"""Just chat: choosing the model per chat, and photos."""

import base64
import io
import json
from pathlib import Path

import pytest
from PIL import Image

from tests.test_api import SessionLocal, client, fresh_db, main, models  # noqa: F401
from tests.test_chat import FakeOllama, parse_sse, use_ollama
from app import general

INSTALLED = [
    {"name": "llama3.1:8b", "vision": False, "default": True, "size_gb": 4.9, "parameters": "8B"},
    {"name": "llama3.2:3b", "vision": False, "default": False, "size_gb": 2.0, "parameters": "3B"},
    {"name": "qwen2.5vl:3b", "vision": True, "default": False, "size_gb": 3.2, "parameters": "3B"},
]


@pytest.fixture(autouse=True)
def installed_models(monkeypatch):
    monkeypatch.setattr(general, "list_models", lambda force=False: INSTALLED)


def photo_b64(size=(40, 30), fmt="PNG", exif=False) -> str:
    image = Image.new("RGB", size, (200, 30, 30))
    out = io.BytesIO()
    if exif:
        data = image.getexif()
        data[0x010F] = "SecretPhoneMaker"   # Make
        image.save(out, "JPEG", exif=data)
    else:
        image.save(out, fmt)
    return base64.b64encode(out.getvalue()).decode()


def test_models_endpoint_lists_installed_models(client):
    body = client.get("/chat/models").json()
    assert [m["name"] for m in body["models"]] == ["llama3.1:8b", "llama3.2:3b", "qwen2.5vl:3b"]
    assert body["vision_model"] == general.VISION_MODEL


def test_chosen_model_is_used_and_remembered(client, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["Fast answer."]))
    first = client.post("/chat", json={"question": "Hi", "model": "llama3.2:3b"}).json()
    assert first["model"] == "llama3.2:3b" and fake.calls[-1]["model"] == "llama3.2:3b"
    client.post("/chat", json={"question": "And again", "session_id": first["session_id"]})
    assert fake.calls[-1]["model"] == "llama3.2:3b"  # the chat keeps its model
    row = client.get("/chat/sessions").json()[0]
    assert row["model"] == "llama3.2:3b"


def test_default_model_when_none_chosen(client, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["ok"]))
    client.post("/chat", json={"question": "Hi"})
    assert fake.calls[-1]["model"] == main.OLLAMA_MODEL


def test_unknown_model_is_refused(client, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    r = client.post("/chat", json={"question": "Hi", "model": "not-installed:1b"})
    assert r.status_code == 422 and "ollama pull not-installed:1b" in r.json()["detail"]


def test_photo_goes_to_vision_model_and_is_stored_without_metadata(client, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "storage_path", str(tmp_path))
    fake = use_ollama(monkeypatch, FakeOllama(["A red square."]))
    with client.stream("POST", "/chat/stream", json={"question": "", "images": [photo_b64(exif=True, size=(3000, 2000))]}) as r:
        events = parse_sse(r.read().decode())
    meta = events[0][1]
    assert meta["model"] == general.VISION_MODEL and meta["switched_to_vision"] is True
    sent = fake.calls[-1]
    assert sent["model"] == general.VISION_MODEL
    assert sent["messages"][-1]["content"] == general.PHOTO_ONLY_QUESTION and len(sent["messages"][-1]["images"]) == 1
    session_id = events[-1][1]["session_id"]
    messages = client.get(f"/sessions/{session_id}/messages").json()
    url = messages[0]["images"][0]
    assert url.startswith("/chat/images/")
    served = client.get(url)
    assert served.status_code == 200 and served.headers["content-type"] == "image/jpeg"
    with Image.open(io.BytesIO(served.content)) as stored:
        assert max(stored.size) == general.IMAGE_MAX_SIDE      # shrunk
        assert "SecretPhoneMaker" not in str(dict(stored.getexif()))  # metadata dropped
    assert client.get("/chat/sessions").json()[0]["title"] == "📷 Photo"


def test_vision_capable_model_keeps_photos(client, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "storage_path", str(tmp_path))
    fake = use_ollama(monkeypatch, FakeOllama(["ok"]))
    body = client.post("/chat", json={"question": "What is it?", "model": "qwen2.5vl:3b", "images": [photo_b64()]}).json()
    assert body["switched_to_vision"] is False and fake.calls[-1]["model"] == "qwen2.5vl:3b"


def test_follow_up_resends_the_latest_photo(client, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "storage_path", str(tmp_path))
    fake = use_ollama(monkeypatch, FakeOllama(["A red square."]))
    first = client.post("/chat", json={"question": "What is this?", "images": [photo_b64()]}).json()
    client.post("/chat", json={"question": "What colour is it?", "session_id": first["session_id"]})
    sent = fake.calls[-1]
    assert sent["model"] == general.VISION_MODEL
    with_photos = [m for m in sent["messages"] if m.get("images")]
    assert len(with_photos) == 1 and with_photos[0]["content"] == "What is this?"
    assert "images" not in sent["messages"][-1]


def test_bad_photos_are_refused(client, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "storage_path", str(tmp_path))
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    not_image = base64.b64encode(b"%PDF-1.4 not a photo").decode()
    assert client.post("/chat", json={"question": "x", "images": [not_image]}).status_code == 422
    assert client.post("/chat", json={"question": "x", "images": ["@@@not base64@@@"]}).status_code == 422
    assert client.post("/chat", json={"question": "x", "images": [photo_b64()] * 4}).status_code == 422
    assert client.post("/chat", json={"question": "  "}).status_code == 422
    assert not list(Path(tmp_path).glob("chat-images/*.jpg"))   # nothing stored


def test_image_names_cannot_escape_the_folder(client):
    assert client.get("/chat/images/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/chat/images/notahexname.jpg").status_code == 404


def test_deleting_a_chat_deletes_its_photos(client, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "storage_path", str(tmp_path))
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    chat = client.post("/chat", json={"question": "Look", "images": [photo_b64()]}).json()["session_id"]
    assert len(list(Path(tmp_path).glob("chat-images/*.jpg"))) == 1
    assert client.delete(f"/sessions/{chat}").status_code == 204
    assert list(Path(tmp_path).glob("chat-images/*.jpg")) == []


def test_traces_never_contain_photo_data(client, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "storage_path", str(tmp_path))
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    seen = []
    monkeypatch.setattr(main.tracing, "set_llm", lambda span, model, messages, *a, **k: seen.append((model, json.dumps(messages))))
    image = photo_b64()
    client.post("/chat", json={"question": "Look", "images": [image]})
    model, traced = seen[-1]
    assert model == general.VISION_MODEL and image[:40] not in traced and "[1 photo(s)]" in traced
