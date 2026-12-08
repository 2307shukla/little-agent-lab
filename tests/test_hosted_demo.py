"""Hosted demo: Neon-style database URLs and the API's own sign-in check."""

from tests.test_api import client, fresh_db, main  # noqa: F401, I001
from app import agents, auth  # noqa: E402
from app.database import normalise_url  # noqa: E402


def test_neon_urls_use_pg8000_with_tls():
    url, args = normalise_url("postgresql://u:p@ep-x.aws.neon.tech/neondb?sslmode=require&channel_binding=require")
    assert url == "postgresql+pg8000://u:p@ep-x.aws.neon.tech/neondb" and args == {"ssl_context": True}
    url, args = normalise_url("postgres://u:p@host:5432/db")
    assert url == "postgresql+pg8000://u:p@host:5432/db" and args == {}
    assert normalise_url("postgresql+pg8000://lab:x@localhost:5432/db") == ("postgresql+pg8000://lab:x@localhost:5432/db", {})
    assert normalise_url("sqlite:///tmp/test.db") == ("sqlite:///tmp/test.db", {})


def test_sign_in_is_required_when_enabled(client, monkeypatch):
    assert client.get("/agents").status_code == 200  # off by default (local use)
    monkeypatch.setattr(main, "AUTH_REQUIRED", True)
    blocked = client.get("/agents")
    assert blocked.status_code == 401 and blocked.json()["detail"] == "Sign in required."
    assert client.get("/health").status_code == 200
    monkeypatch.setattr(auth, "valid_token", lambda token, now=None: token == "good")
    client.cookies.set(auth.COOKIE, "good")
    assert client.get("/agents").status_code == 200
    client.cookies.clear()
    key = client.post("/agents/api-keys", json={"name": "ci", "role": "viewer"}, cookies={auth.COOKIE: "good"}).json()["key"]
    assert client.get("/agents", headers={"X-API-Key": key}).status_code == 200
    assert agents.valid_api_key(key)


def test_hosted_demo_status_marks_local_services_off(monkeypatch):
    from app import status
    monkeypatch.setenv("HOSTED_DEMO", "true")
    monkeypatch.setattr(status, "CHECKS", {**status.CHECKS, **{n: (lambda: status.result("down", "x")) for n in status.LOCAL_ONLY},
                                           "database": lambda: status.result("ok", "db"), "reranker": lambda: status.result("off", ""),
                                           "web": lambda: status.result("off", "")})
    data = status.system_status({"configured": False})
    assert data["overall"] == "ok"
    assert all(data["services"][n]["state"] == "off" for n in status.LOCAL_ONLY)
    assert "backups" not in data["services"]
