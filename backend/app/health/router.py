from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit_event
from app.core.database import get_db
from app.health.models import CustomerAccount

router = APIRouter(prefix="/health-scores", tags=["health-scores"])


class HealthRecalcIn(BaseModel):
    usage_score: int = Field(..., ge=0, le=100)
    support_tickets: int = Field(..., ge=0)
    nps_score: int = Field(..., ge=-100, le=100)
    days_to_renewal: int = Field(..., ge=1)


class CustomerAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_name: str
    arr_usd: float
    usage_score: int
    support_tickets: int
    nps_score: int
    days_to_renewal: int
    composite_health_score: int
    churn_risk_tier: str
    notes: str
    updated_at: datetime


def compute_health_score(
    usage_score: int, support_tickets: int, nps_score: int, days_to_renewal: int
) -> tuple[int, str]:
    """Deterministically compute 0-100 composite customer health score and risk tier."""
    nps_component = max(0.0, min(100.0, (nps_score + 100) / 2.0))
    ticket_penalty = min(35, support_tickets * 5)
    renewal_urgency_penalty = 8 if days_to_renewal <= 30 and usage_score < 60 else 0
    raw = (0.55 * usage_score) + (0.35 * nps_component) + 10.0 - ticket_penalty
    score = max(5, min(100, int(round(raw - renewal_urgency_penalty))))
    if score >= 75:
        tier = "healthy"
    elif score >= 50:
        tier = "watch"
    else:
        tier = "at_risk"
    return score, tier


@router.get("", response_model=list[CustomerAccountOut])
async def list_account_health(db: AsyncSession = Depends(get_db)) -> list[CustomerAccountOut]:
    """List customer accounts ordered by lowest health score first."""
    rows = (
        (
            await db.execute(
                select(CustomerAccount).order_by(CustomerAccount.composite_health_score.asc())
            )
        )
        .scalars()
        .all()
    )
    return [CustomerAccountOut.model_validate(r) for r in rows]


@router.post("/{account_id}/recalculate", response_model=CustomerAccountOut)
async def recalculate_health(
    account_id: str,
    payload: HealthRecalcIn,
    db: AsyncSession = Depends(get_db),
) -> CustomerAccountOut:
    """Recalculate account health score and churn-risk tier from updated telemetry."""
    acct = (
        await db.execute(select(CustomerAccount).where(CustomerAccount.id == account_id))
    ).scalar_one_or_none()
    if acct is None:
        raise HTTPException(status_code=404, detail="Customer account not found")

    score, tier = compute_health_score(
        payload.usage_score,
        payload.support_tickets,
        payload.nps_score,
        payload.days_to_renewal,
    )
    acct.usage_score = payload.usage_score
    acct.support_tickets = payload.support_tickets
    acct.nps_score = payload.nps_score
    acct.days_to_renewal = payload.days_to_renewal
    acct.composite_health_score = score
    acct.churn_risk_tier = tier
    acct.updated_at = datetime.now(UTC)

    await record_audit_event(
        db,
        actor="ai-cs-health-scorer",
        action="health_recalculated",
        entity_type="customer_account",
        entity_id=acct.id,
        summary=f"Recalculated {acct.account_name}: score={score} ({tier})",
        metadata={"score": score, "tier": tier},
    )
    await db.commit()
    await db.refresh(acct)
    return CustomerAccountOut.model_validate(acct)
