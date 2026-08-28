"""Dataset builder: 2023 Al Haouz (Morocco) earthquake backtest fixture.

Composition (documented honestly in README.md):
  * seismic  — REAL events from the USGS FDSN archive (no key, public domain)
  * social/news/official — SYNTHETIC reconstructions derived from each real
    event's public timeline, clearly labelled `synthetic-reconstruction` in
    every payload. They model what the real feeds would have carried, so the
    multi-modality consensus path can be exercised offline and reproducibly.

Ground truth = the real USGS catalog events with M >= min_gt_magnitude.

Usage:
  python -m eval.datasets.build_al_haouz [--min-mag 3.0] [--gt-mag 5.5]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx  # noqa: E402

from argus.domain.enums import Modality  # noqa: E402
from argus.domain.ids import event_id  # noqa: E402
from argus.domain.models import RawEvent  # noqa: E402
from argus.ingestion.connectors.usgs import fetch_fdsn_history  # noqa: E402

DATASET_DIR = Path(__file__).parent / "al_haouz_2023"

# Eyewitness-style social templates (synthetic reconstructions)
_SOCIAL = [
    (
        "I felt violent shaking in Imlil, walls cracked, everyone ran outside #earthquake",
        "eyewitness",
        0.9,
    ),
    ("Just felt the building sway hard here in Asni — that was strong", "eyewitness", 0.85),
    ("Dust clouds rising over the High Atlas foothills after the shaking", "eyewitness", 0.7),
    (
        "Hearing reports of collapsed houses near the epicenter, rescue teams moving",
        "secondhand",
        0.6,
    ),
    ("My family in Marrakesh says the old medina has damage", "secondhand", 0.55),
    (
        "Rumors that a bigger one is coming — no official source, treat as speculation",
        "speculation",
        0.2,
    ),
]
_NEWS = [
    (
        "reuters.com",
        "Strong earthquake strikes Morocco's High Atlas near Marrakesh — significant damage reported",
    ),
    ("afp.com", "Major quake hits Al Haouz province, Morocco; tremors felt across the region"),
    ("bbc.co.uk", "Morocco earthquake: rescue teams deploy to remote Atlas villages"),
    ("aljazeera.com", "Deadly earthquake strikes central Morocco, aftershocks continue"),
    ("moroccoworldnews.com", "Earthquake felt in Marrakesh, authorities assessing damage"),
]
_NOISE_SOCIAL = [
    "Beautiful sunset hike in the Atlas mountains today #morocco",
    "New café opened in Marrakesh medina, great mint tea",
    "Traffic is terrible in Casablanca this evening",
    "Photos from last week's trip to the Sahara",
]
_HOAX_SOCIAL = "That earthquake news is a hoax, nothing happened here #fakenews"


def synth_social(at: datetime, lat: float, lon: float, rng: random.Random) -> list[RawEvent]:
    events = []
    picks = rng.sample(_SOCIAL, k=min(4, len(_SOCIAL)))
    for i, (text, _spec, _conf) in enumerate(picks):
        events.append(
            RawEvent(
                event_id=event_id("synthetic-social", f"{at.isoformat()},{i},{rng.random():.4f}"),
                source="synthetic",
                modality=Modality.SOCIAL,
                occurred_at=at + timedelta(seconds=rng.uniform(60, 900)),
                payload={
                    "text": text,
                    "hashtag": "earthquake",
                    "author": f"syn-user{i}",
                    "lat": lat + rng.uniform(-0.08, 0.08),
                    "lon": lon + rng.uniform(-0.08, 0.08),
                    "reconstruction": True,
                },
                source_url="synthetic://social-reconstruction",
            )
        )
    # Noise + one hoax post (the critic should suppress the hoax influence)
    noise_at = at + timedelta(minutes=rng.uniform(2, 30))
    events.append(
        RawEvent(
            event_id=event_id("synthetic-social-noise", str(noise_at)),
            source="synthetic",
            modality=Modality.SOCIAL,
            occurred_at=noise_at,
            payload={
                "text": rng.choice(_NOISE_SOCIAL),
                "hashtag": "morocco",
                "author": "syn-noise",
                "lat": lat + rng.uniform(-0.3, 0.3),
                "lon": lon + rng.uniform(-0.3, 0.3),
                "reconstruction": True,
            },
            source_url="synthetic://social-reconstruction",
        )
    )
    return events


def synth_news(at: datetime, lat: float, lon: float, rng: random.Random) -> list[RawEvent]:
    outlet, title = _NEWS[rng.randrange(len(_NEWS))]
    return [
        RawEvent(
            event_id=event_id("synthetic-news", f"{at.isoformat()},{outlet}"),
            source="synthetic",
            modality=Modality.NEWS,
            occurred_at=at + timedelta(seconds=rng.uniform(300, 2400)),
            payload={
                "title": title,
                "summary": "Synthetic reconstruction of coverage for the real event.",
                "outlet": outlet,
                "link": "synthetic://news-reconstruction",
                "reconstruction": True,
            },
            source_url="synthetic://news-reconstruction",
        )
    ]


def synth_official(
    at: datetime, lat: float, lon: float, magnitude: float, rng: random.Random
) -> list[RawEvent]:
    if magnitude < 6.5:
        return []
    return [
        RawEvent(
            event_id=event_id("synthetic-official", f"{at.isoformat()},gdacs"),
            source="synthetic",
            modality=Modality.OFFICIAL,
            occurred_at=at + timedelta(seconds=rng.uniform(600, 1800)),
            payload={
                "hazard": "earthquake",
                "alert_level": "red" if magnitude >= 7.0 else "orange",
                "severity_value": min(1.0, magnitude / 8.0),
                "country": "Morocco",
                "title": f"GDACS reconstruction: M{magnitude:.1f} earthquake Al Haouz",
                "lat": lat,
                "lon": lon,
                "reconstruction": True,
            },
            source_url="synthetic://official-reconstruction",
        )
    ]


def synth_weather(at: datetime, lat: float, lon: float, rng: random.Random) -> list[RawEvent]:
    """Benign weather near the events (no severe thresholds crossed)."""
    return [
        RawEvent(
            event_id=event_id("synthetic-weather", f"{at.isoformat()},wx"),
            source="synthetic",
            modality=Modality.WEATHER,
            occurred_at=at + timedelta(seconds=rng.uniform(0, 600)),
            payload={
                "city": "Marrakesh",
                "lat": lat + 0.2,
                "lon": lon + 0.2,
                "condition": "Clear",
                "description": "clear sky (reconstruction)",
                "temp_c": 27.0,
                "humidity": 28,
                "wind_speed_ms": 3.0,
                "wind_deg": 220,
                "rain_1h_mm": 0.0,
                "reconstruction": True,
            },
            source_url="synthetic://weather-reconstruction",
        )
    ]


async def build(min_mag: float, gt_mag: float, seed: int = 7) -> None:
    rng = random.Random(seed)
    start = datetime(2023, 9, 8, 20, 0, tzinfo=UTC)
    end = start + timedelta(days=3)
    bbox = (29.0, 33.0, -11.0, -6.0)

    async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
        real_events = await fetch_fdsn_history(client, start, end, min_magnitude=min_mag, bbox=bbox)

    if not real_events:
        raise SystemExit("USGS returned no events — check network access")

    all_events: list[RawEvent] = list(real_events)
    ground_truth = []
    for ev in real_events:
        mag = ev.payload.get("magnitude") or 0.0
        if mag >= gt_mag:
            ground_truth.append(
                {
                    "event_id": ev.payload["external_id"],
                    "claim_type": "earthquake",
                    "lat": ev.payload["lat"],
                    "lon": ev.payload["lon"],
                    "time": ev.occurred_at.isoformat(),
                    "magnitude": mag,
                    "name": ev.payload.get("place", ""),
                    "source": "usgs",
                }
            )
            # Corroborating reconstruction streams around each GT event
            all_events += synth_social(ev.occurred_at, ev.payload["lat"], ev.payload["lon"], rng)
            all_events += synth_news(ev.occurred_at, ev.payload["lat"], ev.payload["lon"], rng)
            all_events += synth_official(
                ev.occurred_at, ev.payload["lat"], ev.payload["lon"], mag, rng
            )
            all_events += synth_weather(ev.occurred_at, ev.payload["lat"], ev.payload["lon"], rng)
    # A standalone hoax post with no real event behind it (should stay unverified)
    hoax_t = start + timedelta(hours=30)
    all_events.append(
        RawEvent(
            event_id=event_id("synthetic-hoax", str(hoax_t)),
            source="synthetic",
            modality=Modality.SOCIAL,
            occurred_at=hoax_t,
            payload={
                "text": "Hearing about flooding in Marrakesh, might be serious #flood (rumor)",
                "hashtag": "flood",
                "author": "syn-hoax",
                "lat": 31.63,
                "lon": -7.99,
                "reconstruction": True,
            },
            source_url="synthetic://social-reconstruction",
        )
    )

    all_events.sort(key=lambda e: e.occurred_at)

    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    with open(DATASET_DIR / "raw_events.jsonl", "w", encoding="utf-8") as f:  # noqa: ASYNC230 - one-shot dataset write
        for ev in all_events:
            f.write(ev.model_dump_json() + "\n")
    with open(DATASET_DIR / "ground_truth.json", "w", encoding="utf-8") as f:  # noqa: ASYNC230 - one-shot dataset write
        json.dump(
            {
                "event": "2023 Al Haouz earthquake, Morocco",
                "documentation": "README.md",
                "ground_truth_source": "USGS FDSN event archive (public domain)",
                "events": ground_truth,
            },
            f,
            indent=2,
        )
    (DATASET_DIR / "thresholds.json").write_text(
        json.dumps({"min_precision": 0.8, "min_recall": 0.6}, indent=2), encoding="utf-8"
    )
    print(
        f"dataset: {len(all_events)} raw events ({len(real_events)} real USGS), "
        f"{len(ground_truth)} ground-truth events -> {DATASET_DIR}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-mag", type=float, default=3.5)
    parser.add_argument("--gt-mag", type=float, default=5.5)
    args = parser.parse_args()
    asyncio.run(build(args.min_mag, args.gt_mag))
