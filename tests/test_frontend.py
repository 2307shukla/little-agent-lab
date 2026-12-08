"""One-service hosted demo: the API serves the website's static export (app/frontend.py)."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.frontend import FrontendMiddleware


def make_client(tmp_path):
    (tmp_path / "index.html").write_text("<p>home</p>")
    (tmp_path / "agents.html").write_text("<p>agents page</p>")
    (tmp_path / "_next" / "static").mkdir(parents=True)
    (tmp_path / "_next" / "static" / "a.js").write_text("x")
    (tmp_path.parent / "secret.txt").write_text("nope")
    api = FastAPI()

    @api.get("/health")
    def health():
        return {"status": "ok"}

    @api.get("/agents")
    def agents():
        return ["api"]

    @api.get("/auth/login")
    def login():
        return {"login": True}

    api.add_middleware(FrontendMiddleware, directory=str(tmp_path))
    return TestClient(api)


def test_pages_assets_and_api_prefix(tmp_path):
    client = make_client(tmp_path)
    assert client.get("/").text == "<p>home</p>"
    assert client.get("/agents").text == "<p>agents page</p>"
    assert client.get("/api/agents").json() == ["api"]
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/login").json() == {"login": True}
    asset = client.get("/_next/static/a.js")
    assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]


def test_never_serves_outside_the_export(tmp_path):
    client = make_client(tmp_path)
    assert client.get("/../secret.txt").status_code == 404
    assert client.get("/%2e%2e/secret.txt").status_code == 404
    assert client.post("/agents").status_code == 405  # non-GET goes to the API
