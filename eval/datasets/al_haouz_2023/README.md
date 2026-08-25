# Dataset: 2023 Al Haouz earthquake (Morocco)

Backtest fixture for the ARGUS evaluation harness. Rebuilt reproducibly with:

```bash
python -m eval.datasets.build_al_haouz
```

## Composition — read this before citing any number

| Stream | Provenance |
|---|---|
| `seismic` | **Real data** — USGS FDSN event archive, 2023-09-08 → 2023-09-11, M ≥ 3.5, bbox 29–33N / 11–6W. Public domain. |
| `social`, `news`, `official`, `weather` | **Synthetic reconstructions** — generated around each real catalog event to model what those feeds would plausibly have carried. Every payload is labelled `"reconstruction": true` and `source_url` starts with `synthetic://`. |

Ground truth (`ground_truth.json`) is the **real USGS catalog** (events M ≥ 5.5),
not the synthetic streams — so precision measures whether the system verifies
claims that correspond to real events, and recall measures whether the real
events were detected.

## Why synthetic corroborating streams?

Public social/news archives for the event are not re-distributable at feed
granularity. Rather than fabricate "real-looking" data and blur provenance,
the fixture is explicit: the *signal spine* (times, magnitudes, locations) is
real USGS data; the *corroborating chatter* is labelled simulation. This keeps
backtests reproducible forever (no live-API drift) while staying honest about
what is measured: **the consensus/verification logic**, not the fidelity of
any particular feed.

## Files

* `raw_events.jsonl` — one `RawEvent` per line, time-ordered
* `ground_truth.json` — real USGS events (M ≥ 5.5) with times/locations
* `thresholds.json` — CI gate: `min_precision`, `min_recall`

## Matching rule

A verified claim matches a ground-truth event when claim type equals, distance
≤ 50 km, and first observation within ±2 h of the event (see `eval/metrics.py`).
