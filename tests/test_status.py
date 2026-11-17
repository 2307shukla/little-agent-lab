import pytest

from tests.test_api import client, fresh_db, main  # noqa: F401
from app import status


@pytest.fixture
def all_ok(monkeypatch):
    for name in status.CHECKS:
        monkeypatch.setitem(status.CHECKS, name, lambda n=name: status.result("ok", n))


def test_overall_is_ok_when_everything_is(all_ok):
    body = status.system_status({"configured": True, "failing": False,
                                 "last_successful_backup": {"time": "2026-11-17T02:00:00"}})
    assert body["overall"] == "ok" and body["services"]["backups"]["detail"].startswith("Last backup 2026-11-17 02:00")


def test_optional_services_off_do_not_raise_alarm(all_ok, monkeypatch):
    monkeypatch.setitem(status.CHECKS, "voice", lambda: status.result("off", "Voice is off"))
    assert status.system_status()["overall"] == "ok"


def test_worst_state_wins(all_ok, monkeypatch):
    monkeypatch.setitem(status.CHECKS, "reranker", lambda: status.result("warn", "loading"))
    assert status.system_status()["overall"] == "warn"
    monkeypatch.setitem(status.CHECKS, "worker", lambda: status.result("down", "no worker"))
    assert status.system_status()["overall"] == "down"


def test_a_crashing_check_is_reported_as_down(all_ok, monkeypatch):
    def boom():
        raise RuntimeError("unexpected")
    monkeypatch.setitem(status.CHECKS, "vectors", boom)
    body = status.system_status()
    assert body["services"]["vectors"]["state"] == "down" and body["overall"] == "down"


def test_failed_backup_is_down_and_missing_backup_warns(all_ok):
    failing = status.system_status({"configured": True, "failing": True, "last_backup": {"error": "pg_dump failed"}})
    assert failing["services"]["backups"]["state"] == "down" and "pg_dump failed" in failing["services"]["backups"]["detail"]
    assert status.system_status({"configured": False})["services"]["backups"]["state"] == "warn"


def test_ollama_check_reports_missing_models(monkeypatch):
    class Tags:
        def json(self):
            return {"models": [{"name": status.OLLAMA_MODEL}]}
    monkeypatch.setattr(status.requests, "get", lambda *a, **k: Tags())
    checked = status.check_ollama()
    assert checked["state"] == "warn" and "ollama pull" in checked["detail"]


def test_status_endpoint(client, all_ok, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "BACKUP_DIR", str(tmp_path))
    body = client.get("/status").json()
    assert set(body["services"]) == set(status.CHECKS) | {"backups"}
    assert body["services"]["backups"]["state"] == "warn"  # no backups yet


def test_busy_worker_is_ok_not_down(monkeypatch):
    import time as _time
    from app import safety, worker
    worker._current.update(task="generate insights 4", since=_time.time() - 150)
    try:
        worker.write_heartbeat(safety.store())
        checked = status.check_worker()
    finally:
        worker._current.update(task=None, since=None)
    assert checked["state"] == "ok" and checked["detail"] == "Busy: generate insights 4 (2 min)"


def test_stale_heartbeat_and_no_ping_is_down(monkeypatch):
    import json, time as _time
    from app import safety, worker
    safety.store().set(worker.HEARTBEAT_KEY, json.dumps({"time": _time.time() - 600, "task": None}))
    monkeypatch.setattr(worker.celery_app.control, "ping", lambda timeout=1.5: [])
    assert status.check_worker()["state"] == "down"


def test_idle_worker_heartbeat(monkeypatch):
    from app import safety, worker
    worker.write_heartbeat(safety.store())
    assert status.check_worker() == {"state": "ok", "detail": "Background processing (idle)"}
