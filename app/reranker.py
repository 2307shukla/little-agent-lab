"""Cross-encoder reranking (contextual compression).

Hybrid search is tuned for recall: it returns ~10 candidates, several only loosely
related. A cross-encoder reads the question and each candidate together and scores
how well the passage answers it, so only the few best passages reach the LLM.

Runs locally on CPU through FastEmbed (ONNX Runtime, no PyTorch). The model is
downloaded from Hugging Face once and cached in RERANKER_CACHE_DIR. If it cannot be
loaded, reranking is skipped and the hybrid-search order is kept.
"""

import os
import threading
import time

from .retrieval import Passage

RERANKER_ENABLED = os.getenv("RERANKER_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}
RERANKER_MODEL = os.getenv("RERANKER_MODEL", "BAAI/bge-reranker-base")
RERANKER_CACHE_DIR = os.getenv("RERANKER_CACHE_DIR") or None
RERANK_CANDIDATES = int(os.getenv("RERANK_CANDIDATES", "10"))
RERANK_TOP_K = int(os.getenv("RERANK_TOP_K", "3"))

_lock = threading.Lock()
_encoder = None
_load_error: str | None = None


def _load():
    global _encoder, _load_error
    if _encoder is not None or _load_error is not None:
        return _encoder
    with _lock:
        if _encoder is None and _load_error is None:
            try:
                from fastembed.rerank.cross_encoder import TextCrossEncoder
                started = time.monotonic()
                _encoder = TextCrossEncoder(model_name=RERANKER_MODEL, cache_dir=RERANKER_CACHE_DIR)
                print(f"Reranker {RERANKER_MODEL} loaded in {time.monotonic() - started:.1f}s")
            except Exception as exc:  # missing package, no network on first download, bad model name
                _load_error = f"{type(exc).__name__}: {exc}"
                print(f"Reranker unavailable, keeping hybrid-search order: {_load_error}")
    return _encoder


def warm_up_in_background() -> None:
    """Download/load the model at startup so the first question is not slow."""
    if RERANKER_ENABLED:
        threading.Thread(target=_load, name="reranker-warmup", daemon=True).start()


def status() -> dict:
    return {"enabled": RERANKER_ENABLED, "model": RERANKER_MODEL,
            "loaded": _encoder is not None, "error": _load_error}


def rerank(query: str, passages: list[Passage], top_k: int | None = None) -> tuple[list[Passage], bool]:
    """Return the top_k passages by cross-encoder score, and whether reranking ran."""
    top_k = RERANK_TOP_K if top_k is None else top_k
    if not RERANKER_ENABLED or len(passages) <= 1:
        return passages[:top_k], False
    encoder = _load()
    if encoder is None:
        return passages[:top_k], False
    try:
        scores = list(encoder.rerank(query, [p.text for p in passages]))
    except Exception as exc:
        print(f"Reranking failed, keeping hybrid-search order: {type(exc).__name__}: {exc}")
        return passages[:top_k], False
    for passage, score in zip(passages, scores):
        passage.rerank_score = float(score)
    ranked = sorted(passages, key=lambda p: p.rerank_score, reverse=True)
    return ranked[:top_k], True
