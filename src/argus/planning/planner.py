"""PlannerAgent — ranked response priorities over verified claims.

The ranking math is deterministic and auditable:

    priority = severity x population_proxy x recency x proximity

* severity: max observation severity on the claim
* population_proxy: rough exposure weight by latitude band gazetteer
  (production would join a real population raster — documented honestly)
* recency: exponential decay from last_updated (fresh claims rank higher)
* proximity: inverse distance to the nearest known response asset

The LLM (if enabled) only writes the human-readable rationale — it never
produces the ranking itself (see docs/adrs/0008-planner.md).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from math import exp

from argus.agents.llm import LLMClient
from argus.config import Settings
from argus.domain.enums import ClaimStatus
from argus.domain.geohash import haversine_km
from argus.domain.models import Claim, PlanItem

logger = logging.getLogger(__name__)

# Demo response assets (extend per deployment config in production).
RESPONSE_ASSETS: list[tuple[str, tuple[float, float]]] = [
    ("marrakesh-base", (31.63, -7.99)),
    ("casablanca-base", (33.57, -7.59)),
    ("benghazi-base", (32.12, 20.07)),
]

# Coarse population proxy (relative exposure weight, not people/km2).
_POPULATION_PROXY: list[tuple[tuple[float, float, float, float], float]] = [
    # (lat_min, lat_max, lon_min, lon_max, weight)
    (30, 34, -10, -4, 0.9),  # Morocco corridor (dense coastal/interior cities)
    (30, 34, 18, 26, 0.7),  # Libya coastal strip
    (-35, 35, -20, 40, 0.5),  # broad default
]
_DEFAULT_POPULATION = 0.4


def population_proxy(lat: float, lon: float) -> float:
    for lat_min, lat_max, lon_min, lon_max, w in _POPULATION_PROXY:
        if lat_min <= lat <= lat_max and lon_min <= lon <= lon_max:
            return w
    return _DEFAULT_POPULATION


def nearest_asset_km(lat: float, lon: float) -> tuple[str, float]:
    best_name, best_d = "none", 1e9
    for name, (alat, alon) in RESPONSE_ASSETS:
        d = haversine_km(lat, lon, alat, alon)
        if d < best_d:
            best_name, best_d = name, d
    return best_name, best_d


def priority_score(claim: Claim, now: datetime | None = None) -> float:
    now = now or datetime.now(UTC)
    age_hours = max(0.0, (now - claim.last_updated).total_seconds() / 3600)
    recency = exp(-age_hours / 6.0)  # 6-hour half-life-ish decay
    severity = claim.max_severity
    pop = population_proxy(claim.location.lat, claim.location.lon)
    _, dist = nearest_asset_km(claim.location.lat, claim.location.lon)
    proximity = 1.0 / (1.0 + dist / 100.0)
    return round(severity * pop * recency * proximity * 100.0, 2)


class PlannerAgent:
    agent_id = "PlannerAgent-v1"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.llm = LLMClient(settings.llm)

    async def plan(self, verified_claims: list[Claim]) -> list[PlanItem]:
        now = datetime.now(UTC)
        scored = sorted(
            ((priority_score(c, now), c) for c in verified_claims),
            key=lambda t: -t[0],
        )
        items: list[PlanItem] = []
        for rank, (score, claim) in enumerate(scored[:20], start=1):
            asset, dist = nearest_asset_km(claim.location.lat, claim.location.lon)
            rationale = (
                f"{claim.claim_type.value} at {claim.location.lat:.2f},{claim.location.lon:.2f}: "
                f"severity {claim.max_severity:.2f}, {len(claim.modalities)} modalities, "
                f"nearest asset {asset} ({dist:.0f} km)"
            )
            if self.llm.enabled:
                text = await self.llm.extract(
                    f"Claim: {claim.best_summary} Metrics: {rationale}. "
                    "Write one sentence explaining the response priority to an operator.",
                    '{"rationale": string}',
                )
                if text and text.get("rationale"):
                    rationale = str(text["rationale"])
            items.append(
                PlanItem(
                    rank=rank,
                    claim_id=claim.claim_id,
                    claim_type=claim.claim_type,
                    priority_score=score,
                    rationale=rationale,
                )
            )
        return items

    async def plan_and_attach(self, repo, bus) -> list[PlanItem]:
        """Plan over current verified claims, persist plans onto claims."""
        verified = await repo.list_claims(status=ClaimStatus.VERIFIED.value, limit=100)
        items = await self.plan(verified)
        by_id = {c.claim_id: c for c in verified}
        for item in items:
            claim = by_id.get(item.claim_id)
            if claim:
                claim.plan = items  # full ranked list on every planned claim
                await repo.upsert_claim(claim)
        if items:
            await bus.publish(
                "plans.proposed",
                "plan",
                {
                    "generated_at": datetime.now(UTC).isoformat(),
                    "items": [i.model_dump(mode="json") for i in items],
                },
            )
        return items
