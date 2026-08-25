"""Bus construction from settings + a DLQ-safe consumer runner."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from argus.bus.base import EventBus, publish_dlq
from argus.bus.memory import InMemoryEventBus
from argus.bus.topics import TOPICS
from argus.config import Settings
from argus.observability.metrics import BUS_CONSUMED, DLQ_MESSAGES

logger = logging.getLogger(__name__)


def make_bus(settings: Settings) -> EventBus:
    if settings.bus.backend == "kafka":
        from argus.bus.kafka import KafkaEventBus

        return KafkaEventBus(settings.bus.kafka_bootstrap, settings.bus.consumer_group)
    return InMemoryEventBus()


Handler = Callable[[str, dict[str, Any]], Awaitable[None]]
"""async handler(topic, value); raise to route the message to the DLQ."""


async def _handle_or_dlq(bus: EventBus, msg, handler: Handler) -> None:
    """Run the handler; on failure route the message to the topic's DLQ."""
    try:
        await handler(msg.topic, msg.value)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("handler failed on %s: %s -> DLQ", msg.topic, exc)
        DLQ_MESSAGES.labels(topic=msg.topic).inc()
        await publish_dlq(bus, msg.topic, msg.value, str(exc))


async def run_consumer(
    bus: EventBus,
    topics: list[str],
    group: str,
    handler: Handler,
    *,
    stop: asyncio.Event | None = None,
) -> None:
    """Consume ``topics`` calling ``handler`` per message.

    Malformed/handler-failing messages go to the topic's DLQ — never dropped,
    never crashing the consumer loop. Cancellation or ``stop`` ends the loop.
    """
    stream = bus.subscribe(topics, group)
    task = asyncio.current_task()
    assert task is not None
    stop_wait = asyncio.create_task(stop.wait()) if stop else None

    async for msg in stream:
        BUS_CONSUMED.labels(topic=msg.topic).inc()
        await _handle_or_dlq(bus, msg, handler)
        if stop_wait and stop_wait.done():
            return


def all_raw_topics() -> list[str]:
    return [
        TOPICS.raw_seismic,
        TOPICS.raw_weather,
        TOPICS.raw_social,
        TOPICS.raw_satellite,
        TOPICS.raw_news,
        TOPICS.raw_official,
    ]
