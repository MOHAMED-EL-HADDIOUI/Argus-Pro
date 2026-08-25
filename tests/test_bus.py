"""Bus fan-out + DLQ routing."""

from __future__ import annotations

import asyncio

import pytest

from argus.bus.base import publish_dlq
from argus.bus.factory import run_consumer
from argus.bus.topics import TOPICS


async def test_publish_reaches_all_subscribers(bus):
    got1, got2 = [], []
    async with asyncio.TaskGroup() as tg:

        async def consume(slot):
            async for msg in bus.subscribe([TOPICS.raw_seismic], "g"):
                slot.append(msg)
                break

        tg.create_task(consume(got1))
        tg.create_task(consume(got2))
        await asyncio.sleep(0.05)
        await bus.publish(TOPICS.raw_seismic, "k", {"a": 1})
    assert got1 and got2
    assert got1[0].value == {"a": 1}


async def test_late_subscriber_misses_earlier_publish(bus):
    # Published BEFORE anyone subscribes -> no queue existed yet; the memory
    # bus has no replay, so a later subscriber must not see it.
    await bus.publish(TOPICS.raw_news, "k", {"n": 1})
    got = []

    async def consume_once():
        async for msg in bus.subscribe([TOPICS.raw_news], "late-group"):
            got.append(msg)
            break

    task = asyncio.create_task(consume_once())
    await asyncio.sleep(0.05)
    assert not got, "late subscriber must not receive pre-subscription messages"
    await bus.publish(TOPICS.raw_news, "k2", {"n": 2})
    await asyncio.sleep(0.05)
    assert got and got[0].value == {"n": 2}
    task.cancel()
    assert bus.pending(TOPICS.raw_news) == 0


async def test_handler_failure_routes_to_dlq(bus):
    failures = []

    async def bad_handler(topic, value):
        failures.append(value)
        raise ValueError("malformed")

    stop = asyncio.Event()
    # The memory bus has no retention: the DLQ watcher must be subscribed
    # before the failing message is published (see late-subscriber test).
    dlq_seen = []

    async def watch_dlq():
        async for msg in bus.subscribe([TOPICS.dlq(TOPICS.raw_social)], "dlq-watch"):
            dlq_seen.append(msg)
            break

    watcher = asyncio.create_task(watch_dlq())
    task = asyncio.create_task(
        run_consumer(bus, [TOPICS.raw_social], "g", bad_handler, stop=stop)
    )
    await asyncio.sleep(0.05)
    await bus.publish(TOPICS.raw_social, "k", {"text": "x"})
    # give the consumer time to route to DLQ
    await asyncio.sleep(0.2)
    stop.set()
    await asyncio.sleep(0.1)
    task.cancel()
    watcher.cancel()
    assert failures  # handler was invoked
    assert dlq_seen, "message should have landed in DLQ"
    assert dlq_seen[0].value["original_topic"] == TOPICS.raw_social
    assert "malformed" in dlq_seen[0].value["error"]


async def test_publish_dlq_never_raises(bus):
    await publish_dlq(bus, TOPICS.raw_news, {"x": 1}, "boom")  # must not raise


async def test_closed_bus_rejects_publish(bus):
    await bus.close()
    with pytest.raises(RuntimeError):
        await bus.publish(TOPICS.raw_news, "k", {})
