"""SatelliteAgent — clusters FIRMS hotspots into single fire events.

One RawEvent = one satellite pass = one clustering unit (stateless, so the
agent is trivially parallel). Confidence = cluster size x FIRMS' own
confidence field. Spread direction is estimated from the drift of a cell's
cluster centroid between consecutive passes (the only cross-event state).
"""

from __future__ import annotations

from datetime import UTC, datetime

from argus.agents.base import BaseAgent
from argus.bus.topics import TOPICS
from argus.config import Settings
from argus.domain.enums import Modality
from argus.domain.geohash import encode, haversine_km
from argus.domain.models import Location, Observation, RawEvent

CLUSTER_RADIUS_KM = 5.0  # hotspots within this distance of a centroid join it


def cluster_hotspots(hotspots: list[dict]) -> list[list[dict]]:
    """Greedy clustering: nearest open centroid within radius, else new cluster."""
    clusters: list[list[dict]] = []
    centroids: list[tuple[float, float]] = []
    for hs in hotspots:
        lat, lon = float(hs["lat"]), float(hs["lon"])
        best_i, best_d = -1, 1e9
        for i, (clat, clon) in enumerate(centroids):
            d = haversine_km(lat, lon, clat, clon)
            if d < best_d:
                best_i, best_d = i, d
        if best_i >= 0 and best_d <= CLUSTER_RADIUS_KM:
            clusters[best_i].append(hs)
            pts = clusters[best_i]
            centroids[best_i] = (
                sum(float(p["lat"]) for p in pts) / len(pts),
                sum(float(p["lon"]) for p in pts) / len(pts),
            )
        else:
            clusters.append([hs])
            centroids.append((lat, lon))
    return clusters


class SatelliteAgent(BaseAgent):
    agent_id = "SatelliteAgent-v1"
    modality = Modality.SATELLITE.value
    input_topic = TOPICS.raw_satellite

    def __init__(self, settings: Settings, bus, lake) -> None:
        super().__init__(settings, bus, lake)
        self._last_pass: dict[str, tuple[float, float]] = {}  # geohash6 -> centroid

    async def ingest(self, raw: RawEvent) -> list[Observation]:
        hotspots = raw.payload.get("hotspots") or []
        if not hotspots:
            return []
        observations: list[Observation] = []
        for cluster in cluster_hotspots(hotspots):
            obs = self._cluster_observation(cluster)
            if obs:
                observations.append(obs)
        return observations

    def _cluster_metrics(
        self, cluster: list[dict]
    ) -> tuple[float, float, int, float, float, datetime]:
        clat = sum(float(p["lat"]) for p in cluster) / len(cluster)
        clon = sum(float(p["lon"]) for p in cluster) / len(cluster)
        fir_conf = max(float(p.get("confidence", 0.7)) for p in cluster)
        frp = max((p.get("frp") or 0.0) for p in cluster)
        acquired = max(
            (datetime.fromisoformat(p["acquired"]) if p.get("acquired") else datetime.now(UTC))
            for p in cluster
        )
        return clat, clon, len(cluster), fir_conf, frp, acquired

    def _cluster_observation(self, cluster: list[dict]) -> Observation | None:
        clat, clon, size, fir_conf, frp, acquired = self._cluster_metrics(cluster)
        cell = encode(clat, clon, 6)
        confidence = min(0.95, 0.45 + 0.05 * min(size, 8) + 0.15 * fir_conf)
        spread = self._spread_direction(cell, clat, clon)
        severity = min(1.0, 0.3 + 0.05 * min(size, 10) + min(frp, 50) / 100.0)
        return Observation(
            agent_id=self.agent_id,
            modality=Modality.SATELLITE,
            claim_type="fire",
            location=Location(lat=clat, lon=clon),
            timestamp=acquired,
            confidence=round(confidence, 3),
            summary=(
                f"Active fire cluster: {size} thermal hotspot(s) near {clat:.2f},{clon:.2f}{spread}"
            ),
            severity=round(severity, 3),
            extras={"cluster_size": size, "max_frp_mw": frp, "geohash6": cell},
        )

    def _spread_direction(self, cell: str, clat: float, clon: float) -> str:
        prev = self._last_pass.get(cell)
        self._last_pass[cell] = (clat, clon)
        if prev is None:
            return ""
        dlat, dlon = clat - prev[0], clon - prev[1]
        if abs(dlat) < 0.01 and abs(dlon) < 0.01:
            return ""
        ns = "north" if dlat > 0 else "south"
        ew = "east" if dlon > 0 else "west"
        return f", drifting {ns}-{ew}"
