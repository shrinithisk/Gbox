from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.reply_agent import run_reply_agent
from app.agents.search_agent import run_search_agent
from app.agents.summarizer_agent import run_summarizer_agent
from app.core.database import get_db
from app.models.models import Email, EmailAnalysis
from app.schemas.agent import ApprovalDraftResponse
from app.schemas.email import (
    EmailDetail,
    EmailListResponse,
    EmailSummary,
    EmailSyncRequest,
    EmailSyncResponse,
    ThreadResponse,
)
from app.schemas.gbox import (
    AIReplyRequest,
    AIReplyResponse,
    AISearchResponse,
    ComposeEmailRequest,
    ComposeEmailResponse,
    EmailStatePatchRequest,
    SearchMatchItem,
    SummarizeEmailResponse,
)
from app.services import gmail_service
from app.services.llm_service import LLMServiceError

router = APIRouter(prefix="/emails", tags=["emails"])


@router.post("/sync", response_model=EmailSyncResponse)
async def sync_emails(
    payload: EmailSyncRequest = EmailSyncRequest(),
    db: AsyncSession = Depends(get_db),
):
    """Fetch recent emails from Gmail and store them idempotently in PostgreSQL."""
    account = await gmail_service.get_connected_account(db)
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No connected Gmail account. Complete OAuth login first.",
        )

    try:
        result = await gmail_service.sync_emails(
            db,
            account,
            query=payload.query,
            max_results=min(max(payload.max_results, 1), 100),
        )
    except gmail_service.GmailAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    return EmailSyncResponse(**result)


