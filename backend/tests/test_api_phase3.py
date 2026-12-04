from datetime import datetime, timedelta, timezone

from app.agents import action_monitor, intelligence, task_decision
from app.core.security import encrypt_token
from app.models.models import Email, FollowUp, GmailAccount, User
from app.schemas.agent import (
    ActionPlanOutput,
    DraftGenerationOutput,
    EmailIntelligenceOutput,
    ExtractedEntities,
    PlannedTaskItem,
)
from app.services import gmail_service


async def _seed_write_ready_account_and_email(db_session):
    user = User(email="student@gmail.com", name="Student", preferences={})
    db_session.add(user)
    await db_session.flush()

    account = GmailAccount(
        user_id=user.id,
        google_email="student@gmail.com",
        encrypted_access_token=encrypt_token("tok"),
        encrypted_refresh_token=encrypt_token("ref"),
        token_expiry=datetime.now(timezone.utc) + timedelta(hours=1),
        scopes=[
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/gmail.send",
            "https://www.googleapis.com/auth/gmail.modify",
        ],
        connection_status="connected",
    )
    db_session.add(account)
    await db_session.flush()

    email = Email(
        user_id=user.id,
        gmail_account_id=account.id,
        gmail_message_id="msg_intern_1",
        gmail_thread_id="thread_intern_1",
        sender="Recruiter <recruiter@techcorp.com>",
        recipients=["student@gmail.com"],
        subject="Internship Interview Confirmation",
        snippet="Can you confirm Tuesday at 2 PM?",
        clean_body="Hi, please confirm if Tuesday at 2 PM works for your interview.",
        received_at=datetime.now(timezone.utc),
        gmail_labels=["INBOX", "UNREAD"],
        is_unread=True,
        processing_status="pending",
    )
    db_session.add(email)
    await db_session.commit()
    await db_session.refresh(email)
    return user, account, email


def _patch_agents_for_reply(monkeypatch):
    async def fake_intel(*, system_instruction, prompt, tools, response_schema, max_tool_rounds=4):
        return (
            EmailIntelligenceOutput(
                category="professional",
                intent="Confirm internship interview slot.",
                summary="Recruiter asks to confirm Tuesday 2 PM interview.",
                requires_response=True,
                requires_action=True,
                entities=ExtractedEntities(requests=["Confirm Tuesday at 2 PM"]),
                reasoning="Direct interview invitation requiring confirmation.",
            ),
            [],
        )

    async def fake_decision(*, system_instruction, prompt, tools, response_schema, max_tool_rounds=4):
        return (
            ActionPlanOutput(
                priority="high",
                requires_response=True,
                next_workflow="reply",
                tasks_to_create=[
                    PlannedTaskItem(
                        title="Confirm Tuesday interview",
                        description="Reply to confirm 2 PM interview slot.",
                        priority="high",
                    )
                ],
                recommended_labels=["Interviews"],
                decision_summary="Needs reply to confirm interview.",
            ),
            [],
        )

    async def fake_draft(*, system_instruction, prompt, response_schema):
        if "HUMAN REVISION FEEDBACK" in prompt:
            return DraftGenerationOutput(
                reply_subject="Re: Internship Interview Confirmation",
                reply_body="Confirmed for Tuesday at 2 PM. Thanks!",
                proposed_action="reply",
                proposed_labels=["Interviews"],
                propose_archive=False,
                schedule_followup_days=2,
                followup_reason="Confirm calendar invite arrives.",
                action_reasoning="Shortened draft per human feedback.",
            )
        return DraftGenerationOutput(
            reply_subject="Re: Internship Interview Confirmation",
            reply_body="Hello, Tuesday at 2 PM works great for me. Looking forward to speaking!",
            proposed_action="reply",
            proposed_labels=["Interviews"],
            propose_archive=False,
            schedule_followup_days=2,
            followup_reason="Confirm calendar invite arrives.",
            action_reasoning="Generated interview confirmation draft.",
        )

    monkeypatch.setattr(intelligence, "run_agent_with_tools", fake_intel)
    monkeypatch.setattr(task_decision, "run_agent_with_tools", fake_decision)
    monkeypatch.setattr(action_monitor, "generate_structured", fake_draft)


