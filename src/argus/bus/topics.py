"""Topic naming. Every topic has a matching dead-letter twin — nothing is
silently dropped: malformed messages land in `<topic>.dlq` with the error."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Topic:
    raw_seismic: str = "raw.seismic.events"
    raw_weather: str = "raw.weather.events"
    raw_social: str = "raw.social.posts"
    raw_satellite: str = "raw.satellite.hotspots"
    raw_news: str = "raw.news.articles"
    raw_official: str = "raw.official.alerts"

    perception: str = "perception.observations"
    claims_pending: str = "verification.claims.pending"
    claims_verified: str = "verification.claims.verified"
    claims_rejected: str = "verification.claims.rejected"
    claims_escalated: str = "verification.claims.escalated"
    alerts: str = "alerts.dispatch"
    plans: str = "plans.proposed"

    def dlq(self, topic: str) -> str:
        return f"{topic}.dlq"


TOPICS = Topic()
