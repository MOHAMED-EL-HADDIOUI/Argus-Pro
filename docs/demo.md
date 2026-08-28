# ARGUS demo — scripted scenarios, end-to-end

Three scripted scenarios exercise the *full* pipeline offline (ingestion →
perception → verification mesh → critic → trust) in an **isolated temp
store** — your `data/argus.db` is never touched. Each run prints a verdict
and exits non-zero on failure, so the same code path works as a CI gate.

```bash
argus scenario earthquake      # one scenario, human-readable verdict
argus scenario hoax_flood --json-out
argus scenario-all             # all three → writes docs/demo/output.md
make scenario                  # same as scenario-all
```

| Scenario | What it proves | Expected verdict |
|----------|----------------|------------------|
| `earthquake` | A real M6.8 sequence: seismic + social + news + official corroborate → claim **verifies**; every verified claim is multi-modality | ≥ 1 verified, ≥ 2 modalities each |
| `hoax_flood` | Flood rumours auto-verify as social + news pile up, then an official **denial** merges in — the critic's `negation_evidence` flag pulls the penalised score into the **escalation band** (contradicted but plausible → human review, not silent verification) | ≥ 1 escalated, nothing else |
| `lone_signal` | A single eyewitness post is **held pending** — lonely claims never verify regardless of confidence | all pending, none verified |

> Claim IDs are `sha256(type|geohash|15-min bucket)[:16]`, so they differ
> between runs — buckets are wall-clock-relative. Scores and statuses are
> the stable part.

## What to look at

- **`argus scenario earthquake`** — 12 events across 4 modalities. The main
  cluster verifies at ≈0.95 (noisy-OR over trust-weighted confidences). The
  seismic-only hold stays `pending`: high score, one modality — correct
  behaviour, not a bug. Trust weights move off the 0.65 prior via EMA
  (α=0.10) on each verified contribution.
- **`argus scenario hoax_flood`** — the money demo. Three eyewitness posts +
  a Reuters report build a verified-looking flood claim; then civil defense
  says *"no flooding recorded… false alarm"*. The mesh merges the denial
  into the claim, the critic flags `negation_evidence`, and the score is
  multiplied by the critic penalty (0.60): raw ≈0.96 → effective ≈0.58,
  which lands in `[0.55, 0.70)` = **escalated**. Contradicted evidence goes
  to a human — it is never auto-verified and never silently dropped.
- **`argus scenario lone_signal`** — one post, one modality. Score 0.29,
  status `pending`, reason *"awaiting corroboration"*. TTL expiry
  (pending → rejected after 120 min wall-clock) is covered by the mesh unit
  tests, not this fast replay.

## Recorded run (2026-08-28)

`argus scenario-all` on a Windows 11 laptop, no keys, no network:

```text
=== scenario: earthquake ===
events ingested: 12 · observations: 8
  • e8eae8c5b3b5 [earthquake] verified  score=0.95 modalities=news,official,social obs=4
  • 29171edadf7a [earthquake] pending   score=0.90 modalities=seismic obs=2
  • 4cfcbf69cc1c [earthquake] verified  score=0.86 modalities=official,seismic obs=2

trust after:
  NewsAgent-v1                     earthquake  w=0.717
  OfficialAgent-v1                 earthquake  w=0.685
  SeismicAgent-v1                  earthquake  w=0.685
  SocialSignalAgent-v1             earthquake  w=0.626

✓ verdict: PASS
   - 2 verified claim(s) (>= 1)
   - verified claims backed by >= 2 modalities

=== scenario: hoax_flood ===
events ingested: 5 · observations: 5
  • 4441cf53f053 [flood] escalated score=0.58 modalities=news,official,social obs=5
      ⚑ negation_evidence: observation asserts absence: Civil defense: no flooding recorded in Al Haouz val

trust after:
  NewsAgent-v1                     flood       w=0.685
  OfficialAgent-v1                 flood       w=0.650
  SocialSignalAgent-v1             flood       w=0.745

✓ verdict: PASS
   - 1 escalated claim(s) — critic correctly held for review
   - all claim statuses within expected set ['escalated']

=== scenario: lone_signal ===
events ingested: 1 · observations: 1
  • eabba245228f [earthquake] pending   score=0.29 modalities=social obs=1

trust after:
  SocialSignalAgent-v1             earthquake  w=0.650

✓ verdict: PASS
   - all claim statuses within expected set ['pending']
   - no forbidden statuses leaked (['verified'])
```

The full machine-rendered report lives in [`demo/output.md`](demo/output.md).

## Follow the proof trail

Every verdict claim is inspectable — the mesh writes a trace per stage, and
the API exposes it:

```bash
argus serve
curl localhost:8000/claims/<claim_id>/evidence
```

The evidence endpoint returns the observation-level proof: each source's
trust weight and contribution (`w_i · c_i`), the critic flags, and the
perceive/verify timeline. The frontend's claim detail page renders the same
trail.
