from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.agents import action_monitor, intelligence, task_decision
from app.agents.tools import calculate_priority_tool, check_deadline_tool
from app.core.config import get_settings
from app.core.security import encrypt_token
from app.models.models import AgentLog, Email, GmailAccount, Task, User
from app.schemas.agent import (
    ActionPlanOutput,
    DraftGenerationOutput,
    EmailIntelligenceOutput,
    ExtractedEntities,
    PlannedTaskItem,
)
from app.services.llm_service import (
    ToolInvocationRecord,
    _get_candidate_keys,
    use_llm_purpose,
)


async def _seed_emails(db_session):
    user = User(
        email="student@gmail.com",
        name="Student",
        preferences={"vip_senders": ["prof@university.edu"]},
    )
    db_session.add(user)
    await db_session.flush()

    account = GmailAccount(
        user_id=user.id,
        google_email="student@gmail.com",
        encrypted_access_token=encrypt_token("tok"),
        encrypted_refresh_token=encrypt_token("ref"),
        token_expiry=datetime.now(timezone.utc) + timedelta(hours=1),
        scopes=["https://www.googleapis.com/auth/gmail.readonly"],
        connection_status="connected",
    )
    db_session.add(account)
    await db_session.flush()

    e1 = Email(
        user_id=user.id,
        gmail_account_id=account.id,
        gmail_message_id="m_academic_1",
        gmail_thread_id="t_academic_1",
        sender="prof@university.edu",
        recipients=["student@gmail.com"],
        subject="Final Project Report Due Tomorrow",
        snippet="Please upload your final report before tomorrow 5 PM.",
        clean_body="Please upload your final report before tomorrow 5 PM.",
        received_at=datetime.now(timezone.utc),
        gmail_labels=["INBOX", "UNREAD"],
        is_unread=True,
        processing_status="pending",
    )
    e2 = Email(
        user_id=user.id,
        gmail_account_id=account.id,
        gmail_message_id="m_promo_1",
        gmail_thread_id="t_promo_1",
        sender="deals@store.com",
        recipients=["student@gmail.com"],
        subject="Weekend Flash Sale",
        snippet="Up to 40% off",
        clean_body="Shop now for 40% off.",
        received_at=datetime.now(timezone.utc),
        gmail_labels=["INBOX"],
        is_unread=False,
        processing_status="pending",
    )
    db_session.add_all([e1, e2])
    await db_session.commit()
    await db_session.refresh(e1)
    await db_session.refresh(e2)
    return e1, e2


def test_deterministic_deadline_and_priority_tools():
    soon = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
    deadline_res = check_deadline_tool([soon])
    assert deadline_res["soonest_hours_remaining"] is not None
    assert deadline_res["soonest_hours_remaining"] < 13

    prio_res = calculate_priority_tool(
        category="academic",
        requires_response=True,
        requires_action=True,
        soonest_hours_remaining=deadline_res["soonest_hours_remaining"],
        sender="prof@university.edu",
        vip_senders=["prof@university.edu"],
    )
    assert prio_res["suggested_priority"] == "urgent"


