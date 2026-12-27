from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit_event
from app.core.database import get_db
from app.core.telemetry import record_hitl_offer_event
from app.renewals.models import RenewalOffer

router = APIRouter(prefix="/renewals", tags=["renewals"])


class RenewalOfferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_name: str
    play_type: str
    discount_pct: int
    proposed_arr_usd: float
    outreach_summary: str
    status: str
    approved_by: str | None
    approved_at: datetime | None
    sent_at: datetime | None
    created_at: datetime


class ApproveOfferIn(BaseModel):
    approved_by: str = Field(..., min_length=2, max_length=120)


@router.get("/offers", response_model=list[RenewalOfferOut])
async def list_offers(db: AsyncSession = Depends(get_db)) -> list[RenewalOfferOut]:
    """List renewal and save-play offers ordered newest first."""
    rows = (
        (await db.execute(select(RenewalOffer).order_by(RenewalOffer.created_at.desc())))
        .scalars()
        .all()
    )
    return [RenewalOfferOut.model_validate(r) for r in rows]


@router.post("/offers/{offer_id}/approve", response_model=RenewalOfferOut)
async def approve_offer(
    offer_id: str,
    payload: ApproveOfferIn,
    db: AsyncSession = Depends(get_db),
) -> RenewalOfferOut:
    """Grant explicit CSM/VP HITL sign-off for a commercial renewal or save offer."""
    offer = (
        await db.execute(select(RenewalOffer).where(RenewalOffer.id == offer_id))
    ).scalar_one_or_none()
    if offer is None:
        raise HTTPException(status_code=404, detail="Renewal offer not found")
    offer.status = "approved"
    offer.approved_by = payload.approved_by.strip()
    offer.approved_at = datetime.now(UTC)
    await record_audit_event(
        db,
        actor=offer.approved_by,
        action="renewal_offer_approved",
        entity_type="renewal_offer",
        entity_id=offer.id,
        summary=f"Approved {offer.play_type} offer for {offer.account_name}",
        metadata={"discount_pct": offer.discount_pct, "arr_usd": offer.proposed_arr_usd},
    )
    await db.commit()
    await db.refresh(offer)
    record_hitl_offer_event("approved")
    return RenewalOfferOut.model_validate(offer)


@router.post("/offers/{offer_id}/send", response_model=RenewalOfferOut)
async def send_offer(offer_id: str, db: AsyncSession = Depends(get_db)) -> RenewalOfferOut:
    """Send renewal/save outreach; enforces HTTP 409 if HITL approval is missing."""
    offer = (
        await db.execute(select(RenewalOffer).where(RenewalOffer.id == offer_id))
    ).scalar_one_or_none()
    if offer is None:
        raise HTTPException(status_code=404, detail="Renewal offer not found")
    if offer.status != "approved" or not offer.approved_by:
        record_hitl_offer_event("blocked_409")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "HITL CSM/VP approval required before sending commercial "
                f"'{offer.play_type}' offer to {offer.account_name}."
            ),
        )
    offer.status = "sent"
    offer.sent_at = datetime.now(UTC)
    await record_audit_event(
        db,
        actor=offer.approved_by,
        action="renewal_offer_sent",
        entity_type="renewal_offer",
        entity_id=offer.id,
        summary=f"Sent {offer.play_type} offer (${offer.proposed_arr_usd:,.2f}) to "
        f"{offer.account_name}",
    )
    await db.commit()
    await db.refresh(offer)
    record_hitl_offer_event("sent")
    return RenewalOfferOut.model_validate(offer)
