from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adoption.models import OnboardingMilestone
from app.core.audit import record_audit_event
from app.core.config import Settings
from app.health.models import CustomerAccount
from app.health.router import compute_health_score
from app.qbr.models import QbrDeck
from app.renewals.models import RenewalOffer


async def seed_demo_data(
    session_factory: async_sessionmaker[AsyncSession], _settings: Settings
) -> None:
    """Idempotently populate CS accounts, adoption milestones, QBR briefs, and renewal offers."""
    async with session_factory() as db:
        count = (
            await db.execute(select(func.count()).select_from(CustomerAccount))
        ).scalar_one()
        if count > 0:
            return

        s1, t1 = compute_health_score(88, 1, 62, 110)
        s2, t2 = compute_health_score(42, 6, -15, 24)
        a1 = CustomerAccount(
            account_name="Northstar Logistics",
            arr_usd=96000.0,
            usage_score=88,
            support_tickets=1,
            nps_score=62,
            days_to_renewal=110,
            composite_health_score=s1,
            churn_risk_tier=t1,
            notes="Strong SSO adoption and automated analytics rollout.",
        )
        a2 = CustomerAccount(
            account_name="Vanguard Retail Group",
            arr_usd=54000.0,
            usage_score=42,
            support_tickets=6,
            nps_score=-15,
            days_to_renewal=24,
            composite_health_score=s2,
            churn_risk_tier=t2,
            notes="Executive sponsor departed; webhook backlog caused ticket spike.",
        )
        db.add_all([a1, a2])

        m1 = OnboardingMilestone(
            account_name="Northstar Logistics",
            milestone_name="Production SSO & RBAC Provisioned",
            owner_role="Solutions Architect",
            completion_pct=100,
            blocker_notes="Okta SCIM sync active across 240 seats.",
            status="completed",
        )
        m2 = OnboardingMilestone(
            account_name="Vanguard Retail Group",
            milestone_name="Warehouse Webhook Pipeline Cutover",
            owner_role="Onboarding CSM",
            completion_pct=45,
            blocker_notes="Awaiting IT firewall allowlist for staging webhook replay.",
            status="in_progress",
        )
        db.add_all([m1, m2])

        q1 = QbrDeck(
            account_name="Northstar Logistics",
            quarter_label="Q4-2026",
            roi_summary="Reduced manual invoice triage time by 41% across 3 regional hubs.",
            expansion_opportunity_usd=28000.0,
            executive_brief="[mock] QBR highlights 41% ops savings and multi-entity add-on fit.",
            status="ready",
        )
        db.add(q1)

        o1 = RenewalOffer(
            account_name="Vanguard Retail Group",
            play_type="save_play_concierge_discount",
            discount_pct=12,
            proposed_arr_usd=47520.0,
            outreach_summary=(
                "12% 12-month save discount paired with dedicated SA migration workshop."
            ),
            status="pending_approval",
        )
        o2 = RenewalOffer(
            account_name="Northstar Logistics",
            play_type="multi_year_expansion",
            discount_pct=5,
            proposed_arr_usd=118000.0,
            outreach_summary="24-month expansion bundle adding EU compliance module.",
            status="pending_approval",
        )
        db.add_all([o1, o2])
        await db.flush()

        await record_audit_event(
            db,
            actor="ai-cs-bootstrap",
            action="portfolio_health_seeded",
            entity_type="customer_account",
            entity_id=a2.id,
            summary="Initialized CS health scores, onboarding milestones, QBR, and renewal offers.",
        )
        await db.commit()
