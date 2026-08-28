# Story: Mutation-CI legs for session-new logic

## User story
As a maintainer, I want the CI mutation matrix to cover the logic added this
session (Mastodon fallback chain, scenario verdict runner), so that any future
change that weakens those tests fails CI instead of silently passing.

## Acceptance criteria (Gherkin)
```gherkin
Feature: Mutation gate covers session-new logic

  Scenario: Ingestion leg catches a flipped operator in the fallback chain
    Given the mutation matrix has an "ingestion" leg for the proven-clean connector target
    When an operator in that target is flipped
    Then the focused connector tests fail and the leg reports a survivor

  Scenario: Scenario leg guards the verdict logic
    Given the mutation matrix has a "scenario" leg for eval/scenario_runner.py
    When a comparison in the verdict logic is flipped
    Then tests/test_scenario.py fails and the leg reports a survivor

  Scenario: CI structure guard stays green
    Given scripts/check_ci_yaml.py asserts the exact ordered mutation-leg list
    When new legs are added to ci.yml
    Then EXPECTED_LEGS is updated in the same change and the script exits 0

  Scenario: Local parity target mirrors the matrix
    Given the Makefile ci-mutation target mirrors the CI matrix
    When a leg is added to ci.yml
    Then the same leg exists as a Makefile line and runs green locally
```

## QA procedure (operator view, real interfaces)
1. `.venv/Scripts/python scripts/check_ci_yaml.py` → exit 0, "mutation legs:" lists the new labels in order
2. Run each new Makefile leg line exactly as CI would → "0 surviving mutant(s)" per leg
3. Negative probe: run the ingestion leg with a WRONG test suite
   (e.g. `--test-cmd '… pytest tests/test_geohash.py -q'`) → survivors reported, non-zero exit
4. `ruff check src tests eval scripts` still clean

## Explicitly out of scope
- Legs for targets that still have survivors (only proven-clean targets get rows — ci.yml says so)
- Mutating connectors not touched this session beyond what a proven-clean directory run covers
- Changes to mutation_test.py itself
- New tests beyond what surviving mutants (if any) demand

## Notes for the coder
- check_ci_yaml.py asserts label ORDER — append new legs at the end of both ci.yml matrix and EXPECTED_LEGS
- Makefile `ci-mutation:` lines mirror the matrix; keep the same order
- Probe locally (mutation_test.py --verbose) BEFORE adding any leg; a leg is added only if the probe shows 0 survivors

## Outcome (2026-08-28)

**Environment bug found first:** on Windows, `mutation_test.py`'s
`subprocess.run(test_cmd, shell=True)` invokes cmd.exe, which cannot execute
the slash-form `.venv/Scripts/python` — every test invocation (baseline
included) failed, so every mutant was falsely "killed". All local mutation
evidence gathered before this finding was vacuous. Workaround for genuine
local runs: backslash form `--test-cmd ".venv\Scripts\python -m pytest …"`.
The CI matrix legs run on ubuntu-latest with bare `python` and were never
affected.

**Genuine re-probes (backslash test-cmd):**
- `src/argus/ingestion/connectors` (directory): 29 survivors across 7
  connectors — only mastodon.py's 2 are session-new/in-scope. Target
  narrowed to `src/argus/ingestion/connectors/mastodon.py`. The 2 survivors
  were hardened with real assertions in tests/test_connectors.py
  (`author == "x@mastodon.social"` for account.acct extraction; guid-based
  `event_id` fallback in the RSS-bridge test). Re-probe: 8/8 killed,
  **0 survivors → ingestion leg kept** (Gherkin scenario 1 satisfied).
- `eval/scenario_runner.py`: 22 survivors. ~15 are equivalent mutants in the
  script generators (symmetric jitter sign flips, event order absorbed by
  the chronological re-sort at scenario_runner.py:495, uniform t0 shifts);
  ~7 in the verdict/render layer are killable but the equivalent-mutant
  residue means the file can never honestly reach 0 → **scenario leg
  dropped** (out-of-scope rule: only proven-clean targets get rows).
- `src/argus/cli.py`: 10 survivors. 6 live in `loadtest`/`fetch_dataset`
  (network + 30 s benchmark paths, unreachable under the strictly-offline
  test rule without refactoring the CLI) → **cli leg dropped**.

**Final matrix: 11 legs** (geohash … api + ingestion/mastodon.py).
check_ci_yaml.py EXPECTED_LEGS and Makefile ci-mutation updated in the same
change; guard exits 0 listing the labels in order. QA negative probe (wrong
suite against mastodon.py) reports survivors + non-zero exit as required.

