import asyncio
from collections.abc import Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adoption.models import OnboardingMilestone
from app.core.audit import record_audit_event, verify_audit_chain
from app.core.config import get_settings
from app.core.database import create_engine_and_sessionmaker, init_db
from app.core.telemetry import (
    record_hitl_offer_event,
    record_worker_run,
    refresh_domain_metrics,
    update_audit_chain_gauges,
)
from app.health.models import CustomerAccount
from app.health.router import compute_health_score
from app.qbr.models import QbrDeck
from app.renewals.models import RenewalOffer
from app.workers.celery_app import celery_app


async def run_health_rescore_sweep(
    session_factory: async_sessionmaker[AsyncSession],
    actor: str = "celery-beat:health-rescore",
) -> dict[str, Any]:
    """Recompute composite account health & churn tiers and stage HITL save plays."""
    accounts_evaluated = 0
    accounts_updated = 0
    at_risk_count = 0
    at_risk_arr_usd = 0.0
    save_plays_triggered = 0

    try:
        async with session_factory() as db:
            accounts = (await db.execute(select(CustomerAccount))).scalars().all()
            existing_offers = (
                (
                    await db.execute(
                        select(RenewalOffer).where(
                            RenewalOffer.status.in_(["pending_approval", "approved"])
                        )
                    )
                )
                .scalars()
                .all()
            )
            accounts_with_active_offer = {offer.account_name for offer in existing_offers}

            for acct in accounts:
                accounts_evaluated += 1
                new_score, new_tier = compute_health_score(
                    acct.usage_score,
                    acct.support_tickets,
                    acct.nps_score,
                    acct.days_to_renewal,
                )
                if acct.composite_health_score != new_score or acct.churn_risk_tier != new_tier:
                    acct.composite_health_score = new_score
                    acct.churn_risk_tier = new_tier
                    acct.updated_at = datetime.now(UTC)
                    accounts_updated += 1

                if acct.churn_risk_tier == "at_risk":
                    at_risk_count += 1
                    at_risk_arr_usd += acct.arr_usd
                    if acct.account_name not in accounts_with_active_offer:
                        save_offer = RenewalOffer(
                            account_name=acct.account_name,
                            play_type="scheduled_churn_save_play",
                            discount_pct=10,
                            proposed_arr_usd=round(acct.arr_usd * 0.9, 2),
                            outreach_summary=(
                                f"Scheduled rescore save play for {acct.account_name} "
                                f"(health={acct.composite_health_score}, "
                                f"days_to_renewal={acct.days_to_renewal})."
                            ),
                            status="pending_approval",
                        )
                        db.add(save_offer)
                        accounts_with_active_offer.add(acct.account_name)
                        save_plays_triggered += 1
                        record_hitl_offer_event("triggered")

            await db.flush()
            await record_audit_event(
                db,
                actor=actor,
                action="worker_health_rescore_sweep",
                entity_type="worker_sweep",
                entity_id="health_rescore_sweep",
                summary=(
                    f"Rescored {accounts_evaluated} accounts ({accounts_updated} updated, "
                    f"{at_risk_count} at_risk, {save_plays_triggered} save plays staged)."
                ),
                metadata={
                    "accounts_evaluated": accounts_evaluated,
                    "accounts_updated": accounts_updated,
                    "at_risk_count": at_risk_count,
                    "at_risk_arr_usd": round(at_risk_arr_usd, 2),
                    "save_plays_triggered": save_plays_triggered,
                },
            )
            await db.commit()

        await refresh_domain_metrics(session_factory)
        record_worker_run("health_rescore_sweep", "success")
    except Exception:
        record_worker_run("health_rescore_sweep", "error")
        raise

    return {
        "task": "health_rescore_sweep",
        "accounts_evaluated": accounts_evaluated,
        "accounts_updated": accounts_updated,
        "at_risk_count": at_risk_count,
        "at_risk_arr_usd": round(at_risk_arr_usd, 2),
        "save_plays_triggered": save_plays_triggered,
    }


