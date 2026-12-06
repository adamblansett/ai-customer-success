import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class RenewalOffer(Base):
    """Commercial renewal or save-play offer gated by CSM/VP HITL approval."""

    __tablename__ = "renewal_offers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    account_name: Mapped[str] = mapped_column(String(120), index=True)
    play_type: Mapped[str] = mapped_column(String(48), index=True)
    discount_pct: Mapped[int] = mapped_column(Integer, default=0)
    proposed_arr_usd: Mapped[float] = mapped_column(Float)
    outreach_summary: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="pending_approval", index=True)
    approved_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
