"""Tests for hybrid retrieval, chat memory, query planning, tools, reasoning and streaming.

Ollama and Qdrant are replaced with small fakes, so nothing else needs to run."""

import json
from pathlib import Path

import pytest

from tests.test_api import PDF, SessionLocal, add_document, client, fresh_db, main, models  # noqa: F401
from app import assistant
from app.assistant import ReasoningSplitter, clean_query
from app.retrieval import Passage, bm25_rank, reciprocal_rank_fusion, tokenize


# --- fakes ------------------------------------------------------------------

class FakeOllama:
    """Stands in for requests.post against Ollama's /api/chat."""

    def __init__(self, answer_chunks, planner_reply="", tool_call=False):
        self.answer_chunks = answer_chunks
        self.planner_reply = planner_reply
        self.tool_call = tool_call
        self.calls = []

    def post(self, url, json=None, stream=False, timeout=None):
        self.calls.append(json)
        fake = self

        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                message = {"role": "assistant", "content": fake.planner_reply}
                if fake.tool_call:
                    message["tool_calls"] = [{"function": {"name": "get_document_list", "arguments": {}}}]
                return {"message": message, "done": True}

            def iter_lines(self):
                import json as _json
                for chunk in fake.answer_chunks:
                    yield _json.dumps({"message": {"content": chunk}, "done": False}).encode()
                yield _json.dumps({"message": {"content": ""}, "done": True}).encode()

            def close(self):
                pass

        return Response()


@pytest.fixture
def indexed_doc(monkeypatch):
    """A completed document whose PDF text comes from a fake extractor; Qdrant is faked in memory."""
    doc_id = add_document(status="completed")
    with SessionLocal() as db:
        key = db.get(models.Document, doc_id).object_key
    Path(main.storage_path, key).write_bytes(PDF)

    pages = [
        "Invoice INV-2024-001 issued by Acme Corp. Total amount due is 1,250 dollars.",
        "Payment terms: net 30 days. Late fees of 2 percent apply after the due date.",
    ]
    extracted = []
    monkeypatch.setattr(main, "extract_pdf_page_texts", lambda data: extracted.append(data) or list(pages))
    monkeypatch.setattr(main, "embed_texts", lambda texts, prefix: [[0.0] * main.EMBEDDING_SIZE for _ in texts])

    stored = []

    def fake_qdrant(method, path, **kwargs):
        if path.endswith("/points/query"):
            return {"result": {"points": [{"payload": p} for p in stored]}}
        if method == "PUT":
            stored.extend(p["payload"] for p in kwargs["json"]["points"])
        if path.endswith("/points/delete?wait=true"):
            stored.clear()
        return {}

    monkeypatch.setattr(main, "qdrant_request", fake_qdrant)
    return {"id": doc_id, "extracted": extracted, "stored": stored}


def use_ollama(monkeypatch, fake: FakeOllama):
    monkeypatch.setattr(assistant.requests, "post", fake.post)
    return fake


# --- retrieval ----------------------------------------------------------------

def test_tokenize_keeps_identifiers_whole_and_split():
    tokens = tokenize("Invoice INV-2024-001 due 12/03/2024")
    assert "inv-2024-001" in tokens and "2024" in tokens and "12/03/2024" in tokens


def test_bm25_prefers_exact_identifier():
    texts = ["General payment terms and conditions.", "Invoice INV-2024-001 total 50.", "Another invoice INV-2023-777."]
    ranked = bm25_rank("INV-2024-001", texts)
    assert ranked[0][0] == 1


def test_bm25_ignores_stopword_only_queries():
    assert bm25_rank("what is the", ["anything at all"]) == []


def test_rrf_rewards_passages_found_by_both_methods():
    a, b, c = Passage(1, 0, "a"), Passage(1, 1, "b"), Passage(2, 0, "c")
    merged = reciprocal_rank_fusion(("semantic", [a, b]), ("keyword", [c, a]), limit=3)
    assert merged[0].key == a.key
    assert sorted(merged[0].matched_by) == ["keyword", "semantic"]


# --- reasoning splitter -----------------------------------------------------

def collect(chunks):
    splitter = ReasoningSplitter()
    parts = []
    for chunk in chunks:
        parts += splitter.feed(chunk)
    parts += splitter.flush()
    joined = {"thought": "", "answer": ""}
    for kind, text in parts:
        joined[kind] += text
    return joined


