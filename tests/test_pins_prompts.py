"""Pinned chats come first; saved prompts for the "/" menu."""

from tests.test_api import SessionLocal, client, fresh_db, main, models  # noqa: F401
from tests.test_chat import FakeOllama, use_ollama


def test_pinned_chats_are_listed_first(client, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    first = client.post("/chat", json={"question": "Older chat"}).json()["session_id"]
    client.post("/chat", json={"question": "Newer chat"})
    assert [r["title"] for r in client.get("/chat/sessions").json()] == ["Newer chat", "Older chat"]
    pinned = client.put(f"/sessions/{first}/pin", json={"pinned": True}).json()
    assert pinned["pinned"] is True
    rows = client.get("/chat/sessions").json()
    assert [r["title"] for r in rows] == ["Older chat", "Newer chat"] and rows[1]["pinned"] is False
    client.put(f"/sessions/{first}/pin", json={"pinned": False})
    assert client.get("/chat/sessions").json()[0]["title"] == "Newer chat"
    assert client.put("/sessions/missing/pin", json={"pinned": True}).status_code == 404


def test_saved_prompts_crud_and_checks(client):
    made = client.post("/prompts", json={"title": "  Code   review ", "text": " Review this code for bugs:\n "})
    assert made.status_code == 201 and made.json()["title"] == "Code review"
    assert made.json()["text"] == "Review this code for bugs:"
    pid = made.json()["id"]
    client.post("/prompts", json={"title": "Bug report", "text": "Turn this into a bug report:"})
    assert [p["title"] for p in client.get("/prompts").json()] == ["Bug report", "Code review"]
    edited = client.patch(f"/prompts/{pid}", json={"title": "Review", "text": "Review carefully:"}).json()
    assert edited == {"id": pid, "title": "Review", "text": "Review carefully:"}
    assert client.post("/prompts", json={"title": " ", "text": "x"}).status_code == 422
    assert client.post("/prompts", json={"title": "x", "text": "y" * 4001}).status_code == 422
    assert client.delete(f"/prompts/{pid}").status_code == 204
    assert client.delete(f"/prompts/{pid}").status_code == 404
    assert [p["title"] for p in client.get("/prompts").json()] == ["Bug report"]


def test_prompt_limit(client, monkeypatch):
    monkeypatch.setattr(main, "MAX_PROMPTS", 2)
    for i in range(2):
        client.post("/prompts", json={"title": f"P{i}", "text": "t"})
    assert client.post("/prompts", json={"title": "P3", "text": "t"}).status_code == 422
