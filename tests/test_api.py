import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

# Configure the app before importing it: SQLite instead of Postgres, a temp upload folder.
_tmp = tempfile.mkdtemp(prefix="lab-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp, 'test.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(Path(_tmp, "uploads"))
os.environ["MAX_UPLOAD_MB"] = "1"
# Never download the real reranker model in unit tests; tests that need it use a fake.
os.environ["RERANKER_ENABLED"] = "false"
os.environ["MODEL_WARMUP"] = "false"  # no background calls to Ollama during tests
os.environ["AGENT_SCHEDULER"] = "false"  # the scheduler thread is tested by calling it directly
os.environ["RATE_LIMIT_PER_MINUTE"] = "0"  # safety tests enable it explicitly
os.environ.pop("REDIS_URL", None)
os.environ.pop("SPEECH_URL", None)
os.environ.pop("WEB_SEARCH_URL", None)
os.environ.pop("SANDBOX_URL", None)
os.environ.pop("PHOENIX_COLLECTOR_ENDPOINT", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import main, models, safety  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402

PDF = b"%PDF-1.4\n%test\n"


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    os.makedirs(main.storage_path, exist_ok=True)
    safety.reset_store_for_tests()
    main.AUTO_TITLES = False  # a background title call would use up FakeOllama replies; see test_titles.py
    yield


@pytest.fixture
def client():
    # No `with`: the lifespan (Qdrant check) is not run in unit tests.
    return TestClient(main.app)


def add_document(**fields) -> int:
    with SessionLocal() as db:
        doc = models.Document(filename="a.pdf", object_key=f"{datetime.now().timestamp()}.pdf", **fields)
        db.add(doc)
        db.commit()
        return doc.id


class FakeTask:
    id = "task-1"


@pytest.fixture
def queued(monkeypatch):
    calls = []

    def delay(document_id):
        calls.append(document_id)
        return FakeTask()

    from app import worker
    monkeypatch.setattr(worker.process_document_task, "delay", delay)
    return calls


# --- chunking ---------------------------------------------------------------

def test_split_into_chunks_respects_size_and_overlaps():
    chunks = main.split_into_chunks("word " * 600, chunk_size=1000, overlap=150)
    assert len(chunks) >= 3
    assert all(len(c) <= 1000 for c in chunks)
    assert all(not c.startswith(" ") and not c.endswith(" ") for c in chunks)


def test_split_into_chunks_empty_text():
    assert main.split_into_chunks("   \n  ") == []


# --- upload -----------------------------------------------------------------

def test_upload_rejects_non_pdf_extension(client):
    r = client.post("/upload/", files={"file": ("notes.txt", PDF, "text/plain")})
    assert r.status_code == 400


def test_upload_rejects_wrong_magic_bytes(client):
    r = client.post("/upload/", files={"file": ("fake.pdf", b"hello", "application/pdf")})
    assert r.status_code == 400


def test_upload_rejects_oversized_file(client):
    big = PDF + b"0" * (1024 * 1024)
    r = client.post("/upload/", files={"file": ("big.pdf", big, "application/pdf")})
    assert r.status_code == 413


def test_upload_stores_file_and_strips_path(client):
    r = client.post("/upload/", files={"file": ("..\\..\\evil.pdf", PDF, "application/pdf")})
    assert r.status_code == 201
    body = r.json()
    assert body["filename"] == "evil.pdf"
    with SessionLocal() as db:
        doc = db.get(models.Document, body["document_id"])
        assert Path(main.storage_path, doc.object_key).read_bytes() == PDF


# --- processing claim / stale retry ------------------------------------------

def test_process_queues_and_sets_started_at(client, queued):
    doc_id = add_document(status="uploaded")
    r = client.post(f"/process/{doc_id}")
    assert r.status_code == 200
    assert queued == [doc_id]
    with SessionLocal() as db:
        doc = db.get(models.Document, doc_id)
        assert doc.status == "processing"
        assert doc.processing_started_at is not None


def test_process_refuses_while_recently_started(client, queued):
    doc_id = add_document(status="processing", processing_started_at=datetime.now(timezone.utc))
    r = client.post(f"/process/{doc_id}")
    assert r.status_code == 409
    assert queued == []


def test_process_allows_retry_when_stale(client, queued):
    old = datetime.now(timezone.utc) - timedelta(seconds=main.STALE_PROCESSING_SECONDS + 60)
    doc_id = add_document(status="processing", processing_started_at=old)
    r = client.post(f"/process/{doc_id}")
    assert r.status_code == 200
    assert queued == [doc_id]


def test_process_allows_retry_for_legacy_stuck_rows(client, queued):
    doc_id = add_document(status="processing", processing_started_at=None)
    assert client.post(f"/process/{doc_id}").status_code == 200


def test_process_unknown_document(client, queued):
    assert client.post("/process/9999").status_code == 404


def test_process_marks_failed_when_queue_unavailable(client, monkeypatch):
    from app import worker

    def broken(_):
        raise ConnectionError("redis down")

    monkeypatch.setattr(worker.process_document_task, "delay", broken)
    doc_id = add_document(status="uploaded")
    assert client.post(f"/process/{doc_id}").status_code == 503
    with SessionLocal() as db:
        assert db.get(models.Document, doc_id).status == "failed"


def test_ask_requires_completed_document(client):
    doc_id = add_document(status="uploaded")
    r = client.post(f"/documents/{doc_id}/ask", json={"question": "anything?"})
    assert r.status_code == 409


@pytest.mark.parametrize("raw,expected", [
    ("Here is a summary of the source text in three concise sentences: The studio grew.", "The studio grew."),
    ("Here's a three-sentence summary: Revenue rose. Costs fell.", "Revenue rose. Costs fell."),
    ("The invoice totals 420 dollars.", "The invoice totals 420 dollars."),
    ("Here is a summary:", "Here is a summary:"),  # nothing would be left, so keep it
])
def test_summary_preamble_is_removed(raw, expected):
    assert main.strip_preamble(raw) == expected
