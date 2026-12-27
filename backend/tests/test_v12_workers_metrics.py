from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import Settings
from app.health.models import CustomerAccount
from app.main import create_app
from app.workers.celery_app import celery_app
from app.workers.tasks import (
    audit_chain_verify_task,
    health_rescore_sweep_task,
    renewal_qbr_readiness_sweep_task,
    stalled_onboarding_escalation_sweep_task,
)


@asynccontextmanager
async def _app_client(
    tmp_path: Path,
    *,
    db_name: str = "cs_v12_test.db",
    rate_limit_requests_per_minute: int = 120,
    celery_task_always_eager: bool = True,
) -> AsyncIterator[tuple[FastAPI, AsyncClient, str]]:
    db_file = tmp_path / db_name
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    cfg = Settings(
        app_env="test",
        database_url=db_url,
        auto_seed_demo_data=True,
        rate_limit_enabled=True,
        rate_limit_requests_per_minute=rate_limit_requests_per_minute,
        celery_task_always_eager=celery_task_always_eager,
    )
    application = create_app(cfg)
    transport = ASGITransport(app=application)
    async with (
        application.router.lifespan_context(application),
        AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        yield application, client, db_url


async def test_v12_health_version_and_worker_schedules_and_rbac(tmp_path: Path) -> None:
    async with _app_client(tmp_path) as (_app, client, _db_url):
        health = await client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.json()["version"] == "1.2.0"

        schedules_res = await client.get("/api/v1/workers/schedules")
        assert schedules_res.status_code == 200
        schedules_data = schedules_res.json()
        assert schedules_data["broker_configured"] is True
        task_keys = {item["task_key"] for item in schedules_data["schedules"]}
        assert task_keys == {
            "health_rescore_sweep",
            "renewal_qbr_readiness_sweep",
            "stalled_onboarding_escalation_sweep",
            "audit_chain_verify",
        }

        # Missing X-User-Role -> 401
        unauth = await client.post("/api/v1/workers/tasks/health_rescore_sweep/run")
        assert unauth.status_code == 401

        # Insufficient role -> 403
        forbidden = await client.post(
            "/api/v1/workers/tasks/health_rescore_sweep/run",
            headers={"X-User-Role": "viewer"},
        )
        assert forbidden.status_code == 403

        # Unknown task with admin role -> 404
        unknown = await client.post(
            "/api/v1/workers/tasks/nonexistent_task/run",
            headers={"X-User-Role": "admin"},
        )
        assert unknown.status_code == 404


async def test_v12_all_four_worker_tasks_via_api_inline(tmp_path: Path) -> None:
    async with _app_client(tmp_path) as (application, client, _db_url):
        # Insert an unaddressed at-risk account in the 60-day renewal window without QBR/offer
        async with application.state.session_factory() as db:
            db.add(
                CustomerAccount(
                    account_name="Apex BioLabs",
                    arr_usd=72000.0,
                    usage_score=28,
                    support_tickets=7,
                    nps_score=-30,
                    days_to_renewal=45,
                    composite_health_score=80,  # stale score before rescore sweep
                    churn_risk_tier="healthy",
                    notes="Stale health tier prior to scheduled sweep.",
                )
            )
            await db.commit()

        admin_headers = {"X-User-Role": "vp_cs", "X-Actor": "vp-cs-ops"}

        # 1. Composite health & churn-risk rescore sweep
        rescore = await client.post(
            "/api/v1/workers/tasks/health_rescore_sweep/run",
            headers=admin_headers,
        )
        assert rescore.status_code == 200
        rescore_body = rescore.json()
        assert rescore_body["status"] == "completed"
        assert rescore_body["execution_mode"] == "inline"
        assert rescore_body["result"]["accounts_evaluated"] == 3
        assert rescore_body["result"]["accounts_updated"] >= 1
        assert rescore_body["result"]["at_risk_count"] == 2
        assert rescore_body["result"]["save_plays_triggered"] == 1

        # 2. Upcoming 30/60/90-day renewal & QBR readiness sweep
        qbr_sweep = await client.post(
            "/api/v1/workers/tasks/renewal_qbr_readiness_sweep/run",
            headers=admin_headers,
        )
        assert qbr_sweep.status_code == 200
        qbr_res = qbr_sweep.json()["result"]
        assert qbr_res["buckets"]["days_30"] == 1
        assert qbr_res["buckets"]["days_60"] == 1
        assert qbr_res["buckets"]["days_90"] == 0
        assert "Vanguard Retail Group" in qbr_res["missing_qbr_accounts"]
        assert "Apex BioLabs" in qbr_res["missing_qbr_accounts"]

        # 3. Stalled onboarding milestone escalation sweep
        onboard_sweep = await client.post(
            "/api/v1/workers/tasks/stalled_onboarding_escalation_sweep/run",
            headers=admin_headers,
        )
        assert onboard_sweep.status_code == 200
        onboard_res = onboard_sweep.json()["result"]
        assert onboard_res["stalled_count"] == 1
        assert onboard_res["escalated_count"] == 1
        assert "Vanguard Retail Group" in onboard_res["escalated_accounts"]

        # Re-running is idempotent (already escalated)
        onboard_repeat = await client.post(
            "/api/v1/workers/tasks/stalled_onboarding_escalation_sweep/run",
            headers=admin_headers,
        )
        assert onboard_repeat.status_code == 200
        assert onboard_repeat.json()["result"]["escalated_count"] == 0

        # 4. SHA-256 audit-chain integrity verification
        audit_sweep = await client.post(
            "/api/v1/workers/tasks/audit_chain_verify/run",
            headers=admin_headers,
        )
        assert audit_sweep.status_code == 200
        audit_res = audit_sweep.json()["result"]
        assert audit_res["valid"] is True
        assert audit_res["total_entries"] >= 4
        assert audit_res["broken_at_sequence"] is None


async def test_v12_offline_celery_eager_dispatch(tmp_path: Path) -> None:
    prev_eager = celery_app.conf.task_always_eager
    celery_app.conf.task_always_eager = True
    try:
        async with _app_client(tmp_path, db_name="cs_eager.db") as (_app, client, db_url):
            r1 = health_rescore_sweep_task.delay(database_url=db_url)
            assert r1.successful()
            assert r1.get()["task"] == "health_rescore_sweep"

            r2 = renewal_qbr_readiness_sweep_task.delay(database_url=db_url)
            assert r2.successful()
            assert r2.get()["task"] == "renewal_qbr_readiness_sweep"

            r3 = stalled_onboarding_escalation_sweep_task.delay(database_url=db_url)
            assert r3.successful()
            assert r3.get()["task"] == "stalled_onboarding_escalation_sweep"

            r4 = audit_chain_verify_task.delay(database_url=db_url)
            assert r4.successful()
            assert r4.get()["valid"] is True

            # Also verify API mode=celery executes eagerly offline
            api_eager = await client.post(
                "/api/v1/workers/tasks/audit_chain_verify/run?mode=celery",
                headers={"X-User-Role": "admin"},
            )
            assert api_eager.status_code == 200
            assert api_eager.json()["execution_mode"] == "celery_eager"
            assert api_eager.json()["result"]["valid"] is True
    finally:
        celery_app.conf.task_always_eager = prev_eager


async def test_v12_metrics_rate_limit_exemption_and_audit_tamper_flip(tmp_path: Path) -> None:
    async with _app_client(
        tmp_path,
        db_name="cs_metrics.db",
        rate_limit_requests_per_minute=2,
    ) as (application, client, _db_url):
        # Consume the 2-request per-minute budget on regular API routes
        offers_res = await client.get("/api/v1/renewals/offers")
        assert offers_res.status_code == 200
        offer_id = offers_res.json()[0]["id"]

        blocked_res = await client.post(f"/api/v1/renewals/offers/{offer_id}/send")
        assert blocked_res.status_code == 409

        # 3rd regular API call must be rate-limited with 429
        limited = await client.get("/api/v1/dashboard/summary")
        assert limited.status_code == 429
        assert limited.headers.get("retry-after") == "60"

        # Root /metrics MUST remain exempt from rate limiting and return Prometheus 0.0.4
        for _ in range(3):
            metrics_res = await client.get("/metrics")
            assert metrics_res.status_code == 200
            assert "text/plain" in metrics_res.headers["content-type"]
            assert "0.0.4" in metrics_res.headers["content-type"]

        body = metrics_res.text
        assert "cs_http_requests_total" in body
        assert "cs_http_request_duration_seconds_bucket" in body
        assert "cs_at_risk_arr_usd 54000.0" in body
        assert 'cs_churn_alert_accounts{tier="at_risk"} 1.0' in body
        assert 'cs_hitl_renewal_offers_total{outcome="blocked_409"}' in body
        assert "cs_worker_task_runs_total" in body
        assert "cs_audit_chain_valid 1.0" in body

        # Directly tamper with an audit ledger row in SQLite and verify live gauge flip
        async with application.state.session_factory() as db:
            await db.execute(
                text(
                    "UPDATE audit_logs SET summary = 'TAMPERED LEDGER ENTRY' "
                    "WHERE sequence_num = 1"
                )
            )
            await db.commit()

        tampered_metrics = await client.get("/metrics")
        assert tampered_metrics.status_code == 200
        assert "cs_audit_chain_valid 0.0" in tampered_metrics.text
