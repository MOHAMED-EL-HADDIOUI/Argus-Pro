"""Event bus abstraction.

``EventBus`` is the single seam between the streaming layer and everything
else: connectors publish, agents/mesh consume. Two implementations:

* :class:`argus.bus.memory.InMemoryEventBus` — asyncio queues, zero deps,
  the default for dev/demo/tests and the backtest replay path.
* :class:`argus.bus.kafka.KafkaEventBus` — aiokafka against Redpanda/Kafka,
  selected via ``ARGUS_BUS_BACKEND=kafka``.

Both fan out per consumer group so multiple services can share a bus.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from argus.bus.topics import TOPICS

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class Message:
    topic: str
    key: str
    value: dict[str, Any]
    ts: datetime = field(default_factory=lambda: datetime.now(UTC))


class EventBus(Protocol):
    async def publish(self, topic: str, key: str, value: dict[str, Any]) -> None: ...
    def subscribe(self, topics: list[str], group: str) -> AsyncIterator[Message]: ...
    async def close(self) -> None: ...


def encode_message(msg: Message) -> bytes:
    return json.dumps(
        {"topic": msg.topic, "key": msg.key, "value": msg.value, "ts": msg.ts.isoformat()},
        default=str,
    ).encode()


def decode_message(raw: bytes) -> Message:
    data = json.loads(raw)
    return Message(topic=data["topic"], key=data["key"], value=data["value"], ts=data["ts"])


async def publish_dlq(bus: EventBus, topic: str, payload: Any, error: str) -> None:
    """Route an unprocessable message to the topic's DLQ. Never raises."""
    try:
        await bus.publish(
            TOPICS.dlq(topic),
            "dlq",
            {"original_topic": topic, "error": error, "payload": payload},
        )
    except Exception:  # pragma: no cover - last-resort guard
        logger.exception("failed to publish to DLQ for %s", topic)
