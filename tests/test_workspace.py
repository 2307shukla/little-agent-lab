"""Chat across several documents (workspace chat)."""

from pathlib import Path

import pytest

from tests.test_api import PDF, SessionLocal, add_document, client, fresh_db, main, models  # noqa: F401
from tests.test_chat import FakeOllama, use_ollama
from app import safety

TEXTS = {
    "handbook.pdf": ["Employees receive 22 days of paid annual leave. Parental leave is 16 weeks."],
    "invoice.pdf": ["Invoice DEMO-2026-014 from Northstar Design Studio. Total due is 420 dollars."],
    "notes.pdf": ["Meeting notes: the studio picnic is in June at the river park."],
}


@pytest.fixture
def workspace(monkeypatch):
    """Three processed documents; Qdrant is faked in memory and honours the document filter."""
    ids = {}
    for name in TEXTS:
        doc_id = add_document(status="completed")
        with SessionLocal() as db:
            doc = db.get(models.Document, doc_id)
            doc.filename = name
            db.commit()
            Path(main.storage_path, doc.object_key).write_bytes(PDF)
        ids[name] = doc_id
    names = {doc_id: name for name, doc_id in ids.items()}
    original_index = main.index_document

    def index_document(document_id, page_texts, db):
        # Every stored file is the same fake PDF, so index each document's own text instead.
        return original_index(document_id, list(TEXTS[names[document_id]]), db)

    monkeypatch.setattr(main, "index_document", index_document)
    monkeypatch.setattr(main, "extract_pdf_page_texts", lambda data: ["placeholder"])
    monkeypatch.setattr(main, "embed_texts", lambda texts, prefix: [[0.0] * main.EMBEDDING_SIZE for _ in texts])

    stored: list[dict] = []

    def fake_qdrant(method, path, **kwargs):
        body = kwargs.get("json", {})
        if path.endswith("/points/query"):
            match = body["filter"]["must"][0]["match"]
            allowed = set(match.get("any", [match.get("value")]))
            return {"result": {"points": [{"payload": p} for p in stored if p["document_id"] in allowed]}}
        if path.endswith("/points/delete?wait=true"):
            doc_id = body["filter"]["must"][0]["match"]["value"]
            stored[:] = [p for p in stored if p["document_id"] != doc_id]
        elif method == "PUT":
            stored.extend(point["payload"] for point in body["points"])
        return {}

    monkeypatch.setattr(main, "qdrant_request", fake_qdrant)
    return ids


def test_workspace_question_finds_the_right_document(client, workspace, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["<answer>The total due is 420 dollars [invoice.pdf, Page 1].</answer>"]))
    r = client.post("/ask", json={"question": "What is the total due on invoice DEMO-2026-014?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["document_id"] is None and sorted(body["document_ids"]) == sorted(workspace.values())
    top = body["sources"][0]
    assert top["filename"] == "invoice.pdf" and top["document_id"] == workspace["invoice.pdf"]
    prompt = fake.calls[-1]["messages"][-1]["content"]
    assert "[invoice.pdf, Page 1]" in prompt and "several documents" in prompt


def test_document_ids_limit_the_search(client, workspace, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["<answer>I cannot find that in the documents.</answer>"]))
    r = client.post("/ask", json={"question": "What is the total due on the invoice?",
                                  "document_ids": [workspace["handbook.pdf"], workspace["notes.pdf"]]})
    assert r.status_code == 200
    assert {s["filename"] for s in r.json()["sources"]} <= {"handbook.pdf", "notes.pdf"}
    assert "invoice.pdf" not in fake.calls[-1]["messages"][-1]["content"]


def test_workspace_chat_keeps_its_documents_and_history(client, workspace, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["<answer>16 weeks [handbook.pdf, Page 1].</answer>"], planner_reply="parental leave"))
    chosen = [workspace["handbook.pdf"]]
    first = client.post("/ask", json={"question": "How long is parental leave?", "document_ids": chosen}).json()
    # A follow-up with no document_ids keeps the chat's original selection.
    second = client.post("/ask", json={"question": "And annual leave?", "session_id": first["session_id"]}).json()
    assert second["document_ids"] == chosen
    sessions = client.get("/workspace/sessions").json()
    assert sessions[0]["session_id"] == first["session_id"] and sessions[0]["document_ids"] == chosen
    assert [m["role"] for m in client.get(f"/sessions/{first['session_id']}/messages").json()] == \
           ["user", "assistant", "user", "assistant"]


def test_document_and_workspace_sessions_do_not_mix(client, workspace, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["<answer>ok</answer>"]))
    doc_chat = client.post(f"/documents/{workspace['notes.pdf']}/ask", json={"question": "When is the picnic?"}).json()
    r = client.post("/ask", json={"question": "When is the picnic?", "session_id": doc_chat["session_id"]})
    assert r.status_code == 404
    ws_chat = client.post("/ask", json={"question": "When is the picnic?"}).json()
    r = client.post(f"/documents/{workspace['notes.pdf']}/ask",
                    json={"question": "When is the picnic?", "session_id": ws_chat["session_id"]})
    assert r.status_code == 404
    assert all(s["session_id"] != ws_chat["session_id"]
               for s in client.get(f"/documents/{workspace['notes.pdf']}/sessions").json())


def test_no_processed_documents_is_a_clear_error(client):
    add_document(status="uploaded")
    r = client.post("/ask", json={"question": "Anything at all?"})
    assert r.status_code == 409 and "No processed documents" in r.json()["detail"]


def test_workspace_stream(client, workspace, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["<answer>In June [notes.pdf, Page 1].</answer>"]))
    with client.stream("POST", "/ask/stream", json={"question": "When is the studio picnic?"}) as r:
        body = r.read().decode()
    assert r.status_code == 200 and "event: done" in body and '"filename": "notes.pdf"' in body


def test_reindexing_any_document_clears_workspace_cache(client, workspace, monkeypatch):
    monkeypatch.setattr(main, "embed_texts", lambda texts, prefix: [[1.0] + [0.0] * (main.EMBEDDING_SIZE - 1) for _ in texts])
    fake = use_ollama(monkeypatch, FakeOllama(["<answer>June [notes.pdf, Page 1].</answer>"]))
    client.post("/ask", json={"question": "When is the studio picnic?"})
    assert client.post("/ask", json={"question": "When is the studio picnic?"}).json()["cached"] is True
    with SessionLocal() as db:
        main.index_document(workspace["handbook.pdf"], ["changed"], db)
        db.commit()
    assert client.post("/ask", json={"question": "When is the studio picnic?"}).json()["cached"] is False


def test_workspace_cache_is_separate_from_document_cache():
    assert main.Scope([models.Document(id=3)]).cache_key == 3
    scope = main.Scope([models.Document(id=7), models.Document(id=3)], workspace=True)
    assert scope.cache_key == "ws-3-7"


def test_duplicate_uploads_do_not_repeat_sources():
    from app.retrieval import Passage
    passages = [Passage(1, 0, 'Total due is 420 dollars.', document_id=1),
                Passage(1, 0, 'Total  due is 420 dollars.', document_id=2),
                Passage(2, 0, 'Late fees apply.', document_id=3)]
    assert [p.document_id for p in main.drop_duplicate_text(passages)] == [1, 3]
