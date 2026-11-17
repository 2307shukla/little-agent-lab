"""little-agent-lab backup tool: encrypted, incremental backups with automated restore tests.

Commands (run through docker compose, see scripts/backup.ps1):
  backup            dump Postgres, snapshot Qdrant, store new/changed files, encrypt, prune
  verify [ID]       restore a snapshot into throwaway Postgres + Qdrant and check counts and hashes
  restore ID        restore a snapshot into the live services (destructive; wrapper asks first)
  list              list snapshots
  status            show the last log entries

Repository layout in BACKUP_DIR:
  repo.json                     salt and scrypt parameters (no secrets)
  blobs/<hmac>                  encrypted file contents, shared by all snapshots (incremental)
  snapshots/<id>/manifest.json  plaintext summary: time, counts, sizes (no file names)
  snapshots/<id>/*.enc          encrypted database dump, Qdrant snapshot and file index
  log.jsonl                     one line per run: action, status, duration, sizes, error

Encryption: AES-256-GCM with keys derived by scrypt from BACKUP_PASSPHRASE. Blob names are
HMAC-SHA256 of the content, so identical files are stored once and names reveal nothing.
"""

import argparse
import base64
import hashlib
import hmac
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

TOOL_VERSION = 1
MAGIC = b"LAL1"
BACKUP_DIR = Path(os.getenv("BACKUP_DIR", "/backups"))
DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
FILE_FOLDERS = ("uploads", "datasets")
QDRANT_URL = os.getenv("QDRANT_URL", "http://qdrant:6333").rstrip("/")
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "little_agent_lab_chunks")
TEST_PGHOST = os.getenv("RESTORE_TEST_PGHOST", "restore-db")
TEST_QDRANT_URL = os.getenv("RESTORE_TEST_QDRANT_URL", "http://restore-qdrant:6333").rstrip("/")
RETENTION_DAYS = int(os.getenv("BACKUP_RETENTION_DAYS", "30"))
KEEP_MIN = int(os.getenv("BACKUP_KEEP_MIN", "3"))
ALERT_WEBHOOK_URL = os.getenv("ALERT_WEBHOOK_URL", "")
COUNTED_TABLES = ("documents", "document_chunks", "document_insights", "chat_sessions", "chat_messages", "datasets",
                  "app_settings", "memories", "projects", "prompts")


class BackupError(Exception):
    pass


# --- crypto ------------------------------------------------------------------------

class Keys:
    def __init__(self, passphrase: str, salt: bytes, n: int, r: int, p: int):
        material = Scrypt(salt=salt, length=64, n=n, r=r, p=p).derive(passphrase.encode())
        self.aead = AESGCM(material[:32])
        self.mac_key = material[32:]

    def encrypt(self, data: bytes) -> bytes:
        nonce = os.urandom(12)
        return MAGIC + nonce + self.aead.encrypt(nonce, data, MAGIC)

    def decrypt(self, blob: bytes) -> bytes:
        if not blob.startswith(MAGIC):
            raise BackupError("Not an encrypted backup file")
        try:
            return self.aead.decrypt(blob[4:16], blob[16:], MAGIC)
        except Exception as exc:
            raise BackupError("Decryption failed: wrong BACKUP_PASSPHRASE or corrupted file") from exc

    def blob_name(self, data: bytes) -> str:
        return hmac.new(self.mac_key, data, hashlib.sha256).hexdigest()


def passphrase() -> str:
    value = os.getenv("BACKUP_PASSPHRASE", "")
    if len(value) < 12:
        raise BackupError("Set BACKUP_PASSPHRASE in .env (at least 12 characters). Keep a copy somewhere safe: "
                          "backups cannot be decrypted without it.")
    return value


def open_repo(create: bool) -> Keys:
    config_path = BACKUP_DIR / "repo.json"
    if not config_path.exists():
        if not create:
            raise BackupError(f"No backup repository in {BACKUP_DIR}")
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        config = {"version": TOOL_VERSION, "kdf": "scrypt", "salt": base64.b64encode(os.urandom(16)).decode(),
                  "n": 2 ** 15, "r": 8, "p": 1}
        keys = Keys(passphrase(), base64.b64decode(config["salt"]), config["n"], config["r"], config["p"])
        config["check"] = base64.b64encode(keys.encrypt(b"little-agent-lab")).decode()
        write_atomic(config_path, json.dumps(config, indent=2).encode())
        return keys
    config = json.loads(config_path.read_text())
    keys = Keys(passphrase(), base64.b64decode(config["salt"]), config["n"], config["r"], config["p"])
    keys.decrypt(base64.b64decode(config["check"]))  # fails early on a wrong passphrase
    return keys


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


