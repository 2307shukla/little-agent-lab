"""Just chat actions: regenerate, edit, thumbs, custom instructions; speed and keep-alive."""

import base64
import io
import json
from pathlib import Path

import pytest
from PIL import Image

from tests.test_api import client, fresh_db, main  # noqa: F401
from tests.test_chat import FakeOllama, parse_sse, use_ollama
from app import assistant, general


class TimedFake(FakeOllama):
    """Like FakeOllama, and reports Ollama's final counters."""

    def post(self, url, json=None, stream=False, timeout=None):
        response = super().post(url, json=json, stream=stream, timeout=timeout)
        chunks = self.answer_chunks

        def iter_lines():
            import json as _json
            for chunk in chunks:
                yield _json.dumps({"message": {"content": chunk}, "done": False}).encode()
            yield _json.dumps({"message": {"content": ""}, "done": True, "eval_count": 50, "eval_duration": 2_500_000_000,
                               "total_duration": 4_000_000_000, "load_duration": 1_200_000_000}).encode()
        response.iter_lines = iter_lines
        return response


def chat(client, **body):
    return client.post("/chat", json=body).json()


def messages(client, session_id):
    return client.get(f"/sessions/{session_id}/messages").json()


def test_answers_report_speed_and_keep_the_model_loaded(client, monkeypatch):
    fake = use_ollama(monkeypatch, TimedFake(["Hello"]))
    with client.stream("POST", "/chat/stream", json={"question": "Hi"}) as r:
        events = parse_sse(r.read().decode())
    assert events[-1][1]["speed"] == {"tokens": 50, "tokens_per_second": 20.0, "seconds": 4.0, "load_seconds": 1.2}
    assert fake.calls[-1]["keep_alive"] == assistant.OLLAMA_KEEP_ALIVE


def test_vision_model_is_released_sooner(client, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "storage_path", str(tmp_path))
    monkeypatch.setattr(general, "list_models", lambda force=False: [{"name": "llama3.1:8b", "vision": False, "default": True}])
    fake = use_ollama(monkeypatch, FakeOllama(["A cat."]))
    out = io.BytesIO()
    Image.new("RGB", (10, 10)).save(out, "PNG")
    chat(client, question="What is it?", images=[base64.b64encode(out.getvalue()).decode()])
    assert fake.calls[-1]["model"] == general.VISION_MODEL and fake.calls[-1]["keep_alive"] == general.VISION_KEEP_ALIVE


def test_warmup_starts_loading_in_the_background(client, monkeypatch):
    started = []
    monkeypatch.setattr(main, "warm_up", lambda model=None, keep_alive=None: started.append(model) or True)
    assert client.post("/chat/warmup", json={}).json() == {"model": main.OLLAMA_MODEL, "started": True}
    assert started == [main.OLLAMA_MODEL]
    monkeypatch.setattr(general, "list_models", lambda force=False: [])
    assert client.post("/chat/warmup", json={"model": "nope:1b"}).status_code == 404


def test_speed_info_needs_counters():
    assert assistant.speed_info({}) is None
    assert assistant.speed_info({"eval_count": 10, "eval_duration": 1_000_000_000})["tokens_per_second"] == 10.0


def test_regenerate_replaces_only_the_last_answer(client, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["First answer."]))
    sid = chat(client, question="Name a colour")["session_id"]
    first_user_id = messages(client, sid)[0]["id"]
    fake.answer_chunks = ["Second answer."]
    body = chat(client, session_id=sid, regenerate=True)
    assert body["answer"] == "Second answer." and body["user_message_id"] == first_user_id
    saved = messages(client, sid)
    assert [(m["role"], m["content"]) for m in saved] == [("user", "Name a colour"), ("assistant", "Second answer.")]
    assert fake.calls[-1]["messages"][-1]["content"] == "Name a colour"
    assert [m["role"] for m in fake.calls[-1]["messages"]] == ["system", "user"]  # the old answer isn't sent