async def test_phase3_interrupt_revise_and_approve_execution(client, db_session, monkeypatch):
    _, _, email = await _seed_write_ready_account_and_email(db_session)
    _patch_agents_for_reply(monkeypatch)

    sent_calls = []
    modify_calls = []

    async def fake_create_draft(db, account, **kwargs):
        return "gmail_draft_123"

    async def fake_send(db, account, **kwargs):
        sent_calls.append(kwargs)
        return "sent_msg_999"

    async def fake_modify(db, account, **kwargs):
        modify_calls.append(kwargs)
        return ["Label_Interviews"]

    monkeypatch.setattr(gmail_service, "create_gmail_draft", fake_create_draft)
    monkeypatch.setattr(gmail_service, "send_gmail_reply", fake_send)
    monkeypatch.setattr(gmail_service, "apply_labels_and_archive", fake_modify)

    # 1. Start workflow -> must pause at interrupt() awaiting approval
    run_resp = await client.post(f"/workflows/run/{email.id}")
    assert run_resp.status_code == 200
    data = run_resp.json()
    assert data["awaiting_approval"] is True
    assert data["processing_status"] == "awaiting_approval"
    assert data["draft"]["gmail_draft_id"] == "gmail_draft_123"
    assert len(sent_calls) == 0  # MUST NOT send before approval

    draft_id = data["draft"]["id"]
    pending_resp = await client.get("/approvals/pending")
    assert pending_resp.status_code == 200
    assert len(pending_resp.json()) == 1

    # 2. Request revision -> loops back to Agent 3 and pauses again
    revise_resp = await client.post(
        f"/approvals/{draft_id}/decide",
        json={"action": "revise", "feedback": "Make it shorter"},
    )
    assert revise_resp.status_code == 200
    assert "Confirmed for Tuesday at 2 PM" in revise_resp.json()["draft"]["body"]
    assert revise_resp.json()["draft"]["approval_status"] == "pending"
    assert len(sent_calls) == 0

    # 3. Approve -> executes Gmail send + label + archive
    approve_resp = await client.post(
        f"/approvals/{draft_id}/decide",
        json={
            "action": "approve",
            "edited_body": "Confirmed for Tuesday at 2 PM. Thank you!",
            "proposed_labels": ["Interviews"],
            "archive": True,
        },
    )
    assert approve_resp.status_code == 200
    approved = approve_resp.json()
    assert approved["draft"]["approval_status"] == "approved"
    assert approved["draft"]["execution_status"] == "executed"
    assert approved["draft"]["sent_message_id"] == "sent_msg_999"
    assert approved["processing_status"] == "completed"
    assert len(sent_calls) == 1
    assert sent_calls[0]["to_email"] == "recruiter@techcorp.com"
    assert modify_calls[0]["archive"] is True


async def test_phase3_reject_cancels_without_sending(client, db_session, monkeypatch):
    _, _, email = await _seed_write_ready_account_and_email(db_session)
    _patch_agents_for_reply(monkeypatch)

    sent_calls = []

    async def fake_create_draft(*args, **kwargs):
        return "gd_1"

    monkeypatch.setattr(gmail_service, "create_gmail_draft", fake_create_draft)

    async def fake_send(*args, **kwargs):
        sent_calls.append(kwargs)
        return "should_not_happen"

    monkeypatch.setattr(gmail_service, "send_gmail_reply", fake_send)

    run_resp = await client.post(f"/workflows/run/{email.id}")
    draft_id = run_resp.json()["draft"]["id"]

    reject_resp = await client.post(
        f"/approvals/{draft_id}/decide",
        json={"action": "reject", "feedback": "Will reply manually"},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["draft"]["approval_status"] == "rejected"
    assert reject_resp.json()["draft"]["execution_status"] == "not_started"
    assert len(sent_calls) == 0


async def test_phase3_followup_overdue_check(client, db_session, monkeypatch):
    user, _, email = await _seed_write_ready_account_and_email(db_session)
    fup = FollowUp(
        user_id=user.id,
        email_id=email.id,
        gmail_thread_id=email.gmail_thread_id,
        due_at=datetime.now(timezone.utc) - timedelta(hours=3),
        reason="No response on interview time",
        status="waiting",
    )
    db_session.add(fup)
    await db_session.commit()

    async def fake_newer(*args, **kwargs):
        return False

    monkeypatch.setattr(gmail_service, "check_thread_for_newer_message", fake_newer)

    check_resp = await client.post("/followups/check")
    assert check_resp.status_code == 200
    assert check_resp.json()["overdue_count"] == 1

    list_resp = await client.get("/followups")
    assert list_resp.status_code == 200
    assert list_resp.json()[0]["status"] == "overdue"
