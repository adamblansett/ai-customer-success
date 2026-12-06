import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class OnboardingMilestone(Base):
    """Customer product adoption playbook step and utilization gap tracker."""

    __tablename__ = "onboarding_milestones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    account_name: Mapped[str] = mapped_column(String(120), index=True)
    milestone_name: Mapped[str] = mapped_column(String(140))
    owner_role: Mapped[str] = mapped_column(String(64))
    completion_pct: Mapped[int] = mapped_column(Integer, default=0)
    blocker_notes: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="in_progress", index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
