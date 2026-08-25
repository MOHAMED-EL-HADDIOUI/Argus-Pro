"""In-process asyncio event bus. Fan-out per (topic, consumer group)."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import AsyncIterator

from argus.bus.base import Message
from argus.observability.metrics import BUS_PUBLISHED

logger = logging.getLogger(__name__)

_QUEUE_MAX = 50_000


class InMemoryEventBus:
    def __init__(self) -> None:
        self._groups: dict[tuple[str, str], list[asyncio.Queue[Message]]] = defaultdict(list)
        self._closed = False

    async def publish(self, topic: str, key: str, value: dict) -> None:
        if self._closed:
            raise RuntimeError("bus is closed")
        msg = Message(topic=topic, key=key, value=value)
        dropped = 0
        # Fan-out to every subscriber queue on the topic, regardless of group.
        for (t, _group), qs in list(self._groups.items()):
            if t != topic:
                continue
            for q in qs:
                try:
                    q.put_nowait(msg)
                except asyncio.QueueFull:  # pragma: no cover - backpressure guard
                    dropped += 1
        if dropped:
            logger.warning("dropped %d messages (queue full) on %s", dropped, topic)
        BUS_PUBLISHED.labels(topic=topic).inc()

    def subscribe(self, topics: list[str], group: str) -> AsyncIterator[Message]:
        queue: asyncio.Queue[Message] = asyncio.Queue(maxsize=_QUEUE_MAX)
        for t in topics:
            self._groups[(t, group)].append(queue)
        return self._consume(queue)

    async def _consume(self, queue: asyncio.Queue[Message]) -> AsyncIterator[Message]:
        while True:
            yield await queue.get()

    async def close(self) -> None:
        self._closed = True

    # Test/debug helpers -------------------------------------------------
    def pending(self, topic: str) -> int:
        return sum(q.qsize() for (t, _), qs in self._groups.items() if t == topic for q in qs)

    async def drain(self, topic: str, group: str) -> int:
        """Drop queued messages for a (topic, group) — used between tests."""
        n = 0
        for q in self._groups.get((topic, group), []):
            while not q.empty():
                q.get_nowait()
                n += 1
        return n
