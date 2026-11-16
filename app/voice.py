"""Voice: speech-to-text and text-to-speech through a local Speaches container.

Speaches serves faster-whisper (transcription) and Kokoro (speech) behind an
OpenAI-compatible API. The API proxies both so the browser talks to one server and
audio never leaves the machine. Models download once into the speech_models volume;
ensure_models() requests them at startup.
"""

import os
import re
import threading
import time

import requests

SPEECH_URL = os.getenv("SPEECH_URL", "").rstrip("/")
STT_MODEL = os.getenv("STT_MODEL", "Systran/faster-whisper-small")
TTS_MODEL = os.getenv("TTS_MODEL", "speaches-ai/Kokoro-82M-v1.0-ONNX")
TTS_VOICE = os.getenv("TTS_VOICE", "af_heart")
MAX_AUDIO_BYTES = 15 * 1024 * 1024
MAX_SPEAK_CHARS = 3000

_state = {"ready": False, "error": None, "running": False, "preparing": False}
_lock = threading.Lock()


class VoiceError(Exception):
    """A user-safe message about the speech service."""


def enabled() -> bool:
    return bool(SPEECH_URL)


def is_running() -> bool:
    """Is the optional speech container up? (It only runs with `--profile voice`.)"""
    try:
        return requests.get(f"{SPEECH_URL}/health", timeout=1).status_code == 200
    except requests.RequestException:
        return False


def status(probe: bool = True) -> dict:
    """Voice is usable only while the speech container runs. Probing on each call lets voice
    be started or stopped while the app keeps running: a newly started service gets its
    models prepared in the background; a stopped one is reported unavailable."""
    if enabled() and probe:
        running = is_running()
        _state["running"] = running
        if not running:
            _state.update(ready=False, error="Voice is off. Start it with: docker compose --profile voice up -d")
        elif not _state["ready"]:
            prepare_in_background()
    return {"enabled": enabled(), "running": _state["running"], "ready": _state["ready"],
            "preparing": _state["preparing"], "error": _state["error"],
            "stt_model": STT_MODEL, "tts_model": TTS_MODEL, "voice": TTS_VOICE}


def ensure_models(attempts: int = 30, delay: float = 5.0) -> bool:
    """Ask Speaches to download both models (no-op when already present). Retries while the
    speech container is still starting, since Compose does not wait for it."""
    if not enabled():
        return False
    for attempt in range(attempts):
        try:
            for model in (STT_MODEL, TTS_MODEL):
                response = requests.post(f"{SPEECH_URL}/v1/models/{model}", timeout=(5, 1800))
                if response.status_code not in (200, 201, 409):
                    response.raise_for_status()
            _state.update(ready=True, error=None)
            print(f"Voice ready: {STT_MODEL} + {TTS_MODEL}")
            return True
        except requests.ConnectionError as exc:
            _state.update(ready=False, error=f"speech service not reachable yet ({type(exc).__name__})")
            if attempt < attempts - 1:
                time.sleep(delay)
        except requests.RequestException as exc:
            _state.update(ready=False, error=f"{type(exc).__name__}: {exc}")
            break
    print(f"Voice models unavailable: {_state['error']}")
    return False


def _ensure_ready() -> None:
    """Called before each request: if startup preparation failed, try once more."""
    if not _state["ready"]:
        with _lock:
            if not _state["ready"]:
                ensure_models(attempts=1)


def prepare_in_background(attempts: int = 30) -> None:
    """Prepare models once at a time. At API startup the speech container may still be
    starting (or not be part of this run at all), so this retries for a while and then stops."""
    if not enabled():
        return
    with _lock:
        if _state["preparing"] or _state["ready"]:
            return
        _state["preparing"] = True

    def run():
        try:
            ensure_models(attempts=attempts)
        finally:
            _state["preparing"] = False

    threading.Thread(target=run, name="voice-models", daemon=True).start()


def transcribe(audio: bytes, filename: str, content_type: str) -> str:
    if not enabled():
        raise VoiceError("Voice is not configured.")
    if not audio:
        raise VoiceError("No audio was recorded.")
    _ensure_ready()
    try:
        response = requests.post(
            f"{SPEECH_URL}/v1/audio/transcriptions",
            files={"file": (filename or "speech.webm", audio, content_type or "audio/webm")},
            data={"model": STT_MODEL, "response_format": "json"},
            timeout=(5, 300),
        )
        response.raise_for_status()
        return str(response.json().get("text", "")).strip()
    except (requests.RequestException, ValueError) as exc:
        print(f"Transcription failed: {type(exc).__name__}: {exc}")
        raise VoiceError("Could not transcribe the recording. Is voice running? Start it with: docker compose --profile voice up -d") from exc


def speakable(text: str) -> str:
    """Turn an answer into something pleasant to hear: no citation brackets or markdown."""
    text = re.sub(r"\[Page (\d+)\]", r"(page \1)", text)
    text = re.sub(r"[*_`#>]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_SPEAK_CHARS]


def synthesize(text: str, voice: str | None = None) -> bytes:
    if not enabled():
        raise VoiceError("Voice is not configured.")
    spoken = speakable(text)
    if not spoken:
        raise VoiceError("There is nothing to read aloud.")
    _ensure_ready()
    try:
        response = requests.post(
            f"{SPEECH_URL}/v1/audio/speech",
            json={"model": TTS_MODEL, "voice": voice or TTS_VOICE, "input": spoken, "response_format": "mp3"},
            timeout=(5, 300),
        )
        response.raise_for_status()
        return response.content
    except requests.RequestException as exc:
        print(f"Speech synthesis failed: {type(exc).__name__}: {exc}")
        raise VoiceError("Could not generate speech. Is voice running? Start it with: docker compose --profile voice up -d") from exc