async def test_phase2_langgraph_workflow_and_endpoints(client, db_session, monkeypatch):
    e_academic, e_promo = await _seed_emails(db_session)

    async def fake_intel_tools(*, system_instruction, prompt, tools, response_schema, max_tool_rounds=4):
        if "Final Project Report" in prompt:
            out = EmailIntelligenceOutput(
                category="academic",
                intent="Requesting final project report submission by deadline.",
                summary="Professor requested final project report upload before tomorrow 5 PM.",
                requires_response=True,
                requires_action=True,
                entities=ExtractedEntities(
                    deadlines=["2026-12-05T17:00:00Z"],
                    requests=["Upload final project report"],
                    key_people_or_orgs=["prof@university.edu"],
                ),
                reasoning="Academic deadline from VIP professor requiring submission and confirmation.",
            )
            invs = [
                ToolInvocationRecord(
                    tool_name="fetch_email_thread",
                    tool_input={"gmail_thread_id": "t_academic_1"},
                    tool_output={"message_count": 1},
                )
            ]
            return out, invs
        out = EmailIntelligenceOutput(
            category="promotional",
            intent="Retail promotional offer.",
            summary="Marketing email announcing weekend sale.",
            requires_response=False,
            requires_action=False,
            entities=ExtractedEntities(),
            reasoning="Promotional blast with no required user action.",
        )
        return out, []

    async def fake_decision_tools(*, system_instruction, prompt, tools, response_schema, max_tool_rounds=4):
        if "academic" in prompt:
            out = ActionPlanOutput(
                priority="urgent",
                requires_response=True,
                next_workflow="reply",
                tasks_to_create=[
                    PlannedTaskItem(
                        title="Upload Final Project Report",
                        description="Submit report to portal before 5 PM.",
                        deadline_iso="2026-12-05T17:00:00Z",
                        priority="urgent",
                    )
                ],
                recommended_labels=["Academic", "Urgent"],
                decision_summary="Urgent academic deadline; created submission task and routed to reply.",
            )
            invs = [
                ToolInvocationRecord(
                    tool_name="calculate_priority",
                    tool_input={"category": "academic"},
                    tool_output={"suggested_priority": "urgent"},
                )
            ]
            return out, invs
        out = ActionPlanOutput(
            priority="low",
            requires_response=False,
            next_workflow="none",
            tasks_to_create=[],
            recommended_labels=[],
            decision_summary="Informational promotion; no tasks or reply required.",
        )
        return out, []

    async def fake_draft(*, system_instruction, prompt, response_schema):
        return DraftGenerationOutput(
            reply_subject="Re: Final Project Report Due Tomorrow",
            reply_body="Thank you, I will upload the final report before 5 PM tomorrow.",
            proposed_action="reply",
            proposed_labels=["Academic", "Urgent"],
            propose_archive=False,
            action_reasoning="Drafted confirmation reply for academic deadline.",
        )

    monkeypatch.setattr(intelligence, "run_agent_with_tools", fake_intel_tools)
    monkeypatch.setattr(task_decision, "run_agent_with_tools", fake_decision_tools)
    monkeypatch.setattr(action_monitor, "generate_structured", fake_draft)

    # Batch analyze both pending emails
    batch = await client.post("/workflows/analyze-pending", params={"limit": 5})
    assert batch.status_code == 200
    assert batch.json()["processed"] == 2

    # Re-analyze academic email to confirm task deduplication
    re_run = await client.post(f"/workflows/analyze/{e_academic.id}")
    assert re_run.status_code == 200
    assert re_run.json()["next_workflow"] == "reply"

    task_count = (await db_session.execute(select(func.count(Task.id)))).scalar_one()
    assert task_count == 1

    log_count = (await db_session.execute(select(func.count(AgentLog.id)))).scalar_one()
    assert log_count >= 6

    # Verify task listing and status update
    tasks_resp = await client.get("/tasks")
    assert tasks_resp.status_code == 200
    task_id = tasks_resp.json()[0]["id"]

    patch_resp = await client.patch(f"/tasks/{task_id}", json={"status": "completed"})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "completed"

    # Verify filtered email list and dashboard summary
    acad_emails = await client.get("/emails", params={"category": "academic"})
    assert acad_emails.status_code == 200
    assert acad_emails.json()["total"] == 1
    assert acad_emails.json()["items"][0]["analysis"]["priority"] == "urgent"

    summary = await client.get("/dashboard/summary")
    assert summary.status_code == 200
    data = summary.json()
    assert data["analyzed_emails"] == 2
    assert data["urgent_emails"] == 1
    assert data["category_breakdown"]["academic"] == 1
    assert data["category_breakdown"]["promotional"] == 1


def test_classify_purpose_uses_separate_gemini_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "primary-key")
    monkeypatch.setenv("GEMINI_CLASSIFY_API_KEY", "classify-key")
    get_settings.cache_clear()

    assert _get_candidate_keys() == ["primary-key", "classify-key"]
    with use_llm_purpose("classify"):
        assert _get_candidate_keys() == ["classify-key", "primary-key"]

    get_settings.cache_clear()
