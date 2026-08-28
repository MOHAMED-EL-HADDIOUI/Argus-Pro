"""Qdrant-backed near-duplicate detection (optional backend).

Uses simple hashed bag-of-words vectors — no embedding model dependency —
which is sufficient for near-duplicate detection and keeps the deployment
self-contained. Swap in real embeddings by changing ``_embed``.
"""

from __future__ import annotations

import hashlib
import math
from typing import Any

from argus.config import Settings
from argus.vectors.dedup import tokenize

_DIM = 512


def _embed(text: str) -> list[float]:
    vec = [0.0] * _DIM
    for tok in tokenize(text):
        h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
        vec[h % _DIM] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class QdrantDedup:
    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        if client is None:
            from qdrant_client import AsyncQdrantClient  # requires the `qdrant` extra

            client = AsyncQdrantClient(url=settings.vector.qdrant_url)
        self._client = client  # injectable for offline tests
        self._collection = settings.vector.collection
        self._threshold = settings.vector.near_dup_threshold
        self._ready = False

    async def _ensure(self) -> None:
        if self._ready:
            return
        from qdrant_client import models

        if not await self._client.collection_exists(self._collection):
            await self._client.create_collection(
                self._collection,
                vectors_config=models.VectorParams(size=_DIM, distance=models.Distance.COSINE),
            )
        self._ready = True

    async def is_near_duplicate(self, text: str) -> tuple[bool, str | None]:
        await self._ensure()
        from qdrant_client import models

        vector = _embed(text)
        hits = await self._client.search(
            collection_name=self._collection, query_vector=vector, limit=1
        )
        if hits and hits[0].score >= self._threshold:
            return True, hits[0].id
        from uuid import uuid4

        await self._client.upsert(
            self._collection,
            points=[models.Point(id=str(uuid4()), vector=vector, payload={"text": text[:512]})],
        )
        return False, None
