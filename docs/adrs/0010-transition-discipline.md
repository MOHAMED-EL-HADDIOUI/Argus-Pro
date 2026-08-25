# ADR-0010: Transition discipline in the verification mesh

Date: 2026-08 · Status: accepted

## Context

Corroboration re-fires `_reverify` on **every** supporting observation after a
claim reaches a terminal state. Without care, each refresh would:

- push another trust outcome into the EMA (ADR-0006), letting a single claim
  swing an agent's weight many times;
- increment `argus_claims_status_total` once per observation instead of once
  per decision;
- sample verification latency again and again;
- re-trigger alert dispatch downstream.

## Decision

A status change is a **transition** and happens at most once per disposition.
The mesh still publishes every refresh (so dashboards stay live) but tags the
message payload with `transition: bool`. Everything that books an *outcome*
consumes transitions only:

| Consumer | Rule |
| --- | --- |
| Trust EMA | updated only on `pending→verified/rejected` |
| `claims_status` metric | incremented only when `transition=True` |
| Verification-latency histogram | observed only on first verify |
| Alerts consumer | ignores messages where `transition` is falsey |

Human review (`submit_review`) and pending expiry are inherently one-shot and
stay ungated.

## Consequences

- Exactly-one alert dispatch per verified claim, pinned by
  `tests/test_live.py::test_verified_transition_publishes_once`.
- Trust weights move once per real outcome; α=0.10 semantics from ADR-0006 hold.
- The WebSocket pump keeps streaming intermediate score updates (desirable),
  and clients can distinguish decisions via the same field.
