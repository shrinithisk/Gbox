import uuid
from email.utils import parseaddr

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.tools import (
    fetch_email_thread_tool,
    fetch_email_tool,
    get_user_preferences_tool,
    record_agent_log,
)
from app.models.models import Email, EmailDraft
from app.schemas.gbox import ReplyTone
from app.services import gmail_service
from app.services.llm_service import generate_structured

AGENT_NAME = "Reply Agent"

TONE_GUIDANCE: dict[str, str] = {
    "professional": "Clear, polite, and business-appropriate.",
    "formal": "Respectful, structured, and formal academic/corporate etiquette.",
    "friendly": "Warm, approachable, and collaborative while staying clear.",
    "concise": "Ultra-short, direct, and to the point (3-5 sentences max).",
    "apologetic": "Empathetic, accountable, and courteous while proposing next steps.",
}


class ToneReplyLLMOutput(BaseModel):
    sender_intent: str = Field(description="Brief statement of what the sender is asking or expecting.")
    reply_subject: str
    reply_body: str


async def run_reply_agent(
    db: AsyncSession,
    *,
    email_id: int,
    tone: ReplyTone = "professional",
    instructions: str = "",
    draft_id: int | None = None,
    graph_thread_id: str | None = None,
) -> tuple[EmailDraft, str]:
    """Generate a tone-customized AI reply draft for explicit human review (never auto-sends)."""
    run_id = graph_thread_id or f"reply-{email_id}-{uuid.uuid4().hex[:8]}"
    email_row = await db.get(Email, email_id)
    if email_row is None:
        raise ValueError(f"Email {email_id} not found.")

    email_payload = await fetch_email_tool(db, email_id)
    thread_payload = await fetch_email_thread_tool(db, email_row.gmail_thread_id)
    prefs = await get_user_preferences_tool(db, email_row.user_id)

    tone_desc = TONE_GUIDANCE.get(tone, TONE_GUIDANCE["professional"])
    extra_instructions = (
        f"\nUser Instructions: {instructions.strip()}" if instructions.strip() else ""
    )
    signature = prefs.get("preferences", {}).get("signature") or ""
    sig_hint = f"\nUse signature if appropriate: {signature}" if signature else ""

    generated = await generate_structured(
        system_instruction=(
            "You are the Reply Agent in Gbox. Read the incoming email and conversation thread, "
            "identify the sender's intention, and draft a helpful reply in the requested tone. "
            "Never invent commitments or facts the user did not authorize."
        ),
        prompt=(
            f"Requested Tone: {tone} ({tone_desc}){extra_instructions}{sig_hint}\n\n"
            f"Original Email From: {email_payload['sender']}\n"
            f"Subject: {email_payload['subject']}\n"
            f"Body:\n{email_payload['body']}\n\n"
            f"Thread Context: {thread_payload['messages']}"
        ),
        response_schema=ToneReplyLLMOutput,
    )

    _, addr = parseaddr(email_row.sender or "")
    recipient = addr or email_row.sender
    subject = generated.reply_subject.strip() or (
        email_row.subject
        if email_row.subject.lower().startswith("re:")
        else f"Re: {email_row.subject}"
    )

    gmail_draft_id: str | None = None
    account = await gmail_service.get_connected_account(db)
    if account is not None and gmail_service.has_write_scopes(account):
        try:
            gmail_draft_id = await gmail_service.create_gmail_draft(
                db,
                account,
                to_email=recipient,
                subject=subject,
                body=generated.reply_body,
                thread_id=email_row.gmail_thread_id,
            )
        except gmail_service.GmailServiceError:
            gmail_draft_id = None

    draft: EmailDraft | None = await db.get(EmailDraft, draft_id) if draft_id else None
    if draft is None:
        draft = EmailDraft(
            user_id=email_row.user_id,
            email_id=email_row.id,
            graph_thread_id=run_id,
            recipient=recipient,
            subject=subject,
            body=generated.reply_body,
            proposed_action="reply",
            proposed_labels=[],
            approval_status="pending",
            execution_status="not_started",
            gmail_draft_id=gmail_draft_id,
        )
        db.add(draft)
    else:
        draft.subject = subject
        draft.body = generated.reply_body
        draft.approval_status = "pending"
        draft.execution_status = "not_started"
        if gmail_draft_id:
            draft.gmail_draft_id = gmail_draft_id

    await db.flush()

    await record_agent_log(
        db,
        graph_thread_id=run_id,
        email_id=email_id,
        agent_name=AGENT_NAME,
        decision=(
            f"Generated '{tone}' reply draft #{draft.id}. "
            f"Sender intent: {generated.sender_intent}"
        ),
        tool_called="create_email_draft",
        tool_input={"email_id": email_id, "tone": tone, "instructions": instructions},
        result=f"draft_id={draft.id}, awaiting_user_confirmation",
    )
    await db.flush()
    return draft, generated.sender_intent
