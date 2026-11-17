"""Unit tests for the backup tool (crypto, incremental storage, pruning, tamper detection).
Postgres and Qdrant are faked; the live restore test is `backup.ps1 -Verify`.

    docker compose --profile tools run --rm --entrypoint pytest backup -q /tool/test_backup.py
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

import backup as tool


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("BACKUP_PASSPHRASE", "correct horse battery staple")
    monkeypatch.setattr(tool, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(tool, "DATA_DIR", tmp_path / "data")
    (tmp_path / "data" / "uploads").mkdir(parents=True)
    (tmp_path / "data" / "datasets").mkdir(parents=True)
    (tmp_path / "data" / "uploads" / "a.pdf").write_bytes(b"%PDF-1 first document")
    (tmp_path / "data" / "datasets" / "s.csv").write_bytes(b"region,revenue\nNorth,1\n")
    monkeypatch.setattr(tool, "pg_dump", lambda: b"PGDMP fake dump")
    monkeypatch.setattr(tool, "table_counts", lambda host=None: {t: 1 for t in tool.COUNTED_TABLES})
    monkeypatch.setattr(tool, "qdrant_snapshot", lambda: b"qdrant snapshot bytes")
    monkeypatch.setattr(tool, "qdrant_points", lambda url: 7)
    return tmp_path


def test_encrypt_round_trip_and_wrong_passphrase(repo, monkeypatch):
    keys = tool.open_repo(create=True)
    blob = keys.encrypt(b"secret")
    assert b"secret" not in blob and keys.decrypt(blob) == b"secret"
    monkeypatch.setenv("BACKUP_PASSPHRASE", "a different passphrase")
    with pytest.raises(tool.BackupError, match="wrong BACKUP_PASSPHRASE"):
        tool.open_repo(create=False)


def test_short_passphrase_is_refused(repo, monkeypatch):
    monkeypatch.setenv("BACKUP_PASSPHRASE", "short")
    with pytest.raises(tool.BackupError, match="at least 12"):
        tool.open_repo(create=True)


def test_backup_is_encrypted_and_incremental(repo):
    first = tool.backup()
    assert first["file_count"] == 2 and first["new_blobs"] == 2
    snapshot = tool.BACKUP_DIR / "snapshots" / first["id"]
    for name in ("db.dump.enc", "files.json.enc", "qdrant.snapshot.enc"):
        assert (snapshot / name).read_bytes().startswith(tool.MAGIC)
    assert b"PGDMP" not in (snapshot / "db.dump.enc").read_bytes()
    assert b"a.pdf" not in (snapshot / "manifest.json").read_bytes()  # no file names in plaintext

    # A second backup with one new file stores only that file.
    (repo / "data" / "uploads" / "b.pdf").write_bytes(b"%PDF-1 second document")
    tool.BACKUP_DIR.joinpath("snapshots", first["id"]).rename(tool.BACKUP_DIR / "snapshots" / "20200101-000000")
    second = tool.backup()
    assert second["file_count"] == 3 and second["new_blobs"] == 1
    assert len(list((tool.BACKUP_DIR / "blobs").iterdir())) == 3


def test_identical_files_are_stored_once(repo):
    (repo / "data" / "uploads" / "copy.pdf").write_bytes(b"%PDF-1 first document")
    result = tool.backup()
    assert result["file_count"] == 3 and result["new_blobs"] == 2


def test_tampering_is_detected(repo):
    result = tool.backup()
    keys = tool.open_repo(create=False)
    snapshot = tool.BACKUP_DIR / "snapshots" / result["id"]
    data = bytearray((snapshot / "db.dump.enc").read_bytes())
    data[-1] ^= 1
    (snapshot / "db.dump.enc").write_bytes(bytes(data))
    with pytest.raises(tool.BackupError, match="corrupted"):
        tool.read_snapshot(keys, snapshot)


def test_corrupted_file_blob_is_detected(repo):
    tool.backup()
    keys = tool.open_repo(create=False)
    blob = next((tool.BACKUP_DIR / "blobs").iterdir())
    blob.write_bytes(keys.encrypt(b"something else"))
    index = tool.load_index(keys, tool.snapshot_dirs()[-1])
    with pytest.raises(tool.BackupError, match="does not match"):
        tool.check_files(keys, index)


def test_prune_keeps_recent_and_minimum(repo, monkeypatch):
    monkeypatch.setattr(tool, "KEEP_MIN", 2)
    monkeypatch.setattr(tool, "RETENTION_DAYS", 30)
    tool.backup()
    keys = tool.open_repo(create=False)
    newest = tool.snapshot_dirs()[-1]
    old_days = [90, 60, 45]
    for days in old_days:  # copy the snapshot under old dates
        stamp = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y%m%d-%H%M%S")
        target = tool.BACKUP_DIR / "snapshots" / stamp
        target.mkdir()
        for path in newest.iterdir():
            (target / path.name).write_bytes(path.read_bytes())
    # An orphan blob nobody refers to.
    (tool.BACKUP_DIR / "blobs" / ("0" * 64)).write_bytes(keys.encrypt(b"orphan"))
    result = tool.prune(keys)
    remaining = [p.name for p in tool.snapshot_dirs()]
    assert len(result["snapshots"]) == 2 and len(remaining) == 2  # 90 and 60 days removed, 45 kept as minimum
    assert ("0" * 64) in result["blobs"]


def test_failures_are_logged_and_alerted(repo, monkeypatch):
    sent = []
    monkeypatch.setattr(tool, "alert", lambda message: sent.append(message))
    monkeypatch.setattr(tool, "pg_dump", lambda: (_ for _ in ()).throw(tool.BackupError("pg_dump failed: no database")))
    assert tool.main(["backup"]) == 1
    entry = json.loads((tool.BACKUP_DIR / "log.jsonl").read_text().splitlines()[-1])
    assert entry["status"] == "failed" and "no database" in entry["error"]
    assert sent and "FAILED" in sent[0]


def test_success_is_logged(repo):
    assert tool.main(["backup"]) == 0
    entry = json.loads((tool.BACKUP_DIR / "log.jsonl").read_text().splitlines()[-1])
    assert entry["status"] == "ok" and entry["file_count"] == 2 and entry["new_blobs"] == 2


def test_restore_requires_confirmation(repo):
    tool.backup()
    with pytest.raises(tool.BackupError, match="--yes"):
        tool.restore(tool.snapshot_dirs()[-1].name, confirmed=False)
