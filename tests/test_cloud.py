"""Optional OpenAI-compatible backend (Groq, LM Studio...): off by default, same app behaviour when on."""

import json

import pytest

from tests.test_api import client, fresh_db  # noqa: F401
from tests.test_chat import FakeOllama, parse_sse, use_ollama
from app import assistant, cloud, general


class FakeCloud:
    def __init__(self, words=("Hel", "lo!"), status=200):
        self.words = words
        self.status = status
        self.calls = []

    def post(self, url, json=None, headers=None, stream=False, timeout=None):
        self.calls.append({"url": url, "body": json, "headers": headers})
        fake = self

        class Response:
            status_code = fake.status

            def raise_for_status(self):
                if fake.status >= 400:
                    error = assistant.requests.HTTPError(str(fake.status))
                    error.response = self
                    raise error

            def json(self):
                return {"choices": [{"message": {"content": "".join(fake.words)}}],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 2}}

            def iter_lines(self):
                import json as j
                for word in fake.words:
                    yield ("data: " + j.dumps({"choices": [{"delta": {"content": word}}]})).encode()
                yield ("data: " + j.dumps({"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 2}})).encode()
                yield b"data: [DONE]"

            def close(self):
                pass
        return Response()


@pytest.fixture
def groq(monkeypatch):
    monkeypatch.setattr(cloud, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(cloud, "LLM_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setattr(cloud, "LLM_API_KEY", "gsk_test")
    fake = FakeCloud()
    monkeypatch.setattr(cloud.requests, "post", fake.post)
    return fake


def test_off_by_default_answers_come_from_ollama(client, monkeypatch):
    assert not cloud.enabled()
    fake = use_ollama(monkeypatch, FakeOllama(["local"]))
    assert client.post("/chat", json={"question": "Hi there"}).json()["answer"] == "local"
    assert fake.calls[-1]["options"]["num_ctx"] == assistant.OLLAMA_NUM_CTX


def test_chat_streams_from_the_cloud_with_speed(client, groq):
    with client.stream("POST", "/chat/stream", json={"question": "Say hello"}) as r:
        events = parse_sse(r.read().decode())
    assert [e for e, _ in events] == ["meta", "token", "token", "done"]
    assert events[0][1]["model"] == cloud.CLOUD_MODEL
    assert events[-1][1]["speed"]["tokens"] == 2
    call = groq.calls[-1]
    assert call["url"].endswith("/chat/completions") and call["headers"] == {"Authorization": "Bearer gsk_test"}
    assert call["body"]["model"] == cloud.CLOUD_MODEL and call["body"]["stream"] is True
    assert call["body"]["messages"][-1] == {"role": "user", "content": "Say hello"}


def test_photos_go_to_the_cloud_vision_model_as_image_parts():
    messages = [{"role": "user", "content": "What is this?", "images": ["QUJD"]}]
    converted = cloud.to_openai_messages(messages)
    assert converted[0]["content"][1] == {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}
    assert cloud.cloud_model("llama3.2:3b", has_images=True) == cloud.CLOUD_VISION_MODEL
    assert cloud.cloud_model("qwen2.5-coder:3b", has_images=False) == cloud.CLOUD_CODE_MODEL


def test_non_streamed_calls_and_tool_calls_are_translated(groq, monkeypatch):
    reply = assistant.ollama_chat([{"role": "user", "content": "x"}], model="llama3.2:3b", stream=False,
                                  options={"temperature": 0, "num_predict": 20})
    assert reply.json()["message"]["content"] == "Hello!"
    assert groq.calls[-1]["body"]["temperature"] == 0 and groq.calls[-1]["body"]["max_tokens"] == 20
    calls = cloud._tool_calls([{"function": {"name": "get_document_list", "arguments": json.dumps({"a": 1})}}])
    assert calls == [{"function": {"name": "get_document_list", "arguments": {"a": 1}}}]


def test_rate_limit_is_a_clear_error(client, monkeypatch, groq):
    groq.status = 429
    r = client.post("/chat", json={"question": "Hi there"})
    assert r.status_code == 503


def test_model_picker_lists_cloud_models(client, groq):
    names = [m["name"] for m in client.get("/chat/models").json()["models"]]
    assert cloud.CLOUD_MODEL in names and cloud.CLOUD_VISION_MODEL in names
    assert general.list_models()[0]["default"] is True
