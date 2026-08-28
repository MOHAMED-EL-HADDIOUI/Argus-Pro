"""Kafka-API event bus (targets Redpanda) via aiokafka.

Selected with ``ARGUS_BUS_BACKEND=kafka``. Requires the ``kafka`` extra.
Consumer groups give real at-least-once semantics with partition keys =
geohash so related claims land on the same consumer (verification locality).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

from argus.bus.base import Message

logger = logging.getLogger(__name__)


class KafkaEventBus:
    def __init__(
        self,
        bootstrap: str,
        group: str = "argus",
        producer: Any | None = None,
        consumer_cls: Any | None = None,
    ) -> None:
        if producer is None or consumer_cls is None:
            try:
                from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
            except ImportError as exc:  # pragma: no cover
                raise ImportError(
                    "ARGUS_BUS_BACKEND=kafka requires the kafka extra: pip install 'argus[kafka]'"
                ) from exc
            producer = producer or AIOKafkaProducer(bootstrap_servers=bootstrap, linger_ms=5)
            consumer_cls = consumer_cls or AIOKafkaConsumer
        self._producer = producer
        self._consumer_cls = consumer_cls  # injectable for offline tests
        self._bootstrap = bootstrap
        self._group = group
        self._consumers: list[Any] = []

    async def start(self) -> None:
        await self._producer.start()

    async def publish(self, topic: str, key: str, value: dict) -> None:
        await self._producer.send_and_wait(topic, key=key.encode(), value=encode_message_pub(value))

    def subscribe(self, topics: list[str], group: str | None = None) -> AsyncIterator[Message]:
        group = group or self._group

        async def _stream() -> AsyncIterator[Message]:
            consumer = self._consumer_cls(
                *topics,
                bootstrap_servers=self._bootstrap,
                group_id=group,
                enable_auto_commit=True,
            )
            self._consumers.append(consumer)
            await consumer.start()
            try:
                async for record in consumer:
                    yield Message(
                        topic=record.topic,
                        key=(record.key or b"").decode(),
                        value=decode_value(record.value),
                    )
            finally:
                await consumer.stop()

        return _stream()

    async def close(self) -> None:
        for c in self._consumers:
            try:
                await c.stop()
            except Exception:  # pragma: no cover
                logger.exception("consumer stop failed")
        try:
            await self._producer.stop()
        except Exception:  # pragma: no cover
            logger.exception("producer stop failed")


def encode_message_pub(value: dict) -> bytes:
    import json

    return json.dumps(value, default=str).encode()


def decode_value(raw: bytes) -> dict:
    import json

    return json.loads(raw)
