# ADR-0007: Heuristic spread simulation, not a physical model

Date: 2026-08 · Status: accepted

## Context

Planners need "where will this be in 6 hours" for fire and flood. Real models
(WRF-Fire, HEC-RAS) need input data, calibration and compute ARGUS does not
have at edge-deployment time.

## Decision

Two deliberately simple, bounded heuristics over the geohash grid:

- **Fire**: cellular automaton on geohash-7 cells; a cell ignites when a
  weighted neighbour count exceeds threshold, wind shifts ignition probability
  downwind, hard cap 400 cells per run.
- **Flood**: radial growth from the claim centre with saturating radius
  (logistic in elapsed time), capped similarly.

Both are deterministic given (claim, wind, elapsed) so backtests are stable.

## Consequences

- Honest labelling everywhere: output is "indicative spread", never a forecast.
  The API field is `simulation`, the UI labels it as such.
- Bounded compute keeps simulation inside the request path (sub-second).
- Upgrading to a real model later only replaces this module — its interface is
  (claim, hours_ahead) → polygon/affected cells.
