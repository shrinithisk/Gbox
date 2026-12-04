from datetime import datetime, timedelta, timezone

from app.agents import briefing_agent, digest_agent, orchestrator, reply_agent, search_agent, summarizer_agent
from app.agents.reply_agent import ToneReplyLLMOutput
from app.core.security import encrypt_token
from app.models.models import Email, EmailAnalysis, GmailAccount, User
from app.schemas.gbox import (
    DailyBriefingOutput,
    OneLinerBatchLLMOutput,
    OneLinerLLMItem,
    OrchestratorPlanOutput,
    SearchIntentOutput,
    StructuredEmailSummary,
)
from app.services import gmail_service


async def _seed_gbox_inbox(db_session):
    user = User(email="shrinithi@gmail.com", name="Shrinithi", preferences={})
    db_session.add(user)
    await db_session.flush()

    account = GmailAccount(
        user_id=user.id,
        google_email="shrinithi@gmail.com",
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

    e1 = Email(
        user_id=user.id,
        gmail_account_id=account.id,
        gmail_message_id="g_msg_prof",
        gmail_thread_id="g_thr_prof",
        sender="Prof. Anand <anand@uni.edu>",
        recipients=["shrinithi@gmail.com"],
        subject="Assignment 4 Deadline Reminder",
        snippet="Please submit Assignment 4 PDF by Friday.",
        clean_body="Hi Shrinithi, please submit Assignment 4 PDF by Friday at 5 PM.",
        received_at=datetime.now(timezone.utc),
        gmail_labels=["INBOX", "UNREAD"],
        attachments=[{"filename": "assignment4_rubric.pdf", "mime_type": "application/pdf", "size_bytes": 20480}],
        is_unread=True,
        folder="inbox",
        processing_status="analyzed",
    )
    e2 = Email(
        user_id=user.id,
        gmail_account_id=account.id,
        gmail_message_id="g_msg_sent",
        gmail_thread_id="g_thr_sent",
        sender="shrinithi@gmail.com",
        recipients=["placement@uni.edu"],
        subject="Resume Submission",
        snippet="Attached my resume.",
        clean_body="Please find my resume attached.",
        received_at=datetime.now(timezone.utc),
        gmail_labels=["SENT"],
        attachments=[],
        is_unread=False,
        folder="sent",
        processing_status="completed",
    )
    db_session.add_all([e1, e2])
    await db_session.flush()

    db_session.add(
        EmailAnalysis(
            email_id=e1.id,
            category="work_academic",
            priority="high",
            intent="Assignment submission deadline reminder",
            requires_response=True,
            requires_action=True,
            extracted_info={"deadlines": ["Friday 5 PM"]},
            summary="Professor reminded you to submit Assignment 4 PDF by Friday.",
        )
    )
    await db_session.commit()
    await db_session.refresh(e1)
    return e1, e2


async def test_email_state_actions_and_compose_requires_confirmation(client, db_session, monkeypatch):
    e1, _ = await _seed_gbox_inbox(db_session)

    monkeypatch.setattr(gmail_service, "modify_system_labels", lambda *a, **kw: _noop_async())

    # Star and mark read
    patch_resp = await client.patch(
        f"/emails/{e1.id}/state",
        json={"is_starred": True, "is_unread": False},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["is_starred"] is True
    assert patch_resp.json()["is_unread"] is False

    starred_list = await client.get("/emails", params={"folder": "starred"})
    assert starred_list.status_code == 200
    assert starred_list.json()["total"] == 1

    # Archive removes from inbox folder
    arch_resp = await client.patch(f"/emails/{e1.id}/state", json={"is_archived": True})
    assert arch_resp.status_code == 200
    assert arch_resp.json()["folder"] == "archived"

    # Compose without confirmed=True MUST be rejected
    unconfirmed = await client.post(
        "/emails/compose",
        json={"to_email": "x@y.com", "subject": "Hi", "body": "Test", "confirmed": False},
    )
    assert unconfirmed.status_code == 400

    async def fake_send_new(db, account, **kwargs):
        return {"id": "sent_new_1", "threadId": "thr_new_1"}

    monkeypatch.setattr(gmail_service, "send_new_email", fake_send_new)

    confirmed = await client.post(
        "/emails/compose",
        json={"to_email": "x@y.com", "subject": "Hi", "body": "Test", "confirmed": True},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["sent"] is True
    assert confirmed.json()["email"]["folder"] == "sent"


async def _noop_async():
    return None


async def test_gbox_search_summarize_reply_orchestrator_and_briefing(client, db_session, monkeypatch):
    e1, _ = await _seed_gbox_inbox(db_session)

    async def fake_search_llm(*, system_instruction, prompt, response_schema):
        return SearchIntentOutput(
            keywords=["assignment", "deadline"],
            sender_hints=["professor", "anand"],
            search_reasoning="Looking for assignment deadline from professor.",
        )

    async def fake_sum_llm(*, system_instruction, prompt, response_schema):
        return StructuredEmailSummary(
            overview="Your professor reminded you about Assignment 4 due Friday.",
            important_points=["PDF submission required"],
            dates_and_deadlines=["Friday at 5 PM"],
            action_items=["Submit Assignment 4 PDF"],
            questions_to_answer=[],
            attachments_mentioned=["assignment4_rubric.pdf"],
        )

    async def fake_reply_llm(*, system_instruction, prompt, response_schema):
        return ToneReplyLLMOutput(
            sender_intent="Professor expects Assignment 4 by Friday.",
            reply_subject="Re: Assignment 4 Deadline Reminder",
            reply_body="Dear Prof. Anand, could I kindly request a 2-day extension for Assignment 4?",
        )

    async def fake_orch_llm(*, system_instruction, prompt, response_schema):
        if response_schema is OrchestratorPlanOutput:
            return OrchestratorPlanOutput(
                understood_intent="Find professor assignment email and draft extension reply",
                execution_plan=["Search email", "Retrieve deadline", "Draft polite extension reply"],
                primary_action="search_and_draft_reply",
                search_query="professor assignment deadline",
                reply_instructions="Ask politely for a 2-day extension",
                reply_tone="formal",
            )
        return response_schema(
            answer="I found Prof. Anand's Assignment 4 reminder and prepared a formal extension draft for your review."
        )

    async def fake_briefing_llm(*, system_instruction, prompt, response_schema):
        return DailyBriefingOutput(
            headline="1 high-priority academic deadline pending",
            executive_summary="Assignment 4 is due Friday.",
            urgent_highlights=["Assignment 4 Deadline Reminder"],
            upcoming_deadlines=["Friday 5 PM"],
            reply_recommendations=["Reply to Prof. Anand"],
            meetings_and_events=[],
        )

    monkeypatch.setattr(search_agent, "generate_structured", fake_search_llm)
    monkeypatch.setattr(summarizer_agent, "generate_structured", fake_sum_llm)
    monkeypatch.setattr(reply_agent, "generate_structured", fake_reply_llm)
    monkeypatch.setattr(orchestrator, "generate_structured", fake_orch_llm)
    monkeypatch.setattr(briefing_agent, "generate_structured", fake_briefing_llm)

    async def fake_create_draft(*args, **kwargs):
        return "gd_ext_1"

    monkeypatch.setattr(gmail_service, "create_gmail_draft", fake_create_draft)

    # AI Search
    s_resp = await client.get("/emails/ai-search", params={"q": "Find professor assignment deadline"})
    assert s_resp.status_code == 200
    assert s_resp.json()["total"] == 1
    assert s_resp.json()["matches"][0]["email"]["id"] == e1.id

    # Summarize (first uncached, second cached)
    sum1 = await client.post(f"/emails/{e1.id}/summarize")
    assert sum1.status_code == 200
    assert sum1.json()["cached"] is False
    assert sum1.json()["summary"]["dates_and_deadlines"] == ["Friday at 5 PM"]

    sum2 = await client.post(f"/emails/{e1.id}/summarize")
    assert sum2.status_code == 200
    assert sum2.json()["cached"] is True

    # Tone-customized AI Reply (draft only, never auto-sent)
    rep = await client.post(
        f"/emails/{e1.id}/ai-reply",
        json={"tone": "formal", "instructions": "Ask for extension"},
    )
    assert rep.status_code == 200
    assert rep.json()["draft"]["approval_status"] == "pending"

    # Orchestrator Multi-Step Chat + Memory
    chat = await client.post(
        "/chat",
        json={
            "message": "Find the email from my professor about the assignment and draft a reply asking for an extension.",
            "session_id": "s1",
        },
    )
    assert chat.status_code == 200
    cdata = chat.json()
    assert cdata["generated_draft"] is not None
    assert "Search Agent" in cdata["agent_trace"]["agents_used"]
    assert "Reply Agent" in cdata["agent_trace"]["agents_used"]

    hist = await client.get("/chat/history", params={"session_id": "s1"})
    assert hist.status_code == 200
    assert len(hist.json()) == 2

    # Daily Briefing & Settings
    brief = await client.get("/briefing/daily")
    assert brief.status_code == 200
    assert brief.json()["briefing"]["headline"] == "1 high-priority academic deadline pending"

    upd = await client.patch("/settings", json={"vip_senders": ["anand@uni.edu"], "default_reply_tone": "formal"})
    assert upd.status_code == 200
    assert upd.json()["vip_senders"] == ["anand@uni.edu"]

    # One-Liner Digest (datewise + fallback to latest 10)
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    monkeypatch.setattr(
        digest_agent,
        "generate_structured",
        lambda **kw: _async_val(
            OneLinerBatchLLMOutput(
                items=[
                    OneLinerLLMItem(
                        email_id=e1.id,
                        one_liner="Submit Assignment 4 PDF by Friday at 5 PM.",
                        suggested_priority="high",
                    )
                ]
            )
        ),
    )
    dig = await client.get(
        "/digest/one-liners",
        params={"target_date": today_str, "mode": "date", "limit": 10},
    )
    assert dig.status_code == 200
    assert dig.json()["mode"] == "date"
    assert dig.json()["total"] == 1
    assert "Assignment 4" in dig.json()["items"][0]["one_liner"]

    # Empty date falls back to latest
    dig_fb = await client.get(
        "/digest/one-liners",
        params={"target_date": "2020-01-01", "mode": "date", "limit": 10},
    )
    assert dig_fb.status_code == 200
    assert dig_fb.json()["fallback_to_latest"] is True
    assert dig_fb.json()["mode"] == "latest"
    assert dig_fb.json()["total"] == 1


async def _async_val(val):
    return val
