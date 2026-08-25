"""Debug: reproduce the test_bus fan-out scenario outside pytest.

faulthandler dumps all stacks after 10s so a hang shows exactly where.
"""

import asyncio
import faulthandler
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

faulthandler.dump_traceback_later(10, exit=True)

from argus.bus.memory import InMemoryEventBus  # noqa: E402
from argus.bus.topics import TOPICS  # noqa: E402


async def main() -> None:
    bus = InMemoryEventBus()
    got1: list = []
    got2: list = []

    async def consume(slot: list) -> None:
        async for msg in bus.subscribe([TOPICS.raw_seismic], "g"):
            slot.append(msg)
            break

    async with asyncio.TaskGroup() as tg:
        tg.create_task(consume(got1))
        tg.create_task(consume(got2))
        await asyncio.sleep(0.05)
        await bus.publish(TOPICS.raw_seismic, "k", {"a": 1})
    print("OK", got1, got2)


asyncio.run(main())