def test_splitter_handles_tags_split_across_chunks():
    out = collect(["<tho", "ught>Page 1 has it.</th", "ought>\n<ans", "wer>Total is 5 [Page 1]</answer>"])
    assert out["thought"] == "Page 1 has it."
    assert out["answer"].strip() == "Total is 5 [Page 1]"


def test_splitter_without_tags_is_all_answer():
    out = collect(["The total ", "is 5 < 6."])
    assert out == {"thought": "", "answer": "The total is 5 < 6."}


# --- planner: query rewriting and tools ---------------------------------------

def test_clean_query_strips_labels_and_falls_back():
    assert clean_query('Search query: "revenue in 2023"', "q") == "revenue in 2023"
    assert clean_query("", "original") == "original"


def test_planner_rewrites_follow_up(monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama([], planner_reply="late fees after the due date"))
    plan = assistant.plan_question("and after that?", [("user", "what are the late fees?"), ("assistant", "2 percent after the due date")],
                                   run_tool=lambda name: "unused")
    assert plan.search_query == "late fees after the due date"
    assert plan.tool_name is None
    assert "tools" not in fake.calls[0]  # not a workspace question


def test_planner_skips_rewrite_for_first_question(monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama([], planner_reply="total due in 2023"))
    plan = assistant.plan_question("What is the total amount due?", [], run_tool=lambda name: "")
    assert plan.search_query == "What is the total amount due?"
    assert fake.calls == []


def test_planner_rejects_embellished_rewrite(monkeypatch):
    # Seen with llama3.2:3b: the planner answered instead of rewriting.
    history = [("user", "What is the total amount due?"), ("assistant", "The total amount due is $420.00 [Page 1].")]
    use_ollama(monkeypatch, FakeOllama([], planner_reply="The invoice was issued by Smith & Co. in 2023"))
    plan = assistant.plan_question("Who issued it?", history, run_tool=lambda name: "")
    assert plan.search_query == "Who issued it?"


def test_planner_rejects_rewrite_unrelated_to_question(monkeypatch):
    # Seen in the UI with llama3.2:3b: a prompt example copied instead of the question.
    history = [("user", "When do late fees apply?"), ("assistant", "After the due date [Page 2].")]
    use_ollama(monkeypatch, FakeOllama([], planner_reply="when do they apply?"))
    plan = assistant.plan_question("How many days of annual leave do I get?", history, run_tool=lambda name: "")
    assert plan.search_query == "How many days of annual leave do I get?"


def test_planner_runs_tool_for_workspace_question(monkeypatch):
    use_ollama(monkeypatch, FakeOllama([], tool_call=True))
    plan = assistant.plan_question("How many documents have I uploaded?", [], run_tool=lambda name: '{"document_count": 3}')
    assert plan.tool_name == "get_document_list"
    assert plan.tool_result == '{"document_count": 3}'


def test_planner_ignores_tool_call_for_content_question(monkeypatch):
    # Small models call tools eagerly; a content question must not be answered from the tool.
    history = [("user", "What is the total amount due?"), ("assistant", "420 dollars")]
    use_ollama(monkeypatch, FakeOllama([], planner_reply="total amount due", tool_call=True))
    plan = assistant.plan_question("and the total?", history, run_tool=lambda name: "nope")
    assert plan.tool_name is None
    assert plan.search_query == "total amount due"


def test_planner_falls_back_when_ollama_is_down(monkeypatch):
    def down(*a, **k):
        raise assistant.requests.ConnectionError("down")
    monkeypatch.setattr(assistant.requests, "post", down)
    plan = assistant.plan_question("What is the total?", [], run_tool=lambda name: "")
    assert plan.search_query == "What is the total?"


# --- ask: hybrid retrieval, OCR re-index, memory --------------------------------

