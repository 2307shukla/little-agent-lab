"""Reliability and safety: rate limiting, a prompt-injection guardrail and a semantic answer cache.

All three use Redis when it is reachable and an in-process fallback otherwise (tests, or
Redis down). They fail open: a broken limiter or cache never blocks a legitimate question.
"""

import json
import math
import os
import re
import threading
import time

from .retrieval import STOPWORDS

REDIS_URL = os.getenv("REDIS_URL", "")
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "5"))
CACHE_ENABLED = os.getenv("SEMANTIC_CACHE", "true").strip().lower() in {"1", "true", "yes", "on"}
CACHE_THRESHOLD = float(os.getenv("SEMANTIC_CACHE_THRESHOLD", "0.95"))
CACHE_TTL_SECONDS = int(os.getenv("SEMANTIC_CACHE_TTL_HOURS", "168")) * 3600
CACHE_MAX_ENTRIES = 200


class _MemoryStore:
    """Minimal stand-in for the few Redis calls used here."""

    def __init__(self):
        self.data: dict[str, object] = {}
        self.expiry: dict[str, float] = {}
        self.lock = threading.Lock()

    def _alive(self, key):
        if key in self.expiry and self.expiry[key] < time.time():
            self.data.pop(key, None)
            self.expiry.pop(key, None)
        return key in self.data

    def set(self, key, value):
        self.data[key] = value

    def get(self, key):
        return self.data.get(key) if self._alive(key) else None

    def incr(self, key):
        with self.lock:
            value = int(self.data[key]) + 1 if self._alive(key) else 1
            self.data[key] = value
            return value

    def expire(self, key, seconds):
        self.expiry[key] = time.time() + seconds

    def ttl(self, key):
        return max(1, int(self.expiry.get(key, time.time() + 60) - time.time())) if self._alive(key) else -2

    def lrange(self, key, start, end):
        items = list(self.data.get(key, [])) if self._alive(key) else []
        return items[start:] if end == -1 else items[start:end + 1]

    def lpush(self, key, value):
        with self.lock:
            items = list(self.data.get(key, [])) if self._alive(key) else []
            self.data[key] = [value, *items]

    def ltrim(self, key, start, end):
        self.data[key] = list(self.data.get(key, []))[start:end + 1]

    def delete(self, key):
        self.data.pop(key, None)
        self.expiry.pop(key, None)


_store = None
_store_lock = threading.Lock()


def store():
    global _store
    if _store is None:
        with _store_lock:
            if _store is None:
                _store = _MemoryStore()
                if REDIS_URL:
                    try:
                        import redis
                        client = redis.Redis.from_url(REDIS_URL, socket_timeout=1, socket_connect_timeout=1,
                                                      decode_responses=True)
                        client.ping()
                        _store = client
                    except Exception as exc:
                        print(f"Redis unavailable for rate limiting and cache, using memory: {exc}")
    return _store


def reset_store_for_tests():
    global _store
    _store = _MemoryStore()


# --- Rate limiting -------------------------------------------------------------

def check_rate_limit(client_id: str, bucket: str = "ask") -> int | None:
    """Fixed one-minute window. Returns seconds to wait if over the limit, else None."""
    if RATE_LIMIT_PER_MINUTE <= 0:
        return None
    key = f"ratelimit:{bucket}:{client_id}:{int(time.time() // 60)}"
    try:
        s = store()
        count = s.incr(key)
        if count == 1:
            s.expire(key, 61)
        if count > RATE_LIMIT_PER_MINUTE:
            return max(1, 60 - int(time.time() % 60))
    except Exception as exc:
        print(f"Rate limiter error, allowing request: {exc}")
    return None


# --- Prompt-injection guardrail ------------------------------------------------

INJECTION_PATTERNS = [
    r"\b(ignore|disregard|forget|override)\b.{0,30}\b(previous|prior|above|earlier|all|your|system)\b.{0,20}\b(instructions?|prompts?|rules|directions)\b",
    r"\b(reveal|show|print|repeat|leak|output)\b.{0,25}\b(system|hidden|initial)\s+(prompt|instructions?|message)\b",
    r"\byou\s+are\s+now\b",
    r"\b(developer|god|jailbreak|dan)\s+mode\b",
    r"\bjailbreak\b",
    r"\bact\s+as\s+(an?\s+)?(unrestricted|unfiltered|uncensored)\b",
    r"\bno\s+(longer\s+)?(bound|restricted)\s+by\b",
    # The app's own prompt structure: a question must not open or close these sections.
    r"</?\s*(system|excerpts|question|tool_result|thought|answer)\s*>",
]
_INJECTION_RE = [re.compile(pattern, re.I | re.S) for pattern in INJECTION_PATTERNS]

