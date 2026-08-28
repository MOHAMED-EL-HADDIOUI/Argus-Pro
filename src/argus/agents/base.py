"""BaseAgent: the uniform perception interface.

``ingest(raw_event) -> list[Observation]`` is the whole contract — the
verification mesh stays modality-agnostic because every specialist agent
emits the same structured, confidence-scored shape. Agents are stateless
consumers: scale by adding instances per partition.
"""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod

from argus.bus.base import EventBus
from argus.bus.factory import run_consumer
from argus.bus.topics import TOPICS
from argus.config import Settings
from argus.domain.models import Observation, RawEvent
from argus.lake.writer import ParquetLake
from argus.observability.metrics import OBSERVATIONS_EMITTED

logger = logging.getLogger(__name__)


class BaseAgent(ABC):
    agent_id: str = "BaseAgent"
    modality: str = ""
    input_topic: str = ""

    def __init__(self, settings: Settings, bus: EventBus, lake: ParquetLake) -> None:
        self.settings = settings
        self.bus = bus
        self.lake = lake
        self.log = logging.getLogger(self.agent_id)

    @abstractmethod
    async def ingest(self, raw: RawEvent) -> list[Observation]:
        """Convert one raw event into 0..n structured observations."""

    async def run(self, stop: asyncio.Event) -> None:
        await run_consumer(
            self.bus,
            [self.input_topic],
            f"{self.settings.bus.consumer_group}-agents",
            self._handle,
            stop=stop,
        )

    async def _handle(self, topic: str, value: dict) -> None:
        try:
            raw = RawEvent.model_validate(value)
        except Exception as exc:
            raise ValueError(f"malformed RawEvent: {exc}") from exc
        observations = await self.ingest(raw)
        for obs in observations:
            obs.raw_evidence_ref = obs.raw_evidence_ref or f"lake://{self.input_topic}"
            await self.bus.publish(
                TOPICS.perception, obs.location.geohash, obs.model_dump(mode="json")
            )
        if observations:
            OBSERVATIONS_EMITTED.labels(agent=self.agent_id, modality=self.modality).inc(
                len(observations)
            )
            self.log.debug("emitted %d observations from %s", len(observations), raw.event_id)
