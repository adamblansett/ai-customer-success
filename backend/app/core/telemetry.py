import time
from typing import Any

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.adoption.models import OnboardingMilestone
from app.core.audit import verify_audit_chain
from app.health.models import CustomerAccount

CS_METRICS_REGISTRY = CollectorRegistry(auto_describe=True)
PROMETHEUS_CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

HTTP_REQUESTS_TOTAL = Counter(
    "cs_http_requests_total",
    "Total HTTP requests handled by the AI Customer Success API.",
    ["method", "path", "status"],
    registry=CS_METRICS_REGISTRY,
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "cs_http_request_duration_seconds",
    "HTTP request latency in seconds for the AI Customer Success API.",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
    registry=CS_METRICS_REGISTRY,
)
AT_RISK_ARR_USD = Gauge(
    "cs_at_risk_arr_usd",
    "Live total ARR (USD) across customer accounts classified as at_risk.",
    registry=CS_METRICS_REGISTRY,
)
CHURN_ALERT_ACCOUNTS = Gauge(
    "cs_churn_alert_accounts",
    "Live customer account counts grouped by churn risk tier.",
    ["tier"],
    registry=CS_METRICS_REGISTRY,
)
STALLED_MILESTONES = Gauge(
    "cs_stalled_milestones",
    "Live count of incomplete or escalated onboarding milestones.",
    registry=CS_METRICS_REGISTRY,
)
HITL_OFFER_EVENTS_TOTAL = Counter(
    "cs_hitl_renewal_offers_total",
    "Total HITL renewal and save-play approval, dispatch, trigger, and 409-blocked events.",
    ["outcome"],
    registry=CS_METRICS_REGISTRY,
)
WORKER_TASK_RUNS_TOTAL = Counter(
    "cs_worker_task_runs_total",
    "Total Celery Beat / background worker task executions by task key and status.",
    ["task", "status"],
    registry=CS_METRICS_REGISTRY,
)
AUDIT_CHAIN_VALID = Gauge(
    "cs_audit_chain_valid",
    "Live SHA-256 audit hash-chain integrity status (1=valid, 0=tampered).",
    registry=CS_METRICS_REGISTRY,
)
AUDIT_CHAIN_ENTRIES = Gauge(
    "cs_audit_chain_entries",
    "Live count of persisted SHA-256 hash-chained audit ledger entries.",
    registry=CS_METRICS_REGISTRY,
)

for _tier in ("at_risk", "watch", "healthy"):
    CHURN_ALERT_ACCOUNTS.labels(tier=_tier).set(0.0)
for _outcome in ("approved", "sent", "blocked_409", "triggered"):
    HITL_OFFER_EVENTS_TOTAL.labels(outcome=_outcome)


def record_hitl_offer_event(outcome: str) -> None:
    """Increment the HITL renewal/save-play counter for a given lifecycle outcome."""
    HITL_OFFER_EVENTS_TOTAL.labels(outcome=outcome).inc()


def record_worker_run(task_key: str, status: str) -> None:
    """Increment the background worker task run counter."""
    WORKER_TASK_RUNS_TOTAL.labels(task=task_key, status=status).inc()


def update_audit_chain_gauges(valid: bool, total_entries: int) -> None:
    """Set live Prometheus gauges for SHA-256 audit hash-chain integrity."""
    AUDIT_CHAIN_VALID.set(1.0 if valid else 0.0)
    AUDIT_CHAIN_ENTRIES.set(float(total_entries))


async def refresh_domain_metrics(
    session_factory: async_sessionmaker[AsyncSession],
) -> dict[str, Any]:
    """Refresh live portfolio ARR, churn-alert, milestone, and audit-chain gauges from DB."""
    async with session_factory() as db:
        accounts = (await db.execute(select(CustomerAccount))).scalars().all()
        tier_counts = {"at_risk": 0, "watch": 0, "healthy": 0}
        at_risk_arr = 0.0
        for acct in accounts:
            tier_key = acct.churn_risk_tier if acct.churn_risk_tier in tier_counts else "watch"
            tier_counts[tier_key] += 1
            if acct.churn_risk_tier == "at_risk":
                at_risk_arr += acct.arr_usd

        stalled_count = (
            await db.execute(
                select(func.count())
                .select_from(OnboardingMilestone)
                .where(OnboardingMilestone.status != "completed")
            )
        ).scalar_one()

        audit_state = await verify_audit_chain(db)

    AT_RISK_ARR_USD.set(round(at_risk_arr, 2))
    for tier, count in tier_counts.items():
        CHURN_ALERT_ACCOUNTS.labels(tier=tier).set(float(count))
    STALLED_MILESTONES.set(float(stalled_count))
    update_audit_chain_gauges(
        valid=bool(audit_state["valid"]),
        total_entries=int(audit_state["total_entries"]),
    )
    return {
        "at_risk_arr_usd": round(at_risk_arr, 2),
        "tier_counts": tier_counts,
        "stalled_milestones": int(stalled_count),
        "audit_valid": bool(audit_state["valid"]),
        "audit_entries": int(audit_state["total_entries"]),
    }


def render_prometheus_metrics() -> bytes:
    """Serialize all registered Prometheus metrics in exposition format 0.0.4."""
    return generate_latest(CS_METRICS_REGISTRY)


class PrometheusTelemetryMiddleware:
    """Pure ASGI middleware tracking HTTP request counts and duration histograms."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET")).upper()
        status_code = 500
        start = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            elapsed = max(0.0, time.perf_counter() - start)
            route = scope.get("route")
            route_path = getattr(route, "path", None)
            path_label = str(route_path or scope.get("path", "/"))
            HTTP_REQUESTS_TOTAL.labels(
                method=method,
                path=path_label,
                status=str(status_code),
            ).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(
                method=method,
                path=path_label,
            ).observe(elapsed)
