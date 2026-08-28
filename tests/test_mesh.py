"""Mesh integration: claim merging, multi-modality verification, review, expiry."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tests.conftest import make_obs

from argus.domain.enums import ClaimStatus
from argus.domain.ids import claim_id


async def test_single_modality_never_verifies(pipeline):
    obs = make_obs("SeismicAgent-v1", "seismic", "earthquake", confidence=0.95)
    claim = await pipeline.mesh.on_observation(obs)
    assert claim.status in (ClaimStatus.PENDING, ClaimStatus.ESCALATED)
    assert claim.status != ClaimStatus.VERIFIED


async def test_two_modalities_verify(pipeline):
    t = datetime.now(UTC)
    o1 = make_obs("SeismicAgent-v1", "seismic", "earthquake", confidence=0.9, at=t)
    o2 = make_obs("NewsAgent-v1", "news", "earthquake", confidence=0.8, at=t)
    c1 = await pipeline.mesh.on_observation(o1)
    c2 = await pipeline.mesh.on_observation(o2)
    assert c1.claim_id == c2.claim_id  # merged into one claim
    assert c2.status == ClaimStatus.VERIFIED
    assert len(c2.modalities) == 2
    assert c2.verified_at is not None


async def test_deterministic_id_merges_same_event(pipeline):
    t = datetime.now(UTC)
    o1 = make_obs("SeismicAgent-v1", "seismic", "earthquake", at=t)
    o2 = make_obs("NewsAgent-v1", "news", "earthquake", at=t + timedelta(minutes=5))
    c1 = await pipeline.mesh.on_observation(o1)
    c2 = await pipeline.mesh.on_observation(o2)
    assert c1.claim_id == claim_id("earthquake", c1.location.geohash, t)
    assert c2.claim_id == c1.claim_id
    assert len(c2.supporting_observations) == 2


async def test_adjacent_cell_and_next_bucket_still_merge(pipeline):
    """The anchoring regression: same event, different geohash cell AND time bucket."""
    t = datetime.now(UTC)
    epicentre = make_obs(
        "SeismicAgent-v1", "seismic", "earthquake", lat=31.06, lon=-8.42, confidence=0.9, at=t
    )
    eyewitness = make_obs(
        "SocialSignalAgent-v1",
        "social",
        "earthquake",
        lat=31.10,
        lon=-8.40,  # ~5 km away: adjacent geohash5 cell
        confidence=0.85,
        at=t + timedelta(minutes=16),  # next 15-minute bucket
    )
    c1 = await pipeline.mesh.on_observation(epicentre)
    c2 = await pipeline.mesh.on_observation(eyewitness)
    assert c2.claim_id == c1.claim_id, "cross-cell/cross-bucket evidence must anchor to one claim"
    assert len(c2.modalities) == 2 and c2.status == ClaimStatus.VERIFIED


async def test_distant_events_stay_separate(pipeline):
    t = datetime.now(UTC)
    here = make_obs("SeismicAgent-v1", "seismic", "earthquake", lat=31.06, lon=-8.42, at=t)
    there = make_obs("NewsAgent-v1", "news", "earthquake", lat=35.5, lon=-6.0, at=t)  # ~600 km NNE
    c1 = await pipeline.mesh.on_observation(here)
    c2 = await pipeline.mesh.on_observation(there)
    assert c1.claim_id != c2.claim_id
    assert len(c1.supporting_observations) == 1


async def test_duplicate_observation_idempotent(pipeline):
    obs = make_obs("SeismicAgent-v1", "seismic", "earthquake", confidence=0.9)
    await pipeline.mesh.on_observation(obs)
    c2 = await pipeline.mesh.on_observation(obs.model_copy())
    assert len(c2.supporting_observations) == 1


async def test_low_confidence_rejected(pipeline):
    t = datetime.now(UTC)
    await pipeline.mesh.on_observation(
        make_obs("SeismicAgent-v1", "seismic", "earthquake", confidence=0.3, at=t)
    )
    claim = await pipeline.mesh.on_observation(
        make_obs("SocialSignalAgent-v1", "social", "earthquake", confidence=0.2, at=t)
    )
    assert claim.status == ClaimStatus.REJECTED


async def test_borderline_escalates(pipeline):
    t = datetime.now(UTC)
    # trust 0.5 each -> noisy-or of (0.5, 0.6)+(0.5,0.6) ~ 0.64 -> escalation band
    await pipeline.mesh.on_observation(
        make_obs("SeismicAgent-v1", "seismic", "earthquake", confidence=0.6, at=t)
    )
    claim = await pipeline.mesh.on_observation(
        make_obs("NewsAgent-v1", "news", "earthquake", confidence=0.6, at=t)
    )
    assert claim.status == ClaimStatus.ESCALATED


async def test_human_review_confirms_escalated(pipeline):
    t = datetime.now(UTC)
    await pipeline.mesh.on_observation(
        make_obs("SeismicAgent-v1", "seismic", "earthquake", confidence=0.6, at=t)
    )
    claim = await pipeline.mesh.on_observation(
        make_obs("NewsAgent-v1", "news", "earthquake", confidence=0.6, at=t)
    )
    resolved = await pipeline.mesh.submit_review(
        claim.claim_id, "operator", "confirm", "checked imagery"
    )
    assert resolved is not None
    assert resolved.status == ClaimStatus.VERIFIED
    assert resolved.human_review.reviewer == "operator"


async def test_review_updates_trust(pipeline):
    t = datetime.now(UTC)
    await pipeline.mesh.on_observation(
        make_obs("SeismicAgent-v1", "seismic", "earthquake", confidence=0.6, at=t)
    )
    claim = await pipeline.mesh.on_observation(
        make_obs("NewsAgent-v1", "news", "earthquake", confidence=0.6, at=t)
    )
    await pipeline.mesh.submit_review(claim.claim_id, "operator", "confirm")
    w = await pipeline.repo.get_trust("NewsAgent-v1", "earthquake")
    assert w > 0.5  # confirmed -> trust rises


async def test_verified_claim_persists_and_reloads(pipeline):
    t = datetime.now(UTC)
    await pipeline.mesh.on_observation(
        make_obs("SeismicAgent-v1", "seismic", "earthquake", confidence=0.9, at=t)
    )
    claim = await pipeline.mesh.on_observation(
        make_obs("NewsAgent-v1", "news", "earthquake", confidence=0.8, at=t)
    )
    loaded = await pipeline.repo.get_claim(claim.claim_id)
    assert loaded is not None
    assert loaded.status == ClaimStatus.VERIFIED
    assert len(loaded.supporting_observations) == 2


async def test_expire_stale_single_modality(pipeline):
    pipeline.settings.verification.pending_ttl_minutes = 0  # expire immediately
    t = datetime.now(UTC) - timedelta(hours=1)
    obs = make_obs("SeismicAgent-v1", "seismic", "earthquake", confidence=0.6, at=t)
    obs.timestamp = t
    claim = await pipeline.mesh.on_observation(obs)
    # force last_updated into the past
    claim.last_updated = t
    await pipeline.repo.upsert_claim(claim)
    expired = await pipeline.mesh.expire_stale()
    assert expired == 1
    loaded = await pipeline.repo.get_claim(claim.claim_id)
    assert loaded.status == ClaimStatus.REJECTED


async def test_traces_recorded(pipeline):
    t = datetime.now(UTC)
    await pipeline.mesh.on_observation(make_obs("SeismicAgent-v1", "seismic", "earthquake", at=t))
    claim = await pipeline.mesh.on_observation(make_obs("NewsAgent-v1", "news", "earthquake", at=t))
    traces = await pipeline.repo.traces_for_claim(claim.claim_id)
    stages = {t.stage for t in traces}
    assert "perceive" in stages
    assert "verify" in stages
