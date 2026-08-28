"""WeatherAgent — severe-threshold detection relevant to flood/storm claims.

Confidence = how far the observation exceeds the threshold (deviation from
normal), not the raw measurement. Thresholds are documented and testable.
"""

from __future__ import annotations

from argus.agents.base import BaseAgent
from argus.agents.llm import LLMClient
from argus.bus.topics import TOPICS
from argus.config import Settings
from argus.domain.enums import Modality
from argus.domain.models import Location, Observation, RawEvent

# Severe-weather thresholds (documented in docs/architecture.md):
RAIN_1H_MM = 20.0  # >20 mm/h -> flash-flood range
WIND_MS = 24.0  # >24 m/s (~Beaufort 10) -> storm
HUMIDITY_SATURATION = 95


class WeatherAgent(BaseAgent):
    agent_id = "WeatherAgent-v1"
    modality = Modality.WEATHER.value
    input_topic = TOPICS.raw_weather

    def __init__(self, settings: Settings, bus, lake) -> None:
        super().__init__(settings, bus, lake)
        self.llm = LLMClient(settings.llm)

    def _classify(self, p: dict) -> tuple[str | None, float, str]:
        """Threshold detection -> (claim_type, confidence, driver); None = routine."""
        rain = float(p.get("rain_1h_mm") or 0.0)
        wind = float(p.get("wind_speed_ms") or 0.0)
        condition = str(p.get("condition", "")).lower()

        if rain >= RAIN_1H_MM:
            return "flood", min(0.9, 0.55 + (rain - RAIN_1H_MM) / 40.0), f"rain {rain:.0f} mm/h"
        if wind >= WIND_MS:
            return "storm", min(0.9, 0.55 + (wind - WIND_MS) / 40.0), f"wind {wind:.0f} m/s"
        if condition in ("extreme", "storm", "thunderstorm") and wind >= WIND_MS * 0.75:
            return "storm", 0.55, f"condition={condition}, wind {wind:.0f} m/s"
        return None, 0.0, ""  # routine weather is not a crisis observation

    async def _summary(self, p: dict, driver: str, lat, lon) -> str:
        summary = f"Severe weather: {driver} near {p.get('city', f'{lat:.2f},{lon:.2f}')}"
        if self.llm.enabled:
            result = await self.llm.extract(
                f"Weather station data: {p}. One sentence for an ops dashboard.",
                '{"summary": string}',
            )
            if result and result.get("summary"):
                summary = str(result["summary"])
        return summary

    async def ingest(self, raw: RawEvent) -> list[Observation]:
        p = raw.payload
        lat, lon = p.get("lat"), p.get("lon")
        if lat is None or lon is None:
            return []
        claim_type, confidence, driver = self._classify(p)
        if claim_type is None:
            return []

        severity = min(1.0, confidence * 0.9)
        summary = await self._summary(p, driver, lat, lon)
        return [
            Observation(
                agent_id=self.agent_id,
                modality=Modality.WEATHER,
                claim_type=claim_type,  # type: ignore[arg-type]
                location=Location(lat=float(lat), lon=float(lon)),
                timestamp=raw.occurred_at,
                confidence=round(confidence, 3),
                summary=summary,
                source_url=raw.source_url,
                source_event_id=raw.event_id,
                severity=severity,
                extras={
                    "driver": driver,
                    "rain_1h_mm": float(p.get("rain_1h_mm") or 0.0),
                    "wind_speed_ms": float(p.get("wind_speed_ms") or 0.0),
                },
            )
        ]
