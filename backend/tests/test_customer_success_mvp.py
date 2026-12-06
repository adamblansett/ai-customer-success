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
