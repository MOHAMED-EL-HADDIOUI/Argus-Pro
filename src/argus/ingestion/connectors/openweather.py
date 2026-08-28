"""OpenWeatherMap current weather for a configured city list (free tier).

Without OPENWEATHER_API_KEY the connector is skipped. Emits one raw weather
event per city; the WeatherAgent decides if severe thresholds are crossed.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx

from argus.bus.topics import TOPICS
from argus.domain.enums import Modality
from argus.domain.ids import event_id
from argus.domain.models import RawEvent
from argus.ingestion.base import BaseConnector

logger = logging.getLogger(__name__)

CURRENT_URL = "https://api.openweathermap.org/data/2.5/weather"


class OpenWeatherConnector(BaseConnector):
    source = "openweather"
    topic = TOPICS.raw_weather
    requires_key = True
    key_setting = "openweather_api_key"

    async def fetch(self, client: httpx.AsyncClient) -> list[RawEvent]:
        events: list[RawEvent] = []
        for city in self.settings.ingest.cities:
            resp = await client.get(
                CURRENT_URL,
                params={
                    "q": city,
                    "appid": self.settings.ingest.openweather_api_key,
                    "units": "metric",
                },
            )
            if resp.status_code != 200:
                logger.warning("[openweather] %s -> HTTP %d", city, resp.status_code)
                continue
            events.append(parse_current(resp.json(), "openweather", city))
        return events


def parse_current(data: dict, source: str, city: str) -> RawEvent:
    coord = data.get("coord", {})
    weather = (data.get("weather") or [{}])[0]
    main = data.get("main", {})
    wind = data.get("wind", {})
    rain = data.get("rain", {})
    return RawEvent(
        event_id=event_id(source, f"current,{data.get('id', city)}"),
        source=source,
        modality=Modality.WEATHER,
        occurred_at=(
            datetime.fromtimestamp(data["dt"], tz=UTC) if data.get("dt") else datetime.now(UTC)
        ),
        payload={
            "city": city,
            "lat": coord.get("lat"),
            "lon": coord.get("lon"),
            "condition": weather.get("main", ""),
            "description": weather.get("description", ""),
            "temp_c": main.get("temp"),
            "humidity": main.get("humidity"),
            "pressure": main.get("pressure"),
            "wind_speed_ms": wind.get("speed"),
            "wind_deg": wind.get("deg"),
            "rain_1h_mm": rain.get("1h", 0.0),
        },
        source_url="https://openweathermap.org/",
    )
