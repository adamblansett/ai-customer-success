from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adoption.models import OnboardingMilestone
from app.core.database import get_db
from app.health.models import CustomerAccount
from app.qbr.models import QbrDeck
from app.renewals.models import RenewalOffer

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


class DashboardSummary(BaseModel):
    managed_accounts: int
    at_risk_accounts: int
    total_arr_usd: float
    avg_health_score: float
    stalled_milestones: int
    qbr_decks_ready: int
    pending_hitl_offers: int
    sent_offers: int


@router.get("/summary", response_model=DashboardSummary)
async def get_dashboard_summary(db: AsyncSession = Depends(get_db)) -> DashboardSummary:
    """Return Customer Success portfolio KPIs."""
    accounts = (await db.execute(select(CustomerAccount))).scalars().all()
    at_risk = sum(1 for a in accounts if a.churn_risk_tier == "at_risk")
    total_arr = round(sum(a.arr_usd for a in accounts), 2)
    avg_health = (
        round(sum(a.composite_health_score for a in accounts) / len(accounts), 1)
        if accounts
        else 0.0
    )
    stalled = (
        await db.execute(
            select(func.count())
            .select_from(OnboardingMilestone)
            .where(OnboardingMilestone.status != "completed")
        )
    ).scalar_one()
    qbrs = (await db.execute(select(func.count()).select_from(QbrDeck))).scalar_one()
    pending_offers = (
        await db.execute(
            select(func.count())
            .select_from(RenewalOffer)
            .where(RenewalOffer.status == "pending_approval")
        )
    ).scalar_one()
    sent_offers = (
        await db.execute(
            select(func.count())
            .select_from(RenewalOffer)
            .where(RenewalOffer.status == "sent")
        )
    ).scalar_one()

    return DashboardSummary(
        managed_accounts=len(accounts),
        at_risk_accounts=at_risk,
        total_arr_usd=total_arr,
        avg_health_score=avg_health,
        stalled_milestones=stalled,
        qbr_decks_ready=qbrs,
        pending_hitl_offers=pending_offers,
        sent_offers=sent_offers,
    )
