"""General chat: ask the local model anything, without documents."""

from tests.test_api import SessionLocal, add_document, client, fresh_db, main, models  # noqa: F401
from tests.test_chat import FakeOllama, parse_sse, use_ollama
from app import assistant, general


def test_works_with_no_documents_at_all(client, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["Use ", "`sorted()`."]))
    r = client.post("/chat", json={"question": "How do I sort a list in Python?"})
    assert r.status_code == 200 and r.json()["answer"] == "Use `sorted()`."
    sent = fake.calls[-1]
    assert sent["messages"][0]["role"] == "system" and "cannot see the user's documents" in sent["messages"][0]["content"]
    assert sent["messages"][-1] == {"role": "user", "content": "How do I sort a list in Python?"}
    assert sent["options"]["temperature"] == general.GENERAL_TEMPERATURE


def test_follow_up_sends_the_conversation(client, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["Paris."]))
    first = client.post("/chat", json={"question": "Capital of France?"}).json()
    client.post("/chat", json={"question": "And its population?", "session_id": first["session_id"]})
    roles = [(m["role"], m["content"]) for m in fake.calls[-1]["messages"][1:]]
    assert roles == [("user", "Capital of France?"), ("assistant", "Paris."), ("user", "And its population?")]


def test_stream_emits_tokens_and_saves_the_answer(client, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["Hello", " there!"]))
    with client.stream("POST", "/chat/stream", json={"question": "Say hi"}) as r:
        assert r.status_code == 200
        events = parse_sse(r.read().decode())
    assert [e for e, _ in events] == ["meta", "token", "token", "done"]
    session_id = events[-1][1]["session_id"]
    saved = client.get(f"/sessions/{session_id}/messages").json()
    assert [m["content"] for m in saved] == ["Say hi", "Hello there!"]


def test_stream_reports_ollama_down(client, monkeypatch):
    def down(*a, **k):
        raise assistant.requests.ConnectionError("down")
    monkeypatch.setattr(assistant.requests, "post", down)
    with client.stream("POST", "/chat/stream", json={"question": "Hi"}) as r:
        events = parse_sse(r.read().decode())
    assert events[-1][0] == "error" and events[-1][1]["status"] == 503


def test_general_chats_are_listed_separately(client, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    chat = client.post("/chat", json={"question": "Explain recursion"}).json()["session_id"]
    with SessionLocal() as db:
        db.add(models.ChatSession(document_id=None, title="workspace one"))
        db.commit()
    assert [r["session_id"] for r in client.get("/chat/sessions").json()] == [chat]
    assert [r["title"] for r in client.get("/workspace/sessions").json()] == ["workspace one"]
    assert [r["session_id"] for r in client.get("/chat/sessions", params={"q": "recursion"}).json()] == [chat]


def test_sessions_cannot_cross_modes(client, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    doc = add_document(status="completed")
    chat = client.post("/chat", json={"question": "Hi there"}).json()["session_id"]
    with SessionLocal() as db:
        workspace = models.ChatSession(document_id=None, title="ws")
        db.add(workspace)
        db.commit()
        workspace_id = workspace.id
    assert client.post("/chat", json={"question": "Hi", "session_id": workspace_id}).status_code == 404
    assert client.post("/ask", json={"question": "What is it?", "session_id": chat}).status_code == 404
    assert client.post(f"/documents/{doc}/ask", json={"question": "What is it?", "session_id": chat}).status_code == 404


def test_long_coding_questions_and_prompt_words_are_allowed(client, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["Fine."]))
    code = "Why does this fail?\n" + "x = 1\n" * 500
    assert client.post("/chat", json={"question": code}).status_code == 200
    # The document guardrail would block this; general chat has nothing hidden to protect.
    assert client.post("/chat", json={"question": "What does <system> mean in a prompt?"}).status_code == 200
    assert client.post("/chat", json={"question": "x" * 4001}).status_code == 422


def test_rename_and_delete_work_for_general_chats(client, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    chat = client.post("/chat", json={"question": "Hello"}).json()["session_id"]
    assert client.patch(f"/sessions/{chat}", json={"title": "Greetings"}).json()["title"] == "Greetings"
    assert client.delete(f"/sessions/{chat}").status_code == 204
    assert client.get("/chat/sessions").json() == []


def test_history_is_limited_and_clipped():
    history = [("user", f"q{i}") for i in range(30)] + [("assistant", "word " * 2000)]
    messages = general.build_messages("now", history)
    assert len(messages) == 1 + general.GENERAL_HISTORY_MESSAGES + 1
    assert len(messages[-2]["content"]) <= general.GENERAL_HISTORY_CHARS + 2
