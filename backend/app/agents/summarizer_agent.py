import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.tools import (
    fetch_email_thread_tool,
    fetch_email_tool,
    record_agent_log,
)
from app.models.models import EmailAnalysis
from app.schemas.gbox import StructuredEmailSummary
from app.services.llm_service import generate_structured

AGENT_NAME = "Summarisation Agent"


async def run_summarizer_agent(
    db: AsyncSession,
    *,
    email_id: int,
    force_refresh: bool = False,
    graph_thread_id: str | None = None,
) -> tuple[StructuredEmailSummary, bool]:
    """Generate and cache a structured AI summary for an email & its thread."""
    run_id = graph_thread_id or f"summarize-{email_id}-{uuid.uuid4().hex[:8]}"

    existing_analysis = (
        await db.execute(select(EmailAnalysis).where(EmailAnalysis.email_id == email_id))
    ).scalar_one_or_none()

    if (
        not force_refresh
        and existing_analysis is not None
        and isinstance(existing_analysis.extracted_info, dict)
        and existing_analysis.extracted_info.get("structured_summary")
    ):
        cached = StructuredEmailSummary.model_validate(
            existing_analysis.extracted_info["structured_summary"]
        )
        return cached, True

    email_payload = await fetch_email_tool(db, email_id)
    if not email_payload.get("found"):
        raise ValueError(f"Email {email_id} not found.")

    thread_payload = await fetch_email_thread_tool(
        db, str(email_payload["gmail_thread_id"])
    )

    summary = await generate_structured(
        system_instruction=(
            "You are the Summarisation Agent in Gbox. Read the email and its thread context "
            "and produce a concise, structured summary containing: overview, important_points, "
            "dates_and_deadlines, action_items expected from the recipient, questions_to_answer, "
            "and attachments_mentioned. Do not invent facts not present in the email."
        ),
        prompt=(
            f"From: {email_payload['sender']}\n"
            f"Subject: {email_payload['subject']}\n"
            f"Received At: {email_payload['received_at']}\n"
            f"Body:\n{email_payload['body']}\n\n"
            f"Thread Messages Count: {thread_payload['message_count']}\n"
            f"Thread Context: {thread_payload['messages']}"
        ),
        response_schema=StructuredEmailSummary,
    )

    if existing_analysis is None:
        existing_analysis = EmailAnalysis(
            email_id=email_id,
            category="important" if summary.action_items else "personal",
            priority="high" if summary.dates_and_deadlines else "medium",
            intent=summary.overview[:256],
            requires_response=bool(summary.questions_to_answer),
            requires_action=bool(summary.action_items),
            extracted_info={"structured_summary": summary.model_dump()},
            summary=summary.overview,
        )
        db.add(existing_analysis)
    else:
        info = dict(existing_analysis.extracted_info or {})
        info["structured_summary"] = summary.model_dump()
        existing_analysis.extracted_info = info

    await record_agent_log(
        db,
        graph_thread_id=run_id,
        email_id=email_id,
        agent_name=AGENT_NAME,
        decision=f"Generated structured summary with {len(summary.action_items)} action item(s).",
        tool_called="summarize_email",
        tool_input={"email_id": email_id},
        result=summary.overview[:400],
    )
    await db.flush()
    return summary, False
