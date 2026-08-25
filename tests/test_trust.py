"""EMA trust scoring: adaptation direction, per-claim-type granularity."""

from __future__ import annotations

import pytest

from argus.config import VerificationSettings
from argus.verification.trust import TrustScorer, outcome_for_status


@pytest.fixture
async def scorer(pipeline):
    return TrustScorer(VerificationSettings(), pipeline.repo)


async def test_default_prior(scorer):
    # Curated connectors start cautious-optimistic; outcomes move them fast.
    assert await scorer.get("UnknownAgent", "earthquake") == 0.65


async def test_positive_outcome_raises_trust(scorer):
    w0 = await scorer.get("SeismicAgent-v1", "earthquake")
    w1 = await scorer.update("SeismicAgent-v1", "earthquake", 1.0)
    assert w1 > w0
    w2 = await scorer.update("SeismicAgent-v1", "earthquake", 1.0)
    assert w2 > w1  # keeps rising toward 1


async def test_negative_outcome_lowers_trust(scorer):
    w1 = await scorer.update("NoisyAgent", "flood", 0.0)
    assert w1 < 0.65


async def test_per_claim_type_granularity(scorer):
    await scorer.update("NewsAgent-v1", "earthquake", 1.0)
    await scorer.update("NewsAgent-v1", "flood", 0.0)
    eq = await scorer.get("NewsAgent-v1", "earthquake")
    fl = await scorer.get("NewsAgent-v1", "flood")
    assert eq > 0.65 > fl


async def test_ema_alpha_math(scorer):
    # alpha=0.1: one success on the 0.65 prior -> 0.65 + 0.1*0.35 = 0.685
    w = await scorer.update("A", "storm", 1.0)
    assert abs(w - 0.685) < 1e-9


def test_outcome_mapping():
    assert outcome_for_status("verified", None) == 1.0
    assert outcome_for_status("rejected", None) == 0.0
    assert outcome_for_status("pending", None) is None
    assert outcome_for_status("escalated", None) is None
    assert outcome_for_status("escalated", "confirm") == 1.0
    assert outcome_for_status("escalated", "reject") == 0.0
