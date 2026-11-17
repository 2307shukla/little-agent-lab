"""Projects: named groups of Just chats with their own instructions."""

from tests.test_api import SessionLocal, client, fresh_db, main, models  # noqa: F401
from tests.test_chat import FakeOllama, use_ollama


def make(client, name="Java interview prep", instructions="Answer with Java 21 examples."):
    response = client.post("/projects", json={"name": name, "instructions": instructions})
    assert response.status_code == 201
    return response.json()


def test_create_list_rename_and_validate(client):
    project = make(client, name="  Java   interview prep ")
    assert project["name"] == "Java interview prep" and project["chat_count"] == 0
    renamed = client.patch(f"/projects/{project['id']}", json={"name": "Java prep", "instructions": " Be brief. "}).json()
    assert renamed["name"] == "Java prep" and renamed["instructions"] == "Be brief."
    assert [p["name"] for p in client.get("/projects").json()] == ["Java prep"]
    assert client.post("/projects", json={"name": "   "}).status_code == 422
    assert client.post("/projects", json={"name": "x", "instructions": "y" * 3001}).status_code == 422
    assert client.patch("/projects/999", json={"name": "x"}).status_code == 404


def test_new_chat_in_a_project_uses_its_instructions(client, monkeypatch):
    project = make(client)
    fake = use_ollama(monkeypatch, FakeOllama(["Use records."]))
    body = client.post("/chat", json={"question": "How do I model a DTO?", "project_id": project["id"]}).json()
    system = fake.calls[-1]["messages"][0]["content"]
    assert 'project "Java interview prep"' in system and "Answer with Java 21 examples." in system
    rows = client.get("/chat/sessions", params={"project_id": project["id"]}).json()
    assert [r["session_id"] for r in rows] == [body["session_id"]] and rows[0]["project_id"] == project["id"]
    assert client.get("/projects").json()[0]["chat_count"] == 1
    # A follow-up keeps the project even if the request doesn't repeat it.
    client.post("/chat", json={"question": "And with Lombok?", "session_id": body["session_id"]})
    assert "Answer with Java 21 examples." in fake.calls[-1]["messages"][0]["content"]


def test_chats_without_a_project_get_no_project_prompt(client, monkeypatch):
    make(client)
    fake = use_ollama(monkeypatch, FakeOllama(["Hi"]))
    client.post("/chat", json={"question": "Hello"})
    assert "project" not in fake.calls[-1]["messages"][0]["content"].lower()
    assert client.post("/chat", json={"question": "Hello", "project_id": 999}).status_code == 404


def test_move_chats_and_delete_a_project_keeps_them(client, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    project = make(client)
    sid = client.post("/chat", json={"question": "Plain chat"}).json()["session_id"]
    moved = client.put(f"/sessions/{sid}/project", json={"project_id": project["id"]}).json()
    assert moved["project_id"] == project["id"]
    assert len(client.get("/chat/sessions", params={"project_id": project["id"]}).json()) == 1
    assert client.put(f"/sessions/{sid}/project", json={"project_id": 999}).status_code == 404
    assert client.delete(f"/projects/{project['id']}").status_code == 204
    rows = client.get("/chat/sessions").json()
    assert [r["session_id"] for r in rows] == [sid] and rows[0]["project_id"] is None
    assert client.get("/projects").json() == []
    # Only Just chats can be moved.
    with SessionLocal() as db:
        other = models.ChatSession(document_id=None, mode="documents", title="Workspace")
        db.add(other)
        db.commit()
        other_id = other.id
    assert client.put(f"/sessions/{other_id}/project", json={"project_id": None}).status_code == 404


def test_browser_preflight_allows_every_method_the_page_uses(client):
    # The page (localhost:3000) calls the API (localhost:8000), so the browser asks first; a missing
    # method there silently broke saving custom instructions and moving chats.
    for method, path in [("PUT", "/settings/instructions"), ("PUT", "/sessions/x/project"), ("PATCH", "/projects/1"),
                         ("DELETE", "/projects/1"), ("POST", "/code/run")]:
        response = client.options(path, headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": method,
                                                 "Access-Control-Request-Headers": "content-type"})
        assert response.status_code == 200, (method, path)
        assert method in response.headers["access-control-allow-methods"]
