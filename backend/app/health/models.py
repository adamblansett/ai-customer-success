import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class CustomerAccount(Base):
    """Customer account composite health telemetry and churn risk scoring."""

    __tablename__ = "customer_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    account_name: Mapped[str] = mapped_column(String(120), index=True)
    arr_usd: Mapped[float] = mapped_column(Float)
    usage_score: Mapped[int] = mapped_column(Integer)
    support_tickets: Mapped[int] = mapped_column(Integer, default=0)
    nps_score: Mapped[int] = mapped_column(Integer, default=40)
    days_to_renewal: Mapped[int] = mapped_column(Integer)
    composite_health_score: Mapped[int] = mapped_column(Integer)
    churn_risk_tier: Mapped[str] = mapped_column(String(24), index=True)
    notes: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
