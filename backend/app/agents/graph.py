import uuid
from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.action_monitor import (
    run_action_monitoring_node,
    run_execute_approved_action_node,
    run_reject_action_node,
)
from app.agents.intelligence import run_email_intelligence_node
from app.agents.state import MailMateState
from app.agents.task_decision import run_task_decision_node
from app.agents.tools import record_agent_log
from app.core.database import AsyncSessionLocal
from app.models.models import AgentLog, Email, EmailAnalysis, EmailDraft, Task


def _route_after_decision(
    state: MailMateState,
) -> Literal["no_action", "needs_action"]:
    route = state.get("next_workflow", "none")
    if route == "none":
        return "no_action"
    return "needs_action"


def _route_after_approval(
    state: MailMateState,
) -> Literal["approve", "revise", "reject"]:
    decision = state.get("approval_decision") or {}
    action = str(decision.get("action") or "reject").lower()
    if action == "approve":
        return "approve"
    if action == "revise":
        return "revise"
    return "reject"


def build_mailmate_graph(
    checkpointer: BaseCheckpointSaver | None = None,
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
):
    """Build the full 3-agent LangGraph StateGraph with human-in-the-loop interrupt()."""

    async def intelligence_node(state: MailMateState) -> MailMateState:
        async with session_factory() as db:
            out = await run_email_intelligence_node(state, db)
            await db.commit()
            return out

    async def decision_node(state: MailMateState) -> MailMateState:
        async with session_factory() as db:
            out = await run_task_decision_node(state, db)
            await db.commit()
            return out

    async def finalize_no_action_node(state: MailMateState) -> MailMateState:
        async with session_factory() as db:
            await record_agent_log(
                db,
                graph_thread_id=state["graph_thread_id"],
                email_id=state["email_id"],
                agent_name="LangGraph Orchestrator",
                decision="No reply or Gmail organization required; completed workflow.",
                tool_called=None,
                tool_input=None,
                result="END (no_action)",
            )
            await db.commit()
        return {"execution_result": {"status": "no_action"}}

    async def action_monitoring_node(state: MailMateState) -> MailMateState:
        async with session_factory() as db:
            out = await run_action_monitoring_node(state, db)
            await db.commit()
            return out

    async def human_approval_gate_node(state: MailMateState) -> MailMateState:
        decision = interrupt(
            {
                "draft_id": state["draft_id"],
                "email_id": state["email_id"],
                "proposed_action": state.get("proposed_action", "reply"),
                "proposed_labels": state.get("proposed_labels", []),
                "propose_archive": state.get("propose_archive", False),
            }
        )
        return {"approval_decision": dict(decision)}

    async def execute_gmail_action_node(state: MailMateState) -> MailMateState:
        async with session_factory() as db:
            out = await run_execute_approved_action_node(state, db)
            await db.commit()
            return out

    async def cancel_rejected_action_node(state: MailMateState) -> MailMateState:
        async with session_factory() as db:
            out = await run_reject_action_node(state, db)
            await db.commit()
            return out

    builder = StateGraph(MailMateState)
    builder.add_node("email_intelligence_agent", intelligence_node)
    builder.add_node("task_decision_agent", decision_node)
    builder.add_node("finalize_no_action", finalize_no_action_node)
    builder.add_node("action_monitoring_agent", action_monitoring_node)
    builder.add_node("human_approval_gate", human_approval_gate_node)
    builder.add_node("execute_gmail_action", execute_gmail_action_node)
    builder.add_node("cancel_rejected_action", cancel_rejected_action_node)

    builder.add_edge(START, "email_intelligence_agent")
    builder.add_edge("email_intelligence_agent", "task_decision_agent")
    builder.add_conditional_edges(
        "task_decision_agent",
        _route_after_decision,
        {
            "no_action": "finalize_no_action",
            "needs_action": "action_monitoring_agent",
        },
    )
    builder.add_edge("finalize_no_action", END)
    builder.add_edge("action_monitoring_agent", "human_approval_gate")
    builder.add_conditional_edges(
        "human_approval_gate",
        _route_after_approval,
        {
            "approve": "execute_gmail_action",
            "revise": "action_monitoring_agent",
            "reject": "cancel_rejected_action",
        },
    )
    builder.add_edge("execute_gmail_action", END)
    builder.add_edge("cancel_rejected_action", END)

    return builder.compile(checkpointer=checkpointer or MemorySaver())


async def run_email_analysis_workflow(
    db: AsyncSession, email_id: int, graph: Any | None = None
) -> dict[str, Any]:
    """Execute the 3-agent LangGraph pipeline until completion or human-approval interrupt."""
    email = await db.get(Email, email_id)
    if email is None:
        raise ValueError(f"Email {email_id} not found.")

    active_graph = graph or build_mailmate_graph()
    graph_thread_id = f"email-{email_id}-{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": graph_thread_id}}

    final_state = await active_graph.ainvoke(
        {
            "graph_thread_id": graph_thread_id,
            "email_id": email.id,
            "user_id": email.user_id,
        },
        config=config,
    )

    snapshot = await active_graph.aget_state(config)
    state_values = snapshot.values if snapshot and snapshot.values else final_state
    awaiting_approval = bool(snapshot and snapshot.next)
    db.expire_all()

    analysis_row = await db.get(EmailAnalysis, state_values["analysis_id"])
    task_ids = state_values.get("created_task_ids") or []
    tasks_rows: list[Task] = []
    if task_ids:
        tasks_rows = list(
            (await db.execute(select(Task).where(Task.id.in_(task_ids))))
            .scalars()
            .all()
        )

    draft_row: EmailDraft | None = None
    if state_values.get("draft_id"):
        draft_row = await db.get(EmailDraft, state_values["draft_id"])

    logs_rows = list(
        (
            await db.execute(
                select(AgentLog)
                .where(AgentLog.graph_thread_id == graph_thread_id)
                .order_by(AgentLog.id.asc())
            )
        )
        .scalars()
        .all()
    )

    await db.refresh(email)
    return {
        "graph_thread_id": graph_thread_id,
        "email_id": email.id,
        "processing_status": email.processing_status,
        "next_workflow": state_values.get("next_workflow", "none"),
        "awaiting_approval": awaiting_approval,
        "analysis": analysis_row,
        "tasks_created": tasks_rows,
        "draft": draft_row,
        "logs": logs_rows,
    }


async def resume_approval_workflow(
    db: AsyncSession,
    *,
    graph: Any,
    draft_id: int,
    decision_payload: dict[str, Any],
) -> dict[str, Any]:
    """Resume a paused LangGraph execution at human_approval_gate via Command(resume=...)."""
    draft = await db.get(EmailDraft, draft_id)
    if draft is None:
        raise ValueError(f"Draft {draft_id} not found.")

    config = {"configurable": {"thread_id": draft.graph_thread_id}}
    snapshot = await graph.aget_state(config)
    if not snapshot or not snapshot.next:
        raise ValueError(
            f"No paused workflow checkpoint found for draft #{draft_id} "
            f"(current approval_status={draft.approval_status})."
        )

    final_state = await graph.ainvoke(Command(resume=decision_payload), config=config)
    db.expire_all()

    draft = await db.get(EmailDraft, draft_id)
    email = await db.get(Email, draft.email_id) if draft else None
    return {
        "draft": draft,
        "processing_status": email.processing_status if email else "unknown",
        "execution_result": final_state.get("execution_result") or {},
    }
