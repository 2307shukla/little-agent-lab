"""Deleting and renaming documents and spreadsheets."""

import json
from pathlib import Path

import pytest

from tests.test_api import SessionLocal, add_document, client, fresh_db, main, models  # noqa: F401
from tests.test_chat import FakeOllama, indexed_doc, use_ollama  # noqa: F401
from app import datasets, safety


def test_rename_document(client):
    doc_id = add_document(status="completed")
    r = client.patch(f"/documents/{doc_id}", json={"filename": "  ../Q3 board   report.pdf "})
    assert r.status_code == 200 and r.json()["filename"] == "Q3 board report.pdf"
    assert client.patch(f"/documents/{doc_id}", json={"filename": "   "}).status_code == 422
    assert client.patch("/documents/9999", json={"filename": "x.pdf"}).status_code == 404


def test_delete_removes_everything_derived(client, indexed_doc, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["<answer>1,250 dollars [Page 1].</answer>"]))
    doc_id = indexed_doc["id"]
    other = add_document(status="completed")
    doc_chat = client.post(f"/documents/{doc_id}/ask", json={"question": "What is the total?"}).json()["session_id"]
    with SessionLocal() as db:
        db.add(models.DocumentInsight(document_id=doc_id, status="completed", executive_summary="x"))
        only_this = models.ChatSession(document_id=None, title="only", document_ids=json.dumps([doc_id]))
        both = models.ChatSession(document_id=None, title="both", document_ids=json.dumps([doc_id, other]))
        everything = models.ChatSession(document_id=None, title="all", document_ids=None)
        db.add_all([only_this, both, everything])
        db.commit()
        only_id, both_id, all_id = only_this.id, both.id, everything.id
        stored = Path(main.storage_path, db.get(models.Document, doc_id).object_key)
    assert stored.exists() and indexed_doc["stored"]

    assert client.delete(f"/documents/{doc_id}").status_code == 204
    assert client.get(f"/documents/{doc_id}").status_code == 404
    assert not stored.exists()
    assert indexed_doc["stored"] == []  # vectors removed from (fake) Qdrant
    with SessionLocal() as db:
        assert db.query(models.DocumentChunk).filter_by(document_id=doc_id).count() == 0
        assert db.get(models.DocumentInsight, doc_id) is None
        assert db.get(models.ChatSession, doc_chat) is None
        assert db.query(models.ChatMessage).filter_by(session_id=doc_chat).count() == 0
        assert db.get(models.ChatSession, only_id) is None              # nothing left to search
        assert json.loads(db.get(models.ChatSession, both_id).document_ids) == [other]
        assert db.get(models.ChatSession, all_id) is not None           # "all documents" chat stays
        assert db.get(models.Document, other) is not None


def test_delete_refuses_while_processing(client):
    from datetime import datetime, timezone
    doc_id = add_document(status="processing", processing_started_at=datetime.now(timezone.utc))
    r = client.delete(f"/documents/{doc_id}")
    assert r.status_code == 409 and "still processing" in r.json()["detail"]


def test_delete_stops_if_qdrant_is_down(client, monkeypatch):
    doc_id = add_document(status="completed")

    def down(*a, **k):
        raise main.requests.ConnectionError("qdrant down")
    monkeypatch.setattr(main, "qdrant_request", down)
    assert client.delete(f"/documents/{doc_id}").status_code == 503
    with SessionLocal() as db:
        assert db.get(models.Document, doc_id) is not None  # nothing half-deleted


def test_delete_clears_cached_answers(client, monkeypatch):
    doc_id = add_document(status="completed")
    monkeypatch.setattr(main, "qdrant_request", lambda *a, **k: {})
    safety.cache_store(doc_id, "m", "What is the total?", [1.0, 0.0], "420", None, [])
    assert safety.cache_lookup(doc_id, "m", "What is the total?", [1.0, 0.0]) is not None
    client.delete(f"/documents/{doc_id}")
    assert safety.cache_lookup(doc_id, "m", "What is the total?", [1.0, 0.0]) is None


def test_rename_and_delete_dataset(client, monkeypatch, tmp_path):
    monkeypatch.setattr(datasets, "DATASET_DIR", str(tmp_path))
    (tmp_path / "abc.csv").write_text("a,b\n1,2\n")
    with SessionLocal() as db:
        dataset = models.Dataset(filename="sales.csv", object_key="abc.csv", rows=1, schema_json='{"columns": []}')
        db.add(dataset)
        db.commit()
        dataset_id = dataset.id
    assert client.patch(f"/datasets/{dataset_id}", json={"filename": "Sales 2026.csv"}).json()["filename"] == "Sales 2026.csv"
    assert client.delete(f"/datasets/{dataset_id}").status_code == 204
    assert not (tmp_path / "abc.csv").exists()
    assert client.get(f"/datasets/{dataset_id}").status_code == 404
    assert client.delete(f"/datasets/{dataset_id}").status_code == 404


def test_backup_status_reads_the_log(client, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "BACKUP_DIR", str(tmp_path))
    assert client.get("/backups/status").json()["configured"] is False
    (tmp_path / "snapshots" / "20261117-020000").mkdir(parents=True)
    lines = [
        {"time": "2026-11-17T02:00:00", "action": "backup", "status": "ok", "id": "20261117-020000"},
        {"time": "2026-11-17T02:01:00", "action": "verify", "status": "ok"},
        {"time": "2026-11-18T02:00:00", "action": "backup", "status": "failed", "error": "pg_dump failed"},
    ]
    (tmp_path / "log.jsonl").write_text("\n".join(json.dumps(line) for line in lines) + "\nnot json\n")
    body = client.get("/backups/status").json()
    assert body["configured"] is True and body["failing"] is True
    assert body["last_successful_backup"]["id"] == "20261117-020000"
    assert body["last_verify"]["status"] == "ok" and body["snapshot_count"] == 1
    assert body["recent"][0]["status"] == "failed"
