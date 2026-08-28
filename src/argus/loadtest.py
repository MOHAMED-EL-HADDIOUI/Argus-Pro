"""Synthetic load test — the honest, measured throughput number.

Generates N events/sec of mixed-modality synthetic raw events, pushes them
through the real perception agents + verification mesh (direct path), and
reports measured events/sec, observations/sec, and latency percentiles.
No estimates: the report contains what actually happened on this machine.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from argus.config import Settings
from argus.ingestion.connectors.synthetic import SyntheticConnector
from argus.pipeline import Pipeline

logger = logging.getLogger(__name__)


@dataclass
class LoadTestReport:
    rate_eps: float
    duration_s: float
    events_sent: int = 0
    events_processed: int = 0
    observations: int = 0
    claims_created: int = 0
    claims_verified: int = 0
    wall_seconds: float = 0.0
    throughput_eps: float = 0.0
    latency_p50_ms: float = 0.0
    latency_p95_ms: float = 0.0
    latency_p99_ms: float = 0.0
    errors: int = 0
    meta: dict = field(default_factory=dict)

    def markdown(self) -> str:
        return (
            "# ARGUS load-test report\n\n"
            f"*Generated {datetime.now(UTC).isoformat(timespec='seconds')} — synthetic mixed-modality load "
            f"through the real agent + mesh code path.*\n\n"
            f"| Metric | Value |\n|---|---|\n"
            f"| Target rate | {self.rate_eps:,.0f} events/s |\n"
            f"| Duration | {self.duration_s:.0f} s |\n"
            f"| Events sent | {self.events_sent:,} |\n"
            f"| Events processed | {self.events_processed:,} |\n"
            f"| Observations emitted | {self.observations:,} |\n"
            f"| Claims created | {self.claims_created:,} |\n"
            f"| Claims verified | {self.claims_verified:,} |\n"
            f"| **Measured throughput** | **{self.throughput_eps:,.0f} events/s** |\n"
            f"| Latency p50 / p95 / p99 | {self.latency_p50_ms:.1f} / {self.latency_p95_ms:.1f} / {self.latency_p99_ms:.1f} ms |\n"
            f"| Errors | {self.errors} |\n\n"
            f"Hardware: {self.meta.get('platform', 'n/a')}\n"
        )


async def _pump_batches(
    pipeline: Pipeline,
    synth: SyntheticConnector,
    report: LoadTestReport,
    latencies: list[float],
    *,
    rate: float,
    duration: float,
    batch_size: int,
) -> None:
    """Generate and process batches at the target rate until the deadline."""
    start = time.monotonic()
    next_t = start
    while True:
        now = time.monotonic()
        if now - start >= duration:
            return
        n = min(batch_size, max(1, int(rate * (duration - (now - start)))))
        events = synth.make_batch(n)
        report.events_sent += len(events)
        t0 = time.perf_counter()
        for ev in events:
            try:
                report.observations += await pipeline._process_counted(ev)
                report.events_processed += 1
            except Exception:
                report.errors += 1
        latencies.append((time.perf_counter() - t0) / len(events) * 1000)
        # pace to the target rate
        next_t += len(events) / rate
        await asyncio_sleep_until(next_t)


async def _finalize_report(
    pipeline: Pipeline, report: LoadTestReport, latencies: list[float], wall_seconds: float
) -> None:
    report.wall_seconds = wall_seconds
    report.throughput_eps = report.events_processed / wall_seconds if wall_seconds else 0.0
    if latencies:
        latencies.sort()
        report.latency_p50_ms = _pct(latencies, 50)
        report.latency_p95_ms = _pct(latencies, 95)
        report.latency_p99_ms = _pct(latencies, 99)
    claims = await pipeline.repo.list_claims(limit=100000)
    report.claims_created = len(claims)
    report.claims_verified = sum(1 for c in claims if c.status.value == "verified")


async def run_loadtest(
    settings: Settings,
    *,
    rate: float = 500.0,
    duration: float = 30.0,
    batch_size: int = 50,
) -> LoadTestReport:
    report = LoadTestReport(rate_eps=rate, duration_s=duration)
    import platform

    report.meta["platform"] = (
        f"{platform.system()} {platform.release()}, py{platform.python_version()}"
    )
    pipeline = Pipeline(settings)
    await pipeline.setup()
    synth = SyntheticConnector(settings, pipeline.bus, pipeline.lake, rate=rate)
    latencies: list[float] = []
    try:
        start = time.monotonic()
        await _pump_batches(
            pipeline,
            synth,
            report,
            latencies,
            rate=rate,
            duration=duration,
            batch_size=batch_size,
        )
        await _finalize_report(pipeline, report, latencies, time.monotonic() - start)
    finally:
        await pipeline.close()
    return report


def _pct(sorted_vals: list[float], p: float) -> float:
    idx = min(len(sorted_vals) - 1, int(len(sorted_vals) * p / 100))
    return round(sorted_vals[idx], 2)


async def asyncio_sleep_until(deadline: float) -> None:
    delay = deadline - time.monotonic()
    if delay > 0:
        import asyncio

        await asyncio.sleep(delay)


def save_report(report: LoadTestReport, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "loadtest_report.json").write_text(
        json.dumps(asdict(report), indent=2), encoding="utf-8"
    )
    (out_dir / "loadtest_report.md").write_text(report.markdown(), encoding="utf-8")
    return out_dir / "loadtest_report.md"
