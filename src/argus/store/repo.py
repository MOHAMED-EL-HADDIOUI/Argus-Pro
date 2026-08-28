"""Repository layer — the only place that talks SQL.

Bound to the Database's session factory; every method opens a short-lived
session so long-running services never hold a connection across awaits.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from argus.domain.enums import ClaimStatus, ClaimType
from argus.domain.geohash import haversine_km
from argus.domain.models import Claim, CriticFlag, HumanReview, Location, Observation, PlanItem
from argus.store.db import as_utc
from argus.store.models import (
    AlertLogRow,
    ClaimRow,
    ObservationRow,
    PipelineRunRow,
    TraceSpanRow,
    TrustScoreRow,
    WebhookRow,
)

logger = logging.getLogger(__name__)


def _claim_to_row(c: Claim) -> ClaimRow:
    return ClaimRow(
        claim_id=c.claim_id,
        claim_type=c.claim_type.value,
        lat=c.location.lat,
        lon=c.location.lon,
        geohash=c.location.geohash,
        first_seen=c.first_seen,
        last_updated=c.last_updated,
        status=c.status.value,
        verification_score=c.verification_score,
        penalized_score=c.penalized_score,
        verified_at=c.verified_at,
        modalities=sorted(m.value for m in c.modalities),
        supporting_observations=[r.model_dump(mode="json") for r in c.supporting_observations],
        critic_flags=[f.model_dump(mode="json") for f in c.critic_flags],
        human_review=c.human_review.model_dump(mode="json") if c.human_review else None,
        plan=[p.model_dump(mode="json") for p in c.plan],
        simulation=c.simulation,
        alerts_sent=c.alerts_sent,
    )


def _observation_refs(stored: list | None) -> list:
    """JSON blobs -> ObservationRef list, normalising ISO timestamps to UTC."""
    from argus.domain.models import ObservationRef

    refs = []
    for d in stored or []:
        d = dict(d)
        if isinstance(d.get("timestamp"), str):
            d["timestamp"] = as_utc(datetime.fromisoformat(d["timestamp"]))
        refs.append(ObservationRef(**d))
    return refs


def _list_models(stored: list | None, cls) -> list:
    """JSON blob lists -> typed model lists, tolerating NULL columns."""
    return [cls(**d) for d in (stored or [])]


def _maybe_model(blob: dict | None, cls):
    return cls(**blob) if blob else None


def _claim_relations(r: ClaimRow) -> dict:
    """Variable-type fields that need per-row normalisation."""
    return {
        "verified_at": as_utc(r.verified_at) if r.verified_at else None,
        "modalities": set(r.modalities or []),
        "supporting_observations": _observation_refs(r.supporting_observations),
        "critic_flags": _list_models(r.critic_flags, CriticFlag),
        "human_review": _maybe_model(r.human_review, HumanReview),
        "plan": _list_models(r.plan, PlanItem),
        "alerts_sent": r.alerts_sent or [],
    }


def _row_to_claim(r: ClaimRow) -> Claim:
    return Claim(
        claim_id=r.claim_id,
        claim_type=ClaimType(r.claim_type),
        location=Location(lat=r.lat, lon=r.lon, geohash=r.geohash),
        first_seen=as_utc(r.first_seen),
        last_updated=as_utc(r.last_updated),
        status=ClaimStatus(r.status),
        verification_score=r.verification_score,
        penalized_score=r.penalized_score,
        simulation=r.simulation,
        **_claim_relations(r),
    )


class Repository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions

    @asynccontextmanager
    async def _s(self):
        async with self.sessions() as session:
            yield session

    # -- claims ----------------------------------------------------------
    async def upsert_claim(self, claim: Claim) -> None:
        async with self._s() as s:
            await s.merge(_claim_to_row(claim))
            await s.commit()

    async def get_claim(self, claim_id: str) -> Claim | None:
        async with self._s() as s:
            row = await s.get(ClaimRow, claim_id)
            return _row_to_claim(row) if row else None

    async def list_claims(
        self,
        *,
        status: str | None = None,
        claim_type: str | None = None,
        bbox: tuple[float, float, float, float] | None = None,
        since: datetime | None = None,
        limit: int = 200,
    ) -> list[Claim]:
        async with self._s() as s:
            q = select(ClaimRow).order_by(ClaimRow.last_updated.desc()).limit(limit)
            if status:
                q = q.where(ClaimRow.status == status)
            if claim_type:
                q = q.where(ClaimRow.claim_type == claim_type)
            if since:
                q = q.where(ClaimRow.last_updated >= since)
            if bbox:
                lat_min, lat_max, lon_min, lon_max = bbox
                q = q.where(
                    ClaimRow.lat >= lat_min,
                    ClaimRow.lat <= lat_max,
                    ClaimRow.lon >= lon_min,
                    ClaimRow.lon <= lon_max,
                )
            rows = (await s.execute(q)).scalars().all()
            return [_row_to_claim(r) for r in rows]

    async def claims_nearby(
        self,
        claim_type: str | None,
        center: Location,
        radius_km: float,
        window: timedelta,
        statuses: Sequence[str],
        exclude: str | None = None,
    ) -> list[Claim]:
        """Claims of a type within radius_km of center, updated inside window.

        Bounding-box SQL prefilter, then exact haversine in Python. Replaces
        the old exact-geohash window query: sources describing the same event
        routinely land in adjacent geohash cells or the next time bucket.
        """
        cutoff = datetime.now(UTC) - window
        lat_pad = radius_km / 111.0
        lon_pad = radius_km / max(1.0, 111.0 * math.cos(math.radians(center.lat)))
        async with self._s() as s:
            q = (
                select(ClaimRow)
                .where(ClaimRow.last_updated >= cutoff)
                .where(ClaimRow.status.in_(list(statuses)))
                .where(
                    ClaimRow.lat >= center.lat - lat_pad,
                    ClaimRow.lat <= center.lat + lat_pad,
                    ClaimRow.lon >= center.lon - lon_pad,
                    ClaimRow.lon <= center.lon + lon_pad,
                )
                .order_by(ClaimRow.last_updated.desc())
                .limit(50)
            )
            if claim_type:
                q = q.where(ClaimRow.claim_type == claim_type)
            rows = (await s.execute(q)).scalars().all()
            return [
                _row_to_claim(r)
                for r in rows
                if r.claim_id != exclude
                and haversine_km(center.lat, center.lon, r.lat, r.lon) <= radius_km
            ]

    async def claim_counts(self) -> dict[str, int]:
        async with self._s() as s:
            q = select(ClaimRow.status, func.count()).group_by(ClaimRow.status)
            return {status: n for status, n in (await s.execute(q)).all()}

    # -- observations ----------------------------------------------------
    async def add_observation(self, obs: Observation, claim_id: str | None) -> None:
        async with self._s() as s:
            s.add(
                ObservationRow(
                    observation_id=obs.observation_id,
                    claim_id=claim_id,
                    agent_id=obs.agent_id,
                    modality=obs.modality.value,
                    claim_type=obs.claim_type.value,
                    lat=obs.location.lat,
                    lon=obs.location.lon,
                    geohash=obs.location.geohash,
                    timestamp=obs.timestamp,
                    confidence=obs.confidence,
                    severity=obs.severity,
                    specificity=obs.specificity.value,
                    summary=obs.summary,
                    raw_evidence_ref=obs.raw_evidence_ref,
                    source_url=obs.source_url,
                    source_event_id=obs.source_event_id,
                    extras=obs.extras,
                )
            )
            await s.commit()

    # -- trust -----------------------------------------------------------
    async def get_trust(self, agent_id: str, claim_type: str, default: float = 0.5) -> float:
        async with self._s() as s:
            row = await s.get(TrustScoreRow, (agent_id, claim_type))
            return row.weight if row else default

    async def all_trust(self) -> list[TrustScoreRow]:
        async with self._s() as s:
            return list((await s.execute(select(TrustScoreRow))).scalars().all())

    async def set_trust(
        self, agent_id: str, claim_type: str, weight: float, outcome: float | None
    ) -> None:
        async with self._s() as s:
            row = await s.get(TrustScoreRow, (agent_id, claim_type))
            if row is None:
                row = TrustScoreRow(agent_id=agent_id, claim_type=claim_type)
                s.add(row)
            row.weight = weight
            row.updates = (row.updates or 0) + 1
            row.last_outcome = outcome
            row.updated_at = datetime.now(UTC)
            await s.commit()

    # -- webhooks / alerts ------------------------------------------------
    async def add_webhook(
        self,
        url: str,
        channel: str,
        regions: list[str],
        claim_types: list[str],
        min_severity: float,
    ) -> int:
        async with self._s() as s:
            row = WebhookRow(
                url=url,
                channel=channel,
                regions=regions,
                claim_types=claim_types,
                min_severity=min_severity,
                active=True,
                created_at=datetime.now(UTC),
            )
            s.add(row)
            await s.commit()
            return int(row.id)

    async def active_webhooks(self) -> list[WebhookRow]:
        async with self._s() as s:
            q = select(WebhookRow).where(WebhookRow.active.is_(True))
            return list((await s.execute(q)).scalars().all())

    async def log_alert(
        self, claim_id: str, channel: str, target: str, payload: dict, ok: bool, error: str = ""
    ) -> None:
        async with self._s() as s:
            s.add(
                AlertLogRow(
                    claim_id=claim_id,
                    channel=channel,
                    target=target,
                    payload=payload,
                    ok=ok,
                    error=error,
                    sent_at=datetime.now(UTC),
                )
            )
            await s.commit()

    # -- traces -----------------------------------------------------------
    async def append_trace(
        self, agent_id: str, stage: str, detail: dict, claim_id: str | None = None
    ) -> None:
        async with self._s() as s:
            s.add(
                TraceSpanRow(
                    claim_id=claim_id,
                    agent_id=agent_id,
                    stage=stage,
                    detail=detail,
                    ts=datetime.now(UTC),
                )
            )
            await s.commit()

    async def traces_for_claim(self, claim_id: str) -> list[TraceSpanRow]:
        async with self._s() as s:
            q = (
                select(TraceSpanRow)
                .where(TraceSpanRow.claim_id == claim_id)
                .order_by(TraceSpanRow.ts)
            )
            return list((await s.execute(q)).scalars().all())

    # -- runs -------------------------------------------------------------
    async def start_run(self, kind: str, meta: dict) -> int:
        async with self._s() as s:
            row = PipelineRunRow(kind=kind, started_at=datetime.now(UTC), meta=meta)
            s.add(row)
            await s.commit()
            return int(row.id)

    async def finish_run(self, run_id: int, meta: dict) -> None:
        async with self._s() as s:
            row = await s.get(PipelineRunRow, run_id)
            if row:
                row.finished_at = datetime.now(UTC)
                row.meta = meta
                await s.commit()