@router.get("/ai-search", response_model=AISearchResponse)
async def ai_search_emails(
    q: str = Query(..., min_length=1),
    mode: str = Query(default="ai"),
    limit: int = Query(default=20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    """Intelligent natural-language or keyword email search."""
    use_ai = mode.lower() == "ai"
    interpretation, matches = await run_search_agent(
        db, query=q, use_ai=use_ai, limit=limit
    )
    await db.commit()
    return AISearchResponse(
        query=q,
        mode="ai" if use_ai else "keyword",
        interpretation=interpretation,
        total=len(matches),
        matches=[
            SearchMatchItem(
                email=EmailSummary.model_validate(email),
                relevance_score=score,
                match_reason=reason,
            )
            for email, score, reason in matches
        ],
    )


@router.get("", response_model=EmailListResponse)
async def list_emails(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    folder: str = Query(
        default="inbox",
        description="Filter by inbox, starred, sent, important, archived, trash, or all.",
    ),
    search: str | None = Query(default=None),
    unread_only: bool = Query(default=False),
    category: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """List synced emails with Gmail-style folder filtering and AI analysis."""
    stmt = select(Email).options(selectinload(Email.analysis))
    count_stmt = select(func.count(Email.id))

    f = folder.lower()
    if f == "inbox":
        stmt = stmt.where(
            Email.is_trashed.is_(False),
            Email.is_archived.is_(False),
            Email.folder == "inbox",
        )
        count_stmt = count_stmt.where(
            Email.is_trashed.is_(False),
            Email.is_archived.is_(False),
            Email.folder == "inbox",
        )
    elif f == "starred":
        stmt = stmt.where(Email.is_starred.is_(True), Email.is_trashed.is_(False))
        count_stmt = count_stmt.where(
            Email.is_starred.is_(True), Email.is_trashed.is_(False)
        )
    elif f == "sent":
        stmt = stmt.where(Email.folder == "sent", Email.is_trashed.is_(False))
        count_stmt = count_stmt.where(
            Email.folder == "sent", Email.is_trashed.is_(False)
        )
    elif f == "archived":
        stmt = stmt.where(Email.is_archived.is_(True), Email.is_trashed.is_(False))
        count_stmt = count_stmt.where(
            Email.is_archived.is_(True), Email.is_trashed.is_(False)
        )
    elif f == "trash":
        stmt = stmt.where(Email.is_trashed.is_(True))
        count_stmt = count_stmt.where(Email.is_trashed.is_(True))
    elif f == "important":
        stmt = stmt.join(EmailAnalysis, Email.id == EmailAnalysis.email_id).where(
            Email.is_trashed.is_(False),
            or_(
                EmailAnalysis.priority.in_(["urgent", "high"]),
                EmailAnalysis.category.in_(["urgent", "important"]),
            ),
        )
        count_stmt = count_stmt.join(
            EmailAnalysis, Email.id == EmailAnalysis.email_id
        ).where(
            Email.is_trashed.is_(False),
            or_(
                EmailAnalysis.priority.in_(["urgent", "high"]),
                EmailAnalysis.category.in_(["urgent", "important"]),
            ),
        )
    elif f != "all":
        stmt = stmt.where(Email.is_trashed.is_(False))
        count_stmt = count_stmt.where(Email.is_trashed.is_(False))

    if unread_only:
        stmt = stmt.where(Email.is_unread.is_(True))
        count_stmt = count_stmt.where(Email.is_unread.is_(True))

    if category or priority:
        if f != "important":
            stmt = stmt.join(EmailAnalysis, Email.id == EmailAnalysis.email_id)
            count_stmt = count_stmt.join(
                EmailAnalysis, Email.id == EmailAnalysis.email_id
            )
        if category:
            stmt = stmt.where(EmailAnalysis.category == category)
            count_stmt = count_stmt.where(EmailAnalysis.category == category)
        if priority:
            stmt = stmt.where(EmailAnalysis.priority == priority)
            count_stmt = count_stmt.where(EmailAnalysis.priority == priority)

    if search:
        pattern = f"%{search.strip()}%"
        search_filter = or_(
            Email.subject.ilike(pattern),
            Email.sender.ilike(pattern),
            Email.snippet.ilike(pattern),
            Email.clean_body.ilike(pattern),
        )
        stmt = stmt.where(search_filter)
        count_stmt = count_stmt.where(search_filter)

    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(
            stmt.order_by(Email.received_at.desc(), Email.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()

    return EmailListResponse(
        total=total,
        items=[EmailSummary.model_validate(row) for row in rows],
    )


@router.post("/compose", response_model=ComposeEmailResponse)
async def compose_email(
    payload: ComposeEmailRequest,
    db: AsyncSession = Depends(get_db),
):
    """Send an email through Gmail only when explicitly confirmed by the user."""
    if not payload.confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit user confirmation (confirmed=true) is required to send email.",
        )

    account = await gmail_service.get_connected_account(db)
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No connected Gmail account.",
        )
    if not gmail_service.has_write_scopes(account):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Gmail Send permission not granted yet. Click 'Grant Send & Label Access' first.",
        )

    try:
        sent_resp = await gmail_service.send_new_email(
            db,
            account,
            to_email=payload.to_email,
            subject=payload.subject,
            body=payload.body,
            thread_id=payload.thread_id,
        )
    except gmail_service.GmailServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    sent_id = str(sent_resp["id"])
    thread_id = str(sent_resp.get("threadId") or payload.thread_id or sent_id)
    email_row = Email(
        user_id=account.user_id,
        gmail_account_id=account.id,
        gmail_message_id=sent_id,
        gmail_thread_id=thread_id,
        sender=account.google_email,
        recipients=[payload.to_email],
        subject=payload.subject,
        snippet=payload.body[:180],
        clean_body=payload.body,
        received_at=datetime.now(timezone.utc),
        gmail_labels=["SENT"],
        attachments=[],
        is_unread=False,
        is_starred=False,
        is_archived=False,
        is_trashed=False,
        folder="sent",
        processing_status="completed",
    )
    db.add(email_row)
    await db.commit()
    refreshed = (
        await db.execute(
            select(Email)
            .options(selectinload(Email.analysis))
            .where(Email.id == email_row.id)
        )
    ).scalar_one()

    return ComposeEmailResponse(
        sent=True,
        gmail_message_id=sent_id,
        gmail_thread_id=thread_id,
        email=EmailSummary.model_validate(refreshed),
    )


@router.get("/thread/{gmail_thread_id}", response_model=ThreadResponse)
async def get_thread(
    gmail_thread_id: str,
    refresh: bool = Query(
        default=False,
        description="When true, fetches the latest thread messages live from Gmail API.",
    ),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve all messages in a Gmail thread ordered chronologically."""
    if refresh:
        account = await gmail_service.get_connected_account(db)
        if account is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No connected Gmail account to refresh thread from Gmail.",
            )
        try:
            messages = await gmail_service.sync_thread(db, account, gmail_thread_id)
        except gmail_service.GmailAuthError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(exc),
            ) from exc
    else:
        messages = list(
            (
                await db.execute(
                    select(Email)
                    .options(selectinload(Email.analysis))
                    .where(Email.gmail_thread_id == gmail_thread_id)
                    .order_by(Email.received_at.asc(), Email.id.asc())
                )
            )
            .scalars()
            .all()
        )

    if not messages:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Thread {gmail_thread_id} not found.",
        )

    return ThreadResponse(
        gmail_thread_id=gmail_thread_id,
        messages=[EmailDetail.model_validate(msg) for msg in messages],
    )


@router.patch("/{email_id}/state", response_model=EmailDetail)
async def update_email_state(
    email_id: int,
    payload: EmailStatePatchRequest,
    db: AsyncSession = Depends(get_db),
):
    """Mark an email read/unread, starred/unstarred, archived, or trashed."""
    email = (
        await db.execute(
            select(Email)
            .options(selectinload(Email.analysis))
            .where(Email.id == email_id)
        )
    ).scalar_one_or_none()
    if email is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Email {email_id} not found.",
        )

    add_labels: list[str] = []
    remove_labels: list[str] = []

    if payload.is_unread is not None and payload.is_unread != email.is_unread:
        email.is_unread = payload.is_unread
        (add_labels if payload.is_unread else remove_labels).append("UNREAD")

    if payload.is_starred is not None and payload.is_starred != email.is_starred:
        email.is_starred = payload.is_starred
        (add_labels if payload.is_starred else remove_labels).append("STARRED")

    if payload.is_archived is not None:
        email.is_archived = payload.is_archived
        if payload.is_archived:
            email.is_trashed = False
            email.folder = "archived"
            remove_labels.append("INBOX")
        elif not email.is_trashed and email.folder == "archived":
            email.folder = "inbox"
            add_labels.append("INBOX")

    if payload.is_trashed is not None:
        email.is_trashed = payload.is_trashed
        if payload.is_trashed:
            email.folder = "trash"
            add_labels.append("TRASH")
            remove_labels.append("INBOX")
        else:
            email.folder = "archived" if email.is_archived else "inbox"
            remove_labels.append("TRASH")
            if not email.is_archived:
                add_labels.append("INBOX")

    labels = set(email.gmail_labels or [])
    labels.update(add_labels)
    labels.difference_update(remove_labels)
    email.gmail_labels = sorted(labels)

    account = await gmail_service.get_connected_account(db)
    if account is not None and gmail_service.has_write_scopes(account) and (add_labels or remove_labels):
        try:
            await gmail_service.modify_system_labels(
                db,
                account,
                gmail_message_id=email.gmail_message_id,
                add_labels=add_labels,
                remove_labels=remove_labels,
            )
        except gmail_service.GmailServiceError:
            # Keep local state consistent even if Gmail API fails transiently
            pass

    await db.commit()
    refreshed = (
        await db.execute(
            select(Email)
            .options(selectinload(Email.analysis))
            .where(Email.id == email.id)
        )
    ).scalar_one()
    return EmailDetail.model_validate(refreshed)


@router.post("/{email_id}/summarize", response_model=SummarizeEmailResponse)
async def summarize_email(
    email_id: int,
    force: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    """Generate a structured AI summary for an email."""
    try:
        summary, cached = await run_summarizer_agent(
            db, email_id=email_id, force_refresh=force
        )
        await db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except LLMServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    return SummarizeEmailResponse(email_id=email_id, summary=summary, cached=cached)


@router.post("/{email_id}/ai-reply", response_model=AIReplyResponse)
async def generate_ai_reply(
    email_id: int,
    payload: AIReplyRequest,
    db: AsyncSession = Depends(get_db),
):
    """Generate an editable AI reply draft in the requested tone (never auto-sent)."""
    try:
        draft, sender_intent = await run_reply_agent(
            db,
            email_id=email_id,
            tone=payload.tone,
            instructions=payload.instructions,
            draft_id=payload.draft_id,
        )
        await db.commit()
        await db.refresh(draft)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except LLMServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    email = await db.get(Email, email_id)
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
        email_subject=email.subject if email else None,
        email_sender=email.sender if email else None,
        email_snippet=email.snippet if email else None,
    )
    return AIReplyResponse(draft=draft_resp, sender_intent=sender_intent, tone=payload.tone)


@router.get("/{email_id}", response_model=EmailDetail)
async def get_email(email_id: int, db: AsyncSession = Depends(get_db)):
    """Retrieve full details and cleaned body for a single synced email."""
    email = (
        await db.execute(
            select(Email)
            .options(selectinload(Email.analysis))
            .where(Email.id == email_id)
        )
    ).scalar_one_or_none()
    if email is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Email {email_id} not found.",
        )
    return EmailDetail.model_validate(email)
