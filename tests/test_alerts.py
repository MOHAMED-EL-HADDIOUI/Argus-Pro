"""Alert dispatch: severity gate, webhook/Slack delivery, HMAC, filters.

All HTTP goes through an injected httpx.MockTransport — no network.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime

import httpx
import pytest

from argus.alerts.dispatch import AlertDispatcher, claim_alert_payload, sign_payload
from argus.domain.enums import ClaimType, Modality, Specificity
from argus.domain.models import Claim, Location, ObservationRef
from argus.store.db import Database
from argus.store.repo import Repository

SECRET = "test-hmac-secret"


@pytest.fixture(autouse=True)
def _no_dns(monkeypatch):
    """Dispatch tests use MockTransport; the SSRF egress guard is exercised
    separately in test_url_guard.py — skip live DNS checks here."""

    async def _allow(url):
        return url

    monkeypatch.setattr("argus.alerts.dispatch.assert_allowed", _allow)


def make_claim(claim_type: str = "flood", severity: float = 0.9) -> Claim:
    claim = Claim(
        claim_id="c" * 16,
        claim_type=ClaimType(claim_type),
        location=Location(lat=31.06, lon=-8.42),
        first_seen=datetime.now(UTC),
        verification_score=0.88,
    )
    for mod in ("seismic", "news"):
        claim.merge_observation(
            ObservationRef(
                observation_id=f"obs-{mod}",
                agent_id=f"{mod}-agent",
                modality=Modality(mod),
                confidence=0.85,
                timestamp=datetime.now(UTC),
                summary="water rising fast",
                specificity=Specificity.EYE_WITNESS,
                severity=severity,
            )
        )
    return claim


@pytest.fixture
async def repo(settings):
    db = Database(settings)
    await db.init()
    yield Repository(db.sessions)
    await db.close()


def dispatcher(settings, repo, handler) -> AlertDispatcher:
    return AlertDispatcher(settings, repo, transport=httpx.MockTransport(handler))


async def test_severity_gate_skips_low_severity_non_quake(settings, repo):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200)

    d = dispatcher(settings, repo, handler)
    settings.alerts.webhook_url = "https://hooks.test/x"
    assert await d.dispatch_claim(make_claim("flood", severity=0.2), "verified") == 0
    assert not seen  # gate fired before any delivery attempt


async def test_earthquake_bypasses_severity_gate(settings, repo):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200)

    d = dispatcher(settings, repo, handler)
    settings.alerts.webhook_url = "https://hooks.test/x"
    sent = await d.dispatch_claim(make_claim("earthquake", severity=0.2), "verified")
    assert sent == 1 and len(seen) == 1


async def test_webhook_success_records_and_stamps_claim(settings, repo):
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.read()))
        return httpx.Response(200)

    d = dispatcher(settings, repo, handler)
    settings.alerts.webhook_url = "https://hooks.test/x"
    claim = make_claim()
    sent = await d.dispatch_claim(claim, "verified")
    assert sent == 1
    assert len(claim.alerts_sent) == 1 and claim.alerts_sent[0].startswith("1@")
    assert bodies[0]["alert"] == "argus.verified_claim"
    assert bodies[0]["claim_type"] == "flood"
    from sqlalchemy import select

    from argus.store.models import AlertLogRow

    async with repo._s() as s:
        rows = list((await s.execute(select(AlertLogRow))).scalars().all())
    assert len(rows) == 1 and rows[0].ok and rows[0].channel == "webhook"


async def test_webhook_http_error_is_logged_not_raised(settings, repo):
    def handler(request):
        return httpx.Response(500)

    d = dispatcher(settings, repo, handler)
    settings.alerts.webhook_url = "https://hooks.test/x"
    claim = make_claim("earthquake")
    assert await d.dispatch_claim(claim, "verified") == 0
    assert claim.alerts_sent == []


async def test_transport_failure_is_logged_not_raised(settings, repo):
    def handler(request):
        raise httpx.ConnectError("boom")

    d = dispatcher(settings, repo, handler)
    settings.alerts.webhook_url = "https://hooks.test/x"
    assert await d.dispatch_claim(make_claim("earthquake"), "verified") == 0


async def test_slack_delivery_formats_message(settings, repo):
    texts = []

    def handler(request):
        texts.append(json.loads(request.read())["text"])
        return httpx.Response(200)

    d = dispatcher(settings, repo, handler)
    settings.alerts.slack_webhook_url = "https://hooks.test/slack"
    assert await d.dispatch_claim(make_claim(), "verified") == 1
    assert "FLOOD verified" in texts[0] and "31.06" in texts[0]


async def test_registered_webhook_hmac_and_filters(settings, repo):
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200)

    region = make_claim().location.geohash[:1]
    await repo.add_webhook(
        url="https://hooks.test/reg",
        channel="ops",
        regions=[region],
        claim_types=["flood"],
        min_severity=0.5,
    )
    d = dispatcher(settings, repo, handler)
    claim = make_claim()
    sent = await d.dispatch_claim(claim, "verified")
    assert sent == 1
    sig = requests[0].headers["X-Argus-Signature"]
    body = requests[0].read()
    expected = sign_payload(settings.alerts.hmac_secret, body)
    assert sig == expected


async def test_webhook_region_filter_blocks_non_matching(settings, repo):
    hits = 0

    def handler(request):
        nonlocal hits
        hits += 1
        return httpx.Response(200)

    region = make_claim().location.geohash[:1]
    other = "a" if region != "a" else "b"  # guaranteed non-matching prefix
    await repo.add_webhook(
        url="https://hooks.test/eu", channel="eu", regions=[other], claim_types=[], min_severity=0.0
    )
    d = dispatcher(settings, repo, handler)
    sent = await d.dispatch_claim(make_claim(), "verified")
    assert sent == 0 and hits == 0


def test_matches_min_severity():
    class Hook:
        claim_types: list = []
        regions: list = []
        min_severity = 0.8

    claim = make_claim(severity=0.7)
    assert AlertDispatcher._matches(Hook(), claim) is False
    high = make_claim(severity=0.9)
    assert AlertDispatcher._matches(Hook(), high) is True


def test_sign_payload_known_vector():
    body = b'{"a": 1}'
    digest = sign_payload(SECRET, body)
    assert digest == hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()


def test_payload_carries_evidence_trail():
    payload = claim_alert_payload(make_claim(), "verified")
    assert payload["reason"] == "verified"
    assert len(payload["evidence"]) == 2
    assert payload["modalities"] == ["news", "seismic"]
