"""Managing chats: list with message counts, search, rename and delete."""

from tests.test_api import SessionLocal, add_document, client, fresh_db, main, models  # noqa: F401


def make_chat(document_id, title, messages):
    with SessionLocal() as db:
        session = models.ChatSession(document_id=document_id, title=title)
        db.add(session)
        db.flush()
        for role, content in messages:
            db.add(models.ChatMessage(session_id=session.id, role=role, content=content))
        db.commit()
        return session.id


def test_list_includes_message_counts(client):
    doc = add_document(status="completed")
    chat = make_chat(doc, "Leave", [("user", "How many days?"), ("assistant", "25 days.")])
    rows = client.get(f"/documents/{doc}/sessions").json()
    assert rows[0]["session_id"] == chat and rows[0]["message_count"] == 2


def test_search_matches_title_and_message_text(client):
    doc = add_document(status="completed")
    by_title = make_chat(doc, "Parental leave", [("user", "How long?")])
    by_message = make_chat(doc, "Travel", [("user", "What is the per diem?"), ("assistant", "Parental rules differ.")])
    make_chat(doc, "Hardware", [("user", "Laptop stolen?")])
    found = {r["session_id"] for r in client.get(f"/documents/{doc}/sessions", params={"q": "PARENTAL"}).json()}
    assert found == {by_title, by_message}
    assert client.get(f"/documents/{doc}/sessions", params={"q": "nothing like this"}).json() == []


def test_search_treats_wildcards_literally(client):
    make_chat(None, "100% sure", [("user", "x")])
    make_chat(None, "1000 sure", [("user", "y")])
    titles = [r["title"] for r in client.get("/workspace/sessions", params={"q": "100%"}).json()]
    assert titles == ["100% sure"]
    assert client.get("/workspace/sessions", params={"q": "_"}).json() == []


def test_rename_chat(client):
    chat = make_chat(None, "Old", [])
    r = client.patch(f"/sessions/{chat}", json={"title": "  Q3   numbers  "})
    assert r.status_code == 200 and r.json()["title"] == "Q3 numbers"
    assert client.get("/workspace/sessions").json()[0]["title"] == "Q3 numbers"
    assert client.patch(f"/sessions/{chat}", json={"title": "   "}).status_code == 422
    assert client.patch("/sessions/nope", json={"title": "x"}).status_code == 404


def test_delete_chat_removes_its_messages_only(client):
    doc = add_document(status="completed")
    gone = make_chat(doc, "Delete me", [("user", "a"), ("assistant", "b")])
    kept = make_chat(doc, "Keep me", [("user", "c")])
    assert client.delete(f"/sessions/{gone}").status_code == 204
    assert client.get(f"/sessions/{gone}/messages").status_code == 404
    assert [r["session_id"] for r in client.get(f"/documents/{doc}/sessions").json()] == [kept]
    with SessionLocal() as db:
        assert db.query(models.ChatMessage).filter(models.ChatMessage.session_id == gone).count() == 0
        assert db.query(models.ChatMessage).filter(models.ChatMessage.session_id == kept).count() == 1
    assert client.delete(f"/sessions/{gone}").status_code == 404