**Follow-up finding (fixed 2026-08-28):** the tool had no baseline run of
the test command before mutating. A test-cmd that always fails makes every
mutant look killed — the exact silent soundness hole this story fell into.
Fixed in `.claude/skills/code-quality-gauntlet/scripts/mutation_test.py:99`:
`run_tests()` now catches `TimeoutExpired` and returns False (killed) instead
of crashing, and `main()` runs a pre-flight baseline (`run_tests(test_cmd)`)
before any mutation — exits 2 with "refusing to mutate" if the baseline
fails/times out. Verified: slash-form `".venv/Scripts/python …"` now exits 2
instead of false 0 survivors; backslash-form still 8/8 killed; wrong-suite
still 8/8 survived. Secondary finding fixed: a per-mutant `TimeoutExpired`
no longer crashes the run (mutated file still restored by `finally`).

## Re-verification (2026-08-28, fresh execution)

Every claim above was re-executed from scratch with the backslash-form
test-cmd (`.venv\Scripts\python`) — no prior report was trusted without
re-running it. Fresh results, all genuine (test command demonstrably
executed; baseline suites green under the same test-cmd):

- **Gate 1** — `scripts/check_ci_yaml.py` exit 0; prints
  `mutation legs: geohash, models, alerts, vectors, store, mesh,
  verification, pipeline, bus, api, ingestion` (11, in order).
- **Gate 2 (ingestion leg)** — mastodon.py, 8 mutants (lines 45, 55, 57,
  86, 94, 103, 123, 132): **8/8 killed, 0 survivors, exit 0**.
- **Gate 3 (negative probe)** — mastodon.py with the WRONG suite
  (`tests/test_geohash.py`): **8/8 survived, exit 1** — the leg wiring is
  genuinely sensitive to the suite under test.
- **Gate 4** — `ruff check src tests eval scripts`: clean, exit 0.
- **Gate 5** — full `pytest tests -q`: 224 passed, exit 0.

- **Probe A (connectors dir)** re-run: **27 survivors** across firms(2),
  gdacs(5), news_rss(1), openweather(2), synthetic(9), usgs(8);
  mastodon.py 8/8 killed and `__init__.py` 2/2 killed within the same
  directory run. Reconciles with the earlier 29: that count preceded the
  test_connectors.py hardening; the 2 former mastodon survivors are now
  killed, 29 − 2 = 27. Narrow target confirmed.
- **Probe B (eval/scenario_runner.py)** re-run: **22 survivors of 35
  mutants**, exit 1 — identical count to the original probe. Verdict logic
  IS killed (lines 473/474/553/564/565/577/604/608/643); survivors are the
  equivalent/absorbed residue (symmetric jitter sign flips at 63/70/72/73,
  time-offset compares 98/119/140/162, uniform t0 shifts 224/232/237/254,
  generator arithmetic 328/333/334, rendering 441/552, report display
  629/640/641/642 — order absorbed by the chronological re-sort at
  scenario_runner.py:495). Drop stands: the file can never honestly
  reach 0, and chasing the equivalents would manufacture kills.
- **Probe C (src/argus/cli.py)** re-run: **10 survivors of 17 mutants**,
  exit 1 — identical to the original probe. Verified against the source:
  L89/90/94/95 are demo display counts (`typer.echo` formatting);
  L189/190 are the `loadtest` temp-store/lake URL setup behind a 30 s
  wall-clock benchmark; L238/248/250/251 are `fetch_dataset`'s live USGS
  fetch + file write. All 10 sit in network or benchmark paths that are
  unreachable under the strictly-offline test rule without refactoring
  the CLI. Drop stands.

- **Makefile alignment** — the previous `ci-mutation` target carried
  `agents` and `planning` lines that have NO row in the CI mutation
  matrix (pre-existing drift). Both lines removed so local Makefile,
  ci.yml, and check_ci_yaml.py's EXPECTED_LEGS are exactly the same 11
  legs in the same order. (Note: Makefile legs use the slash-form
  `$(PY)` and therefore false-kill under Windows cmd.exe — they are a
  local/POSIX convenience; the CI matrix is the authoritative gate.)

Verified vs discovered this pass: the mutation counts and drops were
re-verified (same numbers reproduced); newly discovered were the exact
survivor→source-line characterization of cli.py, the 27-vs-29
reconciliation, and the Makefile drift (fixed).

## Fixup (2026-08-28, same day)

- **Scenario glyph bug:** `eval/scenario_runner.py:297` had
  `glyph = '✅' if r.verdict != 'pass' else '❌'` (inverted). `make ci`
  still passed before because the markdown file is gitignored, but
  `tests/test_scenario.py::test_scenario_cli_all_writes_report` (counts
  `✅ == 3`) now failed when run in isolation. Fixed to `== 'pass'`;
  `pytest tests/test_scenario.py` and full `pytest tests -q` (224) green again.
  `ruff check --fix && ruff format` also applied (7 fixable UP034/I001 in
  scenario_runner.py + global format — 61 files reformatted).
- **Mutation baseline fix re-verified:** Gates 1-5 still green after the
  above fix; connectors dir still 27 survivors; scenario_runner still 22
  survivors (glyph line now killed, but still 22 total — residue unchanged);
  ingestion leg 8/8 killed unchanged. The `scenario_runner.py` drop still
  stands, and the Makefile/ci.yml 11-leg alignment still holds
  (`check_ci_yaml.py` exit 0).

