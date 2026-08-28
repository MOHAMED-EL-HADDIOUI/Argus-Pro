"""Time-shifted replay: archived raw events -> pipeline -> claims.

Events are shifted so the dataset's t0 becomes "now", preserving inter-event
timing exactly — agents behave as they would live (docs/evaluation.md §3).
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from argus.config import Settings
from argus.domain.ids import CLAIM_TIME_BUCKET
from argus.domain.models import RawEvent
from argus.pipeline import Pipeline

logger = logging.getLogger(__name__)


@dataclass
class ReplayResult:
    events_total: int = 0
    observations: int = 0
    claims: dict = field(default_factory=dict)  # claim_id -> status
    wall_seconds: float = 0.0
    shift_seconds: float = 0.0  # applied t0->now offset; scorers must shift GT too

    @property
    def verified(self) -> list[str]:
        return [cid for cid, s in self.claims.items() if s == "verified"]


def load_dataset_events(dataset_dir: Path) -> list[RawEvent]:
    path = dataset_dir / "raw_events.jsonl"
    events: list[RawEvent] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            events.append(RawEvent.model_validate(json.loads(line)))
    events.sort(key=lambda e: e.occurred_at)
    return events


def _replay_shift(t0: datetime, *, shift_to_now: bool) -> timedelta:
    """t0->now offset, quantized down to a claim-time-bucket multiple.

    Shifted timestamps then keep the bucket phase they had in the dataset, so
    claim merging is identical on every run regardless of wall-clock
    (deterministic eval — docs/evaluation.md §5).
    """
    if not shift_to_now:
        return timedelta(0)
    bucket_s = int(CLAIM_TIME_BUCKET.total_seconds())
    shift = datetime.now(UTC) - t0
    return timedelta(seconds=int(shift.total_seconds()) // bucket_s * bucket_s)


async def run_replay(
    dataset_dir: Path,
    settings: Settings,
    *,
    speed: float = 0.0,
    shift_to_now: bool = True,
) -> ReplayResult:
    """Replay a dataset through the full perception + verification stack.

    ``speed`` > 0 inserts real-time pacing (dataset seconds per wall second
    = 1/speed); 0 = as fast as possible (default for backtests).
    """
    pipeline = Pipeline(settings)
    await pipeline.setup()
    result = ReplayResult()
    run_id = await pipeline.repo.start_run(
        "backtest", {"dataset": str(dataset_dir), "speed": speed}
    )
    try:
        events = load_dataset_events(dataset_dir)
        result.events_total = len(events)
        t0 = events[0].occurred_at if events else datetime.now(UTC)
        shift = _replay_shift(t0, shift_to_now=shift_to_now)
        result.shift_seconds = shift.total_seconds()
        wall_start = datetime.now(UTC).timestamp()
        for ev in events:
            if shift_to_now:
                ev.occurred_at = ev.occurred_at + shift
            if speed > 0:
                await asyncio.sleep(
                    max(0.0, (ev.occurred_at.timestamp() - datetime.now(UTC).timestamp()))
                )
            result.observations += await pipeline._process_counted(ev)
        result.wall_seconds = datetime.now(UTC).timestamp() - wall_start

        claims = await pipeline.repo.list_claims(limit=1000)
        result.claims = {c.claim_id: c.status.value for c in claims}
        await pipeline.repo.finish_run(
            run_id, {"events": result.events_total, "claims": len(result.claims)}
        )
    finally:
        await pipeline.close()
    return result
