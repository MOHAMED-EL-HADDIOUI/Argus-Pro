"""Connector foundation: polling loop, retry with exponential backoff +
jitter, and a circuit breaker. A failing source must never stall the mesh —
it opens its breaker, cools down, half-open probes, and reports to metrics."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import time
from abc import ABC, abstractmethod
from typing import Any

import httpx

from argus.bus.base import EventBus
from argus.bus.topics import TOPICS
from argus.config import Settings
from argus.domain.enums import Modality
from argus.domain.models import RawEvent
from argus.lake.writer import ParquetLake
from argus.observability.metrics import (
    CIRCUIT_STATE,
    CONNECTOR_FAILURES,
    EVENTS_INGESTED,
    INGEST_LAG,
)

logger = logging.getLogger(__name__)

CLOSED, OPEN = 0, 1

# Modality -> ingestion topic. Every published event lands on the topic the
# matching specialist agent consumes (agents/base.py input_topic).
_MODALITY_TOPICS: dict[str, str] = {
    Modality.SEISMIC.value: TOPICS.raw_seismic,
    Modality.WEATHER.value: TOPICS.raw_weather,
    Modality.SOCIAL.value: TOPICS.raw_social,
    Modality.SATELLITE.value: TOPICS.raw_satellite,
    Modality.NEWS.value: TOPICS.raw_news,
    Modality.OFFICIAL.value: TOPICS.raw_official,
}


class CircuitBreaker:
    def __init__(self, source: str, max_failures: int, cooldown_s: float) -> None:
        self.source = source
        self.max_failures = max_failures
        self.cooldown_s = cooldown_s
        self.failures = 0
        self.opened_at: float | None = None

    @property
    def state(self) -> int:
        if self.opened_at is None:
            return CLOSED
        if time.monotonic() - self.opened_at >= self.cooldown_s:
            return CLOSED  # half-open probe: allow one attempt through
        return OPEN

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None
        CIRCUIT_STATE.labels(source=self.source).set(CLOSED)

    def record_failure(self) -> None:
        self.failures += 1
        CONNECTOR_FAILURES.labels(source=self.source).inc()
        if self.failures >= self.max_failures:
            self.opened_at = time.monotonic()
            CIRCUIT_STATE.labels(source=self.source).set(OPEN)
            logger.warning("circuit OPEN for %s after %d failures", self.source, self.failures)


class BaseConnector(ABC):
    """One public data source. ``fetch()`` returns raw events; the base class
    handles publishing, archiving, retries, and the breaker."""

    source: str = "base"
    topic: str = TOPICS.raw_official
    requires_key: bool = False
    key_setting: str = ""  # attribute on settings.ingest holding the API key

    def __init__(self, settings: Settings, bus: EventBus, lake: ParquetLake) -> None:
        self.settings = settings
        self.bus = bus
        self.lake = lake
        self.breaker = CircuitBreaker(
            self.source, settings.ingest.breaker_failures, settings.ingest.breaker_cooldown_s
        )
        self._client: httpx.AsyncClient | None = None

    @classmethod
    def is_configured(cls, ingest: Any) -> bool:
        if not cls.requires_key:
            return True
        return bool(getattr(ingest, cls.key_setting, ""))

    @abstractmethod
    async def fetch(self, client: httpx.AsyncClient) -> list[RawEvent]:
        """Pull current data from the source and normalize to RawEvents."""

    async def run(self, stop: asyncio.Event) -> None:
        """Poll forever until ``stop`` is set."""
        interval = self.settings.ingest.interval_seconds
        async with httpx.AsyncClient(
            timeout=self.settings.ingest.http_timeout_s, follow_redirects=True
        ) as client:
            while not stop.is_set():
                if self.breaker.state == OPEN:
                    await asyncio.wait_for(
                        stop.wait(), timeout=min(5.0, self.breaker.cooldown_s / 4)
                    )
                    continue
                try:
                    events = await self._fetch_with_retry(client)
                except Exception as exc:
                    self.breaker.record_failure()
                    logger.warning("[%s] fetch failed: %s", self.source, exc)
                    events = []
                if events:
                    self.breaker.record_success()
                    await self._publish(events)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=interval)

    async def _fetch_with_retry(self, client: httpx.AsyncClient) -> list[RawEvent]:
        delay = 1.0
        last_exc: Exception | None = None
        for _attempt in range(self.settings.ingest.max_retries):
            try:
                return await self.fetch(client)
            except Exception as exc:  # noqa: BLE001 - retry any transport error
                last_exc = exc
                await asyncio.sleep(delay * (0.5 + random.random()))
                delay *= 2
        assert last_exc is not None
        raise last_exc

    async def _publish(self, events: list[RawEvent]) -> None:
        now_utc = time.time()
        # Route each event to the topic its modality belongs to. Single-modality
        # connectors always hit their primary topic; multi-modality sources
        # (e.g. the synthetic scenario) reach every specialist agent this way.
        by_topic: dict[str, list[RawEvent]] = {}
        for ev in events:
            modality = ev.modality.value if isinstance(ev.modality, Modality) else str(ev.modality)
            topic = _MODALITY_TOPICS.get(modality, self.topic)
            by_topic.setdefault(topic, []).append(ev)
        for topic, evs in by_topic.items():
            for ev in evs:
                await self.bus.publish(topic, ev.event_id, ev.model_dump(mode="json"))
                lag = max(0.0, now_utc - ev.occurred_at.timestamp())
                INGEST_LAG.labels(source=self.source).set(lag)
            EVENTS_INGESTED.labels(topic=topic, source=self.source).inc(len(evs))
            self.lake.write(topic, [e.model_dump(mode="json") for e in evs])
            logger.info("[%s] ingested %d events -> %s", self.source, len(evs), topic)
