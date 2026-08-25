"""Adaptive trust scoring.

w_i(t+1) = alpha * outcome + (1 - alpha) * w_i(t)

Stored per (agent_id, claim_type): a news outlet may be reliable for
earthquakes and noisy for floods. Outcome is 1 when the agent's observation
ended up on a claim confirmed (verified / human-confirm) and 0 when it ended
up on a rejected one; escalations don't update trust until a human decides.
"""

from __future__ import annotations

from datetime import UTC, datetime

from argus.config import VerificationSettings
from argus.observability.metrics import AGENT_TRUST


class TrustScorer:
    def __init__(self, settings: VerificationSettings, repo) -> None:
        self.settings = settings
        self.repo = repo

    async def get(self, agent_id: str, claim_type: str) -> float:
        return await self.repo.get_trust(agent_id, claim_type, self.settings.trust_default)

    async def get_many(self, refs: list[tuple[str, str]]) -> dict[tuple[str, str], float]:
        return {(a, c): await self.get(a, c) for a, c in refs}

    async def update(self, agent_id: str, claim_type: str, outcome: float) -> float:
        """EMA update; returns the new weight."""
        alpha = self.settings.trust_alpha
        current = await self.get(agent_id, claim_type)
        new_w = round(alpha * outcome + (1 - alpha) * current, 4)
        await self.repo.set_trust(agent_id, claim_type, new_w, outcome)
        AGENT_TRUST.labels(agent=agent_id, claim_type=claim_type).set(new_w)
        return new_w

    async def update_for_claim(self, claim, outcome: float) -> dict[str, float]:
        """Update every contributing (agent, claim_type) pair on a claim."""
        results: dict[str, float] = {}
        for ref in claim.supporting_observations:
            new_w = await self.update(ref.agent_id, claim.claim_type.value, outcome)
            results[ref.agent_id] = new_w
        return results

    async def seed(self, agent_id: str, claim_type: str, weight: float) -> None:
        """Explicit prior (e.g. news outlet tiers) — used by dataset loaders."""
        await self.repo.set_trust(agent_id, claim_type, weight, None)
        AGENT_TRUST.labels(agent=agent_id, claim_type=claim_type).set(weight)


def outcome_for_status(status: str, human_decision: str | None) -> float | None:
    """Resolution -> outcome for trust updates. None = do not update yet."""
    if status == "verified":
        return 1.0
    if status == "rejected":
        return 0.0
    if status == "escalated" and human_decision:
        return 1.0 if human_decision == "confirm" else 0.0
    return None


def now_utc() -> datetime:
    return datetime.now(UTC)
