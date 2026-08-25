"""Consensus math + decision policy — the heart of the mesh."""

from __future__ import annotations

from argus.config import VerificationSettings
from argus.domain.enums import ClaimStatus
from argus.verification.consensus import decide, noisy_or

V = VerificationSettings()


def test_noisy_or_empty():
    assert noisy_or([]) == 0.0


def test_noisy_or_single_high_confidence_never_reaches_one():
    s = noisy_or([(1.0, 0.95)])
    assert 0.9 < s < 1.0


def test_noisy_or_monotonic():
    one = noisy_or([(0.5, 0.8)])
    two = noisy_or([(0.5, 0.8), (0.5, 0.8)])
    three = noisy_or([(0.5, 0.8), (0.5, 0.8), (0.5, 0.8)])
    assert one < two < three <= 1.0


def test_noisy_or_zero_trust_contributes_nothing():
    assert noisy_or([(0.0, 0.99)]) == 0.0


def test_noisy_or_clamps_out_of_range():
    assert noisy_or([(1.5, 0.8)]) == noisy_or([(1.0, 0.8)])
    assert noisy_or([(-1.0, 0.8)]) == 0.0


def test_two_modality_rule_blocks_single_source():
    # Score above threshold but only one modality -> not verified.
    d = decide(0.95, 1, V)
    assert d.status != ClaimStatus.VERIFIED


def test_verified_when_threshold_and_modalities_met():
    d = decide(0.75, 2, V)
    assert d.status == ClaimStatus.VERIFIED


def test_borderline_band_escalates():
    d = decide(0.60, 2, V)
    assert d.status == ClaimStatus.ESCALATED
    d2 = decide(0.56, 3, V)
    assert d2.status == ClaimStatus.ESCALATED


def test_low_score_rejected():
    d = decide(0.40, 2, V)
    assert d.status == ClaimStatus.REJECTED


def test_contradiction_pushes_to_escalation_not_auto_reject():
    # 0.72 alone verifies; contradicted, it must escalate instead.
    d = decide(0.72, 2, V, contradicted=True)
    assert d.status == ClaimStatus.ESCALATED
