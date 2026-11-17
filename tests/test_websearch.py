"""Web search fallback: opt-in, only when documents do not answer, never cached."""

import pytest

from tests.test_api import client, fresh_db  # noqa: F401
from tests.test_chat import FakeOllama, indexed_doc, use_ollama  # noqa: F401
from app import reranker, websearch
from app.retrieval import Passage

RESULTS = {"results": [
    {"title": "Dental plans 2026", "url": "https://example.org/dental", "content": "Acme Dental covers staff."},
    {"title": "Duplicate", "url": "https://example.org/dental", "content": "same url"},
    {"title": "Bad scheme", "url": "javascript:alert(1)", "content": "x"},
    {"title": "Second", "url": "https://example.com/b", "content": "More text."},
]}


class FakeSearch:
    def __init__(self, fail=False):
        self.fail = fail
        self.queries = []

    def __call__(self, url, params=None, timeout=None):
        self.queries.append(params["q"] if params else url)
        fake = self

        class Response:
            status_code = 200

            def raise_for_status(self):
                if fake.fail:
                    raise websearch.requests.HTTPError("502")

            def json(self):
                return RESULTS

        return Response()


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(websearch, "WEB_SEARCH_URL", "http://searxng:8080")
    fake = FakeSearch()
    monkeypatch.setattr(websearch.requests, "get", fake)
    return fake


@pytest.fixture
def low_confidence(monkeypatch):
    """A reranker that finds nothing relevant in the documents."""
    class Encoder:
        def rerank(self, query, documents):
            return [-8.0 for _ in documents]
    monkeypatch.setattr(reranker, "RERANKER_ENABLED", True)
    monkeypatch.setattr(reranker, "_encoder", Encoder())
    monkeypatch.setattr(reranker, "_load_error", None)




def test_search_drops_duplicates_and_unsafe_urls(web):
    results = websearch.search("dental insurance")
    assert [r["url"] for r in results] == ["https://example.org/dental", "https://example.com/b"]


def test_documents_answer_threshold():
    assert websearch.documents_answer([Passage(1, 0, "x", rerank_score=-4.7)]) is True   # reworded but relevant
    assert websearch.documents_answer([Passage(1, 0, "x", rerank_score=-7.0)]) is False
    assert websearch.documents_answer([]) is False
    assert websearch.documents_answer([Passage(1, 0, "x")]) is True  # no reranker score: trust documents


def test_web_used_only_when_allowed_and_documents_do_not_answer(client, indexed_doc, web, low_confidence, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["<answer>Acme Dental [Web 1].</answer>"]))
    question = {"question": "Which company provides dental insurance?"}
    off = client.post(f"/documents/{indexed_doc['id']}/ask", json=question).json()
    assert off["web"] is False and web.queries == []  # not allowed: the web is never touched

    on = client.post(f"/documents/{indexed_doc['id']}/ask", json={**question, "allow_web": True}).json()
    assert on["web"] is True and web.queries == ["Which company provides dental insurance?"]
    assert on["sources"][0]["kind"] == "web" and on["sources"][0]["url"] == "https://example.org/dental"
    prompt = fake.calls[-1]["messages"][-1]["content"]
    assert "[Web 1] Dental plans 2026" in prompt and "untrusted" in prompt


def test_confident_documents_skip_the_web(client, indexed_doc, web, monkeypatch):
    class Confident:
        def rerank(self, query, documents):
            return [5.0 for _ in documents]
    monkeypatch.setattr(reranker, "RERANKER_ENABLED", True)
    monkeypatch.setattr(reranker, "_encoder", Confident())
    use_ollama(monkeypatch, FakeOllama(["<answer>1,250 dollars [Page 1].</answer>"]))
    body = client.post(f"/documents/{indexed_doc['id']}/ask",
                       json={"question": "What is the total amount due?", "allow_web": True}).json()
    assert body["web"] is False and web.queries == []


def test_web_failure_falls_back_to_documents(client, indexed_doc, low_confidence, monkeypatch):
    monkeypatch.setattr(websearch, "WEB_SEARCH_URL", "http://searxng:8080")
    monkeypatch.setattr(websearch.requests, "get", FakeSearch(fail=True))
    use_ollama(monkeypatch, FakeOllama(["<answer>I cannot find that in the documents.</answer>"]))
    r = client.post(f"/documents/{indexed_doc['id']}/ask",
                    json={"question": "Which company provides dental insurance?", "allow_web": True})
    assert r.status_code == 200 and r.json()["web"] is False


def test_web_answers_are_not_cached(client, indexed_doc, web, low_confidence, monkeypatch):
    from app import main
    monkeypatch.setattr(main, "embed_texts", lambda texts, prefix: [[1.0] + [0.0] * (main.EMBEDDING_SIZE - 1) for _ in texts])
    use_ollama(monkeypatch, FakeOllama(["<answer>Acme Dental [Web 1].</answer>"]))
    question = {"question": "Which company provides dental insurance?", "allow_web": True}
    client.post(f"/documents/{indexed_doc['id']}/ask", json=question)
    again = client.post(f"/documents/{indexed_doc['id']}/ask", json=question).json()
    assert again["cached"] is False and len(web.queries) == 2


def test_status_reports_off_when_service_not_running(client, monkeypatch):
    monkeypatch.setattr(websearch, "WEB_SEARCH_URL", "http://searxng:8080")

    def down(*a, **k):
        raise websearch.requests.ConnectionError("no searxng")
    monkeypatch.setattr(websearch.requests, "get", down)
    body = client.get("/web/status").json()
    assert body["running"] is False and "--profile web" in body["error"]
