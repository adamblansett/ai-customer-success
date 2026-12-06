from datetime import datetime

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit_event
from app.core.database import get_db
from app.core.llm import LLMRequest, LLMRouter
from app.qbr.models import QbrDeck

router = APIRouter(prefix="/qbr", tags=["qbr"])


class QbrGenerateIn(BaseModel):
    account_name: str = Field(..., min_length=2, max_length=120)
    quarter_label: str = Field(default="Q4-2026", max_length=24)
    roi_summary: str = Field(..., min_length=5)
    expansion_opportunity_usd: float = Field(default=15000.0, ge=0.0)


class QbrDeckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_name: str
    quarter_label: str
    roi_summary: str
    expansion_opportunity_usd: float
    executive_brief: str
    status: str
    generated_at: datetime


@router.get("", response_model=list[QbrDeckOut])
async def list_qbrs(db: AsyncSession = Depends(get_db)) -> list[QbrDeckOut]:
    """List QBR executive briefs ordered newest first."""
    rows = (
        (await db.execute(select(QbrDeck).order_by(QbrDeck.generated_at.desc())))
        .scalars()
        .all()
    )
    return [QbrDeckOut.model_validate(r) for r in rows]


@router.post("/generate", response_model=QbrDeckOut, status_code=status.HTTP_201_CREATED)
async def generate_qbr(
    payload: QbrGenerateIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> QbrDeckOut:
    """Synthesize a QBR executive brief summarizing ROI outcomes and upsell headroom."""
    llm_router: LLMRouter = request.app.state.llm_router
    llm_res = await llm_router.generate(
        LLMRequest(
            task="qbr_synthesis",
            system_prompt="You are an enterprise Customer Success director drafting QBR briefs.",
            user_prompt=f"{payload.account_name} {payload.quarter_label}: {payload.roi_summary}",
        )
    )
    deck = QbrDeck(
        account_name=payload.account_name.strip(),
        quarter_label=payload.quarter_label.strip(),
        roi_summary=payload.roi_summary.strip(),
        expansion_opportunity_usd=round(payload.expansion_opportunity_usd, 2),
        executive_brief=f"[{llm_res.provider}] {llm_res.content}",
        status="ready",
    )
    db.add(deck)
    await db.flush()
    await record_audit_event(
        db,
        actor="ai-cs-qbr",
        action="qbr_generated",
        entity_type="qbr_deck",
        entity_id=deck.id,
        summary=f"Generated {deck.quarter_label} QBR brief for {deck.account_name}",
        metadata={"expansion_usd": deck.expansion_opportunity_usd},
    )
    await db.commit()
    await db.refresh(deck)
    return QbrDeckOut.model_validate(deck)
