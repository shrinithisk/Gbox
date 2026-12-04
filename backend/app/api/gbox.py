from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.briefing_agent import generate_daily_briefing
from app.agents.digest_agent import generate_one_liner_digest
from app.agents.orchestrator import run_orchestrator_chat
from app.core.database import get_db
from app.models.models import ChatMessage, Email, User
from app.schemas.agent import ApprovalDraftResponse
from app.schemas.email import EmailSummary
from app.schemas.gbox import (
    ChatMessageResponse,
    ChatRequest,
    DailyBriefingResponse,
    OneLinerDigestResponse,
    UserSettingsResponse,
    UserSettingsUpdateRequest,
)
from app.services import gmail_service

router = APIRouter(tags=["gbox"])


async def _get_or_create_primary_user(db: AsyncSession) -> User:
    account = await gmail_service.get_latest_account(db)
    if account is not None:
        user = await db.get(User, account.user_id)
        if user is not None:
            return user

    user = (await db.execute(select(User).order_by(User.id.asc()).limit(1))).scalar_one_or_none()
    if user is not None:
        return user

    user = User(email="local@gbox.ai", name="Gbox User", preferences={})
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@router.get("/briefing/daily", response_model=DailyBriefingResponse)
@router.post("/briefing/daily", response_model=DailyBriefingResponse)
async def daily_briefing(db: AsyncSession = Depends(get_db)):
    """Generate My Daily Briefing across recent emails, deadlines, and tasks."""
    stats, briefing = await generate_daily_briefing(db)
    return DailyBriefingResponse(
        generated_at=datetime.now(timezone.utc),
        stats=stats,
        briefing=briefing,
    )


@router.get("/digest/one-liners", response_model=OneLinerDigestResponse)
@router.post("/digest/one-liners", response_model=OneLinerDigestResponse)
async def one_liner_digest(
    target_date: str | None = Query(
        default=None, description="Optional YYYY-MM-DD local date filter."
    ),
    mode: str = Query(default="date", description="'date' or 'latest'"),
    limit: int = Query(default=10, ge=1, le=15),
    tz_offset_minutes: int = Query(
        default=0, description="Browser Date.getTimezoneOffset() in minutes."
    ),
    force: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    """Return crisp one-line summaries for a specific date or latest 10 emails."""
    return await generate_one_liner_digest(
        db,
        target_date=target_date,
        mode=mode,
        limit=limit,
        tz_offset_minutes=tz_offset_minutes,
        force_refresh=force,
    )


@router.post("/chat", response_model=ChatMessageResponse)
async def chat_with_gbox(
    payload: ChatRequest,
    db: AsyncSession = Depends(get_db),
):
    """Run the Gbox Orchestrator Agent for conversational email search, Q&A, and drafting."""
    user = await _get_or_create_primary_user(db)
    assistant_msg, ref_emails, draft = await run_orchestrator_chat(
        db,
        user_id=user.id,
        session_id=payload.session_id,
        user_message=payload.message,
        active_email_id=payload.active_email_id,
    )

    draft_resp: ApprovalDraftResponse | None = None
    if draft is not None:
        em = await db.get(Email, draft.email_id)
        draft_resp = ApprovalDraftResponse(
            id=draft.id,
            email_id=draft.email_id,
            graph_thread_id=draft.graph_thread_id,
            recipient=draft.recipient,
            subject=draft.subject,
            body=draft.body,
            proposed_action=draft.proposed_action,
            proposed_labels=draft.proposed_labels,
            approval_status=draft.approval_status,
            execution_status=draft.execution_status,
            gmail_draft_id=draft.gmail_draft_id,
            sent_message_id=draft.sent_message_id,
            error_message=draft.error_message,
            created_at=draft.created_at,
            updated_at=draft.updated_at,
            email_subject=em.subject if em else None,
            email_sender=em.sender if em else None,
            email_snippet=em.snippet if em else None,
        )

    return ChatMessageResponse(
        id=assistant_msg.id,
        session_id=assistant_msg.session_id,
        role=assistant_msg.role,
        content=assistant_msg.content,
        referenced_emails=[EmailSummary.model_validate(e) for e in ref_emails],
        generated_draft=draft_resp,
        agent_trace=assistant_msg.agent_trace,
        created_at=assistant_msg.created_at,
    )


@router.get("/chat/history", response_model=list[ChatMessageResponse])
async def get_chat_history(
    session_id: str = Query(default="default"),
    db: AsyncSession = Depends(get_db),
):
    """Return persistent conversational history for a chat session."""
    user = await _get_or_create_primary_user(db)
    rows = list(
        (
            await db.execute(
                select(ChatMessage)
                .where(
                    ChatMessage.user_id == user.id,
                    ChatMessage.session_id == session_id,
                )
                .order_by(ChatMessage.id.asc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )

    all_ref_ids = {eid for r in rows for eid in (r.referenced_email_ids or [])}
    emails_by_id: dict[int, Email] = {}
    if all_ref_ids:
        fetched = (
            await db.execute(
                select(Email)
                .options(selectinload(Email.analysis))
                .where(Email.id.in_(all_ref_ids))
            )
        ).scalars().all()
        emails_by_id = {e.id: e for e in fetched}

    return [
        ChatMessageResponse(
            id=r.id,
            session_id=r.session_id,
            role=r.role,
            content=r.content,
            referenced_emails=[
                EmailSummary.model_validate(emails_by_id[eid])
                for eid in (r.referenced_email_ids or [])
                if eid in emails_by_id
            ],
            generated_draft=None,
            agent_trace=r.agent_trace,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.delete("/chat/history")
async def clear_chat_history(
    session_id: str = Query(default="default"),
    db: AsyncSession = Depends(get_db),
):
    """Clear conversation history for a session."""
    user = await _get_or_create_primary_user(db)
    await db.execute(
        delete(ChatMessage).where(
            ChatMessage.user_id == user.id,
            ChatMessage.session_id == session_id,
        )
    )
    await db.commit()
    return {"cleared": True, "session_id": session_id}


@router.get("/settings", response_model=UserSettingsResponse)
async def get_settings_endpoint(db: AsyncSession = Depends(get_db)):
    """Get user preferences (VIP senders, default reply tone, signature)."""
    user = await _get_or_create_primary_user(db)
    prefs = dict(user.preferences or {})
    return UserSettingsResponse(
        email=user.email,
        name=user.name,
        vip_senders=list(prefs.get("vip_senders") or []),
        default_reply_tone=prefs.get("default_reply_tone") or "professional",
        signature=str(prefs.get("signature") or ""),
    )


@router.patch("/settings", response_model=UserSettingsResponse)
async def update_settings_endpoint(
    payload: UserSettingsUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Update VIP senders, default reply tone, or signature."""
    user = await _get_or_create_primary_user(db)
    prefs = dict(user.preferences or {})
    if payload.vip_senders is not None:
        prefs["vip_senders"] = [s.strip() for s in payload.vip_senders if s.strip()]
    if payload.default_reply_tone is not None:
        prefs["default_reply_tone"] = payload.default_reply_tone
    if payload.signature is not None:
        prefs["signature"] = payload.signature

    user.preferences = prefs
    await db.commit()
    await db.refresh(user)
    return UserSettingsResponse(
        email=user.email,
        name=user.name,
        vip_senders=list(prefs.get("vip_senders") or []),
        default_reply_tone=prefs.get("default_reply_tone") or "professional",
        signature=str(prefs.get("signature") or ""),
    )
