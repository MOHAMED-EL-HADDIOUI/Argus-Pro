"""OfficialAgent — structured hazard bulletins from authoritative sources.

GDACS-style alerts and government statements arrive already structured
(hazard, alert level, coordinates), so no geocoding or lexicon guessing is
needed: the agent validates the payload and re-emits it as a confidence-
scored observation. Official confirmation is a distinct *modality* precisely
so it can corroborate social/news signals under the >=2-modality rule.
"""

from __future__ import annotations

from argus.agents.base import BaseAgent
from argus.bus.topics import TOPICS
from argus.domain.enums import ClaimType, Modality, Specificity
from argus.domain.models import Location, Observation, RawEvent

# Alert-level -> confidence multiplier (GDACS green/orange/red semantics).
_ALERT_LEVELS = {"green": 0.75, "orange": 0.85, "red": 0.92}
_DEFAULT_CONFIDENCE = 0.80


class OfficialAgent(BaseAgent):
    agent_id = "OfficialAgent-v1"
    modality = Modality.OFFICIAL.value
    input_topic = TOPICS.raw_official

    async def ingest(self, raw: RawEvent) -> list[Observation]:
        p = raw.payload
        hazard = str(p.get("hazard", "")).lower()
        if hazard not in {t.value for t in ClaimType}:
            return []
        lat, lon = p.get("lat"), p.get("lon")
        if lat is None or lon is None:
            return []  # unplaceable official bulletin is not actionable
        level = str(p.get("alert_level", "")).lower()
        confidence = round(_ALERT_LEVELS.get(level, _DEFAULT_CONFIDENCE), 3)
        severity = float(p.get("severity_value", 0.6))
        title = str(p.get("title") or f"Official {hazard} alert")
        return [
            Observation(
                agent_id=self.agent_id,
                modality=Modality.OFFICIAL,
                claim_type=ClaimType(hazard),
                location=Location(lat=float(lat), lon=float(lon)),
                timestamp=raw.occurred_at,
                confidence=confidence,
                summary=title[:250],
                source_url=raw.source_url,
                source_event_id=raw.event_id,
                specificity=Specificity.EYE_WITNESS,
                severity=max(0.0, min(1.0, severity)),
                extras={"alert_level": level, "country": p.get("country", "")},
            )
        ]
