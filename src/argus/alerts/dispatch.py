"""Alert dispatch — webhook + Slack, HMAC-signed payloads, logged outcomes.

Nothing here can trigger real-world action without a human having configured
a receiver; the payload always carries the full evidence trail reference so
the receiver can audit WHY it was alerted.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from urllib.parse import urlsplit

import httpx

from argus.alerts.url_guard import UrlNotAllowed, assert_allowed
from argus.config import Settings
from argus.domain.models import Claim
from argus.observability.metrics import ALERT_FAILURES, ALERTS_DISPATCHED
from argus.store.repo import Repository

logger = logging.getLogger(__name__)


def sign_payload(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def claim_alert_payload(claim: Claim, reason: str) -> dict:
    return {
        "alert": "argus.verified_claim",
        "reason": reason,
        "claim_id": claim.claim_id,
        "claim_type": claim.claim_type.value,
        "status": claim.status.value,
        "location": {
            "lat": claim.location.lat,
            "lon": claim.location.lon,
            "geohash": claim.location.geohash,
        },
        "verification_score": claim.effective_score(),
        "modalities": sorted(m.value for m in claim.modalities),
        "summary": claim.best_summary,
        "evidence": [
            {
                "agent_id": r.agent_id,
                "modality": r.modality.value,
                "confidence": r.confidence,
                "summary": r.summary,
                "source_url": r.source_url,
            }
            for r in claim.supporting_observations
        ],
        "ts": time.time(),
    }


class AlertDispatcher:
    def __init__(
        self,
        settings: Settings,
        repo: Repository,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self._transport = transport  # injectable for offline tests

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=10.0, transport=self._transport)

    async def _dispatch_registered(self, claim: Claim, payload: dict) -> int:
        """Send to every active webhook whose filters match the claim."""
        sent = 0
        body = json.dumps(payload, default=str).encode()
        headers = {"X-Argus-Signature": sign_payload(self.settings.alerts.hmac_secret, body)}
        for hook in await self.repo.active_webhooks():
            if not self._matches(hook, claim):
                continue
            # Re-validate at dispatch time: registration-time DNS can be stale
            # (DNS rebinding), and hooks may have been edited out-of-band.
            try:
                await assert_allowed(hook.url)
            except UrlNotAllowed as exc:
                logger.warning("blocked webhook dispatch (%s): %s", hook.channel, exc)
                ALERT_FAILURES.labels(channel=hook.channel).inc()
                continue
            sent += await self._post_json(hook.url, payload, hook.channel, claim.claim_id, headers)
        return sent

    async def dispatch_claim(self, claim: Claim, reason: str) -> int:
        """Send to the configured global endpoints + matching registered webhooks."""
        if (
            claim.max_severity < self.settings.alerts.min_severity
            and claim.claim_type.value != "earthquake"
        ):
            return 0
        sent = 0
        payload = claim_alert_payload(claim, reason)
        if self.settings.alerts.webhook_url:
            ok = await self._post_json(
                self.settings.alerts.webhook_url, payload, "webhook", claim.claim_id
            )
            sent += ok
        if self.settings.alerts.slack_webhook_url:
            ok = await self._post_slack(
                self.settings.alerts.slack_webhook_url, payload, claim.claim_id
            )
            sent += ok
        sent += await self._dispatch_registered(claim, payload)
        if sent:
            claim.alerts_sent.append(f"{sent}@{int(time.time())}")
        return sent

    @staticmethod
    def _matches(hook, claim: Claim) -> bool:
        if hook.claim_types and claim.claim_type.value not in hook.claim_types:
            return False
        if hook.regions and not any(claim.location.geohash.startswith(r) for r in hook.regions):
            return False
        return claim.max_severity >= hook.min_severity

    async def _post_json(
        self, url: str, payload: dict, channel: str, claim_id: str, headers: dict | None = None
    ) -> bool:
        # Serialize once and POST those exact bytes — the receiver verifies the
        # HMAC against the raw body, so signing and sending must be identical.
        body = json.dumps(payload, default=str).encode()
        send_headers = {"Content-Type": "application/json", **(headers or {})}
        try:
            async with self._client() as client:
                resp = await client.post(url, content=body, headers=send_headers)
            ok = resp.status_code < 300
            await self.repo.log_alert(
                claim_id, channel, url, payload, ok, "" if ok else f"HTTP {resp.status_code}"
            )
            if ok:
                ALERTS_DISPATCHED.labels(channel=channel).inc()
            else:
                ALERT_FAILURES.labels(channel=channel).inc()
            return ok
        except httpx.HTTPError as exc:
            # Log host only — full URLs can embed tokens (e.g. ?key=...).
            host = urlsplit(url).hostname or "?"
            logger.warning("alert dispatch to %s failed: %s", host, exc)
            await self.repo.log_alert(claim_id, channel, url, payload, False, str(exc))
            ALERT_FAILURES.labels(channel=channel).inc()
            return False

    async def _post_slack(self, url: str, payload: dict, claim_id: str) -> bool:
        text = (
            f":rotating_light: *{payload['claim_type'].upper()} verified* "
            f"(score {payload['verification_score']:.2f}, {', '.join(payload['modalities'])})\n"
            f"{payload['summary']}\n"
            f"`{payload['claim_id']}` at {payload['location']['lat']:.2f},{payload['location']['lon']:.2f}"
        )
        try:
            async with self._client() as client:
                resp = await client.post(url, json={"text": text})
            ok = resp.status_code < 300
            await self.repo.log_alert(
                claim_id, "slack", url, {"text": text}, ok, "" if ok else f"HTTP {resp.status_code}"
            )
            if ok:
                ALERTS_DISPATCHED.labels(channel="slack").inc()
            else:
                ALERT_FAILURES.labels(channel="slack").inc()
            return ok
        except httpx.HTTPError as exc:
            logger.warning("slack dispatch failed: %s", exc)
            await self.repo.log_alert(claim_id, "slack", url, {"text": text}, False, str(exc))
            ALERT_FAILURES.labels(channel="slack").inc()
            return False
