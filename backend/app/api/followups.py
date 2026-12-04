from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.models import Email, FollowUp
from app.scheduler.followups import check_pending_followups
from app.schemas.agent import FollowUpCheckResponse, FollowUpResponse

router = APIRouter(prefix="/followups", tags=["followups"])


class FollowUpUpdateRequest(BaseModel):
    status: Literal["waiting", "overdue", "resolved", "cancelled"]


def _to_followup_response(fup: FollowUp, email: Email | None) -> FollowUpResponse:
    return FollowUpResponse(
        id=fup.id,
        email_id=fup.email_id,
        gmail_thread_id=fup.gmail_thread_id,
        due_at=fup.due_at,
        reason=fup.reason,
        status=fup.status,
        created_at=fup.created_at,
        updated_at=fup.updated_at,
        email_subject=email.subject if email else None,
        email_sender=email.sender if email else None,
    )


@router.get("", response_model=list[FollowUpResponse])
async def list_followups(db: AsyncSession = Depends(get_db)):
    """List scheduled and overdue follow-up reminders."""
    rows = (
        await db.execute(
            select(FollowUp, Email)
            .join(Email, FollowUp.email_id == Email.id)
            .order_by(FollowUp.due_at.asc(), FollowUp.id.desc())
        )
    ).all()
    return [_to_followup_response(fup, email) for fup, email in rows]


@router.post("/check", response_model=FollowUpCheckResponse)
async def run_followup_check(db: AsyncSession = Depends(get_db)):
    """Manually trigger the follow-up monitor check."""
    summary = await check_pending_followups(db)
    return FollowUpCheckResponse(**summary)


@router.patch("/{followup_id}", response_model=FollowUpResponse)
async def update_followup_status(
    followup_id: int,
    payload: FollowUpUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Update a follow-up status (e.g., mark resolved or cancelled)."""
    fup = await db.get(FollowUp, followup_id)
    if fup is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"FollowUp {followup_id} not found.",
        )
    fup.status = payload.status
    await db.commit()
    await db.refresh(fup)
    email = await db.get(Email, fup.email_id)
    return _to_followup_response(fup, email)
