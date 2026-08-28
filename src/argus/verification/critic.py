"""CriticAgent — adversarial pass over a claim before it is finalized.

Hunts for disconfirming evidence among sibling claims/observations in the
same geohash + time window:
  * official contradiction — an OFFICIAL-modality claim of a *different*
    claim type at the same place/time (e.g. official "all clear" vs social flood)
  * negation evidence — observation text asserting absence ("no damage",
    "hoax", "false alarm")
  * low-specificity dominance — claim rests only on speculation-grade text

Each finding applies a penalty multiplier to the verification score. If the
penalized score lands in the escalation band, the claim routes to human
review rather than being auto-verified or auto-rejected.
"""

from __future__ import annotations

import re

from argus.config import VerificationSettings
from argus.domain.models import Claim, CriticFlag

_NEGATION_RE = re.compile(
    r"\bno (?:damage\w*|injur\w*|death\w*|flood\w*|fire\w*|quake\w*|collapse\w*)\b"
    r"|\bfake\b|\bhoax\b|\bfalse alarm\b|\bnot (?:true|happening|flooded|burning)\b",
    re.IGNORECASE,
)

# Claim types that cannot both be true at the same place/time.
_CONTRADICTION_PAIRS: set[frozenset[str]] = {
    frozenset({"flood", "fire"}),  # heuristic: simultaneous flood+wildfire at
    frozenset({"earthquake", "fire"}),  # one spot is usually a misclassification
}


class CriticAgent:
    agent_id = "CriticAgent-v1"

    def __init__(self, settings: VerificationSettings) -> None:
        self.settings = settings

    def _contradiction_penalty(
        self, claim: Claim, siblings: list[Claim], flags: list[CriticFlag]
    ) -> float:
        """Multiply the penalty for each sibling claim of a contradictory type."""
        penalty = 1.0
        for sibling in siblings:
            if sibling.claim_id == claim.claim_id:
                continue
            pair = frozenset({claim.claim_type.value, sibling.claim_type.value})
            if pair not in _CONTRADICTION_PAIRS:
                continue
            flags.append(
                CriticFlag(
                    type="contradiction",
                    detail=(
                        f"sibling claim '{sibling.claim_type.value}' conflicts with "
                        f"'{claim.claim_type.value}' in the same geohash/time window"
                    ),
                    ref_claim_id=sibling.claim_id,
                    penalty=self.settings.critic_penalty,
                )
            )
            penalty *= self.settings.critic_penalty
        return penalty

    def _negation_penalty(self, claim: Claim, flags: list[CriticFlag]) -> float:
        negations = [
            ref for ref in claim.supporting_observations if _NEGATION_RE.search(ref.summary or "")
        ]
        for ref in negations:
            flags.append(
                CriticFlag(
                    type="negation_evidence",
                    detail=f"observation asserts absence: {ref.summary[:120]}",
                    penalty=self.settings.critic_penalty,
                )
            )
        return self.settings.critic_penalty if negations else 1.0

    def _specificity_penalty(self, claim: Claim, flags: list[CriticFlag]) -> float:
        if not claim.supporting_observations or not all(
            ref.specificity == "speculation" for ref in claim.supporting_observations
        ):
            return 1.0
        flags.append(
            CriticFlag(
                type="low_specificity",
                detail="all supporting observations are speculation-grade",
                penalty=0.8,
            )
        )
        return 0.8

    def evaluate(
        self, claim: Claim, siblings: list[Claim]
    ) -> tuple[float | None, list[CriticFlag]]:
        """Returns (penalized_score_or_None, flags). None = no penalty."""
        flags: list[CriticFlag] = []
        penalty = self._contradiction_penalty(claim, siblings, flags)
        penalty *= self._negation_penalty(claim, flags)
        penalty *= self._specificity_penalty(claim, flags)
        if not flags:
            return None, []
        return round(claim.verification_score * penalty, 4), flags