def test_ask_reindexes_old_document_with_ocr_and_returns_sources(client, indexed_doc, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["<thought>Page 1 lists the total.</thought>",
                                        "<answer>The total due is 1,250 dollars [Page 1].</answer>"],
                                       planner_reply="total amount due INV-2024-001"))
    r = client.post(f"/documents/{indexed_doc['id']}/ask", json={"question": "What is the total?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert indexed_doc["extracted"] == [PDF]  # re-indexed via the OCR-capable extractor
    assert body["answer"] == "The total due is 1,250 dollars [Page 1]."
    assert body["reasoning"] == "Page 1 lists the total."
    assert body["search_query"] == "What is the total?"  # first question is not rewritten
    top = body["sources"][0]
    assert top["page"] == 1 and top["filename"] == "a.pdf"
    assert "keyword" in top["matched_by"] and "semantic" in top["matched_by"]
    assert body["citations"][0]["page"] == 1  # old response shape still present
    with SessionLocal() as db:
        assert db.query(models.DocumentChunk).filter_by(document_id=indexed_doc["id"]).count() == 2


def test_follow_up_question_sends_history(client, indexed_doc, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["<answer>2 percent [Page 2].</answer>"], planner_reply="late fees"))
    first = client.post(f"/documents/{indexed_doc['id']}/ask", json={"question": "What are the late fees?"}).json()
    session_id = first["session_id"]

    fake.calls.clear()
    second = client.post(f"/documents/{indexed_doc['id']}/ask",
                         json={"question": "When do they apply?", "session_id": session_id})
    assert second.status_code == 200
    assert second.json()["session_id"] == session_id
    answer_call = fake.calls[-1]
    roles = [m["role"] for m in answer_call["messages"]]
    assert roles == ["system", "user", "assistant", "user"]
    assert answer_call["messages"][1]["content"] == "What are the late fees?"
    assert answer_call["messages"][0]["content"].startswith("You are a careful document assistant")

    messages = client.get(f"/sessions/{session_id}/messages").json()
    assert [m["role"] for m in messages] == ["user", "assistant", "user", "assistant"]
    assert messages[1]["sources"][0]["page"] == 2 or messages[1]["sources"]
    sessions = client.get(f"/documents/{indexed_doc['id']}/sessions").json()
    assert sessions[0]["session_id"] == session_id and sessions[0]["title"] == "What are the late fees?"


def test_session_from_another_document_is_rejected(client, indexed_doc, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["<answer>ok</answer>"], planner_reply="q"))
    session_id = client.post(f"/documents/{indexed_doc['id']}/ask", json={"question": "Anything here?"}).json()["session_id"]
    other = add_document(status="completed")
    r = client.post(f"/documents/{other}/ask", json={"question": "Anything here?", "session_id": session_id})
    assert r.status_code == 404


def test_workspace_question_uses_tool_without_sources(client, indexed_doc, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["<answer>You have 1 document.</answer>"], tool_call=True))
    r = client.post(f"/documents/{indexed_doc['id']}/ask", json={"question": "How many documents have I uploaded?"})
    body = r.json()
    assert body["tool"] == "get_document_list" and body["sources"] == []
    final_user = fake.calls[-1]["messages"][-1]["content"]
    assert '"document_count": 1' in final_user


# --- streaming ------------------------------------------------------------------

def parse_sse(text):
    events = []
    for block in text.strip().split("\n\n"):
        lines = block.splitlines()
        event = lines[0].removeprefix("event: ")
        data = json.loads(lines[1].removeprefix("data: "))
        events.append((event, data))
    return events


def test_stream_emits_meta_thought_tokens_and_done(client, indexed_doc, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["<thought>Check page 1", ".</thought><answer>The total", " is 1,250 [Page 1].</answer>"],
                                       planner_reply="total"))
    with client.stream("POST", f"/documents/{indexed_doc['id']}/ask/stream", json={"question": "What is the total?"}) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        events = parse_sse(r.read().decode())
    kinds = [e for e, _ in events]
    assert kinds[0] == "meta" and kinds[-1] == "done"
    assert events[0][1]["sources"][0]["page"] == 1
    assert "".join(d["text"] for e, d in events if e == "thought") == "Check page 1."
    assert "".join(d["text"] for e, d in events if e == "token").strip() == "The total is 1,250 [Page 1]."
    session_id = events[-1][1]["session_id"]
    saved = client.get(f"/sessions/{session_id}/messages").json()
    assert saved[-1]["content"] == "The total is 1,250 [Page 1]."
    assert saved[-1]["reasoning"] == "Check page 1."


def test_stream_reports_ollama_failure_as_error_event(client, indexed_doc, monkeypatch):
    def down(*a, **k):
        raise assistant.requests.ConnectionError("down")
    monkeypatch.setattr(assistant.requests, "post", down)
    with client.stream("POST", f"/documents/{indexed_doc['id']}/ask/stream", json={"question": "What is the total?"}) as r:
        events = parse_sse(r.read().decode())
    assert events[-1][0] == "error" and events[-1][1]["status"] == 503


def test_stream_rejects_unprocessed_document(client):
    doc_id = add_document(status="uploaded")
    assert client.post(f"/documents/{doc_id}/ask/stream", json={"question": "anything?"}).status_code == 409


def test_document_file_is_served_inline(client, indexed_doc):
    r = client.get(f"/documents/{indexed_doc['id']}/file")
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("inline")
