"""SimulationAgent — intentionally lightweight near-future risk projection.

Fire spread: cellular-automaton on a geohash-7 grid (~150 m cells) driven by
wind direction/speed and a dryness factor. Flood spread: radial growth from
the claim location scaled by recent rainfall.

This is a decision-support HEURISTIC, not a certified hazard model — stated
plainly in the README (docs/adrs/0007-simulation.md).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from argus.domain.geohash import center, encode, neighbors
from argus.domain.models import Claim

logger = logging.getLogger(__name__)

# geohash-7 cell size ~ 153m x 153m
_STEPS = 6  # projection steps (~30 min horizon at ~5 min/step)


def _wind_offset(wind_deg: float, wind_ms: float) -> tuple[int, int]:
    """Convert meteorological wind direction (FROM which it blows) to a
    grid drift per step, scaled by speed."""
    import math

    strength = min(3, max(1, int(wind_ms // 5) + 1))
    # Wind FROM north pushes fire south (negative row).
    rad = math.radians(wind_deg)
    dlat = -math.cos(rad) * strength
    dlon = -math.sin(rad) * strength
    return dlat, dlon


def _ignite_step(burning: set[str], dlat: float, dlon: float, dryness: float) -> set[str]:
    """Cells newly ignited this tick; downwind neighbours ignite more readily."""
    new: set[str] = set()
    for c in burning:
        clat, clon = center(c)
        for nb in neighbors(c):
            nlat, nlon = center(nb)
            drift = (nlat - clat) * dlat + (nlon - clon) * dlon  # >0 = downwind
            p = 0.25 + 0.25 * dryness + (0.2 if drift > 0 else -0.1)
            if p > 0.35:
                new.add(nb)
    return new


def simulate_fire(
    origin_lat: float,
    origin_lon: float,
    wind_deg: float = 225.0,
    wind_ms: float = 6.0,
    dryness: float = 0.7,
    steps: int = _STEPS,
) -> dict:
    """Return projected affected cells + risk summary after `steps` ticks."""
    burning = {encode(origin_lat, origin_lon, 7)}
    dlat, dlon = _wind_offset(wind_deg, wind_ms)
    # Downwind cells ignite with higher probability; upwind with lower.
    for _ in range(steps):
        burning |= _ignite_step(burning, dlat, dlon, dryness)
        if len(burning) > 400:  # hard cap for safety
            break
    cells = list(burning)
    lats, lons = zip(*[center(c) for c in cells], strict=True)
    area_km2 = len(cells) * 0.023  # ~0.023 km² per geohash-7 cell
    return {
        "kind": "fire",
        "horizon_minutes": steps * 5,
        "affected_cells": len(cells),
        "estimated_area_km2": round(area_km2, 2),
        "bbox": [min(lats), max(lats), min(lons), max(lons)],
        "cells": cells[:500],
        "wind_deg": wind_deg,
        "wind_ms": wind_ms,
        "disclaimer": "heuristic cellular-automaton projection, not a hazard model",
        "generated_at": datetime.now(UTC).isoformat(),
    }


def simulate_flood(
    origin_lat: float, origin_lon: float, rain_1h_mm: float = 30.0, hours: float = 3.0
) -> dict:
    """Radial flood growth: radius grows with rainfall, saturating in time."""
    radius_km = min(8.0, (rain_1h_mm / 20.0) * (1 - 2.718**-hours) * 4.0)
    return {
        "kind": "flood",
        "horizon_hours": hours,
        "projected_radius_km": round(radius_km, 2),
        "center": [origin_lat, origin_lon],
        "disclaimer": "heuristic radial projection, not a hydrological model",
        "generated_at": datetime.now(UTC).isoformat(),
    }


class SimulationAgent:
    agent_id = "SimulationAgent-v1"

    def project(self, claim: Claim, weather: dict | None = None) -> dict:
        weather = weather or {}
        if claim.claim_type.value == "fire":
            return simulate_fire(
                claim.location.lat,
                claim.location.lon,
                wind_deg=float(weather.get("wind_deg", 225.0)),
                wind_ms=float(weather.get("wind_speed_ms", 6.0)),
                dryness=float(weather.get("dryness", 0.7)),
            )
        if claim.claim_type.value == "flood":
            return simulate_flood(
                claim.location.lat,
                claim.location.lon,
                rain_1h_mm=float(weather.get("rain_1h_mm", 30.0)),
            )
        return {
            "kind": claim.claim_type.value,
            "note": "no projection model for this claim type",
            "generated_at": datetime.now(UTC).isoformat(),
        }

    def project_cell(self, cell_geohash7: str) -> dict:
        """Convenience wrapper for grid-cell based callers (tests)."""
        lat, lon = center(cell_geohash7)
        return simulate_fire(lat, lon)
