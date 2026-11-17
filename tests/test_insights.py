import json

import pytest

from tests.test_api import SessionLocal, add_document, client, fresh_db, main, models  # noqa: F401
from app import assistant, insights


def add_chunks(doc_id, pages):
    with SessionLocal() as db:
        for page, text in enumerate(pages, start=1):
            db.add(models.DocumentChunk(document_id=doc_id, page=page, chunk_index=0, text=text))
        db.commit()


class FakeInsightModel:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def post(self, url, json=None, stream=False, timeout=None):
        self.calls.append(json)
        reply = self.replies[min(len(self.calls) - 1, len(self.replies) - 1)]

        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                import json as _json
                return {"message": {"content": _json.dumps(reply)}}

        return Response()


INVOICE = ["NORTHSTAR DESIGN STUDIO invoice DEMO-2026-014. Invoice date November 16, 2026. "
           "Due date December 16, 2026. BILL TO Cedar Grove Community Library. TOTAL DUE $420.00"]


@pytest.fixture
def queued(monkeypatch):
    calls = []
    from app import worker
    monkeypatch.setattr(worker.generate_insights_task, "delay", lambda doc_id: calls.append(doc_id))
    return calls


def test_grounding_drops_invented_entities_and_dates():
    text = "Invoice DEMO-2026-014 from Northstar. Due December 16, 2026."
    entities = insights.grounded_entities([
        {"name": "Northstar", "type": "organization"},
        {"name": "Acme Corp", "type": "organization"},          # not in the text
        {"name": "northstar", "type": "organization"},          # duplicate
        {"name": "DEMO-2026-014", "type": "weird-type"},
    ], text)
    assert [e["name"] for e in entities] == ["Northstar", "DEMO-2026-014"]
    assert entities[1]["type"] == "other"
    timeline = insights.grounded_timeline([
        {"date": "December 16, 2026", "event": "Payment due", "page": 1},
        {"date": "2026-12-16", "event": "Payment due (numeric)", "page": 0},   # numbers present
        {"date": "March 3, 2025", "event": "Invented", "page": 1},              # not present
    ], text)
    assert [t["event"] for t in timeline] == ["Payment due", "Payment due (numeric)"]
    assert timeline[1]["page"] is None


def test_generate_insights_stores_grounded_result(monkeypatch):
    doc_id = add_document(status="completed")
    add_chunks(doc_id, INVOICE)
    fake = FakeInsightModel({
        "executive_summary": "An invoice from Northstar Design Studio for $420.00, due December 16, 2026.",
        "entities": [{"name": "NORTHSTAR DESIGN STUDIO", "type": "organization", "detail": "issuer"},
                     {"name": "Imaginary LLC", "type": "organization"}],
        "timeline": [{"date": "December 16, 2026", "event": "Payment due", "page": 1}],
    })
    monkeypatch.setattr(assistant.requests, "post", fake.post)
    with SessionLocal() as db:
        insights.generate_insights(doc_id, db)
    assert fake.calls[0]["format"]["required"] == ["executive_summary", "entities", "timeline"]
    assert "[Page 1]" in fake.calls[0]["messages"][1]["content"]
    with SessionLocal() as db:
        saved = insights.insight_json(db.get(models.DocumentInsight, doc_id), doc_id)
    assert saved["status"] == "completed"
    assert [e["name"] for e in saved["entities"]] == ["NORTHSTAR DESIGN STUDIO"]
    assert saved["timeline"][0]["page"] == 1


def test_long_document_is_summarised_per_section(monkeypatch):
    monkeypatch.setattr(insights, "SECTION_CHARS", 200)
    doc_id = add_document(status="completed")
    add_chunks(doc_id, ["Alpha section about Northstar. " * 6, "Beta section about Cedar Grove. " * 6])
    section = {"executive_summary": "part", "entities": [], "timeline": []}
    final = {"executive_summary": "Combined summary.", "entities": [], "timeline": []}
    fake = FakeInsightModel(section, section, final)
    monkeypatch.setattr(assistant.requests, "post", fake.post)
    with SessionLocal() as db:
        result = insights.generate_insights(doc_id, db)
    assert len(fake.calls) == 3 and result["executive_summary"] == "Combined summary."


def test_failure_is_recorded(monkeypatch):
    doc_id = add_document(status="completed")
    add_chunks(doc_id, INVOICE)

    def down(*a, **k):
        raise assistant.requests.ConnectionError("down")
    monkeypatch.setattr(assistant.requests, "post", down)
    with SessionLocal() as db, pytest.raises(assistant.AssistantError):
        insights.generate_insights(doc_id, db)
    with SessionLocal() as db:
        insight = db.get(models.DocumentInsight, doc_id)
        assert insight.status == "failed" and "Ollama" in insight.error


def test_get_insights_queues_missing_ones(client, queued):
    doc_id = add_document(status="completed")
    body = client.get(f"/documents/{doc_id}/insights").json()
    assert body["status"] == "pending" and queued == [doc_id]
    # A second view while pending does not queue again.
    client.get(f"/documents/{doc_id}/insights")
    assert queued == [doc_id]


def test_get_insights_for_unprocessed_document_does_not_queue(client, queued):
    doc_id = add_document(status="uploaded")
    assert client.get(f"/documents/{doc_id}/insights").json()["status"] == "missing"
    assert queued == []


def test_regenerate_refuses_while_running(client, queued):
    doc_id = add_document(status="completed")
    client.get(f"/documents/{doc_id}/insights")
    assert client.post(f"/documents/{doc_id}/insights").status_code == 409
    with SessionLocal() as db:
        insights.mark(db, doc_id, "completed", executive_summary="done")
    r = client.post(f"/documents/{doc_id}/insights")
    assert r.status_code == 200 and r.json()["status"] == "pending" and queued == [doc_id, doc_id]


def test_queue_failure_marks_insights_failed(client, monkeypatch):
    from app import worker

    def broken(_):
        raise ConnectionError("redis down")
    monkeypatch.setattr(worker.generate_insights_task, "delay", broken)
    doc_id = add_document(status="completed")
    body = client.get(f"/documents/{doc_id}/insights").json()
    assert body["status"] == "failed" and "Redis" in body["error"]


def test_document_deleted_while_insights_run_is_not_resurrected(monkeypatch):
    """Deleting a PDF while the model is still reading it must not save insights for it
    (on PostgreSQL that row would break the foreign key and crash the job)."""
    doc_id = add_document(status="completed")
    add_chunks(doc_id, INVOICE)

    def analyse_then_document_deleted(text):
        with SessionLocal() as other:  # the API deletes the document meanwhile
            other.query(models.DocumentInsight).filter(models.DocumentInsight.document_id == doc_id).delete()
            other.query(models.DocumentChunk).filter(models.DocumentChunk.document_id == doc_id).delete()
            other.delete(other.get(models.Document, doc_id))
            other.commit()
        return {"executive_summary": "x", "entities": [], "timeline": []}

    monkeypatch.setattr(insights, "analyse", analyse_then_document_deleted)
    with SessionLocal() as db:
        assert insights.generate_insights(doc_id, db) == {"status": "deleted"}
    with SessionLocal() as db:
        assert db.get(models.DocumentInsight, doc_id) is None


def test_already_deleted_document_is_skipped_quietly():
    with SessionLocal() as db:
        assert insights.generate_insights(987654, db) == {"status": "deleted"}
