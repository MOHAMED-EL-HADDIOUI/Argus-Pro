"""Validate .github/workflows/ci.yml parses and its jobs are wired."""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
wf = ROOT / ".github" / "workflows" / "ci.yml"
doc = yaml.safe_load(wf.read_text(encoding="utf-8"))

jobs = doc["jobs"]
assert set(jobs) == {"quality", "mutation", "frontend"}, f"unexpected jobs: {sorted(jobs)}"

fe = [s.get("name", s.get("uses")) for s in jobs["frontend"]["steps"]]
for required in ("Install", "Test", "Build (tsc + vite)"):
    assert required in fe, f"frontend job missing step: {required}"

steps = [s.get("name", s.get("uses")) for s in jobs["quality"]["steps"]]
for required in (
    "Ruff",
    "Full test suite + coverage",
    "CRAP score (≤8, real coverage)",
    "Dependency boundaries",
    "Strict backtest gate",
):
    assert required in steps, f"quality job missing step: {required}"

matrix = jobs["mutation"]["strategy"]["matrix"]["include"]
EXPECTED_LEGS = (
    "geohash",
    "models",
    "alerts",
    "vectors",
    "store",
    "mesh",
    "verification",
    "pipeline",
    "bus",
    "api",
    "ingestion",
)
assert len(matrix) == len(EXPECTED_LEGS), (
    f"expected {len(EXPECTED_LEGS)} mutation legs, got {len(matrix)}"
)
assert tuple(leg["label"] for leg in matrix) == EXPECTED_LEGS, "mutation leg labels drifted"
for leg in matrix:
    assert leg["target"] and leg["tests"] and leg["label"]

print("ci.yml OK:", ", ".join(steps))
print("mutation legs:", ", ".join(leg["label"] for leg in matrix))
sys.exit(0)
