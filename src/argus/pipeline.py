"""Pipeline wiring — one object that owns every component and its tasks.

Two execution paths share the same components:
* live: connectors -> bus -> agent consumers -> mesh consumer (real streaming)
* replay/backtest: direct component calls (deterministic, no transport) —
  same agents, same mesh, no network (docs/evaluation.md).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING, Any

from argus.agents.perception import (
    NewsAgent,
    OfficialAgent,
    SatelliteAgent,
    SeismicAgent,
    SocialSignalAgent,
    WeatherAgent,
)
from argus.alerts.dispatch import AlertDispatcher
from argus.bus.base import EventBus
from argus.bus.factory import make_bus, run_consumer
from argus.bus.topics import TOPICS
from argus.config import Settings
from argus.domain.enums import Modality
from argus.domain.models import Observation, RawEvent
from argus.ingestion.base import BaseConnector
from argus.ingestion.connectors import build_connectors
from argus.lake.writer import ParquetLake
from argus.observability.metrics import TASK_RESTARTS
from argus.planning.planner import PlannerAgent
from argus.planning.simulation import SimulationAgent
from argus.store.db import Database
from argus.store.repo import Repository
from argus.verification.mesh import VerificationMesh

if TYPE_CHECKING:
    from argus.verification.trust import TrustScorer

logger = logging.getLogger(__name__)


class Pipeline:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.bus: EventBus = make_bus(self.settings)
        self.db = Database(self.settings)
        self.lake = ParquetLake(self.settings)
        self.agents = [
            SeismicAgent(self.settings, self.bus, self.lake),
            WeatherAgent(self.settings, self.bus, self.lake),
            SatelliteAgent(self.settings, self.bus, self.lake),
            SocialSignalAgent(self.settings, self.bus, self.lake),
            NewsAgent(self.settings, self.bus, self.lake),
            OfficialAgent(self.settings, self.bus, self.lake),
        ]
        self._repo: Repository | None = None
        self.mesh = VerificationMesh(self.settings, self.bus, self.repo)
        self.planner = PlannerAgent(self.settings)
        self.simulation = SimulationAgent()
        self.dispatcher = AlertDispatcher(self.settings, self.repo)
        self.connectors: list[BaseConnector] = []
        self._tasks: list[asyncio.Task] = []
        self.stop = asyncio.Event()

    @property
    def repo(self) -> Repository:
        """Shared repository (short-lived sessions per operation)."""
        if self._repo is None:
            self._repo = Repository(self.db.sessions)
        return self._repo

    @property
    def trust(self) -> TrustScorer:
        """Trust scorer facade (owned by the mesh) for read-only weight lookups."""
        return self.mesh.trust

    async def setup(self) -> None:
        await self.db.init()
        if hasattr(self.bus, "start"):
            await self.bus.start()  # type: ignore[attr-defined]
        self.connectors = build_connectors(self.settings, self.bus, self.lake)

    async def close(self) -> None:
        self.stop.set()
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self.bus.close()
        await self.db.close()

    # -- live mode ---------------------------------------------------------
    async def run_live(self) -> None:
        """Full streaming stack until cancelled. Every long-running task is
        supervised: an unexpected crash is logged, metered, and restarted
        with backoff instead of silently halving the pipeline."""
        await self.setup()
        loop = asyncio.get_running_loop()

        def spawn(name: str, factory: Callable[[], Coroutine[Any, Any, None]]) -> None:
            self._tasks.append(loop.create_task(self._supervise(name, factory), name=name))

        for connector in self.connectors:
            spawn(f"connector-{connector.source}", partial(connector.run, self.stop))
        for agent in self.agents:
            spawn(f"agent-{agent.agent_id}", partial(agent.run, self.stop))
        spawn("mesh", self._run_mesh)
        spawn("alerts", self._run_alerts)
        spawn("maintenance", self._maintenance_loop)
        logger.info(
            "pipeline live: %d connectors, %d agents", len(self.connectors), len(self.agents)
        )
        await asyncio.Event().wait()  # run until cancelled

    async def _supervise(self, name: str, factory: Callable[[], Coroutine[Any, Any, None]]) -> None:
        backoff = 1.0
        while not self.stop.is_set():
            try:
                await factory()
                return  # clean exit (stop event or consumer shutdown)
            except asyncio.CancelledError:
                raise
            except Exception:
                if self.stop.is_set():
                    return
                TASK_RESTARTS.labels(task=name).inc()
                logger.exception("task '%s' crashed; restarting in %.0fs", name, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2.0, 60.0)

    async def _run_mesh(self) -> None:
        async def handler(topic: str, value: dict) -> None:
            obs = Observation.model_validate(value)
            await self.mesh.on_observation(obs)

        await run_consumer(
            self.bus,
            [TOPICS.perception],
            f"{self.settings.bus.consumer_group}-mesh",
            handler,
            stop=self.stop,
        )

    async def _run_alerts(self) -> None:
        """Consume claim status transitions: enrich verified claims with a
        spread simulation and dispatch alerts exactly once per transition."""

        async def handler(topic: str, value: dict) -> None:
            from argus.domain.models import Claim

            if not value.get("transition", True):
                return  # intermediate corroboration refresh, not a decision
            claim = Claim.model_validate(value)
            if topic == TOPICS.claims_verified and claim.simulation is None:
                claim.simulation = self.simulation.project(claim)
                await self.mesh.repo.upsert_claim(claim)
            await self.dispatcher.dispatch_claim(claim, topic.split(".")[-1])

        await run_consumer(
            self.bus,
            [TOPICS.claims_verified, TOPICS.claims_escalated],
            f"{self.settings.bus.consumer_group}-alerts",
            handler,
            stop=self.stop,
        )

    async def _maintenance_loop(self) -> None:
        while not self.stop.is_set():
            try:
                expired = await self.mesh.expire_stale()
                if expired:
                    logger.info("expired %d stale pending claims", expired)
                await self.planner.plan_and_attach(self.mesh.repo, self.bus)
            except Exception:  # noqa: BLE001 - maintenance must never kill the loop
                logger.exception("maintenance iteration failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.stop.wait(), timeout=60.0)

    # -- direct path (replay / backtest / loadtest) -------------------------
    def agent_for(self, modality: Modality):
        return next(a for a in self.agents if a.modality == modality.value)

    async def process_raw(self, raw: RawEvent) -> list[Observation]:
        """RawEvent -> observations -> mesh, bypassing transport. Deterministic."""
        agent = self.agent_for(raw.modality)
        observations = await agent.ingest(raw)
        for obs in observations:
            await self.mesh.on_observation(obs)
        return observations

    async def process_batch(self, events: list[RawEvent]) -> int:
        count = 0
        for ev in sorted(events, key=lambda e: e.occurred_at):
            count += await self._process_counted(ev)
        return count

    async def _process_counted(self, ev: RawEvent) -> int:
        agent = self.agent_for(ev.modality)
        observations = await agent.ingest(ev)
        for obs in observations:
            await self.mesh.on_observation(obs)
        return len(observations)


def utcnow() -> datetime:
    return datetime.now(UTC)
