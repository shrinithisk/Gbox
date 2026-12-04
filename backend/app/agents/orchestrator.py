import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.briefing_agent import generate_daily_briefing
from app.agents.reply_agent import run_reply_agent
from app.agents.search_agent import run_search_agent
from app.agents.summarizer_agent import run_summarizer_agent
from app.agents.tools import get_pending_tasks_tool, record_agent_log
from app.models.models import ChatMessage, Email, EmailDraft, FollowUp
from app.scheduler.followups import check_pending_followups
from app.schemas.gbox import OrchestratorPlanOutput
from app.services.llm_service import LLMServiceError, generate_structured

AGENT_NAME = "Orchestrator Agent"


class ChatSynthesisOutput(BaseModel):
    answer: str


async def run_orchestrator_chat(
    db: AsyncSession,
    *,
    user_id: int,
    session_id: str,
    user_message: str,
    active_email_id: int | None = None,
) -> tuple[ChatMessage, list[Email], EmailDraft | None]:
    """Coordinate specialized agents via an explicit multi-step plan and persist chat memory."""
    run_id = f"orch-{uuid.uuid4().hex[:8]}"

    # Persist user message first
    user_msg_row = ChatMessage(
        user_id=user_id,
        session_id=session_id,
        role="user",
        content=user_message,
        referenced_email_ids=[active_email_id] if active_email_id else [],
        agent_trace=None,
    )
    db.add(user_msg_row)
    await db.flush()

    # Load recent chat history for multi-turn memory
    history_rows = list(
        (
            await db.execute(
                select(ChatMessage)
                .where(
                    ChatMessage.user_id == user_id,
                    ChatMessage.session_id == session_id,
                    ChatMessage.id != user_msg_row.id,
                )
                .order_by(ChatMessage.id.desc())
                .limit(6)
            )
        )
        .scalars()
        .all()
    )
    history_rows.reverse()
    history_text = "\n".join(f"{h.role}: {h.content[:300]}" for h in history_rows)

    # Step 1-3: Understand request, analyze task, create execution plan
    plan = OrchestratorPlanOutput(
        understood_intent=user_message,
        execution_plan=["Search relevant emails", "Synthesize grounded response"],
        primary_action="search_emails",
        search_query=user_message,
    )
    try:
        plan = await generate_structured(
            system_instruction=(
                "You are the Orchestrator Agent in Gbox. Coordinate specialized agents:\n"
                "- search_emails: find emails matching queries, dates, senders, topics, or unread status.\n"
                "- summarize_emails: summarize today's/recent emails or a specific email.\n"
                "- search_and_draft_reply: find a relevant email and draft a reply (e.g. ask for extension, confirm meeting). Never send automatically.\n"
                "- list_tasks_and_deadlines: list tasks/deadlines extracted from emails.\n"
                "- check_followups: check unanswered emails needing follow-up.\n"
                "- daily_briefing: generate My Daily Briefing.\n"
                "- general_qa: answer from conversation memory + email context.\n"
                "Create a concise 3-5 step execution_plan and pick the best primary_action."
            ),
            prompt=(
                f"Active Email ID: {active_email_id}\n"
                f"Recent Conversation:\n{history_text or 'None'}\n\n"
                f"Current User Message: {user_message}"
            ),
            response_schema=OrchestratorPlanOutput,
        )
    except LLMServiceError:
        pass

    await record_agent_log(
        db,
        graph_thread_id=run_id,
        email_id=active_email_id,
        agent_name=AGENT_NAME,
        decision=f"Planned '{plan.primary_action}': {plan.understood_intent}",
        tool_called="orchestrator_plan",
        tool_input={"steps": plan.execution_plan},
        result=f"primary_action={plan.primary_action}",
    )

    referenced_emails: list[Email] = []
    generated_draft: EmailDraft | None = None
    steps_executed: list[str] = list(plan.execution_plan)
    agents_used: list[str] = [AGENT_NAME]
    context_observations: list[str] = []

    if plan.primary_action == "search_and_draft_reply":
        agents_used.extend(["Search Agent", "Reply Agent"])
        target_email: Email | None = None
        if active_email_id and not plan.search_query:
            target_email = (
                await db.execute(
                    select(Email)
                    .options(selectinload(Email.analysis))
                    .where(Email.id == active_email_id)
                )
            ).scalar_one_or_none()
        else:
            q = plan.search_query or user_message
            _, matches = await run_search_agent(
                db, query=q, use_ai=True, limit=5, graph_thread_id=run_id
            )
            referenced_emails = [m[0] for m in matches]
            if referenced_emails:
                target_email = referenced_emails[0]

        if target_email is not None:
            if target_email not in referenced_emails:
                referenced_emails = [target_email]
            draft, sender_intent = await run_reply_agent(
                db,
                email_id=target_email.id,
                tone=plan.reply_tone,
                instructions=plan.reply_instructions or user_message,
                graph_thread_id=run_id,
            )
            generated_draft = draft
            context_observations.append(
                f"Found email #{target_email.id} from {target_email.sender} ('{target_email.subject}'). "
                f"Sender intent: {sender_intent}. Created pending draft #{draft.id} awaiting your review & confirmation."
            )
        else:
            context_observations.append("No matching email was found to draft a reply for.")

    elif plan.primary_action == "daily_briefing":
        agents_used.append("Daily Briefing Agent")
        stats, briefing = await generate_daily_briefing(db)
        context_observations.append(
            f"Daily Briefing stats={stats}. Headline: {briefing.headline}. "
            f"Summary: {briefing.executive_summary}. "
            f"Urgent: {briefing.urgent_highlights}. Deadlines: {briefing.upcoming_deadlines}."
        )

    elif plan.primary_action == "list_tasks_and_deadlines":
        agents_used.append("Task Agent")
        tasks_data = await get_pending_tasks_tool(db, user_id)
        context_observations.append(f"Open tasks: {tasks_data}")
        task_email_ids = [t["email_id"] for t in tasks_data.get("tasks", [])]
        if task_email_ids:
            referenced_emails = list(
                (
                    await db.execute(
                        select(Email)
                        .options(selectinload(Email.analysis))
                        .where(Email.id.in_(task_email_ids[:6]))
                    )
                )
                .scalars()
                .all()
            )

    elif plan.primary_action == "check_followups":
        agents_used.append("Follow-up Agent")
        summary = await check_pending_followups(db)
        fups = list(
            (
                await db.execute(
                    select(FollowUp)
                    .where(FollowUp.status.in_(["waiting", "overdue"]))
                    .order_by(FollowUp.due_at.asc())
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )
        context_observations.append(
            f"Follow-up check summary: {summary}. Active follow-ups: "
            + str([{"id": f.id, "email_id": f.email_id, "status": f.status, "reason": f.reason} for f in fups])
        )

    elif plan.primary_action == "summarize_emails":
        agents_used.append("Summarisation Agent")
        if active_email_id:
            sum_obj, _ = await run_summarizer_agent(
                db, email_id=active_email_id, graph_thread_id=run_id
            )
            em = (
                await db.execute(
                    select(Email)
                    .options(selectinload(Email.analysis))
                    .where(Email.id == active_email_id)
                )
            ).scalar_one_or_none()
            if em:
                referenced_emails = [em]
            context_observations.append(f"Email summary: {sum_obj.model_dump()}")
        else:
            stmt = (
                select(Email)
                .options(selectinload(Email.analysis))
                .where(Email.is_trashed.is_(False))
                .order_by(Email.received_at.desc(), Email.id.desc())
                .limit(10)
            )
            if plan.unread_only:
                stmt = stmt.where(Email.is_unread.is_(True))
            referenced_emails = list((await db.execute(stmt)).scalars().all())
            context_observations.append(
                "Recent emails:\n"
                + "\n".join(
                    f"- [#{e.id}] {e.sender} | {e.subject} | {e.analysis.summary if e.analysis else e.snippet}"
                    for e in referenced_emails
                )
            )

    else:
        # search_emails or general_qa with smart email memory retrieval
        agents_used.append("Search Agent")
        q = plan.search_query or user_message
        _, matches = await run_search_agent(
            db, query=q, use_ai=True, limit=6, graph_thread_id=run_id
        )
        referenced_emails = [m[0] for m in matches]
        if not referenced_emails:
            # Also retrieve recent unread/important emails as fallback memory context
            referenced_emails = list(
                (
                    await db.execute(
                        select(Email)
                        .options(selectinload(Email.analysis))
                        .where(Email.is_trashed.is_(False))
                        .order_by(Email.received_at.desc(), Email.id.desc())
                        .limit(8)
                    )
                )
                .scalars()
                .all()
            )
        context_observations.append(
            "Retrieved emails:\n"
            + "\n".join(
                f"- [#{e.id}] From: {e.sender} | Subject: {e.subject} | Date: {e.received_at} | "
                f"Unread={e.is_unread} | Summary/Body: {(e.analysis.summary if e.analysis else e.clean_body[:250])}"
                for e in referenced_emails
            )
        )

    # Final grounded synthesis
    try:
        synth = await generate_structured(
            system_instruction=(
                "You are Gbox's conversational AI Email Assistant. Answer the user clearly and concisely "
                "using ONLY the retrieved emails, tasks, and draft details provided. If a draft was created, "
                "remind the user to review and confirm before sending. Never fabricate emails or dates."
            ),
            prompt=(
                f"Conversation History:\n{history_text or 'None'}\n\n"
                f"User Request: {user_message}\n\n"
                f"Execution Plan: {steps_executed}\n"
                f"Observations:\n{chr(10).join(context_observations)}"
            ),
            response_schema=ChatSynthesisOutput,
        )
        answer_text = synth.answer
    except LLMServiceError:
        answer_text = "\n\n".join(context_observations) or "Processed your request."

    trace: dict[str, Any] = {
        "graph_thread_id": run_id,
        "understood_intent": plan.understood_intent,
        "primary_action": plan.primary_action,
        "agents_used": list(dict.fromkeys(agents_used)),
        "execution_plan": steps_executed,
    }

    assistant_msg = ChatMessage(
        user_id=user_id,
        session_id=session_id,
        role="assistant",
        content=answer_text,
        referenced_email_ids=[e.id for e in referenced_emails],
        agent_trace=trace,
    )
    db.add(assistant_msg)
    await db.commit()
    await db.refresh(assistant_msg)

    return assistant_msg, referenced_emails, generated_draft
