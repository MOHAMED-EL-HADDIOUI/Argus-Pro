"""Live-path integration: connectors -> bus -> agent consumers -> mesh.

The direct path (pipeline._process_counted) is what demo/replay/backtest use.
This module exercises the real streaming topology instead — connectors,
specialist agents and the mesh all run as bus consumers exactly as
`argus serve` runs them, fully offline via the synthetic scenario.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from tests.conftest import make_obs

from argus.bus.topics import TOPICS
from argus.ingestion.connectors.synthetic import SyntheticConnector
from argus.pipeline import Pipeline


async def _drain(pipeline: Pipeline, seconds: float):
    """Run the live task topology for a bounded time, then shut down."""
    loop = asyncio.get_running_loop()
    tasks = [
        loop.create_task(c.run(pipeline.stop), name=f"connector-{c.source}")
        for c in pipeline.connectors
    ]
    tasks += [
        loop.create_task(a.run(pipeline.stop), name=f"agent-{a.agent_id}") for a in pipeline.agents
    ]
    tasks.append(loop.create_task(pipeline._run_mesh(), name="mesh"))
    deadline = loop.time() + seconds
    try:
        while loop.time() < deadline:
            yield pipeline
            await asyncio.sleep(0.5)
    finally:
        pipeline.stop.set()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")
async def test_streaming_path_verifies_multimodality_claim(settings, tmp_path):
    pipeline = Pipeline(settings)
    await pipeline.setup()
    # The synthetic scenario is the offline stand-in for the real feeds.
    pipeline.connectors.append(SyntheticConnector(settings, pipeline.bus, pipeline.lake))

    verified: dict | None = None
    async for _pipe in _drain(pipeline, seconds=20.0):
        claims = await pipeline.repo.list_claims(limit=100)
        for c in claims:
            if c.status.value == "verified" and len(c.modalities) >= 2:
                verified = {"id": c.claim_id, "modalities": sorted(c.modalities)}
                break
        if verified:
            break

    assert verified, "streaming path produced no multi-modality verified claim"
    assert len(verified["modalities"]) >= 2  # consensus requires independent modalities


async def test_verified_transition_publishes_once(pipeline):
    """Corroboration refreshes a claim repeatedly; the VERIFIED transition —
    trust outcome, status metric, alert trigger — must fire exactly once."""
    seen: list = []

    async def watch():
        async for msg in pipeline.bus.subscribe([TOPICS.claims_verified], "watch"):
            seen.append(msg)

    watcher = asyncio.create_task(watch())
    await asyncio.sleep(0.05)
    t0 = datetime.now(UTC)
    await pipeline.mesh.on_observation(
        make_obs("SeismicAgent-v1", "seismic", "earthquake", confidence=0.9, at=t0)
    )
    claim = await pipeline.mesh.on_observation(
        make_obs("NewsAgent-v1", "news", "earthquake", confidence=0.85, at=t0)
    )
    # further corroboration of the already-verified claim
    await pipeline.mesh.on_observation(
        make_obs("OfficialAgent-v1", "official", "earthquake", confidence=0.85, at=t0)
    )
    await asyncio.sleep(0.1)
    watcher.cancel()

    mine = [m for m in seen if m.value.get("claim_id") == claim.claim_id]
    transitions = [m for m in mine if m.value.get("transition")]
    assert len(transitions) == 1, (
        f"expected exactly one VERIFIED transition, got {len(transitions)}"
    )
