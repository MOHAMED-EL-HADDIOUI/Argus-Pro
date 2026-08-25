# Evaluation methodology

ARGUS claims are only as good as the honesty of their measurement. This document
states exactly what the numbers in `README.md` mean and do **not** mean.

## The eval gate

`eval-gate.yml` replays a labelled dataset through the full pipeline (replay →
perception → verification) and fails CI when:

```
precision < min_precision  (dataset thresholds.json, default 0.80)
recall    < min_recall     (default 0.60)
```

A claim counts as a **true positive** if it matches a ground-truth event within
50 km **and** 2 h (greedy one-to-one matching, cost = d/50km + Δt/2h). The
thresholds live *with* the dataset so each dataset owns its own bar.

## Dataset: `al_haouz_2023`

The 2023 M6.8 Al Haouz (Morocco) earthquake, with honest provenance:

| Stream      | Provenance |
|-------------|------------|
| Seismic     | **Real** — USGS FDSN event query, 2023-09-08 → 11, M ≥ 3.5 |
| Social      | Synthetic reconstruction — labelled eyewitness / secondhand / speculation / noise / hoax templates seeded from the real event's timeline and geography |
| News        | Synthetic headlines across outlet tiers (wire / major / unknown) |
| Official    | Synthetic government statements for M ≥ 6.5 |
| Ground truth| USGS events with M ≥ 5.5 |

Why synthetic corroboration? Because there is no free, geo-located corpus of
Mastodon/News coverage from 2023-09-08 that we can redistribute. The synthetic
streams are labelled at generation time, so precision against *real* seismic
ground truth measures exactly what ARGUS is supposed to measure: does the
verification mesh reject noise/hoaxes while keeping true events?

## What the numbers do not say

- They do not measure performance on modern social media text.
- The synthetic generator shares vocabulary assumptions with the deterministic
  extractors (both written by us) — this inflates absolute precision vs. wild
  data. The gate exists to catch *regressions*, not to promise production
  accuracy.
- Time-to-verify (`median_ttv_s`) is replay-relative: dataset t0 shifted to
  "now", so it measures pipeline latency structure, not wall-clock alerting.
- Load-test throughput is one Python process driving the serial direct path
  over SQLite — a floor, not a ceiling. It deliberately excludes Kafka/Postgres
  deployment ([ADR-0001]) and batched persistence. Reproducibility rule: the
  backtest and loadtest always run against a fresh temporary store, so numbers
  never depend on accumulated local state.

## Adding a dataset

1. `eval/datasets/build_<name>.py` writes `raw_events.jsonl`,
   `ground_truth.json`, `thresholds.json` into `eval/datasets/<name>/`.
2. Document provenance honestly in that directory's README.
3. Run: `python -m eval.backtest_runner <name> --strict`.
