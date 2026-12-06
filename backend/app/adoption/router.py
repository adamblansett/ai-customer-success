from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adoption.models import OnboardingMilestone
from app.core.audit import record_audit_event
from app.core.database import get_db

router = APIRouter(prefix="/adoption", tags=["adoption"])


class MilestoneUpdateIn(BaseModel):
    completion_pct: int = Field(..., ge=0, le=100)
    blocker_notes: str = Field(default="Completed activation verification.")


class MilestoneOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_name: str
    milestone_name: str
    owner_role: str
    completion_pct: int
    blocker_notes: str
    status: str
    updated_at: datetime


@router.get("", response_model=list[MilestoneOut])
async def list_milestones(db: AsyncSession = Depends(get_db)) -> list[MilestoneOut]:
    """List onboarding & feature adoption milestones."""
    rows = (
        (await db.execute(select(OnboardingMilestone).order_by(OnboardingMilestone.completion_pct)))
        .scalars()
        .all()
    )
    return [MilestoneOut.model_validate(r) for r in rows]


@router.post("/{milestone_id}/progress", response_model=MilestoneOut)
async def update_milestone(
    milestone_id: str,
    payload: MilestoneUpdateIn,
    db: AsyncSession = Depends(get_db),
) -> MilestoneOut:
    """Update onboarding milestone completion and status."""
    m = (
        await db.execute(select(OnboardingMilestone).where(OnboardingMilestone.id == milestone_id))
    ).scalar_one_or_none()
    if m is None:
        raise HTTPException(status_code=404, detail="Onboarding milestone not found")
    m.completion_pct = payload.completion_pct
    m.blocker_notes = payload.blocker_notes.strip()
    m.status = "completed" if payload.completion_pct == 100 else "in_progress"
    m.updated_at = datetime.now(UTC)
    await record_audit_event(
        db,
        actor="ai-cs-adoption",
        action="milestone_updated",
        entity_type="onboarding_milestone",
        entity_id=m.id,
        summary=f"{m.account_name} '{m.milestone_name}' -> {m.completion_pct}%",
    )
    await db.commit()
    await db.refresh(m)
    return MilestoneOut.model_validate(m)
