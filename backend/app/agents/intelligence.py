from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.state import MailMateState
from app.agents.tools import (
    fetch_email_thread_tool,
    fetch_email_tool,
    record_agent_log,
    search_related_emails_tool,
)
from app.models.models import EmailAnalysis
from app.schemas.agent import EmailIntelligenceOutput
from app.services.llm_service import ToolSpec, run_agent_with_tools, use_llm_purpose

AGENT_NAME = "Email Intelligence Agent"


async def run_email_intelligence_node(
    state: MailMateState, db: AsyncSession
) -> MailMateState:
    """Agent 1: Read email, gather thread/related context via tools, classify & extract."""
    email_id = state["email_id"]
    user_id = state["user_id"]
    graph_thread_id = state["graph_thread_id"]

    email_payload = await fetch_email_tool(db, email_id)
    await record_agent_log(
        db,
        graph_thread_id=graph_thread_id,
        email_id=email_id,
        agent_name=AGENT_NAME,
        decision="Loaded target email content for intelligence analysis.",
        tool_called="fetch_email",
        tool_input={"email_id": email_id},
        result=f"subject={email_payload.get('subject', '')!r}",
    )

    if not email_payload.get("found"):
        raise ValueError(f"Email id={email_id} not found.")

    async def _handle_fetch_thread(args: dict[str, Any]) -> dict[str, Any]:
        thread_id = str(
            args.get("gmail_thread_id") or email_payload["gmail_thread_id"]
        )
        return await fetch_email_thread_tool(db, thread_id)

    async def _handle_search_related(args: dict[str, Any]) -> dict[str, Any]:
        return await search_related_emails_tool(
            db,
            user_id=user_id,
            sender_query=str(args.get("sender_query") or ""),
            keyword=str(args.get("keyword") or ""),
            exclude_email_id=email_id,
        )

    tools = [
        ToolSpec(
            name="fetch_email_thread",
            description="Retrieve previous messages in the same Gmail conversation thread.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "gmail_thread_id": {
                        "type": "string",
                        "description": "The Gmail thread ID of the conversation.",
                    }
                },
                "required": ["gmail_thread_id"],
            },
            handler=_handle_fetch_thread,
        ),
        ToolSpec(
            name="search_related_emails",
            description="Search other synced emails from the same sender or matching a subject keyword.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "sender_query": {
                        "type": "string",
                        "description": "Email address or sender name substring.",
                    },
                    "keyword": {
                        "type": "string",
                        "description": "Subject or topic keyword.",
                    },
                },
            },
            handler=_handle_search_related,
        ),
    ]

    system_instruction = (
        "You are Agent 1 (Email Intelligence Agent) in Gbox. "
        "Your job is to understand incoming emails accurately. "
        "Use the available tools when conversation thread history or prior emails from the sender "
        "could clarify context, then classify the email into Gbox categories: "
        "'urgent', 'important', 'work_academic', 'personal', 'promotions', or 'spam_suspicious' "
        "(or 'financial'/'automated' if strictly fitting), determine intent, whether a response or user action "
        "is required, and extract explicit deadlines (prefer ISO-8601 when inferable), requests, "
        "commitments, and key people/organizations."
    )

    prompt = (
        "Analyze the following email:\n"
        f"- Email ID: {email_payload['email_id']}\n"
        f"- Gmail Thread ID: {email_payload['gmail_thread_id']}\n"
        f"- From: {email_payload['sender']}\n"
        f"- Recipients: {email_payload['recipients']}\n"
        f"- Received At: {email_payload['received_at']}\n"
        f"- Labels: {email_payload['gmail_labels']}\n"
        f"- Subject: {email_payload['subject']}\n"
        f"- Body:\n{email_payload['body']}\n"
    )

    with use_llm_purpose("classify"):
        parsed, tool_invocations = await run_agent_with_tools(
            system_instruction=system_instruction,
            prompt=prompt,
            tools=tools,
            response_schema=EmailIntelligenceOutput,
            max_tool_rounds=2,
        )

    for inv in tool_invocations:
        await record_agent_log(
            db,
            graph_thread_id=graph_thread_id,
            email_id=email_id,
            agent_name=AGENT_NAME,
            decision=f"Invoked contextual tool {inv.tool_name}.",
            tool_called=inv.tool_name,
            tool_input=inv.tool_input,
            result=str(inv.tool_output)[:600],
        )

    existing_analysis = (
        await db.execute(select(EmailAnalysis).where(EmailAnalysis.email_id == email_id))
    ).scalar_one_or_none()

    extracted_dict = parsed.entities.model_dump()
    extracted_dict["reasoning"] = parsed.reasoning

    if existing_analysis is None:
        analysis_row = EmailAnalysis(
            email_id=email_id,
            category=parsed.category,
            priority="medium",
            intent=parsed.intent[:256],
            requires_response=parsed.requires_response,
            requires_action=parsed.requires_action,
            extracted_info=extracted_dict,
            summary=parsed.summary,
        )
        db.add(analysis_row)
    else:
        analysis_row = existing_analysis
        analysis_row.category = parsed.category
        analysis_row.intent = parsed.intent[:256]
        analysis_row.requires_response = parsed.requires_response
        analysis_row.requires_action = parsed.requires_action
        analysis_row.extracted_info = extracted_dict
        analysis_row.summary = parsed.summary

    await db.flush()

    await record_agent_log(
        db,
        graph_thread_id=graph_thread_id,
        email_id=email_id,
        agent_name=AGENT_NAME,
        decision=(
            f"Classified as '{parsed.category}' | requires_response={parsed.requires_response} "
            f"| requires_action={parsed.requires_action}. {parsed.reasoning}"
        ),
        tool_called="extract_email_information",
        tool_input={"email_id": email_id},
        result=parsed.summary,
    )

    return {
        "email_payload": email_payload,
        "analysis": parsed.model_dump(),
        "analysis_id": analysis_row.id,
    }
