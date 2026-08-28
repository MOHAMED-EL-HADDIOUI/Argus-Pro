"""NewsAgent — structured claims from articles, weighted by outlet reliability.

Outlet tiers come from a small curated allowlist (docs/adrs/0009-outlet-tiers):
tier 1 wire services (0.85), tier 2 major outlets (0.72), unknown (0.55).
The LLM, when enabled, extracts the structured claim; deterministic keyword
matching is the fallback.
"""

from __future__ import annotations

import re

from argus.agents.base import BaseAgent
from argus.agents.llm import LLMClient
from argus.bus.topics import TOPICS
from argus.config import Settings
from argus.domain.enums import Modality, Specificity
from argus.domain.models import Location, Observation, RawEvent

# Curated outlet reliability tiers (extend via PR + ADR, not runtime config)
OUTLET_TIERS: dict[str, float] = {
    "reuters.com": 0.85,
    "apnews.com": 0.85,
    "afp.com": 0.85,
    "bbc.co.uk": 0.72,
    "bbc.com": 0.72,
    "aljazeera.com": 0.72,
    "theguardian.com": 0.72,
    "nytimes.com": 0.72,
    "washingtonpost.com": 0.72,
    "lemonde.fr": 0.72,
    "le360.ma": 0.60,
    "moroccoworldnews.com": 0.60,
}
UNKNOWN_TIER = 0.55

_LEXICON: dict[str, list[str]] = {
    "earthquake": [r"\bearthquake\b", r"\bquake\b", r"\bmagnitude [\d.]+\b", r"\btremor\b"],
    "flood": [r"\bflood", r"\bflash flood\b", r"\bheavy rain", r"\binundat"],
    "fire": [r"\bwildfire\b", r"\bforest fire\b", r"\bblaze\b", r"\bbushfire\b"],
    "storm": [r"\bcyclone\b", r"\bhurricane\b", r"\btyphoon\b", r"\bstorm surge\b", r"\btornado\b"],
}

# Place-name gazetteer for the demo regions (deterministic geocoding of the
# headline text; production would use a proper geocoder — see ADR-001 notes).
_GAZETTEER: dict[str, tuple[float, float]] = {
    "al haouz": (31.06, -8.42),
    "imlil": (31.14, -7.92),
    "asni": (31.24, -8.02),
    "marrakesh": (31.63, -7.99),
    "marrakech": (31.63, -7.99),
    "high atlas": (31.1, -8.0),
    "derna": (32.77, 22.64),
    "benghazi": (32.12, 20.07),
    "libya": (30.5, 20.0),
    "morocco": (31.5, -8.0),
}


class NewsAgent(BaseAgent):
    agent_id = "NewsAgent-v1"
    modality = Modality.NEWS.value
    input_topic = TOPICS.raw_news

    def __init__(self, settings: Settings, bus, lake) -> None:
        super().__init__(settings, bus, lake)
        self.llm = LLMClient(settings.llm)

    async def ingest(self, raw: RawEvent) -> list[Observation]:
        p = raw.payload
        title = str(p.get("title", ""))
        if not title:
            return []
        outlet = str(p.get("outlet", "")).lower()
        tier = OUTLET_TIERS.get(outlet, UNKNOWN_TIER)

        extracted = await self._extract(title, str(p.get("summary", "")))
        if extracted is None:
            return []
        claim_type, place = extracted
        coords = _gazetteer_lookup(place or title)
        if coords is None:
            return []  # cannot place the claim geographically -> not actionable
        confidence = round(min(0.92, tier), 3)
        return [
            Observation(
                agent_id=self.agent_id,
                modality=Modality.NEWS,
                claim_type=claim_type,  # type: ignore[arg-type]
                location=Location(lat=coords[0], lon=coords[1]),
                timestamp=raw.occurred_at,
                confidence=confidence,
                summary=title[:250],
                source_url=raw.source_url,
                source_event_id=raw.event_id,
                specificity=Specificity.SECONDHAND,
                severity=0.6,
                extras={"outlet": outlet, "tier": tier},
            )
        ]

    async def _extract(self, title: str, summary: str) -> tuple[str, str] | None:
        if self.llm.enabled:
            result = await self.llm.extract(
                f"News headline: {title!r}. Summary: {summary[:500]!r}",
                '{"claim_type": "flood|earthquake|fire|storm|other|none", "place_mentioned": string|null}',
            )
            if result:
                ct = str(result.get("claim_type", "none")).lower()
                if ct in {"flood", "earthquake", "fire", "storm"}:
                    return ct, str(result.get("place_mentioned") or "")
                return None
        return _deterministic_extract(title)


def _deterministic_extract(title: str) -> tuple[str, str] | None:
    low = title.lower()
    claim_type = next(
        (ct for ct, pats in _LEXICON.items() if any(re.search(p, low) for p in pats)), None
    )
    if claim_type is None:
        return None
    place = next((name for name in _GAZETTEER if name in low), "")
    return claim_type, place


def _gazetteer_lookup(text: str) -> tuple[float, float] | None:
    low = text.lower()
    for name, coords in _GAZETTEER.items():
        if name in low:
            return coords
    return None