# --- services ----------------------------------------------------------------------

def http(method: str, url: str, body: bytes | None = None, headers: dict | None = None, timeout: int = 120) -> bytes:
    request = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise BackupError(f"{method} {url} -> HTTP {exc.code}: {exc.read()[:300]!r}") from exc
    except urllib.error.URLError as exc:
        raise BackupError(f"{method} {url} failed: {exc.reason}") from exc


def pg_env(host: str | None = None) -> dict:
    env = dict(os.environ)
    if host:
        env["PGHOST"] = host
    return env


def pg_dump() -> bytes:
    result = subprocess.run(["pg_dump", "--format=custom", "--no-owner"], capture_output=True, env=pg_env())
    if result.returncode != 0:
        raise BackupError(f"pg_dump failed: {result.stderr.decode()[-500:]}")
    return result.stdout


def table_counts(host: str | None = None) -> dict:
    counts = {}
    for table in COUNTED_TABLES:
        result = subprocess.run(["psql", "-tAc", f"SELECT count(*) FROM {table}"], capture_output=True,
                                env=pg_env(host))
        counts[table] = int(result.stdout.decode().strip()) if result.returncode == 0 else None
    return counts


def wait_for_postgres(host: str, seconds: int = 90) -> None:
    for _ in range(seconds):
        if subprocess.run(["pg_isready", "-q"], env=pg_env(host)).returncode == 0:
            return
        time.sleep(1)
    raise BackupError(f"Postgres at {host} did not become ready")


def wait_for_qdrant(url: str, seconds: int = 90) -> None:
    for _ in range(seconds):
        try:
            http("GET", f"{url}/healthz", timeout=3)
            return
        except BackupError:
            time.sleep(1)
    raise BackupError(f"Qdrant at {url} did not become ready")


def qdrant_points(url: str) -> int | None:
    try:
        info = json.loads(http("GET", f"{url}/collections/{QDRANT_COLLECTION}"))
    except BackupError as exc:
        if "HTTP 404" in str(exc):
            return None
        raise
    return info["result"].get("points_count")


def qdrant_snapshot() -> bytes | None:
    if qdrant_points(QDRANT_URL) is None:
        return None  # no collection yet
    created = json.loads(http("POST", f"{QDRANT_URL}/collections/{QDRANT_COLLECTION}/snapshots?wait=true", timeout=600))
    name = created["result"]["name"]
    try:
        return http("GET", f"{QDRANT_URL}/collections/{QDRANT_COLLECTION}/snapshots/{name}", timeout=600)
    finally:
        try:
            http("DELETE", f"{QDRANT_URL}/collections/{QDRANT_COLLECTION}/snapshots/{name}")
        except BackupError:
            pass


def qdrant_restore(url: str, snapshot: bytes) -> None:
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"snapshot\"; filename=\"backup.snapshot\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + snapshot + f"\r\n--{boundary}--\r\n".encode()
    http("POST", f"{url}/collections/{QDRANT_COLLECTION}/snapshots/upload?priority=snapshot&wait=true", body,
         {"Content-Type": f"multipart/form-data; boundary={boundary}"}, timeout=600)


# --- snapshots ----------------------------------------------------------------------

def snapshot_dirs() -> list[Path]:
    root = BACKUP_DIR / "snapshots"
    return sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")) if root.exists() else []


def load_index(keys: Keys, snapshot: Path) -> list[dict]:
    return json.loads(keys.decrypt((snapshot / "files.json.enc").read_bytes()))


