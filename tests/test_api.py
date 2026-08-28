"""API smoke tests — full app against a temp SQLite, no network."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from tests.conftest import make_obs

from argus.api.main import create_app


@pytest.fixture
async def client(settings):
    app = create_app(settings)
    with TestClient(app) as c:
        # seed one verified claim through the real mesh
        pipeline = c.app.state.pipeline
        from datetime import UTC, datetime

        t = datetime.now(UTC)
        await pipeline.mesh.on_observation(
            make_obs("SeismicAgent-v1", "seismic", "earthquake", confidence=0.9, at=t)
        )
        claim = await pipeline.mesh.on_observation(
            make_obs("NewsAgent-v1", "news", "earthquake", confidence=0.85, at=t)
        )
        c.claim_id = claim.claim_id  # type: ignore[attr-defined]
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "SeismicAgent-v1" in body["agents"]


def test_list_claims(client):
    r = client.get("/claims")
    assert r.status_code == 200
    assert r.json()["count"] >= 1
    r2 = client.get("/claims", params={"status": "verified"})
    assert r2.status_code == 200
    assert all(c["status"] == "verified" for c in r2.json()["claims"])


def test_claim_detail_has_evidence_trail(client):
    cid = client.claim_id  # type: ignore[attr-defined]
    r = client.get(f"/claims/{cid}")
    assert r.status_code == 200
    body = r.json()
    assert len(body["observations"]) == 2
    assert len(body["traces"]) >= 3  # perceive + verify per observation
    assert {o["modality"] for o in body["observations"]} == {"seismic", "news"}


def test_claim_404(client):
    assert client.get("/claims/deadbeefdeadbeef").status_code == 404


def test_claim_evidence_proof_trail(client):
    cid = client.claim_id  # type: ignore[attr-defined]
    r = client.get(f"/claims/{cid}/evidence")
    assert r.status_code == 200
    body = r.json()
    assert body["claim_id"] == cid
    assert body["status"] == "verified"
    assert body["effective_score"] >= 0.70
    assert body["modalities"] == ["news", "seismic"]
    assert len(body["observations"]) == 2
    for o in body["observations"]:
        assert 0 < o["trust_weight"] <= 1
        assert abs(o["contribution"] - o["trust_weight"] * o["confidence"]) < 1e-3
    assert {o["agent_id"] for o in body["observations"]} == {"SeismicAgent-v1", "NewsAgent-v1"}
    assert len(body["timeline"]) >= 3
    stages = {t["stage"] for t in body["timeline"]}
    assert "perceive" in stages and "verify" in stages


def test_claim_evidence_404(client):
    assert client.get("/claims/deadbeefdeadbeef/evidence").status_code == 404


def test_review_requires_token_when_configured(client, settings):
    settings.api.token = "secret-token"
    cid = client.claim_id  # type: ignore[attr-defined]
    r = client.post(f"/claims/{cid}/review", json={"reviewer": "op", "decision": "confirm"})
    assert r.status_code == 401
    r2 = client.post(
        f"/claims/{cid}/review",
        json={"reviewer": "op", "decision": "confirm"},
        headers={"X-API-Token": "secret-token"},
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == "verified"


def test_review_invalid_decision(client):
    cid = client.claim_id  # type: ignore[attr-defined]
    r = client.post(
        f"/claims/{cid}/review",
        json={"reviewer": "op", "decision": "maybe"},
    )
    assert r.status_code in (404, 422)


def test_agent_trust_endpoint(client):
    r = client.get("/agents/NewsAgent-v1/trust")
    assert r.status_code == 200
    assert r.json()["agent_id"] == "NewsAgent-v1"
    r2 = client.get("/agents/UnknownAgent/trust")
    assert r2.json()["scores"][0]["note"] == "default prior"


def test_webhook_subscription(client, monkeypatch):
    async def _allow(url):
        return url

    monkeypatch.setattr("argus.api.routers.alerts.assert_allowed", _allow)
    r = client.post(
        "/alerts/subscribe",
        json={"url": "https://example.com/hook", "regions": ["sw"], "claim_types": ["earthquake"]},
    )
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_webhook_ssrf_blocked_at_registration(client, monkeypatch):
    # No DNS patch here: metadata/loopback IPs are rejected before resolution
    # even attempts a real lookup.
    r = client.post(
        "/alerts/subscribe",
        json={"url": "http://169.254.169.254/latest/meta-data/", "channel": "webhook"},
    )
    assert r.status_code == 400
    assert "not allowed" in r.json()["detail"]


def test_writes_disabled_when_unconfigured(tmp_path):
    """Fail-closed default: no token AND no explicit opt-in -> 503 on writes."""
    from argus.config import Settings

    s = Settings()
    s.store.url = f"sqlite+aiosqlite:///{(tmp_path / 'fc.db').as_posix()}"
    s.lake.url = str(tmp_path / "lake")
    s.data_dir = tmp_path
    s.api.token = ""
    s.api.allow_open_writes = False
    from fastapi.testclient import TestClient

    from argus.api.main import create_app

    with TestClient(create_app(s)) as c:
        r = c.post(
            "/claims/deadbeefdeadbeef/review", json={"reviewer": "op", "decision": "confirm"}
        )
        assert r.status_code == 503
        assert "ARGUS_API_TOKEN" in r.json()["detail"]


def test_metrics_endpoint(client):
    r = client.get("/metrics")
    assert r.status_code == 200
    assert "argus_events_ingested_total" in r.text


def test_bbox_filter(client):
    r = client.get("/claims", params={"bbox": "30,33,-10,-5"})
    assert r.status_code == 200
    assert r.json()["count"] >= 1
    r2 = client.get("/claims", params={"bbox": "0,1,0,1"})
    assert r2.json()["count"] == 0
