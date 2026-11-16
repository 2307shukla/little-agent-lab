"""Hybrid retrieval: Qdrant vector search merged with BM25 keyword search.

Vectors find passages with the right meaning; BM25 finds exact tokens (invoice
numbers, names, dates) that embeddings tend to blur. Results are merged with
reciprocal rank fusion, which needs no score calibration between the two.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass, field

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*")
STOPWORDS = frozenset(
    "a an and are as at be but by for from has have how i in is it its of on or that the this to was "
    "were what when where which who why will with you your me my do does did can could should would "
    "about there their them they we our us than then so if not no yes all any some".split()
)
RRF_K = 60


def tokenize(text: str) -> list[str]:
    """Lowercase tokens. Joined identifiers (INV-2024-001, 12/03/2024) are kept whole
    and also split into parts, so both exact and partial matches score."""
    tokens: list[str] = []
    for token in TOKEN_RE.findall(text.lower()):
        tokens.append(token)
        parts = re.split(r"[.\-/]", token)
        if len(parts) > 1:
            tokens.extend(part for part in parts if part)
    return tokens


def bm25_rank(query: str, texts: list[str], k1: float = 1.5, b: float = 0.75) -> list[tuple[int, float]]:
    """Return (index, score) pairs for texts with a positive BM25 score, best first."""
    query_terms = {t for t in tokenize(query) if t not in STOPWORDS}
    if not query_terms or not texts:
        return []
    docs = [tokenize(text) for text in texts]
    n = len(docs)
    avgdl = sum(len(d) for d in docs) / n or 1.0
    df = Counter(term for d in docs for term in set(d) if term in query_terms)
    scores = []
    for index, doc in enumerate(docs):
        tf = Counter(doc)
        score = 0.0
        for term in query_terms:
            if not tf[term]:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            score += idf * tf[term] * (k1 + 1) / (tf[term] + k1 * (1 - b + b * len(doc) / avgdl))
        if score > 0:
            scores.append((index, score))
    return sorted(scores, key=lambda pair: pair[1], reverse=True)


@dataclass
class Passage:
    page: int
    chunk_index: int
    text: str
    score: float = 0.0
    matched_by: list[str] = field(default_factory=list)
    rerank_score: float | None = None
    document_id: int = 0

    @property
    def key(self) -> tuple[int, int, int]:
        # Includes the document so page 1 of two different files never collide.
        return (self.document_id, self.page, self.chunk_index)


def reciprocal_rank_fusion(*rankings: tuple[str, list[Passage]], limit: int) -> list[Passage]:
    merged: dict[tuple[int, int], Passage] = {}
    for name, ranking in rankings:
        for rank, passage in enumerate(ranking):
            entry = merged.setdefault(passage.key, Passage(passage.page, passage.chunk_index, passage.text,
                                                           document_id=passage.document_id))
            entry.score += 1.0 / (RRF_K + rank + 1)
            entry.matched_by.append(name)
    return sorted(merged.values(), key=lambda p: p.score, reverse=True)[:limit]
