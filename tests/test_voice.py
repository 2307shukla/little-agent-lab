import pytest

from tests.test_api import client, fresh_db  # noqa: F401
from app import voice


class FakeSpeech:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def post(self, url, files=None, data=None, json=None, timeout=None):
        self.calls.append({"url": url, "files": files, "data": data, "json": json})
        fake = self

        class Response:
            status_code = 200
            content = b"ID3fake-mp3"

            def raise_for_status(self):
                if fake.fail:
                    raise voice.requests.HTTPError("500")

            def json(self):
                return {"text": " What is the total amount due? "}

        return Response()


@pytest.fixture
def speech(monkeypatch):
    monkeypatch.setattr(voice, "SPEECH_URL", "http://speech:8000")
    monkeypatch.setitem(voice._state, "ready", True)  # models already prepared
    fake = FakeSpeech()
    monkeypatch.setattr(voice.requests, "post", fake.post)
    return fake


def test_transcribe_forwards_audio(client, speech):
    r = client.post("/voice/transcribe", files={"audio": ("q.webm", b"webm-bytes", "audio/webm")})
    assert r.status_code == 200 and r.json() == {"text": "What is the total amount due?"}
    call = speech.calls[0]
    assert call["url"] == "http://speech:8000/v1/audio/transcriptions"
    assert call["data"]["model"] == voice.STT_MODEL and call["files"]["file"][1] == b"webm-bytes"


def test_speak_returns_mp3_without_citation_brackets(client, speech):
    r = client.post("/voice/speak", json={"text": "The total is **$420** [Page 1]."})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content == b"ID3fake-mp3"
    sent = speech.calls[0]["json"]
    assert sent["input"] == "The total is $420 (page 1)."
    assert sent["model"] == voice.TTS_MODEL and sent["voice"] == voice.TTS_VOICE


def test_speech_service_failure_is_503(client, monkeypatch):
    monkeypatch.setattr(voice, "SPEECH_URL", "http://speech:8000")
    monkeypatch.setattr(voice.requests, "post", FakeSpeech(fail=True).post)
    assert client.post("/voice/speak", json={"text": "hello"}).status_code == 503
    r = client.post("/voice/transcribe", files={"audio": ("q.webm", b"x", "audio/webm")})
    assert r.status_code == 503 and "speech service" in r.json()["detail"]


def test_voice_disabled_without_speech_url(client, monkeypatch):
    monkeypatch.setattr(voice, "SPEECH_URL", "")
    assert client.get("/voice/status").json()["enabled"] is False
    assert client.post("/voice/speak", json={"text": "hello"}).status_code == 503


def test_oversized_recording_is_rejected(client, speech, monkeypatch):
    monkeypatch.setattr(voice, "MAX_AUDIO_BYTES", 10)
    r = client.post("/voice/transcribe", files={"audio": ("q.webm", b"x" * 11, "audio/webm")})
    assert r.status_code == 413 and speech.calls == []


def test_ensure_models_requests_both_models(speech):
    voice.ensure_models()
    assert [c["url"].rsplit("/v1/models/", 1)[1] for c in speech.calls] == [voice.STT_MODEL, voice.TTS_MODEL]
    assert voice.status()["ready"] is True


def test_ensure_models_retries_until_speech_service_is_up(monkeypatch):
    monkeypatch.setattr(voice, "SPEECH_URL", "http://speech:8000")
    fake = FakeSpeech()
    attempts = []

    def flaky(url, **kwargs):
        attempts.append(url)
        if len(attempts) <= 2:
            raise voice.requests.ConnectionError("not up yet")
        return fake.post(url, **kwargs)

    monkeypatch.setattr(voice.requests, "post", flaky)
    assert voice.ensure_models(attempts=5, delay=0) is True
    assert len(attempts) == 4  # two failures, then both models