def test_edit_replaces_the_question_and_everything_after(client, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["ok"]))
    sid = chat(client, question="One")["session_id"]
    chat(client, question="Two", session_id=sid)
    two_id = [m for m in messages(client, sid) if m["content"] == "Two"][0]["id"]
    body = chat(client, question="Two, but better", session_id=sid, edit_message_id=two_id)
    assert [m["content"] for m in messages(client, sid)] == ["One", "ok", "Two, but better", "ok"]
    assert [m["content"] for m in fake.calls[-1]["messages"][1:]] == ["One", "ok", "Two, but better"]
    assert body["user_message_id"] == messages(client, sid)[2]["id"]


def test_edit_keeps_the_photos_of_the_edited_question(client, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "storage_path", str(tmp_path))
    monkeypatch.setattr(general, "list_models", lambda force=False: [{"name": general.VISION_MODEL, "vision": True, "default": False}])
    fake = use_ollama(monkeypatch, FakeOllama(["A square."]))
    out = io.BytesIO()
    Image.new("RGB", (10, 10), (255, 0, 0)).save(out, "PNG")
    sid = chat(client, question="What is it?", images=[base64.b64encode(out.getvalue()).decode()])["session_id"]
    photo_q = messages(client, sid)[0]
    chat(client, question="What colour is it?", session_id=sid, edit_message_id=photo_q["id"])
    new_q = messages(client, sid)[0]
    assert new_q["content"] == "What colour is it?" and new_q["images"] == photo_q["images"]
    assert len(fake.calls[-1]["messages"][-1]["images"]) == 1
    assert len(list(Path(tmp_path).glob("chat-images/*.jpg"))) == 1      # kept, not deleted


def test_regenerate_and_edit_need_a_chat(client, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    assert client.post("/chat", json={"regenerate": True}).status_code == 422
    sid = chat(client, question="Hi")["session_id"]
    answer_id = messages(client, sid)[1]["id"]
    assert client.post("/chat", json={"question": "x", "session_id": sid, "edit_message_id": answer_id}).status_code == 404
    assert client.post("/chat", json={"question": "x", "session_id": sid, "edit_message_id": 999999}).status_code == 404
    assert client.post("/chat", json={"session_id": sid, "regenerate": True, "edit_message_id": 1}).status_code == 422


def test_stream_meta_has_the_question_id(client, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    with client.stream("POST", "/chat/stream", json={"question": "Hi"}) as r:
        events = parse_sse(r.read().decode())
    sid = events[-1][1]["session_id"]
    assert events[0][1]["user_message_id"] == messages(client, sid)[0]["id"]


def test_thumbs_on_answers(client, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    sid = chat(client, question="Hi")["session_id"]
    question, answer = messages(client, sid)
    assert client.patch(f"/messages/{answer['id']}/feedback", json={"value": "up"}).json()["feedback"] == "up"
    assert messages(client, sid)[1]["feedback"] == "up"
    assert client.patch(f"/messages/{answer['id']}/feedback", json={"value": None}).json()["feedback"] is None
    assert client.patch(f"/messages/{answer['id']}/feedback", json={"value": "meh"}).status_code == 422
    assert client.patch(f"/messages/{question['id']}/feedback", json={"value": "up"}).status_code == 404


def test_custom_instructions_are_saved_and_used(client, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["Namaste"]))
    assert client.get("/settings/instructions").json()["instructions"] == ""
    assert client.put("/settings/instructions", json={"instructions": "  Reply in Hindi. I am a Java developer.  "}).json() == \
        {"instructions": "Reply in Hindi. I am a Java developer."}
    chat(client, question="Hi")
    system = fake.calls[-1]["messages"][0]["content"]
    assert "<custom_instructions>\nReply in Hindi. I am a Java developer.\n</custom_instructions>" in system
    client.put("/settings/instructions", json={"instructions": ""})
    chat(client, question="Hi again")
    assert "custom_instructions" not in fake.calls[-1]["messages"][0]["content"]
    assert client.put("/settings/instructions", json={"instructions": "x" * (general.MAX_INSTRUCTIONS + 1)}).status_code == 422
