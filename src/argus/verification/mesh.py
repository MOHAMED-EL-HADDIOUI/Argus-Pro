"""VerificationMesh — the claim state machine.

observation -> deterministic claim id -> merge -> critic pass -> consensus
-> publish to claims.{pending|verified|rejected|escalated} + persist + trace.

Idempotent by construction: deterministic claim IDs mean replays merge into
existing claims instead of duplicating state (ADR-002).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from argus.bus.base import EventBus
from argus.bus.topics import TOPICS
from argus.config import Settings
from argus.domain.enums import ClaimStatus
from argus.domain.ids import claim_id as compute_claim_id
from argus.domain.models import Claim, HumanReview, Observation
from argus.observability.metrics import CLAIMS_STATUS, CONSENSUS_SCORE, VERIFICATION_LATENCY
from argus.store.repo import Repository
from argus.verification.consensus import Decision, decide, noisy_or
from argus.verification.critic import CriticAgent
from argus.verification.trust import TrustScorer

logger = logging.getLogger(__name__)


class VerificationMesh:
    def __init__(self, settings: Settings, bus: EventBus, repo: Repository) -> None:
        self.settings = settings
        self.bus = bus
        self.repo = repo
        self.trust = TrustScorer(settings.verification, repo)
        self.critic = CriticAgent(settings.verification)
        self.log = logging.getLogger("VerificationMesh")

    # -- observation intake ------------------------------------------------
    async def _find_anchor(self, obs: Observation) -> Claim | None:
        """Existing claim this observation belongs to, by proximity.

        Sources describing one event disagree by more than a geohash5 cell
        (eyewitness GPS, gazetteer geocoding) and can straddle a 15-minute
        bucket. ADR-0002's bucket-boundary trade-off becomes real the moment
        coordinates are honest, so identity is: pure-function ID when no
        anchor exists, otherwise attach to the nearest same-type claim.
        """
        v = self.settings.verification
        window = timedelta(
            minutes=max(2 * v.pending_ttl_minutes / 60, v.contradiction_window_minutes) + 15
        )
        candidates = await self.repo.claims_nearby(
            obs.claim_type.value,
            obs.location,
            radius_km=v.merge_radius_km,
            window=window,
            statuses=[s.value for s in ClaimStatus],
        )
        if not candidates:
            return None
        return min(candidates, key=lambda c: c.location.distance_km(obs.location))

    async def on_observation(self, obs: Observation) -> Claim:
        """Fold one observation into its claim and re-run verification."""
        anchor = await self._find_anchor(obs)
        cid = (
            anchor.claim_id
            if anchor
            else compute_claim_id(obs.claim_type.value, obs.location.geohash, obs.timestamp)
        )
        claim = anchor or await self.repo.get_claim(cid)
        if claim is None:
            claim = Claim(
                claim_id=cid,
                claim_type=obs.claim_type,
                location=obs.location,
                first_seen=obs.timestamp,
            )
        added = claim.merge_observation(obs)
        if not added:
            self.log.debug("duplicate observation %s ignored for %s", obs.observation_id, cid)
            return claim
        await self.repo.add_observation(obs, claim_id=cid)

        await self.repo.append_trace(
            agent_id=obs.agent_id,
            stage="perceive",
            claim_id=cid,
            detail={
                "summary": obs.summary,
                "confidence": obs.confidence,
                "modality": obs.modality.value,
            },
        )
        await self._reverify(claim)
        return claim

    # -- verification ------------------------------------------------------
    async def _weighted_score(self, claim: Claim) -> float:
        """Noisy-OR consensus over the claim's observations, weighted by trust."""
        weighted: list[tuple[float, float]] = []
        for ref in claim.supporting_observations:
            w = await self.trust.get(ref.agent_id, claim.claim_type.value)
            weighted.append((w, ref.confidence))
        return noisy_or(weighted)

    async def _criticized(self, claim: Claim) -> tuple[float, float | None, list]:
        """Critic pass over sibling claims nearby -> (effective, penalized, flags)."""
        v = self.settings.verification
        siblings = await self.repo.claims_nearby(
            claim.claim_type.value,
            claim.location,
            radius_km=max(v.merge_radius_km * 4.0, 50.0),
            window=timedelta(minutes=v.contradiction_window_minutes),
            statuses=["pending", "verified", "escalated"],
            exclude=claim.claim_id,
        )
        penalized, flags = self.critic.evaluate(claim, siblings)
        claim.critic_flags = flags
        claim.penalized_score = penalized
        effective = penalized if penalized is not None else claim.verification_score
        return effective, penalized, flags

    def _next_decision(
        self, claim: Claim, effective: float, flags: list, previous: ClaimStatus
    ) -> Decision:
        v = self.settings.verification
        lonely = len(claim.modalities) < v.min_modalities
        if lonely and not flags and previous != ClaimStatus.REJECTED:
            # A lone signal is held for corroboration rather than judged now;
            # expire_stale gives it an honest timeout instead of silent limbo.
            return Decision(ClaimStatus.PENDING, effective, "awaiting corroboration")
        return decide(effective, len(claim.modalities), v, contradicted=bool(flags))

    async def _book_verified(self, claim: Claim) -> None:
        """First-verify bookkeeping: time-to-verify sample + positive trust."""
        if claim.verified_at is None:
            claim.verified_at = datetime.now(UTC)
        first = min((r.timestamp for r in claim.supporting_observations), default=None)
        if first:
            VERIFICATION_LATENCY.observe(max(0.0, (datetime.now(UTC) - first).total_seconds()))
        await self.trust.update_for_claim(claim, 1.0)

    async def _reverify(self, claim: Claim) -> Claim:
        score = await self._weighted_score(claim)
        claim.verification_score = score
        effective, penalized, flags = await self._criticized(claim)

        previous = claim.status
        decision = self._next_decision(claim, effective, flags, previous)
        claim.status = decision.status
        # A transition happens once; corroboration re-fires _reverify on every
        # supporting observation. Outcome bookkeeping (trust, TTV, status
        # metric, alerting) must count the disposition, not each refresh.
        transition = claim.status != previous

        if decision.status == ClaimStatus.VERIFIED and transition:
            await self._book_verified(claim)
        elif decision.status == ClaimStatus.REJECTED and transition:
            await self.trust.update_for_claim(claim, 0.0)

        CONSENSUS_SCORE.observe(effective)

        await self.repo.upsert_claim(claim)
        await self._publish_claim(claim, decision.reason, transition=transition)
        await self.repo.append_trace(
            agent_id=self.critic.agent_id,
            stage="verify",
            claim_id=claim.claim_id,
            detail={
                "score": score,
                "penalized": penalized,
                "modalities": sorted(m.value for m in claim.modalities),
                "status": decision.status.value,
                "reason": decision.reason,
                "flags": [f.type for f in flags],
            },
        )
        self.log.info(
            "claim %s [%s] -> %s (score %.3f, %d modalities)",
            claim.claim_id,
            claim.claim_type.value,
            decision.status.value,
            effective,
            len(claim.modalities),
        )
        return claim

    async def _publish_claim(self, claim: Claim, reason: str, *, transition: bool = True) -> None:
        payload = claim.model_dump(mode="json")
        payload["decision_reason"] = reason
        payload["transition"] = transition
        topic = {
            ClaimStatus.PENDING: TOPICS.claims_pending,
            ClaimStatus.VERIFIED: TOPICS.claims_verified,
            ClaimStatus.REJECTED: TOPICS.claims_rejected,
            ClaimStatus.ESCALATED: TOPICS.claims_escalated,
        }[claim.status]
        await self.bus.publish(topic, claim.claim_id, payload)
        if transition:
            CLAIMS_STATUS.labels(status=claim.status.value, claim_type=claim.claim_type.value).inc()

    # -- human review ------------------------------------------------------
    async def submit_review(
        self, claim_id: str, reviewer: str, decision: str, note: str = ""
    ) -> Claim | None:
        """Apply a human decision; resolves escalated claims and updates trust."""
        claim = await self.repo.get_claim(claim_id)
        if claim is None or decision not in ("confirm", "reject"):
            return None
        claim.human_review = HumanReview(
            reviewer=reviewer, decision=decision, note=note, reviewed_at=datetime.now(UTC)
        )
        claim.status = ClaimStatus.VERIFIED if decision == "confirm" else ClaimStatus.REJECTED
        await self.trust.update_for_claim(claim, 1.0 if decision == "confirm" else 0.0)
        await self.repo.upsert_claim(claim)
        await self._publish_claim(claim, f"human review: {decision}")
        await self.repo.append_trace(
            agent_id="HumanReview",
            stage="verify",
            claim_id=claim_id,
            detail={"reviewer": reviewer, "decision": decision, "note": note},
        )
        return claim

    # -- expiry ------------------------------------------------------------
    async def expire_stale(self) -> int:
        """Single-modality claims older than the TTL become rejected (honest
        timeout: uncorroborated signals never silently stay 'pending')."""
        v = self.settings.verification
        cutoff = datetime.now(UTC) - timedelta(minutes=v.pending_ttl_minutes)
        pending = await self.repo.list_claims(status=ClaimStatus.PENDING.value, limit=500)
        expired = 0
        for claim in pending:
            if len(claim.modalities) >= v.min_modalities:
                continue
            if claim.last_updated < cutoff:
                claim.status = ClaimStatus.REJECTED
                await self.trust.update_for_claim(claim, 0.0)
                await self.repo.upsert_claim(claim)
                await self._publish_claim(claim, "expired uncorroborated")
                expired += 1
        return expired
