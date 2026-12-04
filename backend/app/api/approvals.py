from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.action_monitor import run_execute_approved_action_node
from app.agents.graph import build_mailmate_graph, resume_approval_workflow
from app.core.database import get_db
from app.models.models import Email, EmailDraft
from app.schemas.agent import (
    ApprovalDecisionRequest,
    ApprovalDecisionResponse,
    ApprovalDraftResponse,
)

router = APIRouter(prefix="/approvals", tags=["approvals"])


def _to_approval_response(draft: EmailDraft, email: Email | None) -> ApprovalDraftResponse:
    return ApprovalDraftResponse(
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


@router.get("/pending", response_model=list[ApprovalDraftResponse])
async def list_pending_approvals(db: AsyncSession = Depends(get_db)):
    """List all proposed email actions awaiting human approval."""
    rows = (
        await db.execute(
            select(EmailDraft, Email)
            .join(Email, EmailDraft.email_id == Email.id)
            .where(EmailDraft.approval_status == "pending")
            .order_by(EmailDraft.id.desc())
        )
    ).all()
    return [_to_approval_response(draft, email) for draft, email in rows]


@router.get("", response_model=list[ApprovalDraftResponse])
async def list_all_approvals(db: AsyncSession = Depends(get_db)):
    """List recent pending, approved, and rejected draft actions."""
    rows = (
        await db.execute(
            select(EmailDraft, Email)
            .join(Email, EmailDraft.email_id == Email.id)
            .order_by(EmailDraft.id.desc())
            .limit(50)
        )
    ).all()
    return [_to_approval_response(draft, email) for draft, email in rows]


@router.post("/{draft_id}/decide", response_model=ApprovalDecisionResponse)
async def decide_approval(
    draft_id: int,
    payload: ApprovalDecisionRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Approve, request revision, or reject a paused LangGraph draft action."""
    graph = getattr(request.app.state, "mailmate_graph", None) or build_mailmate_graph()
    try:
        res = await resume_approval_workflow(
            db,
            graph=graph,
            draft_id=draft_id,
            decision_payload=payload.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    draft = res["draft"]
    email = await db.get(Email, draft.email_id)
    return ApprovalDecisionResponse(
        draft=_to_approval_response(draft, email),
        processing_status=res["processing_status"],
        execution_result=res["execution_result"],
    )


@router.post("/{draft_id}/retry", response_model=ApprovalDecisionResponse)
async def retry_approved_execution(
    draft_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Retry executing an already-approved action after a transient Gmail error or scope upgrade."""
    draft = await db.get(EmailDraft, draft_id)
    if draft is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Draft {draft_id} not found.",
        )
    if draft.approval_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only approved drafts can be retried.",
        )

    out = await run_execute_approved_action_node(
        {
            "draft_id": draft.id,
            "email_id": draft.email_id,
            "graph_thread_id": draft.graph_thread_id,
            "propose_archive": draft.proposed_action == "reply_and_archive",
            "approval_decision": {
                "action": "approve",
                "edited_body": draft.body,
                "proposed_labels": draft.proposed_labels,
                "archive": draft.proposed_action == "reply_and_archive",
            },
        },
        db,
    )
    await db.commit()
    await db.refresh(draft)
    email = await db.get(Email, draft.email_id)
    return ApprovalDecisionResponse(
        draft=_to_approval_response(draft, email),
        processing_status=email.processing_status if email else "unknown",
        execution_result=out.get("execution_result") or {},
    )