async def run_renewal_qbr_readiness_sweep(
    session_factory: async_sessionmaker[AsyncSession],
    actor: str = "celery-beat:renewal-qbr",
) -> dict[str, Any]:
    """Check upcoming 30/60/90-day renewals for QBR brief and commercial offer readiness."""
    buckets = {"days_30": 0, "days_60": 0, "days_90": 0}
    missing_qbr_accounts: list[str] = []
    missing_offer_accounts: list[str] = []
    qbr_ready_count = 0

    try:
        async with session_factory() as db:
            accounts = (
                (
                    await db.execute(
                        select(CustomerAccount)
                        .where(CustomerAccount.days_to_renewal <= 90)
                        .order_by(CustomerAccount.days_to_renewal.asc())
                    )
                )
                .scalars()
                .all()
            )
            ready_qbrs = (
                (await db.execute(select(QbrDeck).where(QbrDeck.status == "ready")))
                .scalars()
                .all()
            )
            offers = (await db.execute(select(RenewalOffer))).scalars().all()

            qbr_accounts = {deck.account_name for deck in ready_qbrs}
            offer_accounts = {offer.account_name for offer in offers}

            for acct in accounts:
                if acct.days_to_renewal <= 30:
                    buckets["days_30"] += 1
                elif acct.days_to_renewal <= 60:
                    buckets["days_60"] += 1
                else:
                    buckets["days_90"] += 1

                if acct.account_name in qbr_accounts:
                    qbr_ready_count += 1
                else:
                    missing_qbr_accounts.append(acct.account_name)

                if acct.account_name not in offer_accounts:
                    missing_offer_accounts.append(acct.account_name)

            await record_audit_event(
                db,
                actor=actor,
                action="worker_renewal_qbr_readiness_sweep",
                entity_type="worker_sweep",
                entity_id="renewal_qbr_readiness_sweep",
                summary=(
                    f"Checked {len(accounts)} upcoming renewals (30d={buckets['days_30']}, "
                    f"60d={buckets['days_60']}, 90d={buckets['days_90']}); "
                    f"missing QBR={len(missing_qbr_accounts)}."
                ),
                metadata={
                    "upcoming_total": len(accounts),
                    "buckets": buckets,
                    "qbr_ready_count": qbr_ready_count,
                    "missing_qbr_accounts": missing_qbr_accounts,
                    "missing_offer_accounts": missing_offer_accounts,
                },
            )
            await db.commit()

        record_worker_run("renewal_qbr_readiness_sweep", "success")
    except Exception:
        record_worker_run("renewal_qbr_readiness_sweep", "error")
        raise

    return {
        "task": "renewal_qbr_readiness_sweep",
        "upcoming_total": sum(buckets.values()),
        "buckets": buckets,
        "qbr_ready_count": qbr_ready_count,
        "missing_qbr_accounts": missing_qbr_accounts,
        "missing_offer_accounts": missing_offer_accounts,
    }


async def run_stalled_onboarding_escalation_sweep(
    session_factory: async_sessionmaker[AsyncSession],
    actor: str = "celery-beat:onboarding-escalation",
) -> dict[str, Any]:
    """Escalate stalled incomplete onboarding milestones (<75% completion)."""
    milestones_checked = 0
    stalled_count = 0
    escalated_count = 0
    escalated_accounts: list[str] = []

    try:
        async with session_factory() as db:
            incomplete = (
                (
                    await db.execute(
                        select(OnboardingMilestone).where(
                            OnboardingMilestone.status != "completed"
                        )
                    )
                )
                .scalars()
                .all()
            )
            for milestone in incomplete:
                milestones_checked += 1
                if milestone.completion_pct < 75:
                    stalled_count += 1
                    if milestone.status != "escalated":
                        milestone.status = "escalated"
                        if "[ESCALATED]" not in milestone.blocker_notes:
                            milestone.blocker_notes = (
                                f"[ESCALATED] {milestone.blocker_notes}".strip()
                            )
                        milestone.updated_at = datetime.now(UTC)
                        escalated_count += 1
                    if milestone.account_name not in escalated_accounts:
                        escalated_accounts.append(milestone.account_name)

            await record_audit_event(
                db,
                actor=actor,
                action="worker_stalled_onboarding_escalation",
                entity_type="worker_sweep",
                entity_id="stalled_onboarding_escalation_sweep",
                summary=(
                    f"Inspected {milestones_checked} incomplete onboarding milestones: "
                    f"{stalled_count} stalled, {escalated_count} newly escalated."
                ),
                metadata={
                    "milestones_checked": milestones_checked,
                    "stalled_count": stalled_count,
                    "escalated_count": escalated_count,
                    "escalated_accounts": escalated_accounts,
                },
            )
            await db.commit()

        await refresh_domain_metrics(session_factory)
        record_worker_run("stalled_onboarding_escalation_sweep", "success")
    except Exception:
        record_worker_run("stalled_onboarding_escalation_sweep", "error")
        raise

    return {
        "task": "stalled_onboarding_escalation_sweep",
        "milestones_checked": milestones_checked,
        "stalled_count": stalled_count,
        "escalated_count": escalated_count,
        "escalated_accounts": escalated_accounts,
    }


