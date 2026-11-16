"""Reranker and tracing tests. A fake cross-encoder stands in for bge-reranker-base."""

import pytest

from tests.test_api import client, fresh_db  # noqa: F401
from tests.test_chat import FakeOllama, indexed_doc, use_ollama  # noqa: F401
from app import reranker, tracing
from app.retrieval import Passage


class FakeEncoder:
    """Scores a passage by how many query words it contains."""

    def rerank(self, query, documents):
        words = set(query.lower().split())
        return [float(sum(w in doc.lower() for w in words)) for doc in documents]


@pytest.fixture
def fake_reranker(monkeypatch):
    monkeypatch.setattr(reranker, "RERANKER_ENABLED", True)
    monkeypatch.setattr(reranker, "_encoder", FakeEncoder())
    monkeypatch.setattr(reranker, "_load_error", None)


def test_rerank_reorders_and_keeps_top_k(fake_reranker):
    passages = [Passage(1, 0, "general terms"), Passage(1, 1, "late fees apply after due date"),
                Passage(2, 0, "late payment"), Passage(2, 1, "unrelated")]
    kept, ran = reranker.rerank("late fees due", passages, top_k=2)
    assert ran
    assert [p.chunk_index for p in kept] == [1, 0]  # (1,1) scores 3, (2,0) scores 1
    assert kept[0].page == 1 and kept[0].rerank_score == 3.0


def test_rerank_falls_back_when_model_cannot_load(monkeypatch):
    monkeypatch.setattr(reranker, "RERANKER_ENABLED", True)
    monkeypatch.setattr(reranker, "_encoder", None)
    monkeypatch.setattr(reranker, "_load_error", "ConnectionError: no network")
    passages = [Passage(1, i, f"text {i}") for i in range(5)]
    kept, ran = reranker.rerank("anything", passages, top_k=3)
    assert not ran
    assert [p.chunk_index for p in kept] == [0, 1, 2]  # hybrid-search order kept


def test_rerank_survives_encoder_error(monkeypatch):
    class Broken:
        def rerank(self, query, documents):
            raise RuntimeError("onnx failure")
    monkeypatch.setattr(reranker, "RERANKER_ENABLED", True)
    monkeypatch.setattr(reranker, "_encoder", Broken())
    kept, ran = reranker.rerank("q", [Passage(1, 0, "a"), Passage(1, 1, "b")], top_k=1)
    assert not ran and len(kept) == 1


def test_ask_sends_only_reranked_passages(client, indexed_doc, fake_reranker, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["<answer>Late fees are 2 percent [Page 2].</answer>"]))
    monkeypatch.setattr(reranker, "RERANK_TOP_K", 1)
    r = client.post(f"/documents/{indexed_doc['id']}/ask", json={"question": "late fees after due date"})
    assert r.status_code == 200, r.text
    sources = r.json()["sources"]
    assert len(sources) == 1 and sources[0]["page"] == 2
    assert sources[0]["rerank_score"] > 0
    prompt = fake.calls[-1]["messages"][-1]["content"]
    assert "[Page 2]" in prompt and "[Page 1]" not in prompt  # only the reranked passage reached the LLM


def test_health_reports_reranker_and_tracing(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert set(body["reranker"]) == {"enabled", "model", "loaded", "error"}
    assert body["tracing"] is False


def test_tracing_is_a_noop_without_phoenix():
    span = tracing.start("ask", "CHAIN", input_value="question")
    tracing.set_documents(span, "retrieval.documents", [Passage(1, 0, "text", score=0.5)])
    tracing.set_llm(span, "model", [{"role": "user", "content": "hi"}], "out", {"prompt_eval_count": 3, "eval_count": 2})
    tracing.finish(span, output="ok")
    assert not span.is_recording()


def test_answer_span_starts_when_generation_starts(monkeypatch):
    """Regression: the answer span was created after streaming and showed ~0 s."""
    import time as _time
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from app import main

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(tracing, "_tracer", provider.get_tracer("test"))

    prepared = main.PreparedAnswer(session=None, plan=None, sources=[], messages=[{"role": "user", "content": "q"}])
    stats = {"started_ns": _time.time_ns() - 3_000_000_000, "prompt_eval_duration": 2_500_000_000,
             "eval_duration": 400_000_000, "prompt_eval_count": 800, "eval_count": 20}
    main.trace_answer(None, prepared, "answer", None, stats)
    span = exporter.get_finished_spans()[0]
    assert (span.end_time - span.start_time) / 1e9 >= 2.9
    assert span.attributes["llm.ollama_prompt_ms"] == 2500
    assert span.attributes["llm.token_count.prompt"] == 800


# --- contextual compression -------------------------------------------------------

PARAGRAPH = ("Payment terms: net 30 days. The studio closes in December. Late fees of 2 percent apply after "
             "the due date. Office plants are watered on Thursdays. Visitors sign in at reception.")


def test_compress_keeps_relevant_sentences_in_order(fake_reranker):
    [out] = reranker.compress("late fees due date", [Passage(2, 0, PARAGRAPH)], max_sentences=2)
    assert out.text == "Payment terms: net 30 days. … Late fees of 2 percent apply after the due date."
    assert out.page == 2 and out.chunk_index == 0


def test_compress_falls_back_to_keywords_without_reranker(monkeypatch):
    monkeypatch.setattr(reranker, "RERANKER_ENABLED", False)
    [out] = reranker.compress("When are office plants watered?", [Passage(1, 0, PARAGRAPH)], max_sentences=1)
    assert out.text == "Office plants are watered on Thursdays."


def test_compress_leaves_short_passages_and_can_be_disabled(fake_reranker):
    short = Passage(1, 0, "One sentence. Two sentences.")
    assert reranker.compress("q", [short], max_sentences=3)[0] is short
    long = Passage(1, 1, PARAGRAPH)
    assert reranker.compress("q", [long], max_sentences=0)[0] is long


def test_history_is_shortened_in_the_prompt(monkeypatch):
    from app import assistant
    long_answer = "word " * 200
    history = [("user", f"q{i}") if i % 2 == 0 else ("assistant", long_answer) for i in range(8)]
    messages = assistant.history_to_messages(history)
    assert len(messages) == assistant.HISTORY_MESSAGES
    assert all(len(m["content"]) <= assistant.HISTORY_CHARS + 2 for m in messages)
