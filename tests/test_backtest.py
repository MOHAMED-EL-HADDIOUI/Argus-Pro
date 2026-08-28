"""End-to-end backtest gate: replay a tiny inline dataset and score it.

Uses the real pipeline (agents + mesh + store) with a synthetic mini-dataset,
so the eval path itself is regression-tested without network.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from eval.metrics import compute_report
from tests.conftest import make_settings


def _mini_dataset(tmp_path: Path) -> Path:
    ds = tmp_path / "mini_quake"
    ds.mkdir(parents=True)
    t0 = datetime(2023, 9, 8, 22, 11, tzinfo=UTC)

    def ev(eid, source, modality, at, payload):
        return {
            "event_id": eid,
            "source": source,
            "modality": modality,
            "occurred_at": at.isoformat(),
            "ingested_at": at.isoformat(),
            "payload": payload,
            "source_url": "test://fixture",
        }

    events = [
        ev(
            "q1",
            "usgs",
            "seismic",
            t0,
            {
                "external_id": "q1",
                "magnitude": 6.5,
                "depth_km": 12,
                "place": "Al Haouz",
                "lat": 31.06,
                "lon": -8.42,
                "status": "reviewed",
                "tsunami_flag": 0,
            },
        ),
        ev(
            "s1",
            "synthetic",
            "social",
            t0 + timedelta(seconds=120),
            {
                "text": "I felt violent shaking in Imlil, everyone ran outside",
                "lat": 31.10,
                "lon": -8.40,
                "author": "a",
            },
        ),
        ev(
            "n1",
            "synthetic",
            "news",
            t0 + timedelta(seconds=600),
            {
                "title": "Major earthquake strikes Al Haouz province near Marrakesh",
                "outlet": "reuters.com",
                "summary": "",
                "link": "",
            },
        ),
        # noise: unrelated social chatter -> must NOT become a verified claim
        ev(
            "x1",
            "synthetic",
            "social",
            t0 + timedelta(seconds=300),
            {
                "text": "Great mint tea at the new café in the medina",
                "lat": 31.63,
                "lon": -7.99,
                "author": "b",
            },
        ),
    ]
    with open(ds / "raw_events.jsonl", "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e) + "\n")
    (ds / "ground_truth.json").write_text(
        json.dumps(
            {
                "events": [
                    {
                        "event_id": "q1",
                        "claim_type": "earthquake",
                        "lat": 31.06,
                        "lon": -8.42,
                        "time": t0.isoformat(),
                        "magnitude": 6.5,
                        "name": "Al Haouz",
                        "source": "usgs",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (ds / "thresholds.json").write_text(
        json.dumps({"min_precision": 0.9, "min_recall": 0.9}), encoding="utf-8"
    )
    return ds


async def test_mini_backtest_detects_real_event(settings, tmp_path):
    from argus.replay import run_replay

    ds = _mini_dataset(tmp_path)
    result = await run_replay(ds, make_settings(tmp_path / "replay-store"))
    assert result.events_total == 4
    assert result.observations >= 3
    assert "verified" in result.claims.values()


async def test_metrics_precision_recall(settings, tmp_path):
    from eval.backtest_runner import load_ground_truth

    from argus.replay import run_replay
    from argus.store.db import Database
    from argus.store.repo import Repository

    ds = _mini_dataset(tmp_path)
    store_dir = tmp_path / "replay-store2"
    result = await run_replay(ds, make_settings(store_dir))
    db = Database(make_settings(store_dir))
    claims = await Repository(db.sessions).list_claims(limit=100)
    await db.close()

    gt = load_ground_truth(ds)
    # Replay shifted t0 to "now"; shift GT identically before time matching.
    gt_shift = timedelta(seconds=result.shift_seconds)
    for e in gt:
        e.time += gt_shift
    report = compute_report(ds.name, claims, gt)
    assert report.total_gt_events == 1
    assert report.recall == 1.0, "the real event must be detected"
    assert report.precision == 1.0, "noise must not be verified"
    assert report.gate_passed is False  # gate not yet computed here


def test_threshold_gate_logic():
    from eval.backtest_runner import load_thresholds

    assert load_thresholds(Path("eval/datasets/al_haouz_2023"))["min_precision"] == 0.8
