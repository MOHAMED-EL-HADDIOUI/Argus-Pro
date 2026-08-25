# ADR-0008: Deterministic priority ranking for response planning

Date: 2026-08 · Status: accepted

## Context

Which verified claims get scarce response assets first? The answer must be
explainable to operators and reproducible in audits — an opaque learned ranker
is a liability when lives and budgets are at stake.

## Decision

```
priority = severity × population_proxy × exp(−age_hours / 6) × 1 / (1 + distance_km / 100)
```

- **severity**: max observed severity of the claim's evidence.
- **population_proxy**: static gazetteer proximity (city within bbox), a
  deliberately crude but honest stand-in for real exposure data.
- **recency decay** (τ = 6 h): stale claims sink without deletion.
- **distance falloff**: assets respond locally first.

Asset bases are declarative data (name, coordinates, capabilities). The LLM may
write the *rationale sentence* attached to each plan item (ADR-0004); it never
computes the numbers.

## Consequences

- Every plan item carries the arithmetic that produced it — auditable.
- Swapping in real exposure rasters or OR-style assignment is a data + module
  change, not a redesign.
