"""Consensus scoring — noisy-OR over trust-weighted confidences.

verification_score = 1 - Π (1 - w_i · c_i)

* c_i = observation confidence; w_i = the agent's historical trust for this
  claim type (adaptive, see trust.py) — the mesh learns who to believe.
* A claim verifies only when score >= threshold AND >= min_modalities
  distinct modalities support it. A single very-confident agent is never
  enough: that independence rule is the whole point of the mesh.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import prod

from argus.config import VerificationSettings
from argus.domain.enums import ClaimStatus


def noisy_or(weighted_confidences: list[tuple[float, float]]) -> float:
    """Combine (trust, confidence) pairs; empty input -> 0.0.

    Trust and confidence are clamped individually into [0, 1] before the
    product so an out-of-range weight can never push a factor above certainty.
    """
    if not weighted_confidences:
        return 0.0
    survival = prod(
        1.0 - max(0.0, min(1.0, w)) * max(0.0, min(1.0, c))
        for w, c in weighted_confidences
    )
    return round(1.0 - survival, 4)


@dataclass(slots=True)
class Decision:
    status: ClaimStatus
    score: float
    reason: str


def decide(
    score: float,
    modality_count: int,
    settings: VerificationSettings,
    *,
    contradicted: bool = False,
) -> Decision:
    """Map (score, modalities, contradiction) -> claim status.

    Escalation band [escalate_threshold, verify_threshold): borderline or
    contradicted claims go to human review instead of auto-reject/verify —
    the safety-conscious path for high-stakes information.
    """
    if (
        score >= settings.verify_threshold
        and modality_count >= settings.min_modalities
        and not contradicted
    ):
        return Decision(ClaimStatus.VERIFIED, score, "consensus met")
    if score < settings.escalate_threshold:
        return Decision(ClaimStatus.REJECTED, score, "score below escalation floor")
    # Borderline band — and any contradicted high scorer: escalate to humans.
    reason = "contradicted but plausible" if contradicted else "borderline score"
    return Decision(ClaimStatus.ESCALATED, score, reason)
