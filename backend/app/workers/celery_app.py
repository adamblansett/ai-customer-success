from dataclasses import dataclass
from typing import Any

from celery import Celery
from celery.schedules import crontab

from app.core.config import Settings, get_settings


@dataclass(frozen=True)
class WorkerScheduleSpec:
    """Metadata describing a scheduled Celery Beat customer success sweep."""

    task_key: str
    celery_task_name: str
    cron_expression: str
    cadence_label: str
    description: str
    queue: str = "customer_success"


BEAT_SCHEDULE_SPECS: tuple[WorkerScheduleSpec, ...] = (
    WorkerScheduleSpec(
        task_key="health_rescore_sweep",
        celery_task_name="customer_success.health_rescore_sweep",
        cron_expression="*/30 * * * *",
        cadence_label="Every 30 minutes",
        description=(
            "Recompute composite account health scores and churn-risk tiers across all "
            "accounts and stage HITL-gated save plays for unaddressed at-risk accounts."
        ),
    ),
    WorkerScheduleSpec(
        task_key="renewal_qbr_readiness_sweep",
        celery_task_name="customer_success.renewal_qbr_readiness_sweep",
        cron_expression="0 7 * * *",
        cadence_label="Daily at 07:00 UTC",
        description=(
            "Audit upcoming 30/60/90-day renewals and verify QBR executive brief and "
            "commercial renewal offer readiness."
        ),
    ),
    WorkerScheduleSpec(
        task_key="stalled_onboarding_escalation_sweep",
        celery_task_name="customer_success.stalled_onboarding_escalation_sweep",
        cron_expression="15 */4 * * *",
        cadence_label="Every 4 hours at :15 UTC",
        description=(
            "Detect stalled incomplete onboarding milestones (<75% completion) and "
            "escalate blocked accounts to Customer Success leadership."
        ),
    ),
    WorkerScheduleSpec(
        task_key="audit_chain_verify",
        celery_task_name="customer_success.audit_chain_verify",
        cron_expression="0 * * * *",
        cadence_label="Hourly at :00 UTC",
        description=(
            "Verify end-to-end SHA-256 audit hash-chain integrity and update live "
            "Prometheus tamper-detection gauges."
        ),
    ),
)

SCHEDULE_BY_KEY: dict[str, WorkerScheduleSpec] = {
    spec.task_key: spec for spec in BEAT_SCHEDULE_SPECS
}


def build_beat_schedule() -> dict[str, dict[str, Any]]:
    """Construct the Celery Beat schedule dictionary for all customer success sweeps."""
    return {
        "cs-health-rescore-sweep": {
            "task": "customer_success.health_rescore_sweep",
            "schedule": crontab(minute="*/30"),
        },
        "cs-renewal-qbr-readiness-sweep": {
            "task": "customer_success.renewal_qbr_readiness_sweep",
            "schedule": crontab(hour="7", minute="0"),
        },
        "cs-stalled-onboarding-escalation-sweep": {
            "task": "customer_success.stalled_onboarding_escalation_sweep",
            "schedule": crontab(hour="*/4", minute="15"),
        },
        "cs-audit-chain-verify": {
            "task": "customer_success.audit_chain_verify",
            "schedule": crontab(minute="0"),
        },
    }


def create_celery_app(settings: Settings | None = None) -> Celery:
    """Create and configure the Celery application with Beat schedules."""
    cfg = settings or get_settings()
    app = Celery(
        "ai_customer_success",
        broker=cfg.resolved_celery_broker_url,
        backend=cfg.resolved_celery_result_backend,
        include=["app.workers.tasks"],
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_default_queue="customer_success",
        task_always_eager=cfg.celery_task_always_eager,
        task_eager_propagates=True,
        worker_prefetch_multiplier=1,
        beat_schedule=build_beat_schedule(),
    )
    return app


celery_app = create_celery_app()
