"""Evaluation metrics: precision / recall / F1 / time-to-verification.

Matching rule: a verified claim matches a ground-truth event when claim_type
equals, the locations are within ``max_distance_km``, and the claim's first
observation falls within the event's time window (+-``max_time_hours``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from argus.domain.geohash import haversine_km
from argus.domain.models import Claim


@dataclass
class GroundTruthEvent:
    event_id: str
    claim_type: str
    lat: float
    lon: float
    time: datetime
    magnitude: float | None = None
    name: str = ""
    source: str = "usgs"


@dataclass
class Match:
    gt_event_id: str
    claim_id: str
    distance_km: float
    time_delta_h: float
    time_to_verify_min: float | None = None


@dataclass
class EvalReport:
    dataset: str = ""
    total_gt_events: int = 0
    total_verified: int = 0
    total_escalated: int = 0
    total_rejected: int = 0
    total_pending: int = 0
    matches: list[Match] = field(default_factory=list)
    false_positives: list[str] = field(default_factory=list)
    missed_events: list[str] = field(default_factory=list)
    precision: float = 0.0
    recall: float = 0.0
    f1: float = 0.0
    median_time_to_verify_min: float | None = None
    gate_passed: bool = False
    gate_reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "dataset": self.dataset,
            "ground_truth_events": self.total_gt_events,
            "claims_verified": self.total_verified,
            "claims_escalated": self.total_escalated,
            "claims_rejected": self.total_rejected,
            "claims_pending": self.total_pending,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "median_time_to_verify_min": (
                round(self.median_time_to_verify_min, 2)
                if self.median_time_to_verify_min is not None
                else None
            ),
            "matches": [m.__dict__ for m in self.matches],
            "false_positives": self.false_positives,
            "missed_events": self.missed_events,
            "gate_passed": self.gate_passed,
            "gate_reasons": self.gate_reasons,
        }

    def render(self) -> str:
        lines = [
            f"Backtest: {self.dataset}",
            f"  ground-truth events : {self.total_gt_events}",
            f"  verified / escalated / rejected / pending: "
            f"{self.total_verified} / {self.total_escalated} / {self.total_rejected} / {self.total_pending}",
            f"  precision           : {self.precision:.3f}",
            f"  recall              : {self.recall:.3f}",
            f"  F1                  : {self.f1:.3f}",
            f"  median time-to-verify: "
            f"{f'{self.median_time_to_verify_min:.1f} min' if self.median_time_to_verify_min is not None else 'n/a'}",
            f"  gate                : {'PASS' if self.gate_passed else 'FAIL'}",
        ]
        for r in self.gate_reasons:
            lines.append(f"    - {r}")
        return "\n".join(lines)


def match_claims(
    verified: list[Claim],
    ground_truth: list[GroundTruthEvent],
    *,
    max_distance_km: float = 50.0,
    max_time_hours: float = 2.0,
) -> tuple[list[Match], list[str], list[str]]:
    """Greedy best-match pairing by (distance + time) cost."""
    matches: list[Match] = []
    used_claims: set[str] = set()
    candidates: list[tuple[float, int, int]] = []  # (cost, gt_idx, claim_idx)
    for gi, gt in enumerate(ground_truth):
        for ci, claim in enumerate(verified):
            if claim.claim_type.value != gt.claim_type:
                continue
            d = haversine_km(gt.lat, gt.lon, claim.location.lat, claim.location.lon)
            dt = abs((claim.first_seen - gt.time).total_seconds()) / 3600.0
            if d <= max_distance_km and dt <= max_time_hours:
                candidates.append((d / max_distance_km + dt / max_time_hours, gi, ci))
    candidates.sort()
    used_gt: set[int] = set()
    for _, gi, ci in candidates:
        if gi in used_gt or verified[ci].claim_id in used_claims:
            continue
        gt, claim = ground_truth[gi], verified[ci]
        used_gt.add(gi)
        used_claims.add(claim.claim_id)
        # In instant replay (speed=0) shifted observation timestamps can land
        # slightly *after* the wall-clock verification instant, producing a
        # negative raw delta. Clamp to 0 — replay TTV measures pipeline work,
        # not wall-clock waiting (docs/evaluation.md §4).
        ttv = (
            max(0.0, (claim.verified_at - claim.first_seen).total_seconds() / 60.0)
            if claim.verified_at
            else None
        )
        matches.append(
            Match(
                gt_event_id=gt.event_id,
                claim_id=claim.claim_id,
                distance_km=round(
                    haversine_km(gt.lat, gt.lon, claim.location.lat, claim.location.lon), 2
                ),
                time_delta_h=round(abs((claim.first_seen - gt.time).total_seconds()) / 3600.0, 2),
                time_to_verify_min=round(ttv, 2) if ttv is not None else None,
            )
        )
    false_positives = [c.claim_id for c in verified if c.claim_id not in used_claims]
    missed = [ground_truth[gi].event_id for gi in range(len(ground_truth)) if gi not in used_gt]
    return matches, false_positives, missed


def compute_report(
    dataset: str,
    claims: list[Claim],
    ground_truth: list[GroundTruthEvent],
    *,
    max_distance_km: float = 50.0,
    max_time_hours: float = 2.0,
) -> EvalReport:
    verified = [c for c in claims if c.status.value == "verified"]
    matches, fps, missed = match_claims(
        verified, ground_truth, max_distance_km=max_distance_km, max_time_hours=max_time_hours
    )
    report = EvalReport(
        dataset=dataset,
        total_gt_events=len(ground_truth),
        total_verified=len(verified),
        total_escalated=sum(1 for c in claims if c.status.value == "escalated"),
        total_rejected=sum(1 for c in claims if c.status.value == "rejected"),
        total_pending=sum(1 for c in claims if c.status.value == "pending"),
        matches=matches,
        false_positives=fps,
        missed_events=missed,
    )
    tp = len(matches)
    report.precision = tp / len(verified) if verified else 0.0
    report.recall = tp / len(ground_truth) if ground_truth else 0.0
    report.f1 = (
        2 * report.precision * report.recall / (report.precision + report.recall)
        if (report.precision + report.recall) > 0
        else 0.0
    )
    ttvs = sorted(m.time_to_verify_min for m in matches if m.time_to_verify_min is not None)
    report.median_time_to_verify_min = ttvs[len(ttvs) // 2] if ttvs else None
    return report
