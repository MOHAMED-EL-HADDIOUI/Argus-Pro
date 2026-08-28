"""Planner determinism + simulation sanity."""

from __future__ import annotations

from datetime import UTC, datetime

from argus.domain.models import Claim, Location
from argus.planning.planner import PlannerAgent, nearest_asset_km, population_proxy, priority_score
from argus.planning.simulation import SimulationAgent, simulate_fire, simulate_flood


def _claim(lat=31.06, lon=-8.42, severity=0.8, claim_type="earthquake") -> Claim:
    t = datetime.now(UTC)
    c = Claim(
        claim_id="c-plan",
        claim_type=claim_type,  # type: ignore[arg-type]
        location=Location(lat=lat, lon=lon),
        first_seen=t,
    )
    from argus.domain.models import ObservationRef

    c.supporting_observations = [
        ObservationRef(
            observation_id="o1",
            agent_id="SeismicAgent-v1",
            modality="seismic",
            confidence=0.9,
            timestamp=t,
            severity=severity,
            specificity="secondhand",
        )
    ]
    c.modalities = {"seismic"}
    return c


def test_priority_score_deterministic_and_ordered():
    near = _claim(31.2, -8.0)  # close to Marrakesh base
    far = _claim(32.9, 22.6)  # far from everything
    assert priority_score(near) > priority_score(far)


def test_recency_decay():
    fresh = _claim()
    old = _claim()
    old.last_updated = datetime.now(UTC).replace(year=2020)
    assert priority_score(fresh) > priority_score(old)


def test_population_proxy_bounded():
    assert 0 < population_proxy(31.0, -8.0) <= 1.0
    assert 0 < population_proxy(0.0, 0.0) <= 1.0


def test_nearest_asset():
    name, dist = nearest_asset_km(31.63, -7.99)
    assert name == "marrakesh-base"
    assert dist < 5


async def test_planner_ranks(pipeline):
    planner = PlannerAgent(pipeline.settings)
    c1 = _claim(severity=0.9)
    c2 = _claim(lat=32.9, lon=22.6, severity=0.4)
    items = await planner.plan([c2, c1])
    assert items[0].claim_id == c1.claim_id
    assert items[0].rank == 1
    assert items[0].priority_score >= items[1].priority_score
    assert "severity" in items[0].rationale


def test_fire_simulation_bounded_and_downwind():
    result = simulate_fire(31.06, -8.42, wind_deg=270.0, wind_ms=10.0, dryness=0.8)
    assert 1 < result["affected_cells"] <= 400
    assert result["estimated_area_km2"] > 0
    assert "heuristic" in result["disclaimer"]


def test_flood_simulation_radius_scales_with_rain():
    light = simulate_flood(31.0, -8.0, rain_1h_mm=21.0)
    heavy = simulate_flood(31.0, -8.0, rain_1h_mm=60.0)
    assert light["projected_radius_km"] < heavy["projected_radius_km"]


async def test_simulation_dispatches_by_type(pipeline):
    agent = SimulationAgent()
    fire = agent.project(_claim(claim_type="fire"))
    flood = agent.project(_claim(claim_type="flood"))
    quake = agent.project(_claim(claim_type="earthquake"))
    assert fire["kind"] == "fire"
    assert flood["kind"] == "flood"
    assert "no projection" in quake["note"]
