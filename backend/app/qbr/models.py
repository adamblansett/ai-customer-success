import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class QbrDeck(Base):
    """Quarterly Business Review executive summary and expansion brief."""

    __tablename__ = "qbr_decks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    account_name: Mapped[str] = mapped_column(String(120), index=True)
    quarter_label: Mapped[str] = mapped_column(String(24))
    roi_summary: Mapped[str] = mapped_column(Text)
    expansion_opportunity_usd: Mapped[float] = mapped_column(Float, default=0.0)
    executive_brief: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="ready", index=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
