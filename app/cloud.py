"""Optional cloud or other inference backend through an OpenAI-compatible API.

By default every answer comes from Ollama on this computer. Set LLM_PROVIDER=openai to send chat
answers to any OpenAI-compatible server instead, for example:

  Groq (free tier, no card, very fast):  LLM_BASE_URL=https://api.groq.com/openai/v1
                                          LLM_API_KEY=gsk_...   CLOUD_MODEL=llama-3.1-8b-instant
  LM Studio / llama.cpp server on this PC: LLM_BASE_URL=http://host.docker.internal:1234/v1

Privacy: with a cloud service, your chat messages (and photos) leave this computer. Embeddings
for document search still come from local Ollama, so documents never go to the cloud for indexing.

`chat()` returns an object shaped like Ollama's /api/chat response (json() and iter_lines()), so
the rest of the app does not need to know which backend answered.
"""

import json
import os
import time

import requests

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
CLOUD_MODEL = os.getenv("CLOUD_MODEL", "llama-3.1-8b-instant")
CLOUD_CODE_MODEL = os.getenv("CLOUD_CODE_MODEL", "") or CLOUD_MODEL
CLOUD_VISION_MODEL = os.getenv("CLOUD_VISION_MODEL", "meta-llama/llama-4-scout-17b-16e-instruct")
CODE_HINTS = ("coder", "code", "deepseek", "starcoder", "codellama", "devstral")


def enabled() -> bool:
    return LLM_PROVIDER in ("openai", "groq", "cloud") and bool(LLM_BASE_URL)


def cloud_model(local_model: str, has_images: bool) -> str:
    """The backend model that stands in for a local model name (cloud names are kept)."""
    if local_model == CLOUD_VISION_MODEL or (local_model in (CLOUD_MODEL, CLOUD_CODE_MODEL) and not has_images):
        return local_model
    if has_images:
        return CLOUD_VISION_MODEL
    if any(h in (local_model or "").lower() for h in CODE_HINTS):
        return CLOUD_CODE_MODEL
    return CLOUD_MODEL


def to_openai_messages(messages: list[dict]) -> list[dict]:
    out = []
    for message in messages:
        images = message.get("images")
        if images:
            parts = [{"type": "text", "text": message.get("content", "")}]
            parts += [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}} for b64 in images]
            out.append({"role": message["role"], "content": parts})
        elif message.get("role") == "tool":
            out.append({"role": "user", "content": f"Tool result:\n{message.get('content', '')}"})
        else:
            out.append({"role": message["role"], "content": message.get("content", "")})
    return out


def _tool_calls(calls) -> list[dict] | None:
    if not calls:
        return None
    converted = []
    for call in calls:
        function = call.get("function", {})
        arguments = function.get("arguments") or "{}"
        try:
            arguments = json.loads(arguments) if isinstance(arguments, str) else arguments
        except ValueError:
            arguments = {}
        converted.append({"function": {"name": function.get("name", ""), "arguments": arguments}})
    return converted


class Reply:
    """Looks like a requests.Response from Ollama's /api/chat."""

    def __init__(self, response: requests.Response, stream: bool):
        self.response = response
        self.stream = stream
        self.status_code = response.status_code

    def raise_for_status(self):
        self.response.raise_for_status()

    def json(self) -> dict:
        data = self.response.json()
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        usage = data.get("usage") or {}
        result = {"role": "assistant", "content": message.get("content") or ""}
        calls = _tool_calls(message.get("tool_calls"))
        if calls:
            result["tool_calls"] = calls
        return {"message": result, "done": True, "prompt_eval_count": usage.get("prompt_tokens"),
                "eval_count": usage.get("completion_tokens")}

    def iter_lines(self):
        started = time.monotonic_ns()
        first = None
        count = 0
        usage = {}
        for raw in self.response.iter_lines():
            if not raw:
                continue
            line = raw.decode() if isinstance(raw, bytes) else raw
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                chunk = json.loads(payload)
            except ValueError:
                continue
            if chunk.get("error"):
                yield json.dumps({"error": str(chunk["error"])}).encode()
                return
            usage = chunk.get("usage") or (chunk.get("x_groq") or {}).get("usage") or usage
            for choice in chunk.get("choices") or []:
                text = (choice.get("delta") or {}).get("content") or ""
                if text:
                    first = first or time.monotonic_ns()
                    count += 1
                    yield json.dumps({"message": {"content": text}, "done": False}).encode()
        now = time.monotonic_ns()
        yield json.dumps({"message": {"content": ""}, "done": True,
                          "prompt_eval_count": usage.get("prompt_tokens"),
                          "eval_count": usage.get("completion_tokens") or count,
                          "eval_duration": max(now - (first or started), 1),
                          "total_duration": now - started, "load_duration": 0}).encode()

    def close(self):
        self.response.close()


def chat(messages: list[dict], *, model: str, stream: bool, tools: list | None = None, options: dict | None = None,
         response_format: dict | None = None) -> Reply:
    has_images = any(m.get("images") for m in messages)
    body: dict = {"model": cloud_model(model, has_images), "messages": to_openai_messages(messages), "stream": stream}
    options = options or {}
    if "temperature" in options:
        body["temperature"] = options["temperature"]
    if options.get("num_predict"):
        body["max_tokens"] = options["num_predict"]
    if tools:
        body["tools"] = tools
    if response_format:
        body["response_format"] = {"type": "json_object"}
    if stream:
        body["stream_options"] = {"include_usage": True}
    headers = {"Authorization": f"Bearer {LLM_API_KEY}"} if LLM_API_KEY else {}
    response = requests.post(f"{LLM_BASE_URL}/chat/completions", json=body, headers=headers, stream=stream,
                             timeout=(10, 300))
    if response.status_code == 400 and "stream_options" in body:
        # Some servers don't know stream_options: retry without it.
        response.close()
        body.pop("stream_options")
        response = requests.post(f"{LLM_BASE_URL}/chat/completions", json=body, headers=headers, stream=stream,
                                 timeout=(10, 300))
    response.raise_for_status()
    return Reply(response, stream)


def models() -> list[dict]:
    """What the model picker shows when the cloud backend is on."""
    names = list(dict.fromkeys([CLOUD_MODEL, CLOUD_CODE_MODEL]))
    return [{"name": name, "size_gb": 0, "vision": False, "default": i == 0, "parameters": "cloud"}
            for i, name in enumerate(names)] + [
        {"name": CLOUD_VISION_MODEL, "size_gb": 0, "vision": True, "default": False, "parameters": "cloud"}]