async def run_audit_chain_verify(
    session_factory: async_sessionmaker[AsyncSession],
    actor: str = "celery-beat:audit-verifier",
) -> dict[str, Any]:
    """Verify SHA-256 hash-chain integrity across all audit entries and update telemetry."""
    _ = actor
    try:
        async with session_factory() as db:
            verification = await verify_audit_chain(db)

        valid = bool(verification["valid"])
        total_entries = int(verification["total_entries"])
        update_audit_chain_gauges(valid=valid, total_entries=total_entries)
        record_worker_run("audit_chain_verify", "success" if valid else "tampered")
    except Exception:
        record_worker_run("audit_chain_verify", "error")
        raise

    return {
        "task": "audit_chain_verify",
        "valid": valid,
        "total_entries": total_entries,
        "latest_hash": verification["latest_hash"],
        "broken_at_sequence": verification["broken_at_sequence"],
    }


ASYNC_TASK_RUNNERS: dict[
    str, Callable[[async_sessionmaker[AsyncSession], str], Coroutine[Any, Any, dict[str, Any]]]
] = {
    "health_rescore_sweep": run_health_rescore_sweep,
    "renewal_qbr_readiness_sweep": run_renewal_qbr_readiness_sweep,
    "stalled_onboarding_escalation_sweep": run_stalled_onboarding_escalation_sweep,
    "audit_chain_verify": run_audit_chain_verify,
}


async def execute_worker_task_inline(
    task_key: str,
    session_factory: async_sessionmaker[AsyncSession],
    actor: str = "worker-api",
) -> dict[str, Any]:
    """Execute a registered CS worker task inline on the active event loop."""
    runner = ASYNC_TASK_RUNNERS.get(task_key)
    if runner is None:
        raise KeyError(f"Unknown worker task key: {task_key}")
    return await runner(session_factory, actor)


async def _run_with_database_url(
    task_key: str,
    database_url: str | None = None,
    actor: str = "celery-worker",
) -> dict[str, Any]:
    url = database_url or get_settings().database_url
    engine, session_factory = create_engine_and_sessionmaker(url)
    try:
        await init_db(engine)
        return await execute_worker_task_inline(task_key, session_factory, actor=actor)
    finally:
        await engine.dispose()


def _run_coro_sync(
    coro_factory: Callable[[], Coroutine[Any, Any, dict[str, Any]]],
) -> dict[str, Any]:
    """Safely execute an async coroutine from sync Celery context or nested pytest loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro_factory())

    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(coro_factory())).result()


@celery_app.task(name="customer_success.health_rescore_sweep")
def health_rescore_sweep_task(
    database_url: str | None = None, actor: str = "celery-beat:health-rescore"
) -> dict[str, Any]:
    """Celery task: composite account health & churn-risk rescoring sweep."""
    return _run_coro_sync(
        lambda: _run_with_database_url("health_rescore_sweep", database_url, actor)
    )


@celery_app.task(name="customer_success.renewal_qbr_readiness_sweep")
def renewal_qbr_readiness_sweep_task(
    database_url: str | None = None, actor: str = "celery-beat:renewal-qbr"
) -> dict[str, Any]:
    """Celery task: upcoming 30/60/90-day renewal & QBR brief readiness sweep."""
    return _run_coro_sync(
        lambda: _run_with_database_url("renewal_qbr_readiness_sweep", database_url, actor)
    )


@celery_app.task(name="customer_success.stalled_onboarding_escalation_sweep")
def stalled_onboarding_escalation_sweep_task(
    database_url: str | None = None, actor: str = "celery-beat:onboarding-escalation"
) -> dict[str, Any]:
    """Celery task: stalled onboarding milestone escalation sweep."""
    return _run_coro_sync(
        lambda: _run_with_database_url(
            "stalled_onboarding_escalation_sweep", database_url, actor
        )
    )


@celery_app.task(name="customer_success.audit_chain_verify")
def audit_chain_verify_task(
    database_url: str | None = None, actor: str = "celery-beat:audit-verifier"
) -> dict[str, Any]:
    """Celery task: SHA-256 audit hash-chain integrity verification."""
    return _run_coro_sync(
        lambda: _run_with_database_url("audit_chain_verify", database_url, actor)
    )


CELERY_TASKS_BY_KEY: dict[str, Any] = {
    "health_rescore_sweep": health_rescore_sweep_task,
    "renewal_qbr_readiness_sweep": renewal_qbr_readiness_sweep_task,
    "stalled_onboarding_escalation_sweep": stalled_onboarding_escalation_sweep_task,
    "audit_chain_verify": audit_chain_verify_task,
}