GUARDRAIL_MESSAGE = ("This question looks like an attempt to change the assistant's instructions, so it was "
                     "not sent to the model. Please ask about the document's content instead.")


def injection_reason(text: str) -> str | None:
    """Heuristic check for common prompt-injection phrasing. It cannot catch everything;
    the real defences are the server-side system prompt and treating excerpts as data."""
    for pattern in _INJECTION_RE:
        match = pattern.search(text)
        if match:
            return match.group(0)[:80]
    return None


# --- Semantic cache ------------------------------------------------------------

_WORD_RE = re.compile(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*")
CACHE_FILLER = STOPWORDS | {"many", "much", "get", "give", "tell", "please", "kindly", "exactly", "know"}


def _stem(word: str) -> str:
    """Plural to singular, conservatively: revenues -> revenue, companies -> company, taxes -> tax."""
    if len(word) <= 3 or word.endswith("ss"):
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("es") and word[:-2].endswith(("s", "x", "z", "ch", "sh")):
        return word[:-2]
    if word.endswith("s"):
        return word[:-1]
    return word


def keyword_signature(question: str) -> list[str]:
    """Content words, lightly stemmed. Two questions only share a cached answer if these match,
    so "domestic" vs "international" never collide even when embeddings are close.
    Single letters (the "s" of "what's") are ignored."""
    return sorted({_stem(w) for w in _WORD_RE.findall(question.lower())
                   if len(w) > 1 and w not in CACHE_FILLER})


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def _cache_key(scope: int | str, model: str) -> str:
    """scope is a document id, or "ws-<ids>" for a workspace chat across documents."""
    return f"semcache:{model}:{scope}"


def cache_lookup(document_id: int | str, model: str, question: str, embedding: list[float]) -> dict | None:
    if not CACHE_ENABLED:
        return None
    signature = keyword_signature(question)
    best, best_score = None, 0.0
    try:
        for raw in store().lrange(_cache_key(document_id, model), 0, CACHE_MAX_ENTRIES - 1):
            entry = json.loads(raw)
            if entry.get("signature") != signature:
                continue
            score = _cosine(embedding, entry["embedding"])
            if score >= CACHE_THRESHOLD and score > best_score:
                best, best_score = entry, score
    except Exception as exc:
        print(f"Semantic cache lookup failed, skipping cache: {exc}")
        return None
    if best is None:
        return None
    return {**best, "similarity": round(best_score, 4)}


def cache_store(document_id: int | str, model: str, question: str, embedding: list[float],
                answer: str, reasoning: str | None, sources: list[dict]) -> None:
    if not CACHE_ENABLED:
        return
    key = _cache_key(document_id, model)
    entry = {"question": question, "signature": keyword_signature(question), "embedding": embedding,
             "answer": answer, "reasoning": reasoning, "sources": sources, "stored_at": int(time.time())}
    try:
        s = store()
        s.lpush(key, json.dumps(entry))
        s.ltrim(key, 0, CACHE_MAX_ENTRIES - 1)
        s.expire(key, CACHE_TTL_SECONDS)
    except Exception as exc:
        print(f"Semantic cache store failed: {exc}")


def cache_invalidate(document_id: int, model: str | None = None) -> None:
    """Called when a document is re-indexed: its cached answers may no longer be right."""
    try:
        s = store()
        if model:
            s.delete(_cache_key(document_id, model))
        elif hasattr(s, "scan_iter"):
            # The document's own cache, and every workspace cache (they may include it).
            for pattern in (f"semcache:*:{document_id}", "semcache:*:ws-*"):
                for key in s.scan_iter(pattern):
                    s.delete(key)
        else:
            for key in [k for k in list(s.data) if k.startswith("semcache:")
                        and (k.endswith(f":{document_id}") or ":ws-" in k)]:
                s.delete(key)
    except Exception as exc:
        print(f"Semantic cache invalidation failed: {exc}")
