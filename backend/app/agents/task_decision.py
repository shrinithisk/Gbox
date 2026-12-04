from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.state import MailMateState
from app.agents.tools import (
    calculate_priority_tool,
    check_deadline_tool,
    create_task_tool,
    get_pending_tasks_tool,
    get_user_preferences_tool,
    record_agent_log,
)
from app.models.models import Email, EmailAnalysis
from app.schemas.agent import ActionPlanOutput
from app.services.llm_service import ToolSpec, run_agent_with_tools, use_llm_purpose

AGENT_NAME = "Task & Decision Agent"


async def run_task_decision_node(
    state: MailMateState, db: AsyncSession
) -> MailMateState:
    """Agent 2: Prioritize email, create tasks, and route the next workflow."""
    email_id = state["email_id"]
    user_id = state["user_id"]
    graph_thread_id = state["graph_thread_id"]
    email_payload = state["email_payload"]
    analysis = state["analysis"]
    analysis_id = state["analysis_id"]

    async def _handle_get_prefs(_: dict[str, Any]) -> dict[str, Any]:
        return await get_user_preferences_tool(db, user_id)

    async def _handle_get_pending(_: dict[str, Any]) -> dict[str, Any]:
        return await get_pending_tasks_tool(db, user_id)

    async def _handle_check_deadline(args: dict[str, Any]) -> dict[str, Any]:
        raw_list = args.get("deadlines")
        if not isinstance(raw_list, list):
            raw_list = analysis.get("entities", {}).get("deadlines") or []
        return check_deadline_tool([str(d) for d in raw_list])

    async def _handle_calc_priority(args: dict[str, Any]) -> dict[str, Any]:
        prefs = await get_user_preferences_tool(db, user_id)
        vip = prefs.get("preferences", {}).get("vip_senders") or []
        hours = args.get("soonest_hours_remaining")
        return calculate_priority_tool(
            category=str(args.get("category") or analysis["category"]),
            requires_response=bool(
                args.get("requires_response", analysis["requires_response"])
            ),
            requires_action=bool(
                args.get("requires_action", analysis["requires_action"])
            ),
            soonest_hours_remaining=float(hours) if hours is not None else None,
            sender=str(email_payload.get("sender") or ""),
            vip_senders=vip if isinstance(vip, list) else [],
        )

    tools = [
        ToolSpec(
            name="get_user_preferences",
            description="Fetch user email preferences and VIP senders.",
            parameters_schema={"type": "object", "properties": {}},
            handler=_handle_get_prefs,
        ),
        ToolSpec(
            name="get_pending_tasks",
            description="List currently open tasks for the user to avoid duplicates and gauge workload.",
            parameters_schema={"type": "object", "properties": {}},
            handler=_handle_get_pending,
        ),
        ToolSpec(
            name="check_deadline",
            description="Evaluate extracted deadline strings against current UTC time.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "deadlines": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Deadline strings from email analysis.",
                    }
                },
            },
            handler=_handle_check_deadline,
        ),
        ToolSpec(
            name="calculate_priority",
            description="Compute baseline priority score from category, response need, deadlines, and VIP status.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "category": {"type": "string"},
                    "requires_response": {"type": "boolean"},
                    "requires_action": {"type": "boolean"},
                    "soonest_hours_remaining": {"type": "number"},
                },
            },
            handler=_handle_calc_priority,
        ),
    ]

    system_instruction = (
        "You are Agent 2 (Task & Decision Agent) in MailMate AI. "
        "Given the structured email analysis from Agent 1, use your tools "
        "(get_user_preferences, get_pending_tasks, check_deadline, calculate_priority) "
        "to decide final priority (urgent, high, medium, low), concrete user tasks to create "
        "(only create tasks for genuine actionable obligations—do NOT invent tasks for marketing/newsletters/OTPs), "
        "and which workflow should happen next: 'reply' (user needs to answer), 'organize' (label/archive only), "
        "'followup' (waiting on someone else), or 'none' (informational, no action needed)."
    )

    prompt = (
        "Create a prioritized action plan from this Agent 1 analysis:\n"
        f"- Sender: {email_payload.get('sender')}\n"
        f"- Subject: {email_payload.get('subject')}\n"
        f"- Category: {analysis.get('category')}\n"
        f"- Intent: {analysis.get('intent')}\n"
        f"- Summary: {analysis.get('summary')}\n"
        f"- Requires Response: {analysis.get('requires_response')}\n"
        f"- Requires Action: {analysis.get('requires_action')}\n"
        f"- Extracted Entities: {analysis.get('entities')}\n"
    )

    with use_llm_purpose("classify"):
        plan, tool_invocations = await run_agent_with_tools(
            system_instruction=system_instruction,
            prompt=prompt,
            tools=tools,
            response_schema=ActionPlanOutput,
            max_tool_rounds=2,
        )

    for inv in tool_invocations:
        await record_agent_log(
            db,
            graph_thread_id=graph_thread_id,
            email_id=email_id,
            agent_name=AGENT_NAME,
            decision=f"Consulted tool {inv.tool_name}.",
            tool_called=inv.tool_name,
            tool_input=inv.tool_input,
            result=str(inv.tool_output)[:600],
        )

    created_task_ids: list[int] = []
    for item in plan.tasks_to_create:
        task, created = await create_task_tool(
            db,
            user_id=user_id,
            email_id=email_id,
            title=item.title,
            description=item.description,
            deadline_iso=item.deadline_iso,
            priority=item.priority,
        )
        created_task_ids.append(task.id)
        await record_agent_log(
            db,
            graph_thread_id=graph_thread_id,
            email_id=email_id,
            agent_name=AGENT_NAME,
            decision=(
                f"{'Created' if created else 'Updated existing'} task #{task.id}: {task.title}"
            ),
            tool_called="create_task",
            tool_input={
                "title": item.title,
                "priority": item.priority,
                "deadline_iso": item.deadline_iso,
            },
            result=f"task_id={task.id}, status={task.status}",
        )

    analysis_row = await db.get(EmailAnalysis, analysis_id)
    if analysis_row is not None:
        analysis_row.priority = plan.priority
        analysis_row.requires_response = plan.requires_response
        updated_info = dict(analysis_row.extracted_info or {})
        updated_info["action_plan"] = plan.model_dump()
        analysis_row.extracted_info = updated_info

    email_row = await db.get(Email, email_id)
    if email_row is not None:
        email_row.processing_status = "analyzed"

    await db.flush()

    await record_agent_log(
        db,
        graph_thread_id=graph_thread_id,
        email_id=email_id,
        agent_name=AGENT_NAME,
        decision=(
            f"Final priority='{plan.priority}', next_workflow='{plan.next_workflow}'. "
            f"{plan.decision_summary}"
        ),
        tool_called="calculate_priority",
        tool_input={"email_id": email_id},
        result=f"tasks_created={len(created_task_ids)}, route={plan.next_workflow}",
    )

    return {
        "action_plan": plan.model_dump(),
        "created_task_ids": created_task_ids,
        "next_workflow": plan.next_workflow,
    }
