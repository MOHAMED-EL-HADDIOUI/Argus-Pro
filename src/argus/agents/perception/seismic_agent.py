"""SeismicAgent — mostly structured pass-through; confidence driven by the
USGS-reported magnitude, review status, and depth plausibility. The LLM, if
enabled, only writes the plain-language summary and anomaly notes."""

from __future__ import annotations

from argus.agents.base import BaseAgent
from argus.agents.llm import LLMClient
from argus.bus.topics import TOPICS
from argus.config import Settings
from argus.domain.enums import Modality
from argus.domain.models import Location, Observation, RawEvent


class SeismicAgent(BaseAgent):
    agent_id = "SeismicAgent-v1"
    modality = Modality.SEISMIC.value
    input_topic = TOPICS.raw_seismic

    def __init__(self, settings: Settings, bus, lake) -> None:
        super().__init__(settings, bus, lake)
        self.llm = LLMClient(settings.llm)

    async def ingest(self, raw: RawEvent) -> list[Observation]:
        p = raw.payload
        lat, lon = p.get("lat"), p.get("lon")
        if lat is None or lon is None:
            return []
        magnitude = float(p.get("magnitude") or 0.0)
        if magnitude < 2.5:
            return []  # below signal threshold — noise, not a crisis observation
        depth = p.get("depth_km")
        status = p.get("status", "automatic")
        confidence = _confidence(magnitude, status, depth)
        claim_type = "earthquake"
        summary = await self._summarize(p, magnitude, depth)
        severity = min(1.0, max(0.0, (magnitude - 3.0) / 4.0))
        return [
            Observation(
                agent_id=self.agent_id,
                modality=Modality.SEISMIC,
                claim_type=claim_type,  # type: ignore[arg-type]
                location=Location(lat=float(lat), lon=float(lon)),
                timestamp=raw.occurred_at,
                confidence=confidence,
                summary=summary,
                source_url=raw.source_url,
                source_event_id=raw.event_id,
                severity=severity,
                extras={
                    "magnitude": magnitude,
                    "depth_km": depth,
                    "status": status,
                    "place": p.get("place", ""),
                    "tsunami_flag": p.get("tsunami_flag", 0),
                },
            )
        ]

    async def _summarize(self, p: dict, magnitude: float, depth) -> str:
        base = f"M{magnitude:.1f} earthquake"
        if p.get("place"):
            base += f" — {p['place']}"
        if depth is not None:
            base += f", depth {depth:.0f} km"
        if not self.llm.enabled:
            return base
        result = await self.llm.extract(
            f"USGS event: magnitude {magnitude}, depth {depth} km, place: {p.get('place')}. "
            "Write one plain-language sentence for an ops dashboard.",
            '{"summary": string}',
        )
        if result and result.get("summary"):
            return str(result["summary"])
        return base


def _confidence(magnitude: float, status: str, depth: float | None) -> float:
    """USGS magnitude + review status + depth plausibility."""
    if magnitude >= 6.5:
        mag_score = 0.95
    elif magnitude >= 5.0:
        mag_score = 0.85
    elif magnitude >= 4.0:
        mag_score = 0.72
    else:
        mag_score = 0.60
    if status == "reviewed":
        mag_score = min(1.0, mag_score + 0.08)
    # Very deep events are tectonically real but rarely surface-damaging;
    # unusual depth/magnitude combos get a small anomaly haircut.
    if depth is not None and depth > 300:
        mag_score -= 0.10
    return round(max(0.05, min(1.0, mag_score)), 3)
