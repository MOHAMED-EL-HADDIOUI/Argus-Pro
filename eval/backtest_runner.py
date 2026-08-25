"""Backtest runner — replay + score + CI gate.

The eval harness is a CI gate, not a side script: `eval-gate.yml` fails the
build when precision/recall regress below the dataset's checked-in thresholds
(docs/evaluation.md).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

from argus.config import Settings
from argus.replay import run_replay
from argus.store.repo import Repository
from eval.metrics import EvalReport, GroundTruthEvent, compute_report

logger = logging.getLogger(__name__)


def load_ground_truth(dataset_dir: Path) -> list[GroundTruthEvent]:
    with open(dataset_dir / "ground_truth.json", encoding="utf-8") as f:
        data = json.load(f)
    return [
        GroundTruthEvent(
            event_id=e["event_id"],
            claim_type=e["claim_type"],
            lat=e["lat"],
            lon=e["lon"],
            time=datetime.fromisoformat(e["time"]),
            magnitude=e.get("magnitude"),
            name=e.get("name", ""),
            source=e.get("source", "usgs"),
        )
        for e in data["events"]
    ]


def load_thresholds(dataset_dir: Path) -> dict:
    path = dataset_dir / "thresholds.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"min_precision": 0.8, "min_recall": 0.6}


class BacktestRunner:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def run(self, dataset_dir: Path) -> EvalReport:
        replay = await run_replay(dataset_dir, self.settings)
        ground_truth = load_ground_truth(dataset_dir)
        # Replay shifted dataset t0 to "now"; shift GT by the same offset so
        # time matching measures pipeline behaviour, not calendar distance.
        if replay.shift_seconds:
            gt_shift = timedelta(seconds=replay.shift_seconds)
            for e in ground_truth:
                e.time += gt_shift
        # Fresh repo read: replay closed its pipeline; open a standalone one
        # for reads only (same SQLite file / store URL).
        from argus.store.db import Database

        db = Database(self.settings)
        repo = Repository(db.sessions)
        claims = await repo.list_claims(limit=100000)
        await db.close()

        report = compute_report(
            dataset_dir.name,
            claims,
            ground_truth,
            max_distance_km=50.0,
            max_time_hours=2.0,
        )
        thresholds = load_thresholds(dataset_dir)
        reasons: list[str] = []
        if report.precision < thresholds.get("min_precision", 0.8):
            reasons.append(
                f"precision {report.precision:.3f} < gate {thresholds['min_precision']}"
            )
        if report.recall < thresholds.get("min_recall", 0.6):
            reasons.append(f"recall {report.recall:.3f} < gate {thresholds['min_recall']}")
        report.gate_reasons = reasons
        report.gate_passed = not reasons
        self._write_reports(report, dataset_dir)
        return report

    def _write_reports(self, report: EvalReport, dataset_dir: Path) -> None:
        out = Path("data/eval")
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{dataset_dir.name}_report.json").write_text(
            json.dumps(report.to_dict(), indent=2, default=str), encoding="utf-8"
        )
        logger.info("eval report written to data/eval/%s_report.json", dataset_dir.name)


def _main() -> int:
    import argparse
    import asyncio

    parser = argparse.ArgumentParser(
        description="Replay a labelled dataset through the pipeline and gate on precision/recall"
    )
    parser.add_argument("dataset", help="dataset name under eval/datasets/, e.g. al_haouz_2023")
    parser.add_argument("--strict", action="store_true", help="exit non-zero when the gate fails")
    args = parser.parse_args()

    dataset_dir = Path(__file__).resolve().parent / "datasets" / args.dataset
    if not dataset_dir.exists():
        print(f"dataset not found: {dataset_dir}")
        return 2

    import shutil

    # Isolated eval state: claims/trust rows from a live instance or a
    # previous run must never leak into scoring — backtests are reproducible
    # by construction (docs/evaluation.md §5).
    import tempfile

    from argus.config import get_settings

    base = get_settings()
    tmp = Path(tempfile.mkdtemp(prefix="argus-eval-"))
    settings = base.model_copy(deep=True)
    settings.store.url = f"sqlite+aiosqlite:///{(tmp / 'eval.db').as_posix()}"
    settings.lake.url = str(tmp / "lake")
    try:
        report = asyncio.run(BacktestRunner(settings).run(dataset_dir))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps(report.to_dict(), indent=2, default=str))
    return 1 if (args.strict and not report.gate_passed) else 0


if __name__ == "__main__":
    raise SystemExit(_main())
