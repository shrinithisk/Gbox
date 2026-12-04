from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_token
from app.models.models import Email, GmailAccount, User
from app.services import gmail_service
from tests.conftest import encode_b64url


async def _seed_connected_account(db_session: AsyncSession) -> GmailAccount:
    user = User(email="testuser@gmail.com", name="Test User", preferences={})
    db_session.add(user)
    await db_session.flush()

    account = GmailAccount(
        user_id=user.id,
        google_email="testuser@gmail.com",
        encrypted_access_token=encrypt_token("fake-access-token"),
        encrypted_refresh_token=encrypt_token("fake-refresh-token"),
        token_expiry=datetime.now(timezone.utc) + timedelta(hours=1),
        scopes=["https://www.googleapis.com/auth/gmail.readonly"],
        connection_status="connected",
    )
    db_session.add(account)
    await db_session.commit()
    await db_session.refresh(account)
    return account


async def test_health_and_initial_auth_status(client):
    health = await client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    status_resp = await client.get("/auth/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["connected"] is False

    sync_resp = await client.post("/emails/sync")
    assert sync_resp.status_code == 400


async def test_oauth_login_url_generation(client):
    resp = await client.get("/auth/google/login")
    assert resp.status_code == 200
    url = resp.json()["authorization_url"]
    assert "accounts.google.com/o/oauth2/auth" in url
    assert "gmail.readonly" in url


async def test_idempotent_email_sync_and_thread_listing(client, db_session, monkeypatch):
    await _seed_connected_account(db_session)

    batch_messages = [
        {
            "id": "gmail_m1",
            "threadId": "gmail_t1",
            "labelIds": ["INBOX", "UNREAD"],
            "snippet": "Internship offer details",
            "payload": {
                "mimeType": "text/plain",
                "headers": [
                    {"name": "From", "value": "recruiter@company.com"},
                    {"name": "To", "value": "testuser@gmail.com"},
                    {"name": "Subject", "value": "Internship Offer"},
                    {"name": "Date", "value": "Thu, 03 Dec 2026 09:00:00 +0000"},
                ],
                "body": {"data": encode_b64url("Please confirm acceptance by Dec 10.")},
            },
        },
        {
            "id": "gmail_m2",
            "threadId": "gmail_t1",
            "labelIds": ["INBOX"],
            "snippet": "Follow-up on documents",
            "payload": {
                "mimeType": "text/plain",
                "headers": [
                    {"name": "From", "value": "hr@company.com"},
                    {"name": "To", "value": "testuser@gmail.com"},
                    {"name": "Subject", "value": "Re: Internship Offer"},
                    {"name": "Date", "value": "Thu, 03 Dec 2026 11:00:00 +0000"},
                ],
                "body": {"data": encode_b64url("Also attach your transcript.")},
            },
        },
    ]

    monkeypatch.setattr(
        gmail_service,
        "_fetch_messages_batch_sync",
        lambda credentials, query, max_results: batch_messages,
    )

    first_sync = await client.post("/emails/sync", json={"query": "in:inbox", "max_results": 10})
    assert first_sync.status_code == 200
    assert first_sync.json()["fetched"] == 2
    assert first_sync.json()["inserted"] == 2
    assert first_sync.json()["skipped"] == 0

    # Mark first message as read in Gmail and re-sync: must create 0 duplicates
    batch_messages[0]["labelIds"] = ["INBOX"]
    second_sync = await client.post("/emails/sync", json={"query": "in:inbox", "max_results": 10})
    assert second_sync.status_code == 200
    assert second_sync.json()["inserted"] == 0
    assert second_sync.json()["skipped"] == 2

    count = (await db_session.execute(select(func.count(Email.id)))).scalar_one()
    assert count == 2

    list_resp = await client.get("/emails", params={"search": "Internship"})
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 2

    thread_resp = await client.get("/emails/thread/gmail_t1")
    assert thread_resp.status_code == 200
    msgs = thread_resp.json()["messages"]
    assert len(msgs) == 2
    assert msgs[0]["gmail_message_id"] == "gmail_m1"
    assert msgs[0]["is_unread"] is False


async def test_disconnect_clears_tokens(client, db_session):
    account = await _seed_connected_account(db_session)

    resp = await client.post("/auth/google/disconnect")
    assert resp.status_code == 200
    assert resp.json()["disconnected"] is True

    await db_session.refresh(account)
    assert account.connection_status == "disconnected"
    assert account.encrypted_access_token is None
    assert account.encrypted_refresh_token is None

    status_resp = await client.get("/auth/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["connected"] is False
