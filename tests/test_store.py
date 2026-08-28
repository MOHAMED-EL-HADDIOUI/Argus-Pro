"""Repository layer: full-fidelity claim roundtrip, filters, trust, traces, runs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from argus.domain.enums import ClaimStatus, ClaimType, Modality, Specificity
from argus.domain.models import (
    Claim,
    CriticFlag,
    HumanReview,
    Location,
    ObservationRef,
    PlanItem,
)
from argus.store.db import Database
from argus.store.models import PipelineRunRow
from argus.store.repo import Repository

T0 = datetime(2023, 9, 8, 22, 11, tzinfo=UTC)


def ref(mod: str, oid: str, sev: float = 0.8) -> ObservationRef:
    return ObservationRef(
        observation_id=oid,
        agent_id=f"{mod}-agent",
        modality=Modality(mod),
        confidence=0.85,
        timestamp=T0,
        summary=f"{mod} says so",
        specificity=Specificity.EYE_WITNESS,
        severity=sev,
        source_url="https://t.example/x",
    )


def full_claim(claim_id: str = "c" * 16, claim_type: str = "flood") -> Claim:
    c = Claim(
        claim_id=claim_id,
        claim_type=ClaimType(claim_type),
        location=Location(lat=31.06, lon=-8.42),
        first_seen=T0,
        verification_score=0.82,
        penalized_score=0.71,
        verified_at=T0 + timedelta(minutes=5),
        status=ClaimStatus.VERIFIED,
        simulation={"burned": ["k123"], "hours": 6},
        alerts_sent=["1@1694220600"],
        human_review=HumanReview(reviewer="ana", decision="confirm", note="ok", reviewed_at=T0),
        critic_flags=[CriticFlag(type="low_specificity", detail="vague", penalty=0.9)],
        plan=[
            PlanItem(
                rank=1,
                claim_id=claim_id,
                claim_type=ClaimType.FLOOD,
                priority_score=0.9,
                rationale="top",
            )
        ],
    )
    c.merge_observation(ref("seismic", "o-1"))
    c.merge_observation(ref("news", "o-2", sev=0.6))
    return c


@pytest.fixture
async def repo(settings):
    db = Database(settings)
    await db.init()
    yield Repository(db.sessions)
    await db.close()


async def test_full_field_roundtrip(repo):
    await repo.upsert_claim(full_claim())
    got = await repo.get_claim("c" * 16)
    assert got is not None
    assert got.status is ClaimStatus.VERIFIED
    assert got.penalized_score == 0.71 and got.effective_score() == 0.71
    assert got.verified_at == T0 + timedelta(minutes=5)
    assert got.modalities == {Modality.SEISMIC, Modality.NEWS}
    assert [r.observation_id for r in got.supporting_observations] == ["o-1", "o-2"]
    assert got.supporting_observations[0].timestamp.tzinfo is not None  # ISO -> UTC normalised
    assert got.critic_flags[0].type == "low_specificity" and got.critic_flags[0].penalty == 0.9
    assert got.human_review.reviewer == "ana"
    assert got.plan[0].rationale == "top"
    assert got.simulation == {"burned": ["k123"], "hours": 6}
    assert got.alerts_sent == ["1@1694220600"]


async def test_upsert_merges_state_changes(repo):
    c = full_claim()
    await repo.upsert_claim(c)
    c.status = ClaimStatus.REJECTED
    c.human_review = HumanReview(reviewer="bo", decision="reject")
    await repo.upsert_claim(c)
    got = await repo.get_claim(c.claim_id)
    assert got.status is ClaimStatus.REJECTED
    assert got.human_review.decision == "reject"


async def test_get_missing_claim_returns_none(repo):
    assert await repo.get_claim("nope") is None


async def seed_two(repo):
    a = full_claim("a" * 16)
    b = full_claim("b" * 16, claim_type="earthquake")
    b.status = ClaimStatus.PENDING
    b.verified_at = None
    b.penalized_score = None
    b.location = Location(lat=48.85, lon=2.35)
    await repo.upsert_claim(a)
    await repo.upsert_claim(b)
    return a, b


async def test_list_claims_status_and_type_filters(repo):
    a, b = await seed_two(repo)
    pending = await repo.list_claims(status="pending")
    assert [c.claim_id for c in pending] == [b.claim_id]
    quakes = await repo.list_claims(claim_type="earthquake")
    assert [c.claim_id for c in quakes] == [b.claim_id]
    everything = await repo.list_claims(limit=10)
    assert len(everything) == 2


async def test_list_claims_bbox_and_since(repo):
    a, b = await seed_two(repo)
    france = await repo.list_claims(bbox=(40.0, 55.0, -5.0, 10.0))
    assert [c.claim_id for c in france] == [b.claim_id]
    fresh = await repo.list_claims(since=datetime.now(UTC) - timedelta(seconds=5))
    assert len(fresh) >= 1  # both were just written


async def test_claims_nearby_matches_radius_and_statuses(repo):
    a, b = await seed_two(repo)
    hits = await repo.claims_nearby(
        "flood",
        a.location,
        radius_km=50,
        window=timedelta(hours=1),
        statuses=["verified", "pending"],
        exclude=a.claim_id,
    )
    assert hits == []  # only neighbour is an earthquake in another country
    quake = await repo.claims_nearby(
        None,
        Location(lat=48.9, lon=2.4),
        radius_km=50,
        window=timedelta(hours=1),
        statuses=["pending"],
    )
    assert [c.claim_id for c in quake] == [b.claim_id]
    far = await repo.claims_nearby(
        None,
        Location(lat=40.0, lon=2.0),
        radius_km=50,
        window=timedelta(hours=1),
        statuses=["pending"],
    )
    assert far == []  # ~950 km south of both claims


async def test_claim_counts(repo):
    await seed_two(repo)
    counts = await repo.claim_counts()
    assert counts["verified"] == 1 and counts["pending"] == 1


async def test_trust_default_set_and_updates(repo):
    assert await repo.get_trust("seismic-agent", "earthquake", default=0.65) == 0.65
    await repo.set_trust("seismic-agent", "earthquake", 0.9, outcome=1.0)
    await repo.set_trust("seismic-agent", "earthquake", 0.8, outcome=0.0)
    rows = await repo.all_trust()
    assert len(rows) == 1
    row = rows[0]
    assert row.weight == 0.8 and row.updates == 2 and row.last_outcome == 0.0
    assert await repo.get_trust("seismic-agent", "earthquake") == 0.8


async def test_webhook_registration_roundtrip(repo):
    wid = await repo.add_webhook(
        url="https://h/x", channel="ops", regions=["ev"], claim_types=["flood"], min_severity=0.5
    )
    assert isinstance(wid, int)
    hooks = await repo.active_webhooks()
    assert len(hooks) == 1 and hooks[0].url == "https://h/x" and hooks[0].active is True


async def test_trace_append_and_fetch_ordered(repo):
    await repo.append_trace("mesh", "score", {"v": 1}, claim_id="c1")
    await repo.append_trace("critic", "evaluate", {"v": 2}, claim_id="c1")
    await repo.append_trace("planner", "plan", {"v": 3})  # no claim id
    spans = await repo.traces_for_claim("c1")
    assert [s.agent_id for s in spans] == ["mesh", "critic"]
    assert spans[0].detail == {"v": 1}


async def test_run_lifecycle(repo):
    run_id = await repo.start_run("backtest", {"dataset": "al_haouz"})
    assert isinstance(run_id, int)
    await repo.finish_run(run_id, {"events": 42})
    async with repo._s() as s:
        row = (
            await s.execute(select(PipelineRunRow).where(PipelineRunRow.id == run_id))
        ).scalar_one()
    assert row.meta == {"events": 42} and row.finished_at is not None
