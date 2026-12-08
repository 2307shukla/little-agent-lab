"""One call that reports the health of every part of the system, for the status bar.

Each check is quick (short timeouts) and runs in parallel, so the endpoint answers in
about a second even when something is down. States: "ok", "warn" (working but degraded,
e.g. a model missing), "down", "off" (optional and not started).
"""

import os
from concurrent.futures import ThreadPoolExecutor

import requests
from sqlalchemy import text

from . import datasets, reranker, safety, voice, websearch
from .assistant import OLLAMA_FAST_MODEL, OLLAMA_MODEL, OLLAMA_URL
from .database import engine

QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333").rstrip("/")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "nomic-embed-text:latest")


def result(state: str, detail: str) -> dict:
    return {"state": state, "detail": detail}


def check_ollama() -> dict:
    try:
        tags = requests.get(f"{OLLAMA_URL}/api/tags", timeout=2).json()
    except (requests.RequestException, ValueError):
        return result("down", "Ollama is not reachable. Start the Ollama app.")
    installed = {m.get("name") for m in tags.get("models", [])}
    missing = [m for m in {OLLAMA_MODEL, OLLAMA_FAST_MODEL, EMBEDDING_MODEL} if m not in installed]
    if missing:
        return result("warn", "Missing models: " + ", ".join(sorted(missing)) + " (run ollama pull)")
    return result("ok", f"Answers: {OLLAMA_MODEL}")


def check_database() -> dict:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return result("ok", "PostgreSQL")
    except Exception:
        return result("down", "The database is not reachable.")


def check_qdrant() -> dict:
    try:
        requests.get(f"{QDRANT_URL}/healthz", timeout=2).raise_for_status()
        return result("ok", "Vector search")
    except requests.RequestException:
        return result("down", "Qdrant (vector search) is not reachable.")


def check_redis() -> dict:
    store = safety.store()
    if not hasattr(store, "ping"):
        return result("warn", "Redis unavailable: rate limit and cache are running in memory.")
    try:
        store.ping()
        return result("ok", "Queue, rate limit and cache")
    except Exception:
        return result("down", "Redis is not reachable.")


WORKER_STALE_SECONDS = 45


def check_worker() -> dict:
    """The worker's heartbeat thread keeps writing while a long job runs, so "busy" is not
    mistaken for "down". A control ping is the fallback (e.g. an older worker)."""
    import json
    import time
    from .worker import HEARTBEAT_KEY
    try:
        raw = safety.store().get(HEARTBEAT_KEY)
        beat = json.loads(raw) if raw else None
    except Exception:
        beat = None
    if beat and time.time() - beat.get("time", 0) < WORKER_STALE_SECONDS:
        if beat.get("task"):
            minutes = int((time.time() - (beat.get("since") or time.time())) // 60)
            return result("ok", f"Busy: {beat['task']}" + (f" ({minutes} min)" if minutes else ""))
        return result("ok", "Background processing (idle)")
    try:
        from .worker import celery_app
        if celery_app.control.ping(timeout=1.5):
            return result("ok", "Background processing")
    except Exception:
        pass
    return result("down", "No background worker is answering: uploads will not be processed.")


def check_reranker() -> dict:
    info = reranker.status()
    if not info["enabled"]:
        return result("off", "Reranking is turned off.")
    if info["loaded"]:
        return result("ok", info["model"])
    if info["error"]:
        return result("warn", "Reranker could not load; search order is used instead.")
    return result("warn", "Reranker is still loading.")


def check_sandbox() -> dict:
    if not datasets.enabled():
        return result("off", "Spreadsheet analysis is not configured.")
    try:
        requests.get(f"{datasets.SANDBOX_URL}/health", timeout=2).raise_for_status()
        return result("ok", "Spreadsheet sandbox")
    except requests.RequestException:
        return result("down", "The analysis sandbox is not running.")


def check_voice() -> dict:
    info = voice.status()
    if not info["enabled"] or not info["running"]:
        return result("off", "Voice is off (docker compose --profile voice up -d).")
    return result("ok" if info["ready"] else "warn", "Voice ready" if info["ready"] else "Voice models are loading.")


def check_web() -> dict:
    info = websearch.status()
    return result("ok", "Web search available") if info["running"] else result("off", "Web search is off.")


CHECKS = {
    "ollama": check_ollama, "database": check_database, "vectors": check_qdrant, "redis": check_redis,
    "worker": check_worker, "reranker": check_reranker, "sandbox": check_sandbox,
    "voice": check_voice, "web": check_web,
}


# Hosted demo (Render): these run only in the local stack, so they are "off", not "down".
LOCAL_ONLY = {"ollama", "vectors", "redis", "worker", "sandbox", "voice"}


def hosted_demo() -> bool:
    return os.getenv("HOSTED_DEMO", "false").strip().lower() in {"1", "true", "yes", "on"}


def system_status(backups: dict | None = None) -> dict:
    hosted = hosted_demo()
    checks = {n: c for n, c in CHECKS.items() if not (hosted and n in LOCAL_ONLY)}
    with ThreadPoolExecutor(max_workers=len(checks)) as pool:
        futures = {name: pool.submit(check) for name, check in checks.items()}
        services = {}
        for name, future in futures.items():
            try:
                services[name] = future.result(timeout=4)
            except Exception:
                services[name] = result("down", "Status check failed.")
    if hosted:
        for name in LOCAL_ONLY:
            services[name] = result("off", "Not part of the hosted demo (local install only).")
        backups = None
    if backups is not None:
        if not backups.get("configured"):
            services["backups"] = result("warn", "No backups yet. Run .\\scripts\\backup.ps1")
        elif backups.get("failing"):
            services["backups"] = result("down", "The last backup failed: " + str((backups.get("last_backup") or {}).get("error", ""))[:150])
        else:
            last = backups.get("last_successful_backup") or {}
            services["backups"] = result("ok", f"Last backup {last.get('time', 'unknown')[:16].replace('T', ' ')} UTC")
    states = [s["state"] for s in services.values()]
    overall = "down" if "down" in states else "warn" if "warn" in states else "ok"
    return {"overall": overall, "services": services}
