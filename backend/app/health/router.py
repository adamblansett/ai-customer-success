import hashlib
import hmac
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit_event
from app.core.database import get_db
from app.core.telemetry import record_hitl_offer_event
from app.health.models import CustomerAccount
from app.renewals.models import RenewalOffer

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


class TelemetryWebhookIn(BaseModel):
    account_name: str = Field(..., min_length=2, max_length=120)
    arr_usd: float = Field(default=24000.0, ge=0)
    usage_score: int = Field(..., ge=0, le=100)
    support_tickets: int = Field(default=0, ge=0)
    nps_score: int = Field(default=20, ge=-100, le=100)
    days_to_renewal: int = Field(default=60, ge=1)
    source: str = Field(default="crm_telemetry", min_length=2, max_length=64)


class TelemetryWebhookOut(BaseModel):
    account_id: str
    composite_health_score: int
    churn_risk_tier: str
    triggered_save_play_id: str | None
    hitl_gate: str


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


def _verify_cs_signature(secret: str, body: bytes, signature_header: str | None) -> None:
    if not signature_header or not signature_header.startswith("sha256="):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed X-CS-Signature-256 header.",
        )
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature_header.strip()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid customer telemetry webhook signature.",
        )


@router.post("/webhooks/telemetry", response_model=TelemetryWebhookOut)
async def ingest_telemetry_webhook(
    payload: TelemetryWebhookIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TelemetryWebhookOut:
    """Ingest signed CRM/usage telemetry and trigger a 409-gated save play on at_risk."""
    settings = request.app.state.settings
    secret = getattr(settings, "webhook_secret", "")
    if secret:
        raw_body = await request.body()
        _verify_cs_signature(secret, raw_body, request.headers.get("X-CS-Signature-256"))

    score, tier = compute_health_score(
        payload.usage_score,
        payload.support_tickets,
        payload.nps_score,
        payload.days_to_renewal,
    )
    clean_name = payload.account_name.strip()
    acct = (
        await db.execute(select(CustomerAccount).where(CustomerAccount.account_name == clean_name))
    ).scalar_one_or_none()
    if acct is None:
        acct = CustomerAccount(
            account_name=clean_name,
            arr_usd=payload.arr_usd,
            usage_score=payload.usage_score,
            support_tickets=payload.support_tickets,
            nps_score=payload.nps_score,
            days_to_renewal=payload.days_to_renewal,
            composite_health_score=score,
            churn_risk_tier=tier,
            notes=f"Synced via {payload.source.strip()} telemetry webhook.",
        )
        db.add(acct)
        await db.flush()
    else:
        acct.arr_usd = payload.arr_usd
        acct.usage_score = payload.usage_score
        acct.support_tickets = payload.support_tickets
        acct.nps_score = payload.nps_score
        acct.days_to_renewal = payload.days_to_renewal
        acct.composite_health_score = score
        acct.churn_risk_tier = tier
        acct.notes = f"Synced via {payload.source.strip()} telemetry webhook."
        acct.updated_at = datetime.now(UTC)

    triggered_id: str | None = None
    if tier == "at_risk":
        save_offer = RenewalOffer(
            account_name=clean_name,
            play_type="churn_save_play",
            discount_pct=10,
            proposed_arr_usd=round(payload.arr_usd * 0.9, 2),
            outreach_summary=(
                f"Automated at-risk save play triggered by {payload.source.strip()} webhook "
                f"(health={score}, usage={payload.usage_score}, tickets={payload.support_tickets})."
            ),
            status="pending_approval",
        )
        db.add(save_offer)
        await db.flush()
        triggered_id = save_offer.id
        record_hitl_offer_event("triggered")

    await record_audit_event(
        db,
        actor="ai-cs-telemetry-webhook",
        action="telemetry_webhook_processed",
        entity_type="customer_account",
        entity_id=acct.id,
        summary=(
            f"Telemetry webhook for {clean_name}: score={score} ({tier}), "
            f"save_play={triggered_id is not None}"
        ),
        metadata={"score": score, "tier": tier, "save_play_id": triggered_id},
    )
    await db.commit()

    return TelemetryWebhookOut(
        account_id=acct.id,
        composite_health_score=score,
        churn_risk_tier=tier,
        triggered_save_play_id=triggered_id,
        hitl_gate="pending_approval" if triggered_id else "none",
    )
