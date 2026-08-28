"""Alert subscription endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from argus.alerts.url_guard import UrlNotAllowed, assert_allowed
from argus.api.deps import get_pipeline, require_token
from argus.api.schemas import WebhookSubscribe
from argus.pipeline import Pipeline

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.post("/subscribe", dependencies=[Depends(require_token)])
async def subscribe(body: WebhookSubscribe, pipeline: Pipeline = Depends(get_pipeline)) -> dict:
    if body.channel not in ("webhook", "slack"):
        raise HTTPException(400, "channel must be 'webhook' or 'slack'")
    try:
        # SSRF guard at registration; dispatch re-validates (DNS can change).
        await assert_allowed(body.url)
    except UrlNotAllowed as exc:
        raise HTTPException(400, f"webhook URL not allowed: {exc}") from exc
    hook_id = await pipeline.repo.add_webhook(
        url=body.url,
        channel=body.channel,
        regions=body.regions,
        claim_types=body.claim_types,
        min_severity=body.min_severity,
    )
    return {
        "ok": True,
        "webhook_id": hook_id,
        "note": "payloads signed with X-Argus-Signature (HMAC-SHA256)",
    }
