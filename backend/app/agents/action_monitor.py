from email.utils import parseaddr
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.state import MailMateState
from app.agents.tools import (
    get_user_preferences_tool,
    record_agent_log,
    schedule_followup_tool,
)
from app.models.models import Email, EmailDraft
from app.schemas.agent import DraftGenerationOutput
from app.services import gmail_service
from app.services.llm_service import generate_structured

AGENT_NAME = "Action & Monitoring Agent"


def _extract_reply_address(sender: str) -> str:
    _, addr = parseaddr(sender or "")
    return addr or sender


async def run_action_monitoring_node(
    state: MailMateState, db: AsyncSession
) -> MailMateState:
    """Agent 3: Draft contextual reply, propose labels/archive, schedule follow-ups."""
    email_id = state["email_id"]
    user_id = state["user_id"]
    graph_thread_id = state["graph_thread_id"]
    email_payload = state["email_payload"]
    analysis = state["analysis"]
    action_plan = state["action_plan"]
    next_workflow = state.get("next_workflow", "reply")
    approval_decision = state.get("approval_decision") or {}
    revision_feedback = approval_decision.get("feedback")

    prefs = await get_user_preferences_tool(db, user_id)

    system_instruction = (
        "You are Agent 3 (Action & Monitoring Agent) in MailMate AI. "
        "Based on the email content, Agent 1 analysis, and Agent 2 action plan, "
        "generate an appropriate action proposal:\n"
        "- If a reply is needed ('reply' or 'followup'), write a polite, clear, concise reply body.\n"
        "- If organization is needed ('organize'), propose clean Gmail labels and whether to archive.\n"
        "- Decide if a follow-up check should be scheduled (e.g. 2-3 days ahead).\n"
        "If revision feedback from the human is provided, strictly incorporate it."
    )

    feedback_block = (
        f"\nHUMAN REVISION FEEDBACK: {revision_feedback}\n"
        if revision_feedback
        else ""
    )

    prompt = (
        f"Next Workflow Route: {next_workflow}\n"
        f"User Preferences: {prefs.get('preferences')}\n"
        f"Email From: {email_payload.get('sender')}\n"
        f"Email Subject: {email_payload.get('subject')}\n"
        f"Email Body:\n{email_payload.get('body')}\n\n"
        f"Agent 1 Summary: {analysis.get('summary')}\n"
        f"Agent 1 Entities: {analysis.get('entities')}\n"
        f"Agent 2 Decision: {action_plan.get('decision_summary')}\n"
        f"Recommended Labels: {action_plan.get('recommended_labels')}\n"
        f"{feedback_block}"
    )

    draft_out = await generate_structured(
        system_instruction=system_instruction,
        prompt=prompt,
        response_schema=DraftGenerationOutput,
    )

    recipient = _extract_reply_address(str(email_payload.get("sender") or ""))
    subject = draft_out.reply_subject.strip() or (
        email_payload["subject"]
        if str(email_payload["subject"]).lower().startswith("re:")
        else f"Re: {email_payload['subject']}"
    )

    proposed_action = draft_out.proposed_action
    if proposed_action == "reply" and draft_out.propose_archive:
        proposed_action = "reply_and_archive"

    # Attempt real Gmail draft creation when write scopes are granted
    gmail_draft_id: str | None = None
    account = await gmail_service.get_connected_account(db)
    if (
        account is not None
        and draft_out.reply_body.strip()
        and proposed_action in {"reply", "reply_and_archive", "followup"}
    ):
        if gmail_service.has_write_scopes(account):
            try:
                gmail_draft_id = await gmail_service.create_gmail_draft(
                    db,
                    account,
                    to_email=recipient,
                    subject=subject,
                    body=draft_out.reply_body,
                    thread_id=str(email_payload["gmail_thread_id"]),
                )
            except gmail_service.GmailServiceError as exc:
                await record_agent_log(
                    db,
                    graph_thread_id=graph_thread_id,
                    email_id=email_id,
                    agent_name=AGENT_NAME,
                    decision="Gmail draft API failed; stored local draft for approval.",
                    tool_called="create_email_draft",
                    tool_input={"recipient": recipient, "subject": subject},
                    result=str(exc),
                )
        else:
            await record_agent_log(
                db,
                graph_thread_id=graph_thread_id,
                email_id=email_id,
                agent_name=AGENT_NAME,
                decision="Gmail account lacks send/modify scopes; stored draft locally for review.",
                tool_called="create_email_draft",
                tool_input={"recipient": recipient},
                result="local_draft_only (reconnect Gmail to sync drafts/send)",
            )

    existing_draft_id = state.get("draft_id")
    draft_row: EmailDraft | None = None
    if existing_draft_id:
        draft_row = await db.get(EmailDraft, existing_draft_id)
    if draft_row is None:
        draft_row = (
            await db.execute(
                select(EmailDraft)
                .where(
                    EmailDraft.email_id == email_id,
                    EmailDraft.approval_status == "pending",
                )
                .order_by(EmailDraft.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    if draft_row is None:
        draft_row = EmailDraft(
            user_id=user_id,
            email_id=email_id,
            graph_thread_id=graph_thread_id,
            recipient=recipient,
            subject=subject,
            body=draft_out.reply_body,
            proposed_action=proposed_action,
            proposed_labels=draft_out.proposed_labels,
            approval_status="pending",
            execution_status="not_started",
            gmail_draft_id=gmail_draft_id,
        )
        db.add(draft_row)
    else:
        draft_row.graph_thread_id = graph_thread_id
        draft_row.recipient = recipient
        draft_row.subject = subject
        draft_row.body = draft_out.reply_body
        draft_row.proposed_action = proposed_action
        draft_row.proposed_labels = draft_out.proposed_labels
        draft_row.approval_status = "pending"
        draft_row.execution_status = "not_started"
        draft_row.error_message = None
        if gmail_draft_id:
            draft_row.gmail_draft_id = gmail_draft_id

    await db.flush()

    if draft_out.schedule_followup_days or next_workflow == "followup":
        days = draft_out.schedule_followup_days or 2
        reason = (
            draft_out.followup_reason
            or action_plan.get("followup_reason")
            or "Track reply/resolution on email thread."
        )
        fup, created = await schedule_followup_tool(
            db,
            user_id=user_id,
            email_id=email_id,
            gmail_thread_id=str(email_payload["gmail_thread_id"]),
            days_ahead=days,
            reason=reason,
        )
        await record_agent_log(
            db,
            graph_thread_id=graph_thread_id,
            email_id=email_id,
            agent_name=AGENT_NAME,
            decision=f"{'Scheduled' if created else 'Updated'} follow-up check in {days} day(s).",
            tool_called="schedule_followup",
            tool_input={"days_ahead": days, "reason": reason},
            result=f"followup_id={fup.id}, due_at={fup.due_at.isoformat()}",
        )

    email_row = await db.get(Email, email_id)
    if email_row is not None:
        email_row.processing_status = "awaiting_approval"

    await record_agent_log(
        db,
        graph_thread_id=graph_thread_id,
        email_id=email_id,
        agent_name=AGENT_NAME,
        decision=(
            f"Prepared '{proposed_action}' proposal (draft #{draft_row.id}) "
            f"and paused for human approval. {draft_out.action_reasoning}"
        ),
        tool_called="create_email_draft",
        tool_input={
            "draft_id": draft_row.id,
            "proposed_action": proposed_action,
            "proposed_labels": draft_out.proposed_labels,
            "propose_archive": draft_out.propose_archive,
        },
        result=f"gmail_draft_id={gmail_draft_id or 'local'}, awaiting_approval",
    )

    return {
        "draft_id": draft_row.id,
        "proposed_action": proposed_action,
        "proposed_labels": draft_out.proposed_labels,
        "propose_archive": draft_out.propose_archive,
    }


async def run_execute_approved_action_node(
    state: MailMateState, db: AsyncSession
) -> MailMateState:
    """Execute explicitly human-approved Gmail actions (send, label, archive)."""
    draft_id = state["draft_id"]
    email_id = state["email_id"]
    graph_thread_id = state["graph_thread_id"]
    decision = state.get("approval_decision") or {}

    draft = await db.get(EmailDraft, draft_id)
    email_row = await db.get(Email, email_id)
    if draft is None or email_row is None:
        return {"execution_result": {"status": "failed", "error": "Draft or email missing"}}

    if decision.get("edited_body") is not None:
        draft.body = str(decision["edited_body"])
    if decision.get("proposed_labels") is not None:
        draft.proposed_labels = [str(l) for l in decision["proposed_labels"]]
    archive = bool(decision.get("archive", state.get("propose_archive", False)))

    draft.approval_status = "approved"
    account = await gmail_service.get_connected_account(db)

    if account is None:
        draft.execution_status = "failed"
        draft.error_message = "No connected Gmail account."
        await record_agent_log(
            db,
            graph_thread_id=graph_thread_id,
            email_id=email_id,
            agent_name=AGENT_NAME,
            decision="Approved action could not execute: Gmail account disconnected.",
            tool_called="send_approved_email",
            tool_input={"draft_id": draft_id},
            result="failed: disconnected",
        )
        return {"execution_result": {"status": "failed", "error": draft.error_message}}

    if not gmail_service.has_write_scopes(account):
        draft.execution_status = "failed"
        draft.error_message = (
            "Gmail account only has read-only scope. Click Upgrade/Reconnect Gmail "
            "in the top bar to grant Send & Modify permissions, then retry approval."
        )
        await record_agent_log(
            db,
            graph_thread_id=graph_thread_id,
            email_id=email_id,
            agent_name=AGENT_NAME,
            decision="Blocked execution because Gmail write scopes have not been granted.",
            tool_called="send_approved_email",
            tool_input={"draft_id": draft_id},
            result="failed: insufficient scopes",
        )
        return {"execution_result": {"status": "failed", "error": draft.error_message}}

    exec_summary: dict[str, Any] = {"status": "executed"}
    try:
        if draft.proposed_action in {"reply", "reply_and_archive", "followup"} and draft.body.strip():
            sent_id = await gmail_service.send_gmail_reply(
                db,
                account,
                to_email=draft.recipient,
                subject=draft.subject,
                body=draft.body,
                thread_id=email_row.gmail_thread_id,
            )
            draft.sent_message_id = sent_id
            exec_summary["sent_message_id"] = sent_id
            await record_agent_log(
                db,
                graph_thread_id=graph_thread_id,
                email_id=email_id,
                agent_name=AGENT_NAME,
                decision=f"Sent approved reply to {draft.recipient}.",
                tool_called="send_approved_email",
                tool_input={"draft_id": draft_id, "recipient": draft.recipient},
                result=f"sent_message_id={sent_id}",
            )

        if draft.proposed_labels or archive:
            label_ids = await gmail_service.apply_labels_and_archive(
                db,
                account,
                gmail_message_id=email_row.gmail_message_id,
                label_names=draft.proposed_labels,
                archive=archive,
            )
            exec_summary["applied_label_ids"] = label_ids
            exec_summary["archived"] = archive
            await record_agent_log(
                db,
                graph_thread_id=graph_thread_id,
                email_id=email_id,
                agent_name=AGENT_NAME,
                decision=f"Applied labels={draft.proposed_labels}, archive={archive}.",
                tool_called="archive_email" if archive else "apply_gmail_label",
                tool_input={"labels": draft.proposed_labels, "archive": archive},
                result=f"applied_label_ids={label_ids}",
            )

        draft.execution_status = "executed"
        draft.error_message = None
        email_row.processing_status = "completed"
    except gmail_service.GmailServiceError as exc:
        draft.execution_status = "failed"
        draft.error_message = str(exc)
        exec_summary = {"status": "failed", "error": str(exc)}
        await record_agent_log(
            db,
            graph_thread_id=graph_thread_id,
            email_id=email_id,
            agent_name=AGENT_NAME,
            decision="Gmail execution failed after approval.",
            tool_called="send_approved_email",
            tool_input={"draft_id": draft_id},
            result=str(exc),
        )

    await db.flush()
    return {"execution_result": exec_summary}


async def run_reject_action_node(
    state: MailMateState, db: AsyncSession
) -> MailMateState:
    """Cancel proposed Gmail action when human rejects."""
    draft_id = state["draft_id"]
    email_id = state["email_id"]
    graph_thread_id = state["graph_thread_id"]
    feedback = (state.get("approval_decision") or {}).get("feedback") or ""

    draft = await db.get(EmailDraft, draft_id)
    email_row = await db.get(Email, email_id)
    if draft is not None:
        draft.approval_status = "rejected"
        draft.execution_status = "not_started"
        if feedback:
            draft.error_message = f"Rejected: {feedback}"
    if email_row is not None:
        email_row.processing_status = "analyzed"

    await record_agent_log(
        db,
        graph_thread_id=graph_thread_id,
        email_id=email_id,
        agent_name="Human Approval Gate",
        decision=f"User rejected proposed action (draft #{draft_id}). {feedback}".strip(),
        tool_called=None,
        tool_input={"draft_id": draft_id},
        result="cancelled",
    )
    await db.flush()
    return {"execution_result": {"status": "rejected"}}
