# ADR-0003: Noisy-OR consensus with a modality floor and an escalation band

Date: 2026-08 · Status: accepted

## Context

The core differentiator of ARGUS is *not being confidently wrong*. Single-source
crisis reports are frequently wrong (hoaxes, stale satellite passes, confused
eyewitnesses), yet demanding unanimity would be too slow. The verifier needs a
fusion rule that rewards independent corroboration, tolerates weak individual
signals, and has an explicit "not sure" output.

## Decision

For claim *c* with supporting observations *(wᵢ, cᵢ)* — trust weight × confidence:

```
score(c) = critic_penalty × [ 1 − Π (1 − wᵢ·cᵢ) ]
```

Decision policy:

| Condition                                    | Outcome                    |
|----------------------------------------------|----------------------------|
| score ≥ 0.70 **and** ≥ 2 distinct modalities  | `verified`                 |
| 0.55 ≤ score < 0.70                          | `escalated` → human review |
| otherwise                                     | stays/reverts to `pending` |
| contradiction flagged by critic at high score | escalate instead of verify |

## Consequences

- Two mediocre-but-independent sources verify what one excellent source cannot
  — by design. The modality floor is the anti-single-point-of-failure rule.
- The escalation band makes uncertainty a *first-class output* surfaced to
  humans, not a hidden threshold artifact.
- Noisy-OR assumes conditional independence of sources; correlated syndication
  (many outlets carrying the same wire story) is mitigated by news outlet
  tiering (ADR-0009) and the near-duplicate filter.
