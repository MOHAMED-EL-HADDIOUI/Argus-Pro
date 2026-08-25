# ADR-0006: EMA trust scoring per (agent, claim_type)

Date: 2026-08 · Status: accepted

## Context

Agents differ in reliability *per domain*: a seismic feed is authoritative for
earthquakes and useless for floods; a social extractor may be good for fires
and noisy for storms. Trust must adapt from outcomes without batch jobs or a
separate ML service.

## Decision

Exponentially weighted moving average, stored per `(agent_id, claim_type)`:

```
w(t+1) = α·outcome + (1−α)·w(t)        α = 0.10
```

- `outcome ∈ [0,1]` derived from the final disposition of claims the agent
  contributed to (verified=1.0, rejected=0.0; escalated resolves via the human
  decision). Prior = **0.65** — curated connectors start cautious-optimistic,
  and with α=0.10 outcomes dominate within ~10 updates either way.
- Trust weights feed directly into noisy-OR consensus (ADR-0003), so a
  repeatedly wrong agent is automatically down-weighted until its observations
  barely move the score — no hard bans, automatic recovery when it improves.

## Consequences

- Cheap, incremental, explainable: `/agents/trust` exposes every weight and its
  update count on the public API.
- α = 0.10 ≈ effective memory of ~10 outcomes: slow enough to resist one bad
  day, fast enough to demote a broken connector within hours.
- Known limitation: circularity risk (agents verified by agents) is bounded by
  the human review queue and the ≥2-modality rule; fully independent outcome
  labels remain future work (USGS ground truth in backtests).
