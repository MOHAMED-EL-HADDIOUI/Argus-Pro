# ADR-0002: Deterministic, time-bucketed claim IDs

Date: 2026-08 · Status: accepted

## Context

Independent agents observe the same real-world event at different times and from
different modalities. Claims need identity that merges those observations
without a coordination service, and replays of historical data must produce the
*same* identity as the live run did.

## Decision

```
claim_id = sha256(f"{claim_type}|{geohash5}|{15_min_bucket}")[:16]
```

- **geohash5** (~5 km × 5 km at mid-latitudes) balances "same event" against
  "distinct events nearby"; geohash7 would split one flood into many claims.
- **15-minute bucket** bounds clock skew between modalities while keeping a
  slow-building crisis (rising river → later flood claim) in separate buckets.
- The ID is a pure function of observation content + time. No DB sequence, no
  random UUID, no ordering requirement.

## Consequences

- Replay determinism: backtests and load tests are idempotent and comparable.
- Merge is trivial: same ID ⇒ merge into existing claim row (upsert).
- Known trade-off: an event spanning a bucket boundary can briefly exist as two
  claims; the critic window and bbox queries treat them as siblings, and this is
  preferred over merging genuinely distinct events.

### Amendment (2026-08): proximity anchoring

Honest coordinates broke the pure-function assumption in practice: eyewitness
GPS, gazetteer geocoding, and agency epicentres describing the *same* event
routinely land in adjacent geohash5 cells or the next 15-minute bucket — and
split claims can never satisfy the ≥2-modality rule, so they silently rot in
`pending` until expiry.

Identity is therefore two-stage:

1. **Anchor lookup**: an observation attaches to the nearest existing claim of
   the same type within `ARGUS_VERIFY_MERGE_RADIUS_KM` (12 km default,
   bounding-box SQL prefilter + haversine), updated inside the anchor window.
2. **Pure-function fallback**: no anchor ⇒ `claim_id` exactly as specified
   above.

Determinism is preserved where it matters: replay processes events in a fixed
order over empty state, so every run picks the same anchors and produces the
same claims (verified by the backtest gate). Only resuming onto a live store
with concurrent writers can diverge. The same proximity query replaced exact-
geohash sibling lookups in the critic pass, which previously matched only
identical cells — i.e., almost never.
