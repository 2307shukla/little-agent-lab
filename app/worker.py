import json
import os
import threading
import time

from celery import Celery
from celery.signals import task_postrun, task_prerun, worker_ready
from dotenv import load_dotenv

# Celery imports this module first, so load .env here too when running outside Docker.
load_dotenv()

celery_app = Celery(
    "little_agent_lab",
    broker=os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
    backend=os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/1"),
)

# --- Heartbeat --------------------------------------------------------------------
# The worker runs one job at a time (solo pool), so it cannot answer a control ping while
# a long job runs (insights take minutes). A background thread writes a heartbeat to
# Redis instead, so the status bar can tell "busy" from "down".

HEARTBEAT_KEY = "lal:worker:heartbeat"
HEARTBEAT_SECONDS = 10
_current = {"task": None, "since": None}


def write_heartbeat(store=None) -> None:
    from . import safety
    store = store or safety.store()
    payload = {"time": time.time(), "task": _current["task"], "since": _current["since"]}
    store.set(HEARTBEAT_KEY, json.dumps(payload))
    store.expire(HEARTBEAT_KEY, HEARTBEAT_SECONDS * 6)


def _heartbeat_loop() -> None:
    while True:
        try:
            write_heartbeat()
        except Exception as exc:  # Redis briefly unavailable: try again next tick
            print(f"Heartbeat failed: {exc}")
        time.sleep(HEARTBEAT_SECONDS)


@worker_ready.connect
def _start_heartbeat(**_):
    threading.Thread(target=_heartbeat_loop, name="heartbeat", daemon=True).start()


@task_prerun.connect
def _task_started(task=None, args=None, **_):
    label = (task.name.rsplit(".", 1)[-1] if task else "task").replace("_", " ")
    _current.update(task=f"{label} {args[0]}" if args else label, since=time.time())


@task_postrun.connect
def _task_finished(**_):
    _current.update(task=None, since=None)


@celery_app.task(name="little_agent_lab.process_document")
def process_document_task(document_id: int):
    from .database import SessionLocal
    from .main import process_document_record, queue_insights

    db = SessionLocal()
    try:
        result = process_document_record(document_id, db)
        # The "deep dive" runs as its own job so the summary and chat are usable sooner.
        queue_insights(document_id, db)
        return result
    finally:
        db.close()


@celery_app.task(name="little_agent_lab.generate_insights")
def generate_insights_task(document_id: int):
    from .database import SessionLocal
    from .insights import generate_insights

    db = SessionLocal()
    try:
        result = generate_insights(document_id, db)
        return {"document_id": document_id, "status": result.get("status", "completed")}
    finally:
        db.close()
