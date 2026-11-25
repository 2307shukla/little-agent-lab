"""Tests for new features: analytics, suggestions, and batch operations."""

import os
import sys
import tempfile
from pathlib import Path

# Configure the app before importing it
_tmp = tempfile.mkdtemp(prefix="lab-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp, 'test.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(Path(_tmp, "uploads"))
os.environ["RERANKER_ENABLED"] = "false"
os.environ["MODEL_WARMUP"] = "false"
os.environ["RATE_LIMIT_PER_MINUTE"] = "0"
os.environ.pop("REDIS_URL", None)
os.environ.pop("SPEECH_URL", None)
os.environ.pop("WEB_SEARCH_URL", None)
os.environ.pop("SANDBOX_URL", None)
os.environ.pop("PHOENIX_COLLECTOR_ENDPOINT", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from app import main, models
from app.database import Base, SessionLocal, engine


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    os.makedirs(main.storage_path, exist_ok=True)
    yield


@pytest.fixture
def client():
    return TestClient(main.app)


def test_analytics_overview_empty(client):
    """Analytics should return zero stats for empty database."""
    response = client.get("/analytics/overview")
    assert response.status_code == 200
    data = response.json()
    assert data["statistics"]["total_documents"] == 0
    assert data["statistics"]["total_chats"] == 0
    assert data["most_asked_documents"] == []


def test_analytics_overview_with_data(client):
    """Analytics should count documents and chats."""
    # Create a document
    db = SessionLocal()
    doc = models.Document(filename="test.pdf", object_key="test.pdf", status="completed")
    db.add(doc)
    db.commit()

    # Create a chat session
    session = models.ChatSession(document_id=doc.id, title="Test Chat")
    db.add(session)
    db.commit()

    # Create messages
    msg = models.ChatMessage(session_id=session.id, role="user", content="test")
    db.add(msg)
    db.commit()
    db.close()

    response = client.get("/analytics/overview")
    assert response.status_code == 200
    data = response.json()
    assert data["statistics"]["total_documents"] == 1
    assert data["statistics"]["processed_documents"] == 1
    assert data["statistics"]["total_chats"] == 1
    assert data["statistics"]["total_messages"] == 1
    assert data["statistics"]["processing_rate"] == "100.0%"


def test_suggest_follow_up_empty_chat(client):
    """An empty chat has nothing to follow up on."""
    db = SessionLocal()
    session = models.ChatSession(title="Empty Chat")
    db.add(session)
    db.commit()
    session_id = session.id
    db.close()

    response = client.get(f"/suggestions/follow-up?session_id={session_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["suggestions"] == []


def test_suggest_follow_up_not_found(client):
    """Should return 404 for non-existent chat."""
    response = client.get("/suggestions/follow-up?session_id=nonexistent")
    assert response.status_code == 404


def test_batch_tag_documents(client):
    """Should add tags to multiple documents at once."""
    db = SessionLocal()

    # Create documents
    doc1 = models.Document(filename="doc1.pdf", object_key="doc1.pdf", status="processed")
    doc2 = models.Document(filename="doc2.pdf", object_key="doc2.pdf", status="processed")
    db.add(doc1)
    db.add(doc2)
    db.commit()

    # Create tags
    tag1 = models.DocumentTag(name="important")
    tag2 = models.DocumentTag(name="urgent")
    db.add(tag1)
    db.add(tag2)
    db.commit()

    doc1_id = doc1.id
    doc2_id = doc2.id
    tag1_id = tag1.id
    tag2_id = tag2.id
    db.close()

    # Add tags to both documents
    response = client.post("/batch/tags", json={
        "document_ids": [doc1_id, doc2_id],
        "tag_ids": [tag1_id, tag2_id],
        "operation": "add"
    })
    assert response.status_code == 204

    # Verify tags were added
    db = SessionLocal()
    count = db.query(models.DocumentTagMember).count()
    assert count == 4  # 2 docs × 2 tags
    db.close()


def test_batch_remove_tags(client):
    """Should remove tags from multiple documents at once."""
    db = SessionLocal()

    # Create documents and tags
    doc1 = models.Document(filename="doc1.pdf", object_key="doc1.pdf", status="processed")
    doc2 = models.Document(filename="doc2.pdf", object_key="doc2.pdf", status="processed")
    db.add(doc1)
    db.add(doc2)
    db.commit()

    tag = models.DocumentTag(name="important")
    db.add(tag)
    db.commit()

    # Add tags
    for doc_id in [doc1.id, doc2.id]:
        member = models.DocumentTagMember(document_id=doc_id, tag_id=tag.id)
        db.add(member)
    db.commit()

    doc1_id = doc1.id
    doc2_id = doc2.id
    tag_id = tag.id
    db.close()

    # Remove tags
    response = client.post("/batch/tags", json={
        "document_ids": [doc1_id, doc2_id],
        "tag_ids": [tag_id],
        "operation": "remove"
    })
    assert response.status_code == 204

    # Verify tags were removed
    db = SessionLocal()
    count = db.query(models.DocumentTagMember).count()
    assert count == 0
    db.close()


def test_batch_collection_add_documents(client):
    """Should add multiple documents to a collection at once."""
    db = SessionLocal()

    # Create documents
    doc1 = models.Document(filename="doc1.pdf", object_key="doc1.pdf", status="processed")
    doc2 = models.Document(filename="doc2.pdf", object_key="doc2.pdf", status="processed")
    db.add(doc1)
    db.add(doc2)
    db.commit()

    # Create collection
    col = models.DocumentCollection(name="Project A")
    db.add(col)
    db.commit()

    doc1_id = doc1.id
    doc2_id = doc2.id
    col_id = col.id
    db.close()

    # Add documents to collection
    response = client.post("/batch/collections", json={
        "document_ids": [doc1_id, doc2_id],
        "collection_id": col_id,
        "operation": "add"
    })
    assert response.status_code == 204

    # Verify documents were added
    db = SessionLocal()
    count = db.query(models.DocumentCollectionMember).filter(
        models.DocumentCollectionMember.collection_id == col_id
    ).count()
    assert count == 2
    db.close()


def test_export_workspace_data(client):
    """Should export workspace data as JSON."""
    db = SessionLocal()

    # Add data
    doc = models.Document(filename="doc.pdf", object_key="doc.pdf", status="processed")
    db.add(doc)
    db.commit()

    col = models.DocumentCollection(name="Collection 1")
    db.add(col)
    db.commit()

    tag = models.DocumentTag(name="tag1")
    db.add(tag)
    db.commit()
    db.close()

    response = client.get("/export/workspace")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert "content-disposition" in response.headers

    data = response.json()
    assert "version" in data
    assert "exported_at" in data
    assert len(data["documents"]) == 1
    assert len(data["collections"]) == 1
    assert len(data["tags"]) == 1
    assert data["total_documents"] == 1


def test_batch_tag_invalid_document(client):
    """Should return 404 when document doesn't exist."""
    db = SessionLocal()
    tag = models.DocumentTag(name="test")
    db.add(tag)
    db.commit()
    tag_id = tag.id
    db.close()

    response = client.post("/batch/tags", json={
        "document_ids": [99999],
        "tag_ids": [tag_id],
        "operation": "add"
    })
    assert response.status_code == 404


def test_batch_collection_invalid_collection(client):
    """Should return 404 when collection doesn't exist."""
    db = SessionLocal()
    doc = models.Document(filename="doc.pdf", object_key="doc.pdf", status="processed")
    db.add(doc)
    db.commit()
    doc_id = doc.id
    db.close()

    response = client.post("/batch/collections", json={
        "document_ids": [doc_id],
        "collection_id": 99999,
        "operation": "add"
    })
    assert response.status_code == 404


def test_suggestions_follow_the_latest_answer_and_are_cleaned(client, monkeypatch):
    from tests.test_chat import FakeOllama, use_ollama
    from app import main as app_main
    db = SessionLocal()
    session = models.ChatSession(title="Chat", mode="general")
    db.add(session)
    db.commit()
    for role, text in [("user", "What is Rust?"), ("assistant", "A systems language."),
                       ("user", "Is it fast?"), ("assistant", "Yes, as fast as C++.")]:
        db.add(models.ChatMessage(session_id=session.id, role=role, content=text))
        db.commit()
    session_id = session.id
    db.close()
    fake = use_ollama(monkeypatch, FakeOllama([], planner_reply=(
        "Here are three questions:\n1. How does it compare to Go?\n2) Is it hard to learn\n- How does it compare to Go?")))
    data = client.get(f"/suggestions/follow-up?session_id={session_id}").json()
    assert data["suggestions"] == ["How does it compare to Go?", "Is it hard to learn?"]
    prompt = fake.calls[-1]["messages"][-1]["content"]
    assert "as fast as C++" in prompt and "Is it fast?" in prompt and fake.calls[-1]["model"] == app_main.OLLAMA_FAST_MODEL


def test_analytics_timeline_kinds_and_top_documents(client):
    db = SessionLocal()
    doc = models.Document(filename="handbook.pdf", object_key="h.pdf", status="completed")
    db.add(doc)
    db.commit()
    chat = models.ChatSession(document_id=doc.id, title="Doc chat")
    general = models.ChatSession(title="Just chat", mode="general")
    db.add_all([chat, general])
    db.commit()
    db.add_all([models.ChatMessage(session_id=chat.id, role="user", content="q1"),
                models.ChatMessage(session_id=chat.id, role="user", content="q2"),
                models.ChatMessage(session_id=general.id, role="user", content="hi"),
                models.ChatMessage(session_id=general.id, role="assistant", content="hello", feedback="up")])
    db.commit()
    db.close()
    data = client.get("/analytics/overview?days=7").json()
    assert len(data["timeline"]) == 7 and data["timeline"][-1]["questions"] == 3
    assert data["chats_by_kind"]["general"] == 1 and data["chats_by_kind"]["documents"] == 1
    assert data["most_asked_documents"] == [{"document_id": doc.id, "filename": "handbook.pdf", "questions": 2}]
    assert data["feedback"] == {"up": 1, "down": 0} and data["statistics"]["questions"] == 3


def test_documents_list_includes_tags_and_collections(client):

    db = SessionLocal()
    doc = models.Document(filename="a.pdf", object_key="a-tags.pdf", status="completed")
    db.add(doc)
    db.commit()
    doc_id = doc.id
    db.close()
    tag = client.post("/tags", json={"name": "finance"}).json()
    col = client.post("/collections", json={"name": "Work"}).json()
    client.post(f"/documents/{doc_id}/tags/{tag['id']}")
    client.post(f"/collections/{col['id']}/documents/{doc_id}")
    row = next(d for d in client.get("/documents").json() if d["document_id"] == doc_id)
    assert row["tag_ids"] == [tag["id"]] and row["collection_ids"] == [col["id"]]
