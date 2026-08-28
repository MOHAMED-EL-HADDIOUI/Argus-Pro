"""Scripted crisis scenario runner — exercises the full ARGUS pipeline.

The scenario is *honest*: it is labelled `scenario_id`, runs against an
isolated fresh DB/lake (same rule as backtest/loadtest — never against the
dev `data/argus.db`), and emits a deterministic verdict table.

Three scripted scenarios ship by default:

  - earthquake    Al Haouz, Morocco — multi-modality earthquake with social
                  reports, news, weather, official alert. Should VERIFY.
  - hoax_flood    Flood rumours auto-verify as social + news reports pile up,
                  then ESCALATE when an official denial merges into the claim
                  — the critic's negation flag pulls the penalised score into
                  the escalation band ("contradicted but plausible") and the
                  claim is handed to human review, never left verified.
  - lone_signal   A single noisy social report — held PENDING awaiting
                  corroboration (single-modality claims never verify). TTL
                  expiry to REJECTED requires wall-clock elapsed time and is
                  covered by the mesh unit tests, not this fast replay.

The runner is a CLI + a library: tests can import `run_scenario` and assert
on the resulting verdict dict.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from argus.config import Settings
from argus.domain.enums import ClaimStatus, ClaimType, Modality
from argus.domain.ids import event_id
from argus.domain.models import RawEvent

logger = logging.getLogger(__name__)
SCENARIO_CENTER = (31.06, -8.42)


def _jitter(rng, span: float = 0.15) -> tuple[float, float]:
    return (rng.uniform(-span, span), rng.uniform(-span, span))


def script_earthquake(seed: int = 42) -> list[tuple[datetime, RawEvent]]:
    """Multi-modality earthquake scenario: seismic + social + news + official + weather.

    Verdict target: at least one VERIFIED claim under the verify threshold,
    built from ≥3 modalities (seismic + social + official).
    """
    import random as _r

    rng = _r.Random(seed)
    t0 = datetime.now(UTC) - timedelta(hours=2)
    out: list[tuple[datetime, RawEvent]] = []
    counter = 0

    def add(seconds: int, kind: int) -> None:
        nonlocal counter
        counter += 1
        at = t0 + timedelta(seconds=seconds)
        dlat, dlon = _jitter(rng)
        lat = SCENARIO_CENTER[0] + dlat
        lon = SCENARIO_CENTER[1] + dlon
        if kind == 0:
            out.append(
                (
                    at,
                    RawEvent(
                        event_id=event_id("usgs", f"scenario-eq-{counter}"),
                        source="scenario_usgs",
                        modality=Modality.SEISMIC,
                        occurred_at=at,
                        payload={
                            "external_id": f"us6000-{counter:04d}",
                            "magnitude": 6.8,
                            "depth_km": 18.5,
                            "place": "Al Haouz region (scenario)",
                            "lat": lat,
                            "lon": lon,
                            "status": "reviewed",
                            "tsunami_flag": 0,
                            "significance": 800,
                        },
                        source_url="scenario://usgs",
                    ),
                )
            )
        elif kind == 1:
            out.append(
                (
                    at,
                    RawEvent(
                        event_id=event_id("scenario_mastodon", f"scenario-soc-{counter}"),
                        source="scenario_social",
                        modality=Modality.SOCIAL,
                        occurred_at=at,
                        payload={
                            "text": "Strong shaking just hit near Imlil, walls cracked, people in the street #earthquake",
                            "hashtag": "earthquake",
                            "author": f"citizen{counter % 5}",
                            "lat": lat,
                            "lon": lon,
                            "place_name": "High Atlas",
                        },
                        source_url="scenario://social",
                    ),
                )
            )
        elif kind == 2:
            out.append(
                (
                    at,
                    RawEvent(
                        event_id=event_id("scenario_news", f"scenario-news-{counter}"),
                        source="scenario_news",
                        modality=Modality.NEWS,
                        occurred_at=at,
                        payload={
                            "title": "Magnitude 6.8 earthquake strikes Al Haouz province, Morocco",
                            "summary": "Significant damage reported across the High Atlas region.",
                            "outlet": "reuters.com",
                            "link": "scenario://article",
                            "lat": lat,
                            "lon": lon,
                        },
                        source_url="scenario://news",
                    ),
                )
            )
        elif kind == 3:
            out.append(
                (
                    at,
                    RawEvent(
                        event_id=event_id("scenario_gdacs", f"scenario-off-{counter}"),
                        source="scenario_official",
                        modality=Modality.OFFICIAL,
                        occurred_at=at,
                        payload={
                            "hazard": ClaimType.EARTHQUAKE.value,
                            "alert_level": "red",
                            "severity_value": 0.95,
                            "country": "Morocco",
                            "title": "GDACS scenario: M6.8 earthquake Al Haouz",
                            "lat": lat,
                            "lon": lon,
                        },
                        source_url="scenario://gdacs",
                    ),
                )
            )
        elif kind == 4:
            out.append(
                (
                    at,
                    RawEvent(
                        event_id=event_id("scenario_owm", f"scenario-wx-{counter}"),
                        source="scenario_weather",
                        modality=Modality.WEATHER,
                        occurred_at=at,
                        payload={
                            "city": "Marrakesh",
                            "lat": lat,
                            "lon": lon,
                            "condition": "Clear",
                            "description": "clear sky (scenario)",
                            "temp_c": 28.0,
                            "humidity": 30,
                            "pressure": 1013,
                            "wind_speed_ms": 4.2,
                            "wind_deg": 220,
                            "rain_1h_mm": 0.0,
                        },
                        source_url="scenario://weather",
                    ),
                )
            )

    add(0, 0)
    add(45, 0)
    add(60, 1)
    add(90, 1)
    add(120, 2)
    add(180, 3)
    add(360, 4)
    add(420, 1)
    add(480, 2)
    add(540, 0)
    add(600, 3)
    add(900, 4)
    return out


def script_hoax_flood(seed: int = 43) -> list[tuple[datetime, RawEvent]]:
    """Flood rumours + official denial — a hoax that reaches the escalation queue.

    Three distinct eyewitness rumours (social) and one Reuters headline
    (news) merge into a single flood claim whose two-modality noisy-OR score
    clears the verify threshold, so the mesh first auto-VERIFYs it. Then an
    official denial ("no flooding recorded — false alarm") merges into the
    same claim: the critic flags it as negation evidence, the penalised
    effective score drops below verify_threshold but stays above
    escalate_threshold, and the mesh demotes the claim to ESCALATED for
    human review.

    Verdict target: final state ESCALATED — neither silently rejected (the
    score is still plausible) nor left verified (an official source
    contradicts the rumours).
    """
    import random as _r

    rng = _r.Random(seed)
    t0 = datetime.now(UTC) - timedelta(hours=1)
    out: list[tuple[datetime, RawEvent]] = []
    counter = 0

    def _loc() -> tuple[float, float]:
        dlat, dlon = _jitter(rng, span=0.02)
        return (SCENARIO_CENTER[0] + dlat, SCENARIO_CENTER[1] + dlon)

    def add(seconds: int, kind: int) -> None:
        nonlocal counter
        counter += 1
        at = t0 + timedelta(seconds=seconds)
        lat, lon = _loc()
        if kind == 1:
            texts = [
                "I saw the river burst its banks, water rushing into my street #flood",
                "Water rising fast outside, my house is flooding right now #flood",
                "I witnessed flood water sweeping across the road in front of me #flood",
            ]
            out.append(
                (
                    at,
                    RawEvent(
                        event_id=event_id("scenario_mastodon", f"scenario-fl-{counter}"),
                        source="scenario_social",
                        modality=Modality.SOCIAL,
                        occurred_at=at,
                        payload={
                            "text": texts[(counter - 1) % len(texts)],
                            "hashtag": "flood",
                            "author": f"witness{counter % 5}",
                            "lat": lat,
                            "lon": lon,
                            "place_name": "Al Haouz valley",
                        },
                        source_url="scenario://social",
                    ),
                )
            )
        elif kind == 2:
            out.append(
                (
                    at,
                    RawEvent(
                        event_id=event_id("scenario_news", f"scenario-flnews-{counter}"),
                        source="scenario_news",
                        modality=Modality.NEWS,
                        occurred_at=at,
                        payload={
                            "title": "Flash flood reported in Al Haouz valley, residents describe rising water",
                            "summary": "Locals say water is inundating streets near the river.",
                            "outlet": "reuters.com",
                            "link": "scenario://article",
                            "lat": lat,
                            "lon": lon,
                        },
                        source_url="scenario://news",
                    ),
                )
            )
        elif kind == 3:
            out.append(
                (
                    at,
                    RawEvent(
                        event_id=event_id("scenario_gdacs", f"scenario-deny-{counter}"),
                        source="scenario_official",
                        modality=Modality.OFFICIAL,
                        occurred_at=at,
                        payload={
                            "hazard": ClaimType.FLOOD.value,
                            "alert_level": "green",
                            "severity_value": 0.05,
                            "country": "Morocco",
                            "title": "Civil defense: no flooding recorded in Al Haouz valley, reports are a false alarm",
                            "lat": lat,
                            "lon": lon,
                        },
                        source_url="scenario://gdacs",
                    ),
                )
            )

    add(0, 1)
    add(90, 1)
    add(180, 1)
    add(300, 2)
    add(480, 3)
    return out


def script_lone_signal(seed: int = 44) -> list[tuple[datetime, RawEvent]]:
    """Single noisy social report with no corroboration.

    Verdict target: PENDING — the mesh holds single-modality claims at
    "awaiting corroboration" and never verifies them. TTL expiry to REJECTED
    needs wall-clock elapsed time (merge_observation refreshes last_updated),
    so that path is covered by the mesh unit tests, not this fast replay.
    """
    import random as _r

    rng = _r.Random(seed)
    t0 = datetime.now(UTC) - timedelta(hours=10)
    out: list[tuple[datetime, RawEvent]] = []
    counter = 0
    counter += 1
    dlat, dlon = _jitter(rng, span=0.05)
    lat = SCENARIO_CENTER[0] + dlat
    lon = SCENARIO_CENTER[1] + dlon
    at = t0
    out.append(
        (
            at,
            RawEvent(
                event_id=event_id("scenario_mastodon", f"scenario-lone-{counter}"),
                source="scenario_social",
                modality=Modality.SOCIAL,
                occurred_at=at,
                payload={
                    "text": "Heard something loud, no idea what happened, maybe an earthquake?",
                    "hashtag": "earthquake",
                    "author": "anon1234",
                    "lat": lat,
                    "lon": lon,
                    "place_name": "High Atlas",
                },
                source_url="scenario://social",
            ),
        )
    )
    return out


SCENARIOS: dict[str, Any] = {
    "earthquake": script_earthquake,
    "hoax_flood": script_hoax_flood,
    "lone_signal": script_lone_signal,
}
EXPECTED: dict[str, dict[str, Any]] = {
    "earthquake": {"min_verified": 1, "expect_min_modalities": 2},
    "hoax_flood": {"min_escalated": 1, "expect_statuses": {ClaimStatus.ESCALATED.value}},
    "lone_signal": {
        "expect_statuses": {ClaimStatus.PENDING.value},
        "forbid_statuses": {ClaimStatus.VERIFIED.value},
    },
}


@dataclass(slots=True)
class ScenarioResult:
    """One scenario run: claim outcomes, trust changes, verdict."""

    scenario: str
    started_at: str
    finished_at: str
    events_ingested: int
    observations_processed: int
    claims: list[dict[str, Any]] = field(default_factory=list)
    trust_after: dict[str, dict[str, float]] = field(default_factory=dict)
    verdict: Literal["pass", "fail"] = "fail"
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario": self.scenario,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "events_ingested": self.events_ingested,
            "observations_processed": self.observations_processed,
            "claims": self.claims,
            "trust_after": self.trust_after,
            "verdict": self.verdict,
            "reasons": self.reasons,
        }

    def render(self) -> str:
        """Human-readable verdict table."""
        lines: list[str] = []
        lines.append(f"\n=== scenario: {self.scenario} ===")
        lines.append(
            f"events ingested: {self.events_ingested} · observations: {self.observations_processed}"
        )
        if not self.claims:
            lines.append("(no claims produced)")
        for c in self.claims:
            modalities = ",".join(sorted(c["modalities"]))
            lines.append(
                f"  • {c['claim_id'][:12]} [{c['claim_type']}] {c['status']:9s} score={c['score']:.2f} modalities={modalities} obs={c['n_observations']}"
            )
            if c["critic_flags"]:
                for f in c["critic_flags"]:
                    lines.append(f"      ⚑ {f.get('type', '?')}: {f.get('detail', '')[:80]}")
        if self.trust_after:
            lines.append("\ntrust after:")
            for agent, by_type in sorted(self.trust_after.items()):
                for ct, w in sorted(by_type.items()):
                    lines.append(f"  {agent:32s} {ct:11s} w={w:.3f}")
        lines.append("")
        verdict_glyph = "✓" if self.verdict == "pass" else "✗"
        lines.append(f"{verdict_glyph} verdict: {self.verdict.upper()}")
        for r in self.reasons:
            lines.append(f"   - {r}")
        return "\n".join(lines)


async def run_scenario(
    name: str,
    *,
    seed: int | None = None,
    isolated: bool = True,
    expire: bool = True,
    settings: Settings | None = None,
) -> ScenarioResult:
    """Run a scripted scenario end-to-end and return a structured verdict.

    `isolated=True` (default) creates a fresh SQLite+ParquetLake in a temp
    dir, mirroring the backtest/loadtest rule — never touches dev data.
    `expire=True` calls the mesh's `expire_stale()` after ingest; in a fast
    replay nothing expires (merge_observation refreshes last_updated with
    the wall clock), but the call keeps the run honest against the same code
    path production uses.
    """
    if name not in SCENARIOS:
        raise ValueError(f"unknown scenario '{name}'; choices: {sorted(SCENARIOS)}")
    if settings is None:
        settings = Settings()
    if isolated:
        tmp = Path(tempfile.mkdtemp(prefix=f"argus-scenario-{name}-"))
        settings = settings.model_copy(deep=True)
        settings.store.url = f"sqlite+aiosqlite:///{(tmp / 'scenario.db').as_posix()}"
        settings.lake.url = str(tmp / "lake")
    else:
        tmp = None
    started = datetime.now(UTC)
    result = ScenarioResult(
        scenario=name,
        started_at=started.isoformat(),
        finished_at="",
        events_ingested=0,
        observations_processed=0,
    )
    try:
        from argus.pipeline import Pipeline

        pipeline = Pipeline(settings)
        await pipeline.setup()
        events = SCENARIOS[name](seed=seed if seed is not None else _default_seed(name))
        result.events_ingested = len(events)
        for _at, ev in sorted(events, key=lambda pair: pair[0]):
            try:
                result.observations_processed += await pipeline._process_counted(ev)
            except Exception as e:
                logger.warning("scenario %s: failed to process %s: %s", name, ev.event_id, e)
        if expire:
            try:
                await pipeline.mesh.expire_stale()
            except Exception as e:
                logger.warning("scenario %s: expire_stale failed: %s", name, e)
        claims = await pipeline.repo.list_claims(limit=200)
        for c in claims:
            result.claims.append(
                {
                    "claim_id": c.claim_id,
                    "claim_type": c.claim_type.value,
                    "status": c.status.value,
                    "score": c.effective_score(),
                    "modalities": sorted(m.value for m in c.modalities),
                    "n_observations": len(c.supporting_observations),
                    "critic_flags": [f.model_dump() for f in c.critic_flags],
                    "summary": c.best_summary[:140],
                }
            )
        for c in claims:
            for obs in c.supporting_observations:
                w = await pipeline.trust.get(obs.agent_id, c.claim_type.value)
                result.trust_after.setdefault(obs.agent_id, {})[c.claim_type.value] = w
        _apply_expected(result, EXPECTED[name])
        await pipeline.close()
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)
        result.finished_at = datetime.now(UTC).isoformat()
    return result


def _default_seed(name: str) -> int:
    return {"earthquake": 42, "hoax_flood": 43, "lone_signal": 44}.get(name, 42)


def _apply_expected(result: ScenarioResult, expected: dict[str, Any]) -> None:
    """Evaluate every expectation check and aggregate: the verdict passes
    only when ALL checks pass (no last-write-wins override between rules)."""
    checks: list[tuple[bool, str]] = []
    statuses = [c["status"] for c in result.claims]
    if "min_verified" in expected:
        n = sum(1 for s in statuses if s == ClaimStatus.VERIFIED.value)
        ok = n >= expected["min_verified"]
        checks.append(
            (
                ok,
                f"{n} verified claim(s) (>= {expected['min_verified']})"
                if ok
                else f"only {n} verified claim(s) — expected >= {expected['min_verified']}",
            )
        )
    if "min_escalated" in expected:
        n = sum(1 for s in statuses if s == ClaimStatus.ESCALATED.value)
        ok = n >= expected["min_escalated"]
        checks.append(
            (
                ok,
                f"{n} escalated claim(s) — critic correctly held for review"
                if ok
                else f"only {n} escalated — expected >= {expected['min_escalated']}",
            )
        )
    if "expect_statuses" in expected:
        allowed = expected["expect_statuses"]
        leaked = sorted({s for s in statuses} - allowed)
        ok = not leaked
        checks.append(
            (
                ok,
                f"all claim statuses within expected set {sorted(allowed)}"
                if ok
                else f"unexpected status(es): {leaked} (expected only {sorted(allowed)})",
            )
        )
    if "forbid_statuses" in expected:
        forbidden = expected["forbid_statuses"]
        leaked = [s for s in statuses if s in forbidden]
        ok = not leaked
        checks.append(
            (
                ok,
                f"no forbidden statuses leaked ({sorted(forbidden)})"
                if ok
                else f"forbidden status leaked: {leaked}",
            )
        )
    if "expect_min_modalities" in expected:
        verified = [c for c in result.claims if c["status"] == ClaimStatus.VERIFIED.value]
        weak = [
            c["claim_id"][:12]
            for c in verified
            if len(c["modalities"]) < expected["expect_min_modalities"]
        ]
        if not verified:
            checks.append((False, "no verified claims at all"))
        elif weak:
            checks.append(
                (
                    False,
                    f"verified claim(s) with < {expected['expect_min_modalities']} modalities: {weak} (single-source verify is the exact failure mode the mesh exists to prevent)",
                )
            )
        else:
            checks.append(
                (
                    True,
                    f"verified claims backed by >= {expected['expect_min_modalities']} modalities",
                )
            )
    result.reasons = [reason for _, reason in checks]
    result.verdict = "pass" if checks and all((ok for ok, _ in checks)) else "fail"


def render_markdown(results: list[ScenarioResult]) -> str:
    """Render a list of scenario results as a Markdown verdict table."""
    lines: list[str] = []
    lines.append("# ARGUS — scripted scenario verdicts\n")
    lines.append("| scenario | events | obs | verified | escalated | rejected | verdict |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | :---: |")
    for r in results:
        statuses = [c["status"] for c in r.claims]
        n_v = sum(1 for s in statuses if s == ClaimStatus.VERIFIED.value)
        n_e = sum(1 for s in statuses if s == ClaimStatus.ESCALATED.value)
        n_r = sum(1 for s in statuses if s == ClaimStatus.REJECTED.value)
        glyph = "✅" if r.verdict == "pass" else "❌"
        lines.append(
            f"| `{r.scenario}` | {r.events_ingested} | {r.observations_processed} | {n_v} | {n_e} | {n_r} | {glyph} |"
        )
    lines.append("")
    return "\n".join(lines)
