"""CriticAgent: contradiction, negation, and specificity penalties."""

from __future__ import annotations

from datetime import UTC, datetime

from argus.config import VerificationSettings
from argus.domain.models import Claim, Location
from argus.verification.critic import CriticAgent

C = CriticAgent(VerificationSettings())


def base_claim(claim_type: str = "flood", lat: float = 31.0, lon: float = -7.0) -> Claim:
    t = datetime.now(UTC)
    return Claim(
        claim_id="c1",
        claim_type=claim_type,  # type: ignore[arg-type]
        location=Location(lat=lat, lon=lon),
        first_seen=t,
        verification_score=0.8,
    )


def _claim_with_summaries(claim_type: str, summaries: list[str]) -> Claim:
    claim = base_claim(claim_type)
    from argus.domain.models import ObservationRef

    claim.supporting_observations = [
        ObservationRef(
            observation_id=f"o{i}",
            agent_id="SocialSignalAgent-v1",
            modality="social",
            confidence=0.7,
            timestamp=datetime.now(UTC),
            summary=s,
            specificity="secondhand",
        )
        for i, s in enumerate(summaries)
    ]
    return claim


def test_no_flags_when_clean():
    claim = _claim_with_summaries("flood", ["water rising fast in the district"])
    penalized, flags = C.evaluate(claim, siblings=[])
    assert penalized is None
    assert flags == []


def test_negation_evidence_penalizes():
    claim = _claim_with_summaries("flood", ["streets dry, no flooding here", "some water reported"])
    penalized, flags = C.evaluate(claim, siblings=[])
    assert penalized is not None and penalized < claim.verification_score
    assert any(f.type == "negation_evidence" for f in flags)


def test_sibling_contradiction_penalizes():
    flood = _claim_with_summaries("flood", ["water rising fast"])
    fire = _claim_with_summaries("fire", ["fire spreading on the hill"])
    fire.claim_id = "c2"
    penalized, flags = C.evaluate(flood, siblings=[fire])
    assert penalized is not None
    assert any(f.type == "contradiction" for f in flags)
    assert flags[0].ref_claim_id == "c2"


def test_speculation_only_claim_penalized():
    from argus.domain.models import ObservationRef

    claim = base_claim("earthquake")
    claim.supporting_observations = [
        ObservationRef(
            observation_id="o1",
            agent_id="SocialSignalAgent-v1",
            modality="social",
            confidence=0.5,
            timestamp=datetime.now(UTC),
            summary="rumor of a big quake",
            specificity="speculation",
        )
    ]
    penalized, flags = C.evaluate(claim, siblings=[])
    assert penalized is not None
    assert any(f.type == "low_specificity" for f in flags)


def test_penalties_compose_multiplicatively():
    claim = _claim_with_summaries("flood", ["no flooding at all", "water everywhere"])
    fire = _claim_with_summaries("fire", ["fire on the ridge"])
    fire.claim_id = "c2"
    penalized, flags = C.evaluate(claim, siblings=[fire])
    expected = 0.8 * 0.6 * 0.6  # contradiction + negation
    assert penalized is not None
    assert abs(penalized - round(expected, 4)) < 1e-6
    assert len(flags) == 2
