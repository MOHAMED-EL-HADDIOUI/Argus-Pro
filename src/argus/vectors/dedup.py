"""Near-duplicate detection over observation text.

Two interchangeable backends behind one interface:

* ``local`` — in-process TF-IDF cosine (pure Python, zero deps). Default.
* ``qdrant`` — embeddings in Qdrant (requires the ``vectordb`` extra).

Used by the SocialSignalAgent to collapse near-identical posts into
corroboration counts instead of N duplicate observations.
"""

from __future__ import annotations

import logging
import math
import re
from collections import Counter
from dataclasses import dataclass, field

from argus.config import Settings

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9']+")

_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "in",
        "on",
        "at",
        "to",
        "i",
        "you",
        "he",
        "she",
        "they",
        "we",
        "my",
        "your",
        "just",
        "so",
        "with",
        "for",
        "from",
    ]
)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS and len(t) > 1]


@dataclass
class _Entry:
    doc_id: str
    tf: Counter[str]
    meta: dict = field(default_factory=dict)


def _idf(df: int, n_docs: int) -> float:
    """Smoothed IDF, strictly positive so terms in every document still count."""
    return math.log((n_docs + 1) / (df + 1)) + 1.0


class LocalTfidfIndex:
    """Cosine similarity over TF-IDF vectors, capped size with FIFO eviction."""

    def __init__(self, threshold: float = 0.90, capacity: int = 10_000) -> None:
        self.threshold = threshold
        self.capacity = capacity
        self._entries: list[_Entry] = []
        self._df: Counter[str] = Counter()

    def add(self, doc_id: str, text: str, meta: dict | None = None) -> None:
        tf = Counter(tokenize(text))
        if not tf:
            return
        if len(self._entries) >= self.capacity:
            old = self._entries.pop(0)
            for tok in old.tf:
                self._df[tok] -= 1
                if self._df[tok] <= 0:
                    del self._df[tok]
        self._entries.append(_Entry(doc_id, tf, meta or {}))
        for tok in set(tf):
            self._df[tok] += 1

    def _weights(self, tf: Counter[str]) -> dict[str, float]:
        """TF-IDF weights against the CURRENT corpus (both query and entries use
        the same basis, so an identical document scores exactly 1.0)."""
        n = max(1, len(self._entries))
        return {tok: count * _idf(self._df.get(tok, 0), n) for tok, count in tf.items()}

    def _similarities(self, query_weights: dict[str, float]) -> list[tuple[str, float]]:
        """(doc_id, cosine similarity) for every stored entry."""
        qnorm = math.sqrt(sum(w * w for w in query_weights.values())) or 1.0
        sims: list[tuple[str, float]] = []
        for entry in self._entries:
            ew = self._weights(entry.tf)
            enorm = math.sqrt(sum(w * w for w in ew.values())) or 1.0
            dot = sum(query_weights[t] * ew[t] for t in query_weights.keys() & ew.keys())
            sims.append((entry.doc_id, dot / (qnorm * enorm)))
        return sims

    def query(self, text: str) -> list[tuple[str, float]]:
        """Return (doc_id, similarity) for all entries above threshold, best first."""
        tf = Counter(tokenize(text))
        if not tf or not self._entries:
            return []
        hits = [
            (did, sim)
            for did, sim in self._similarities(self._weights(tf))
            if sim >= self.threshold
        ]
        return sorted(hits, key=lambda x: -x[1])


class DedupIndex:
    """Facade selecting the backend from settings."""

    def __init__(self, settings: Settings) -> None:
        self.backend_name = settings.vector.backend
        self._local = LocalTfidfIndex(settings.vector.near_dup_threshold)
        self._qdrant = None
        if self.backend_name == "qdrant":
            try:
                from argus.vectors.qdrant_store import QdrantDedup

                self._qdrant = QdrantDedup(settings)
            except ImportError:
                logger.warning("qdrant extra not installed; falling back to local TF-IDF dedup")

    async def is_near_duplicate(self, text: str) -> tuple[bool, str | None]:
        """Check-and-add. Returns (is_dup, original_doc_id)."""
        if self._qdrant is not None:
            return await self._qdrant.is_near_duplicate(text)
        hits = self._local.query(text)
        if hits:
            return True, hits[0][0]
        self._local.add(text[:64], text)
        return False, None

    def reset(self) -> None:
        self._local = LocalTfidfIndex(self._local.threshold)
