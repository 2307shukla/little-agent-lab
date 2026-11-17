"""Tests for document collections and tags."""

import os
import sys
import tempfile
from pathlib import Path

# Configure the app before importing it: SQLite instead of Postgres, a temp upload folder.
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


def test_list_collections_empty(client):
    response = client.get("/collections")
    assert response.status_code == 200
    assert response.json() == []


def test_create_collection(client):
    response = client.post("/collections", json={
        "name": "Test Collection",
        "description": "A test collection"
    })
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Test Collection"
    assert data["description"] == "A test collection"
    assert data["document_count"] == 0
    assert "id" in data
    assert "created_at" in data


def test_create_collection_minimal(client):
    response = client.post("/collections", json={
        "name": "Minimal"
    })
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Minimal"
    assert data["description"] is None


def test_list_collections(client):
    client.post("/collections", json={"name": "Collection 1"})
    client.post("/collections", json={"name": "Collection 2"})
    response = client.get("/collections")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    assert data[0]["name"] in ["Collection 1", "Collection 2"]


def test_update_collection(client):
    create_resp = client.post("/collections", json={"name": "Original"})
    col_id = create_resp.json()["id"]

    response = client.patch(f"/collections/{col_id}", json={
        "name": "Updated",
        "description": "New description"
    })
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Updated"
    assert data["description"] == "New description"


def test_delete_collection(client):
    create_resp = client.post("/collections", json={"name": "To Delete"})
    col_id = create_resp.json()["id"]

    response = client.delete(f"/collections/{col_id}")
    assert response.status_code == 204

    # Verify it's gone
    get_resp = client.get("/collections")
    assert all(c["id"] != col_id for c in get_resp.json())


def test_add_document_to_collection(client):
    # Create a document
    db = SessionLocal()
    doc = models.Document(filename="test.pdf", object_key="test.pdf", status="processed")
    db.add(doc)
    db.commit()
    doc_id = doc.id
    db.close()

    # Create a collection
    col_resp = client.post("/collections", json={"name": "Test"})
    col_id = col_resp.json()["id"]

    # Add document to collection
    response = client.post(f"/collections/{col_id}/documents/{doc_id}")
    assert response.status_code == 204

    # Verify document count increased
    col_resp = client.get(f"/collections")
    col_data = [c for c in col_resp.json() if c["id"] == col_id][0]
    assert col_data["document_count"] == 1


def test_get_collection_documents(client):
    # Create a document
    db = SessionLocal()
    doc = models.Document(filename="test.pdf", object_key="test.pdf", status="processed")
    db.add(doc)
    db.commit()
    doc_id = doc.id
    db.close()

    # Create a collection and add document
    col_resp = client.post("/collections", json={"name": "Test"})
    col_id = col_resp.json()["id"]
    client.post(f"/collections/{col_id}/documents/{doc_id}")

    # Get collection documents
    response = client.get(f"/collections/{col_id}/documents")
    assert response.status_code == 200
    docs = response.json()
    assert len(docs) == 1
    assert docs[0]["filename"] == "test.pdf"


def test_remove_document_from_collection(client):
    # Setup
    db = SessionLocal()
    doc = models.Document(filename="test.pdf", object_key="test.pdf", status="processed")
    db.add(doc)
    db.commit()
    doc_id = doc.id
    db.close()

    col_resp = client.post("/collections", json={"name": "Test"})
    col_id = col_resp.json()["id"]
    client.post(f"/collections/{col_id}/documents/{doc_id}")

    # Remove
    response = client.delete(f"/collections/{col_id}/documents/{doc_id}")
    assert response.status_code == 204

    # Verify document was removed
    docs_resp = client.get(f"/collections/{col_id}/documents")
    assert len(docs_resp.json()) == 0


def test_list_tags_empty(client):
    response = client.get("/tags")
    assert response.status_code == 200
    assert response.json() == []


def test_create_tag(client):
    response = client.post("/tags", json={"name": "Important"})
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Important"
    assert data["document_count"] == 0
    assert "id" in data


def test_create_tag_duplicate(client):
    client.post("/tags", json={"name": "Research"})
    # Creating same tag again should return existing tag
    response = client.post("/tags", json={"name": "Research"})
    assert response.status_code == 201
    assert response.json()["name"] == "Research"


def test_delete_tag(client):
    create_resp = client.post("/tags", json={"name": "Temporary"})
    tag_id = create_resp.json()["id"]

    response = client.delete(f"/tags/{tag_id}")
    assert response.status_code == 204

    # Verify it's gone
    get_resp = client.get("/tags")
    assert all(t["id"] != tag_id for t in get_resp.json())


def test_add_tag_to_document(client):
    # Create a document
    db = SessionLocal()
    doc = models.Document(filename="test.pdf", object_key="test.pdf", status="processed")
    db.add(doc)
    db.commit()
    doc_id = doc.id
    db.close()

    # Create a tag
    tag_resp = client.post("/tags", json={"name": "Research"})
    tag_id = tag_resp.json()["id"]

    # Add tag to document
    response = client.post(f"/documents/{doc_id}/tags/{tag_id}")
    assert response.status_code == 204

    # Verify document count increased
    tag_resp = client.get("/tags")
    tag_data = [t for t in tag_resp.json() if t["id"] == tag_id][0]
    assert tag_data["document_count"] == 1


def test_remove_tag_from_document(client):
    # Setup
    db = SessionLocal()
    doc = models.Document(filename="test.pdf", object_key="test.pdf", status="processed")
    db.add(doc)
    db.commit()
    doc_id = doc.id
    db.close()

    tag_resp = client.post("/tags", json={"name": "Research"})
    tag_id = tag_resp.json()["id"]
    client.post(f"/documents/{doc_id}/tags/{tag_id}")

    # Remove
    response = client.delete(f"/documents/{doc_id}/tags/{tag_id}")
    assert response.status_code == 204

    # Verify tag document count decreased
    tag_resp = client.get("/tags")
    tag_data = [t for t in tag_resp.json() if t["id"] == tag_id][0]
    assert tag_data["document_count"] == 0


def test_404_collection_not_found(client):
    response = client.patch("/collections/99999", json={"name": "New"})
    assert response.status_code == 404


def test_404_tag_not_found(client):
    response = client.delete("/tags/99999")
    assert response.status_code == 404


def test_404_document_not_found(client):
    col_resp = client.post("/collections", json={"name": "Test"})
    col_id = col_resp.json()["id"]

    response = client.post(f"/collections/{col_id}/documents/99999")
    assert response.status_code == 404
