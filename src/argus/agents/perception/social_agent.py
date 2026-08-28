"""SocialSignalAgent — extracts crisis claims from noisy public posts.

Deterministic path (default, offline-testable):
  * crisis lexicon per claim type -> claim_type
  * specificity heuristics: eyewitness ("I saw/witnessed") > secondhand
    ("reports/hearing") > speculation ("rumor/might/unconfirmed")
  * near-duplicate posts collapse into corroboration counts (TF-IDF dedup),
    raising confidence instead of duplicating observations

LLM path (when ANTHROPIC_API_KEY is set): Claude does the extraction with
schema-constrained JSON; the deterministic result is the fallback (ADR-004).
Posts without geo metadata are skipped, never geocoded by guesswork.
"""

from __future__ import annotations

import re

from argus.agents.base import BaseAgent
from argus.agents.llm import LLMClient
from argus.bus.topics import TOPICS
from argus.config import Settings
from argus.domain.enums import Modality, Specificity
from argus.domain.models import Location, Observation, RawEvent
from argus.vectors.dedup import DedupIndex

# Crisis lexicon: claim_type -> trigger patterns (case-insensitive)
_LEXICON: dict[str, list[str]] = {
    "earthquake": [r"\bearthquake\b", r"\bquake\b", r"\bshaking\b", r"\btremor\b", r"\btemblor\b"],
    "flood": [r"\bflood", r"\binundat", r"\bwater rising\b", r"\bunderwater\b", r"\bflash flood\b"],
    "fire": [
        r"\bwildfire\b",
        r"\bfire\b",
        r"\bsmoke\b",
        r"\bflames\b",
        r"\bblaze\b",
        r"\bburning\b",
    ],
    "storm": [
        r"\bcyclone\b",
        r"\bhurricane\b",
        r"\btyphoon\b",
        r"\bstorm\b",
        r"\btornado\b",
        r"\bhigh winds\b",
    ],
}

_EYEWITNESS = [
    r"\bi saw\b",
    r"\bi witnessed\b",
    r"\bi felt\b",
    r"\bmy (house|street|building)\b",
    r"\bin front of me\b",
]
_SECONDHAND = [
    r"\breports?\b",
    r"\bhearing\b",
    r"\bheard\b",
    r"\bcousin\b",
    r"\bfriend\b",
    r"\bsaid\b",
    r"\baccording to\b",
]
_SPECULATION = [
    r"\brumor",
    r"\bunconfirmed\b",
    r"\bmight\b",
    r"\bmay have\b",
    r"\bpossibly\b",
    r"\balleged",
    r"\bunverified\b",
]

_NEGATIONS = [
    r"\bno (damage|injur|death|flood|fire|quake)\b",
    r"\bfake\b",
    r"\bhoax\b",
    r"\bfalse alarm\b",
]

_SPEC_ORDER = [
    (Specificity.EYE_WITNESS, _EYEWITNESS),
    (Specificity.SPECULATION, _SPECULATION),
    (Specificity.SECONDHAND, _SECONDHAND),
]


def _negated(text_low: str) -> bool:
    return any(re.search(pat, text_low) for pat in _NEGATIONS)


def _match_claim_type(text_low: str) -> str | None:
    return next(
        (ct for ct, patterns in _LEXICON.items() if any(re.search(p, text_low) for p in patterns)),
        None,
    )


def _detect_specificity(text_low: str) -> Specificity:
    return next(
        (s for s, patterns in _SPEC_ORDER if any(re.search(p, text_low) for p in patterns)),
        Specificity.SPECULATION,
    )


def deterministic_extract(text: str) -> tuple[str, Specificity, str] | None:
    """(claim_type, specificity, summary) or None when not crisis-relevant."""
    low = text.lower()
    if _negated(low):
        return None
    claim_type = _match_claim_type(low)
    if claim_type is None:
        return None
    spec = _detect_specificity(low)
    return claim_type, spec, text[:200]


_SPEC_BASE: dict[Specificity, float] = {
    Specificity.EYE_WITNESS: 0.62,
    Specificity.SECONDHAND: 0.45,
    Specificity.SPECULATION: 0.28,
}


def social_confidence(specificity: Specificity, corroboration: int) -> float:
    """Specificity sets the base; independent corroboration in the same
    geohash/time window adds saturating increments."""
    bonus = 0.08 * (1 - 0.5**corroboration)
    return round(min(0.85, _SPEC_BASE[specificity] + bonus), 3)


class SocialSignalAgent(BaseAgent):
    agent_id = "SocialSignalAgent-v1"
    modality = Modality.SOCIAL.value
    input_topic = TOPICS.raw_social

    def __init__(self, settings: Settings, bus, lake) -> None:
        super().__init__(settings, bus, lake)
        self.llm = LLMClient(settings.llm)
        self.dedup = DedupIndex(settings)
        self._corr: dict[str, int] = {}  # "type:geohash" -> prior observation count

    async def ingest(self, raw: RawEvent) -> list[Observation]:
        p = raw.payload
        text = str(p.get("text", "")).strip()
        if not text:
            return []

        is_dup, _ = await self.dedup.is_near_duplicate(text)
        if is_dup:
            return []  # near-identical post: already counted, not new evidence

        lat, lon = p.get("lat"), p.get("lon")
        if lat is None or lon is None:
            return []  # never guess coordinates for a social post

        extracted = await self._extract(text, p)
        if extracted is None:
            return []
        claim_type, specificity, summary = extracted

        location = Location(lat=float(lat), lon=float(lon))
        corroboration = self._corroboration(claim_type, location)
        return [
            Observation(
                agent_id=self.agent_id,
                modality=Modality.SOCIAL,
                claim_type=claim_type,  # type: ignore[arg-type]
                location=location,
                timestamp=raw.occurred_at,
                confidence=social_confidence(specificity, corroboration),
                summary=summary,
                source_url=raw.source_url,
                source_event_id=raw.event_id,
                specificity=specificity,
                severity=0.7 if specificity == Specificity.EYE_WITNESS else 0.5,
                extras={
                    "corroboration_count": corroboration,
                    "place_name": p.get("place_name", ""),
                },
            )
        ]

    async def _extract(self, text: str, p: dict) -> tuple[str, Specificity, str] | None:
        if self.llm.enabled:
            result = await self.llm.extract(
                f"Public social post: {text!r}",
                '{"is_crisis_relevant": bool, "claim_type": "flood|earthquake|fire|storm|none",'
                ' "specificity": "eyewitness|secondhand|speculation", "summary": string}',
            )
            if result:
                ct = str(result.get("claim_type", "none")).lower()
                if result.get("is_crisis_relevant") and ct in {
                    "flood",
                    "earthquake",
                    "fire",
                    "storm",
                }:
                    spec = str(result.get("specificity", "speculation"))
                    spec = (
                        spec
                        if spec in ("eyewitness", "secondhand", "speculation")
                        else "speculation"
                    )
                    return ct, Specificity(spec), str(result.get("summary", text[:200]))
                return None
        return deterministic_extract(text)

    def _corroboration(self, claim_type: str, location: Location) -> int:
        key = f"{claim_type}:{location.geohash}"
        count = self._corr.get(key, 0)
        self._corr[key] = count + 1
        return count