def backup() -> dict:
    keys = open_repo(create=True)
    started = time.monotonic()
    snapshot_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    work = BACKUP_DIR / "snapshots" / f".tmp-{snapshot_id}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    database = pg_dump()
    counts = table_counts()
    vectors = qdrant_snapshot()
    points = qdrant_points(QDRANT_URL)

    files, new_blobs, new_bytes, total_bytes = [], [], 0, 0
    for folder in FILE_FOLDERS:
        base = DATA_DIR / folder
        if not base.exists():
            continue
        for path in sorted(p for p in base.rglob("*") if p.is_file()):
            data = path.read_bytes()
            name = keys.blob_name(data)
            blob_path = BACKUP_DIR / "blobs" / name
            if not blob_path.exists():  # incremental: unchanged files are already stored
                encrypted = keys.encrypt(data)
                write_atomic(blob_path, encrypted)
                new_blobs.append(name)
                new_bytes += len(encrypted)
            total_bytes += len(data)
            files.append({"path": str(path.relative_to(DATA_DIR)).replace("\\", "/"), "blob": name,
                          "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})

    artifacts = {"db.dump.enc": keys.encrypt(database), "files.json.enc": keys.encrypt(json.dumps(files).encode())}
    if vectors is not None:
        artifacts["qdrant.snapshot.enc"] = keys.encrypt(vectors)
    for name, data in artifacts.items():
        write_atomic(work / name, data)
    manifest = {
        "id": snapshot_id, "created": datetime.now(timezone.utc).isoformat(), "tool_version": TOOL_VERSION,
        "encrypted": "AES-256-GCM", "counts": counts, "qdrant_points": points, "file_count": len(files),
        "files_bytes": total_bytes, "new_blobs": len(new_blobs), "new_blob_bytes": new_bytes,
        "database_bytes": len(database), "vector_bytes": len(vectors) if vectors else 0,
        "snapshot_bytes": sum(len(d) for d in artifacts.values()),
        "artifact_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in artifacts.items()},
    }
    write_atomic(work / "manifest.json", json.dumps(manifest, indent=2).encode())
    final = BACKUP_DIR / "snapshots" / snapshot_id
    os.replace(work, final)

    pruned = prune(keys)
    cloud = upload_to_cloud(final, new_blobs, pruned)
    manifest["duration_seconds"] = round(time.monotonic() - started, 1)
    manifest["pruned_snapshots"] = pruned["snapshots"]
    manifest["cloud"] = cloud
    return manifest


def prune(keys: Keys) -> dict:
    """Delete snapshots older than RETENTION_DAYS (always keeping the newest KEEP_MIN), then
    delete blobs no remaining snapshot refers to."""
    snapshots = snapshot_dirs()
    cutoff = datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)
    removed = []
    for snapshot in snapshots[:-KEEP_MIN] if KEEP_MIN else snapshots:
        created = datetime.strptime(snapshot.name, "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc)
        if created < cutoff:
            shutil.rmtree(snapshot)
            removed.append(snapshot.name)
    referenced = {entry["blob"] for snapshot in snapshot_dirs() for entry in load_index(keys, snapshot)}
    removed_blobs = []
    blob_dir = BACKUP_DIR / "blobs"
    if blob_dir.exists():
        for blob in blob_dir.iterdir():
            if blob.is_file() and blob.name not in referenced and not blob.name.startswith("."):
                blob.unlink()
                removed_blobs.append(blob.name)
    return {"snapshots": removed, "blobs": removed_blobs}


def pick_snapshot(snapshot_id: str | None) -> Path:
    snapshots = snapshot_dirs()
    if not snapshots:
        raise BackupError("No snapshots yet. Run a backup first.")
    if snapshot_id is None:
        return snapshots[-1]
    for snapshot in snapshots:
        if snapshot.name == snapshot_id:
            return snapshot
    raise BackupError(f"Snapshot {snapshot_id} not found")


def read_snapshot(keys: Keys, snapshot: Path) -> tuple[dict, dict]:
    manifest = json.loads((snapshot / "manifest.json").read_text())
    artifacts = {}
    for name, digest in manifest["artifact_sha256"].items():
        data = (snapshot / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise BackupError(f"{snapshot.name}/{name} is corrupted (checksum mismatch)")
        artifacts[name] = keys.decrypt(data)
    return manifest, artifacts


def check_files(keys: Keys, files: list[dict]) -> int:
    for entry in files:
        blob = BACKUP_DIR / "blobs" / entry["blob"]
        if not blob.exists():
            raise BackupError(f"Missing stored file for {entry['path']}")
        if hashlib.sha256(keys.decrypt(blob.read_bytes())).hexdigest() != entry["sha256"]:
            raise BackupError(f"Stored file for {entry['path']} does not match its checksum")
    return len(files)


def verify(snapshot_id: str | None) -> dict:
    """Restore into throwaway services and compare with what was backed up."""
    keys = open_repo(create=False)
    started = time.monotonic()
    snapshot = pick_snapshot(snapshot_id)
    manifest, artifacts = read_snapshot(keys, snapshot)
    files_ok = check_files(keys, json.loads(artifacts["files.json.enc"]))

    wait_for_postgres(TEST_PGHOST)
    restored = subprocess.run(["pg_restore", "--no-owner", "--clean", "--if-exists", "--dbname",
                               os.getenv("PGDATABASE", "little_agent_lab")],
                              input=artifacts["db.dump.enc"], capture_output=True, env=pg_env(TEST_PGHOST))
    if restored.returncode != 0 and b"error" in restored.stderr.lower():
        raise BackupError(f"pg_restore into the test database failed: {restored.stderr.decode()[-500:]}")
    counts = table_counts(TEST_PGHOST)
    mismatched = {t: (manifest["counts"][t], counts[t]) for t in COUNTED_TABLES if manifest["counts"].get(t) != counts.get(t)}
    if mismatched:
        raise BackupError(f"Restored row counts differ (expected, got): {mismatched}")

    points = None
    if "qdrant.snapshot.enc" in artifacts:
        wait_for_qdrant(TEST_QDRANT_URL)
        qdrant_restore(TEST_QDRANT_URL, artifacts["qdrant.snapshot.enc"])
        points = qdrant_points(TEST_QDRANT_URL)
        if points != manifest["qdrant_points"]:
            raise BackupError(f"Restored vectors differ: expected {manifest['qdrant_points']}, got {points}")
    return {"snapshot": snapshot.name, "rows": counts, "qdrant_points": points, "files_checked": files_ok,
            "duration_seconds": round(time.monotonic() - started, 1)}


def restore(snapshot_id: str, confirmed: bool) -> dict:
    if not confirmed:
        raise BackupError("Restore overwrites the current database, vectors and files. Re-run with --yes.")
    keys = open_repo(create=False)
    snapshot = pick_snapshot(snapshot_id)
    manifest, artifacts = read_snapshot(keys, snapshot)
    files = json.loads(artifacts["files.json.enc"])
    check_files(keys, files)  # fail before touching anything
    result = subprocess.run(["pg_restore", "--no-owner", "--clean", "--if-exists", "--dbname",
                             os.getenv("PGDATABASE", "little_agent_lab")],
                            input=artifacts["db.dump.enc"], capture_output=True, env=pg_env())
    if result.returncode != 0 and b"error" in result.stderr.lower():
        raise BackupError(f"pg_restore failed: {result.stderr.decode()[-500:]}")
    if "qdrant.snapshot.enc" in artifacts:
        qdrant_restore(QDRANT_URL, artifacts["qdrant.snapshot.enc"])
    for entry in files:
        target = DATA_DIR / entry["path"]
        if not str(target.resolve()).startswith(str(DATA_DIR.resolve())):
            raise BackupError(f"Refusing to write outside {DATA_DIR}: {entry['path']}")
        write_atomic(target, keys.decrypt((BACKUP_DIR / "blobs" / entry["blob"]).read_bytes()))
    return {"snapshot": snapshot.name, "files_restored": len(files), "counts": manifest["counts"]}


# --- cloud (optional, S3-compatible) -------------------------------------------------

def s3_client():
    if not os.getenv("S3_BUCKET"):
        return None
    import boto3
    return boto3.client("s3", endpoint_url=os.getenv("S3_ENDPOINT") or None,
                        aws_access_key_id=os.getenv("S3_ACCESS_KEY_ID"),
                        aws_secret_access_key=os.getenv("S3_SECRET_ACCESS_KEY"),
                        region_name=os.getenv("S3_REGION", "auto"))


def upload_to_cloud(snapshot: Path, new_blobs: list[str], pruned: dict) -> dict | None:
    """Mirror the (already encrypted) repository to S3-compatible storage. Only new blobs are
    uploaded; snapshots and blobs pruned locally are deleted remotely too."""
    client = s3_client()
    if client is None:
        return None
    bucket, prefix = os.environ["S3_BUCKET"], os.getenv("S3_PREFIX", "little-agent-lab").strip("/")
    uploaded = 0
    for name in new_blobs:
        client.upload_file(str(BACKUP_DIR / "blobs" / name), bucket, f"{prefix}/blobs/{name}")
        uploaded += 1
    for path in snapshot.iterdir():
        client.upload_file(str(path), bucket, f"{prefix}/snapshots/{snapshot.name}/{path.name}")
        uploaded += 1
    client.upload_file(str(BACKUP_DIR / "repo.json"), bucket, f"{prefix}/repo.json")
    deleted = 0
    for snapshot_name in pruned["snapshots"]:
        listed = client.list_objects_v2(Bucket=bucket, Prefix=f"{prefix}/snapshots/{snapshot_name}/")
        for item in listed.get("Contents", []):
            client.delete_object(Bucket=bucket, Key=item["Key"])
            deleted += 1
    for name in pruned["blobs"]:
        client.delete_object(Bucket=bucket, Key=f"{prefix}/blobs/{name}")
        deleted += 1
    return {"bucket": bucket, "uploaded_objects": uploaded, "deleted_objects": deleted}


# --- logging and alerts ---------------------------------------------------------------

def log(entry: dict) -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    with open(BACKUP_DIR / "log.jsonl", "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, default=str) + "\n")


def alert(message: str) -> None:
    """Slack and Teams incoming webhooks both accept {"text": ...}."""
    if not ALERT_WEBHOOK_URL:
        return
    try:
        http("POST", ALERT_WEBHOOK_URL, json.dumps({"text": message}).encode(), {"Content-Type": "application/json"}, 15)
    except BackupError as exc:
        print(f"Alert could not be sent: {exc}", file=sys.stderr)


def run(action: str, func, *args) -> int:
    started = time.monotonic()
    stamp = datetime.now(timezone.utc).isoformat()
    try:
        result = func(*args)
    except Exception as exc:  # every failure is logged and alerted, never silent
        error = str(exc) if isinstance(exc, BackupError) else f"{type(exc).__name__}: {exc}"
        log({"time": stamp, "action": action, "status": "failed", "error": error[:1000],
             "duration_seconds": round(time.monotonic() - started, 1)})
        alert(f":rotating_light: little-agent-lab {action} FAILED: {error[:500]}")
        print(f"{action} failed: {error}", file=sys.stderr)
        return 1
    entry = {"time": stamp, "action": action, "status": "ok",
             "duration_seconds": result.get("duration_seconds", round(time.monotonic() - started, 1))}
    for key in ("id", "snapshot", "snapshot_bytes", "files_bytes", "file_count", "new_blobs", "new_blob_bytes",
                "database_bytes", "vector_bytes", "qdrant_points", "files_checked", "files_restored",
                "pruned_snapshots", "cloud"):
        if key in result:
            entry[key] = result[key]
    log(entry)
    print(json.dumps(result, indent=2, default=str))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("backup")
    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("snapshot", nargs="?")
    restore_parser = sub.add_parser("restore")
    restore_parser.add_argument("snapshot")
    restore_parser.add_argument("--yes", action="store_true")
    sub.add_parser("list")
    sub.add_parser("status")
    args = parser.parse_args(argv)

    if args.command == "backup":
        return run("backup", backup)
    if args.command == "verify":
        return run("verify", verify, args.snapshot)
    if args.command == "restore":
        return run("restore", restore, args.snapshot, args.yes)
    if args.command == "list":
        for snapshot in snapshot_dirs():
            m = json.loads((snapshot / "manifest.json").read_text())
            print(f"{m['id']}  docs={m['counts'].get('documents')}  files={m['file_count']}  "
                  f"vectors={m['qdrant_points']}  size={m['snapshot_bytes'] + m['new_blob_bytes']:,} B new")
        return 0
    path = BACKUP_DIR / "log.jsonl"
    print(path.read_text()[-4000:] if path.exists() else "No backups logged yet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
