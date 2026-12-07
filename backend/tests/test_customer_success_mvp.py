import hashlib
import hmac
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.pii import redact_pii
from app.main import create_app


@asynccontextmanager
async def _client(tmp_path: Path) -> AsyncIterator[AsyncClient]:
    db_file = tmp_path / "ai_customer_success_test.db"
    cfg = Settings(
        app_env="test",
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        auto_seed_demo_data=True,
    )
    app = create_app(cfg)
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        yield client


async def test_cs_health_adoption_and_qbr(tmp_path: Path) -> None:
    async with _client(tmp_path) as client:
        summary = await client.get("/api/v1/dashboard/summary")
        assert summary.status_code == 200
        assert summary.json()["managed_accounts"] == 2
        assert summary.json()["at_risk_accounts"] == 1

        accounts = (await client.get("/api/v1/health-scores")).json()
        target_id = accounts[0]["id"]
        recalc = await client.post(
            f"/api/v1/health-scores/{target_id}/recalculate",
            json={
                "usage_score": 86,
                "support_tickets": 1,
                "nps_score": 55,
                "days_to_renewal": 90,
            },
        )
        assert recalc.status_code == 200
        assert recalc.json()["churn_risk_tier"] == "healthy"

        milestones = (await client.get("/api/v1/adoption")).json()
        updated_m = await client.post(
            f"/api/v1/adoption/{milestones[0]['id']}/progress",
            json={"completion_pct": 100, "blocker_notes": "Webhook live in production."},
        )
        assert updated_m.status_code == 200
        assert updated_m.json()["status"] == "completed"

        qbr = await client.post(
            "/api/v1/qbr/generate",
            json={
                "account_name": "Vanguard Retail Group",
                "quarter_label": "Q4-2026",
                "roi_summary": "Cut fulfillment exceptions by 32% after cutover.",
                "expansion_opportunity_usd": 18000.0,
            },
        )
        assert qbr.status_code == 201
        assert "QBR highlights" in qbr.json()["executive_brief"]


async def test_cs_hitl_renewal_gate_and_audit(tmp_path: Path) -> None:
    async with _client(tmp_path) as client:
        offers = (await client.get("/api/v1/renewals/offers")).json()
        offer_id = offers[0]["id"]

        blocked = await client.post(f"/api/v1/renewals/offers/{offer_id}/send")
        assert blocked.status_code == 409

        approved = await client.post(
            f"/api/v1/renewals/offers/{offer_id}/approve",
            json={"approved_by": "VP Customer Success"},
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "approved"

        sent = await client.post(f"/api/v1/renewals/offers/{offer_id}/send")
        assert sent.status_code == 200
        assert sent.json()["status"] == "sent"

        verify = (await client.get("/api/v1/audit/verify")).json()
        assert verify["valid"] is True
        assert verify["total_entries"] >= 3


def test_cs_stakeholder_pii_redaction() -> None:
    sample = "VP cfo@customer.example.com card 4111-2222-3333-4444 phone 555-777-8899"
    res = redact_pii(sample)
    assert res.redactions_count == 3
    assert "[REDACTED_EMAIL]" in res.redacted_text
    assert "[REDACTED_CARD]" in res.redacted_text


async def test_cs_v11_telemetry_webhook_hmac_and_save_play_gate(tmp_path: Path) -> None:
    db_file = tmp_path / "ai_cs_webhook.db"
    cfg = Settings(
        app_env="test",
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        auto_seed_demo_data=True,
        webhook_secret="cs-webhook-secret-123",
    )
    app = create_app(cfg)
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        at_risk_payload = {
            "account_name": "Northstar Logistics",
            "arr_usd": 48000.0,
            "usage_score": 22,
            "support_tickets": 8,
            "nps_score": -40,
            "days_to_renewal": 18,
            "source": "segment_crm",
        }
        raw_bad = json.dumps(at_risk_payload).encode("utf-8")
        bad_sig = await client.post(
            "/api/v1/health-scores/webhooks/telemetry",
            content=raw_bad,
            headers={"Content-Type": "application/json", "X-CS-Signature-256": "sha256=bad"},
        )
        assert bad_sig.status_code == 401

        sig1 = "sha256=" + hmac.new(b"cs-webhook-secret-123", raw_bad, hashlib.sha256).hexdigest()
        res1 = await client.post(
            "/api/v1/health-scores/webhooks/telemetry",
            content=raw_bad,
            headers={"Content-Type": "application/json", "X-CS-Signature-256": sig1},
        )
        assert res1.status_code == 200
        d1 = res1.json()
        assert d1["churn_risk_tier"] == "at_risk"
        assert d1["hitl_gate"] == "pending_approval"
        save_id = d1["triggered_save_play_id"]
        assert save_id is not None

        # Triggered save play must stay blocked behind HTTP 409 until approved.
        blocked = await client.post(f"/api/v1/renewals/offers/{save_id}/send")
        assert blocked.status_code == 409

        healthy_payload = {
            "account_name": "Healthy Cloud Co",
            "arr_usd": 60000.0,
            "usage_score": 92,
            "support_tickets": 0,
            "nps_score": 70,
            "days_to_renewal": 120,
            "source": "segment_crm",
        }
        raw_healthy = json.dumps(healthy_payload).encode("utf-8")
        sig2 = "sha256=" + hmac.new(
            b"cs-webhook-secret-123", raw_healthy, hashlib.sha256
        ).hexdigest()
        res2 = await client.post(
            "/api/v1/health-scores/webhooks/telemetry",
            content=raw_healthy,
            headers={"Content-Type": "application/json", "X-CS-Signature-256": sig2},
        )
        assert res2.status_code == 200
        assert res2.json()["churn_risk_tier"] == "healthy"
        assert res2.json()["triggered_save_play_id"] is None
        assert res2.json()["hitl_gate"] == "none"
