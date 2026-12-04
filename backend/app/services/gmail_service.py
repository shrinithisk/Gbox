import asyncio
import base64
import logging
import secrets
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Any

import httpx
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import (
    create_oauth_state,
    decrypt_token,
    encrypt_token,
    verify_oauth_state,
)
from app.models.models import Email, GmailAccount, User
from app.services.mime_parser import parse_gmail_message

logger = logging.getLogger(__name__)


class GmailServiceError(Exception):
    """Base error for Gmail integration failures."""


class GmailAuthError(GmailServiceError):
    """Raised when Gmail OAuth credentials are missing, invalid, or revoked."""


def _client_config() -> dict[str, Any]:
    settings = get_settings()
    if (
        not settings.google_client_id
        or not settings.google_client_secret
        or settings.google_client_id.startswith("REPLACE_WITH")
    ):
        raise GmailAuthError(
            "Google OAuth credentials are not configured in environment variables."
        )
    return {
        "web": {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [settings.google_redirect_uri],
        }
    }


def _build_flow(
    state: str | None = None, code_verifier: str | None = None
) -> Flow:
    settings = get_settings()
    flow = Flow.from_client_config(
        _client_config(),
        scopes=settings.gmail_scopes,
        state=state,
        code_verifier=code_verifier,
    )
    flow.redirect_uri = settings.google_redirect_uri
    return flow


def get_authorization_url(next_target: str | None = None) -> str:
    """Generate a Google OAuth 2.0 consent URL with tamper-proof state and PKCE."""
    code_verifier = secrets.token_urlsafe(64)
    payload: dict[str, str] = {
        "nonce": secrets.token_urlsafe(16),
        "cv": code_verifier,
    }
    if next_target:
        payload["next"] = next_target
    state = create_oauth_state(payload)
    flow = _build_flow(state=state, code_verifier=code_verifier)
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    return auth_url


def _normalize_expiry(expiry: datetime | None) -> datetime | None:
    if expiry is None:
        return None
    if expiry.tzinfo is None:
        return expiry.replace(tzinfo=timezone.utc)
    return expiry.astimezone(timezone.utc)


def _fetch_profile_sync(credentials: Credentials) -> tuple[str, str]:
    """Fetch authenticated user's email and display name via Google APIs."""
    oauth2_service = build("oauth2", "v2", credentials=credentials, cache_discovery=False)
    user_info = oauth2_service.userinfo().get().execute()
    email = user_info.get("email")
    name = user_info.get("name") or ""
    if not email:
        gmail_service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        profile = gmail_service.users().getProfile(userId="me").execute()
        email = profile["emailAddress"]
    return str(email), str(name)


async def handle_oauth_callback(
    db: AsyncSession, code: str, state: str
) -> tuple[GmailAccount, dict[str, str]]:
    """Exchange OAuth authorization code for tokens and persist encrypted credentials."""
    try:
        state_payload = verify_oauth_state(state)
    except ValueError as exc:
        raise GmailAuthError(str(exc)) from exc

    flow = _build_flow(state=state, code_verifier=state_payload.get("cv"))
    await asyncio.to_thread(flow.fetch_token, code=code)
    credentials = flow.credentials

    if not credentials or not credentials.token:
        raise GmailAuthError("OAuth token exchange did not return an access token.")

    google_email, display_name = await asyncio.to_thread(_fetch_profile_sync, credentials)

    result = await db.execute(select(User).where(User.email == google_email))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(email=google_email, name=display_name, preferences={})
        db.add(user)
        await db.flush()
    elif display_name and not user.name:
        user.name = display_name

    acc_result = await db.execute(
        select(GmailAccount).where(GmailAccount.google_email == google_email)
    )
    account = acc_result.scalar_one_or_none()

    encrypted_access = encrypt_token(credentials.token)
    encrypted_refresh = (
        encrypt_token(credentials.refresh_token) if credentials.refresh_token else None
    )
    scopes = list(credentials.scopes or get_settings().gmail_scopes)
    expiry = _normalize_expiry(credentials.expiry)

    if account is None:
        account = GmailAccount(
            user_id=user.id,
            google_email=google_email,
            encrypted_access_token=encrypted_access,
            encrypted_refresh_token=encrypted_refresh,
            token_expiry=expiry,
            scopes=scopes,
            connection_status="connected",
        )
        db.add(account)
    else:
        account.encrypted_access_token = encrypted_access
        if encrypted_refresh is not None:
            account.encrypted_refresh_token = encrypted_refresh
        account.token_expiry = expiry
        account.scopes = scopes
        account.connection_status = "connected"

    await db.commit()
    await db.refresh(account)
    logger.info("Connected Gmail account id=%s", account.id)
    return account, state_payload


async def get_connected_account(db: AsyncSession) -> GmailAccount | None:
    """Return the active connected Gmail account (MVP single-account scope)."""
    result = await db.execute(
        select(GmailAccount)
        .where(GmailAccount.connection_status == "connected")
        .order_by(GmailAccount.updated_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def get_latest_account(db: AsyncSession) -> GmailAccount | None:
    """Return the most recently used Gmail account regardless of connection status."""
    result = await db.execute(
        select(GmailAccount).order_by(GmailAccount.updated_at.desc()).limit(1)
    )
    return result.scalar_one_or_none()


async def get_valid_credentials(
    db: AsyncSession, account: GmailAccount
) -> Credentials:
    """Build Google Credentials and refresh the access token if expired."""
    settings = get_settings()
    if account.connection_status != "connected":
        raise GmailAuthError("Gmail account is disconnected. Please reconnect via OAuth.")

    access_token = (
        decrypt_token(account.encrypted_access_token)
        if account.encrypted_access_token
        else None
    )
    refresh_token = (
        decrypt_token(account.encrypted_refresh_token)
        if account.encrypted_refresh_token
        else None
    )

    if not access_token and not refresh_token:
        raise GmailAuthError("No OAuth tokens stored for Gmail account.")

    # Google's Credentials.expired compares naive UTC datetimes
    if account.token_expiry is None:
        naive_expiry = None
    elif account.token_expiry.tzinfo is None:
        naive_expiry = account.token_expiry
    else:
        naive_expiry = account.token_expiry.astimezone(timezone.utc).replace(tzinfo=None)

    credentials = Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        scopes=account.scopes or settings.gmail_scopes,
        expiry=naive_expiry,
    )

    if not credentials.valid:
        if not credentials.refresh_token:
            account.connection_status = "disconnected"
            await db.commit()
            raise GmailAuthError("Access token expired and no refresh token is available.")
        try:
            await asyncio.to_thread(credentials.refresh, GoogleAuthRequest())
        except RefreshError as exc:
            account.connection_status = "disconnected"
            await db.commit()
            raise GmailAuthError(
                "Gmail refresh token is no longer valid. Please reconnect."
            ) from exc

        account.encrypted_access_token = encrypt_token(credentials.token)
        account.token_expiry = _normalize_expiry(credentials.expiry)
        await db.commit()

    return credentials


def _build_gmail_client(credentials: Credentials) -> Any:
    return build("gmail", "v1", credentials=credentials, cache_discovery=False)


def _fetch_messages_batch_sync(
    credentials: Credentials, query: str, max_results: int
) -> list[dict[str, Any]]:
    service = _build_gmail_client(credentials)
    list_resp = (
        service.users()
        .messages()
        .list(userId="me", q=query, maxResults=max_results)
        .execute()
    )
    refs = list_resp.get("messages") or []
    messages: list[dict[str, Any]] = []
    for ref in refs:
        msg = (
            service.users()
            .messages()
            .get(userId="me", id=ref["id"], format="full")
            .execute()
        )
        messages.append(msg)
    return messages


def _fetch_thread_sync(credentials: Credentials, thread_id: str) -> list[dict[str, Any]]:
    service = _build_gmail_client(credentials)
    thread_resp = (
        service.users()
        .threads()
        .get(userId="me", id=thread_id, format="full")
        .execute()
    )
    return list(thread_resp.get("messages") or [])


async def _upsert_raw_messages(
    db: AsyncSession,
    account: GmailAccount,
    raw_messages: list[dict[str, Any]],
) -> tuple[int, int]:
    """Insert new messages idempotently by gmail_message_id; update labels on existing."""
    if not raw_messages:
        return 0, 0

    msg_ids = [str(m["id"]) for m in raw_messages]
    existing_result = await db.execute(
        select(Email).where(Email.gmail_message_id.in_(msg_ids))
    )
    existing_by_id = {
        email.gmail_message_id: email for email in existing_result.scalars().all()
    }

    inserted = 0
    skipped = 0
    for raw_msg in raw_messages:
        parsed = parse_gmail_message(raw_msg)
        existing = existing_by_id.get(parsed.gmail_message_id)
        if existing is not None:
            existing.gmail_labels = parsed.gmail_labels
            existing.attachments = parsed.attachments
            existing.clean_body = parsed.clean_body
            existing.html_body = parsed.html_body
            existing.is_unread = parsed.is_unread
            existing.is_starred = parsed.is_starred
            existing.is_archived = parsed.is_archived
            existing.is_trashed = parsed.is_trashed
            existing.folder = parsed.folder
            skipped += 1
            continue

        db.add(
            Email(
                user_id=account.user_id,
                gmail_account_id=account.id,
                gmail_message_id=parsed.gmail_message_id,
                gmail_thread_id=parsed.gmail_thread_id,
                sender=parsed.sender,
                recipients=parsed.recipients,
                subject=parsed.subject,
                snippet=parsed.snippet,
                clean_body=parsed.clean_body,
                html_body=parsed.html_body,
                received_at=parsed.received_at,
                gmail_labels=parsed.gmail_labels,
                attachments=parsed.attachments,
                is_unread=parsed.is_unread,
                is_starred=parsed.is_starred,
                is_archived=parsed.is_archived,
                is_trashed=parsed.is_trashed,
                folder=parsed.folder,
                processing_status="pending",
            )
        )
        inserted += 1

    return inserted, skipped


async def sync_emails(
    db: AsyncSession,
    account: GmailAccount,
    query: str = "in:inbox OR in:sent",
    max_results: int = 25,
) -> dict[str, Any]:
    """Fetch matching Gmail messages and store them idempotently in PostgreSQL."""
    credentials = await get_valid_credentials(db, account)
    raw_messages = await asyncio.to_thread(
        _fetch_messages_batch_sync, credentials, query, max_results
    )

    inserted, skipped = await _upsert_raw_messages(db, account, raw_messages)
    synced_at = datetime.now(timezone.utc)
    account.last_synced_at = synced_at
    await db.commit()

    logger.info(
        "Synced Gmail account id=%s fetched=%s inserted=%s skipped=%s",
        account.id,
        len(raw_messages),
        inserted,
        skipped,
    )
    return {
        "fetched": len(raw_messages),
        "inserted": inserted,
        "skipped": skipped,
        "last_synced_at": synced_at,
    }


async def sync_thread(
    db: AsyncSession, account: GmailAccount, gmail_thread_id: str
) -> list[Email]:
    """Fetch an entire Gmail conversation thread and store any missing messages."""
    credentials = await get_valid_credentials(db, account)
    raw_messages = await asyncio.to_thread(
        _fetch_thread_sync, credentials, gmail_thread_id
    )
    await _upsert_raw_messages(db, account, raw_messages)
    await db.commit()

    result = await db.execute(
        select(Email)
        .where(
            Email.user_id == account.user_id,
            Email.gmail_thread_id == gmail_thread_id,
        )
        .order_by(Email.received_at.asc(), Email.id.asc())
    )
    return list(result.scalars().all())


async def disconnect_account(db: AsyncSession, account: GmailAccount) -> None:
    """Revoke stored Google OAuth token (best-effort) and wipe credentials from DB."""
    token_to_revoke: str | None = None
    for encrypted in (account.encrypted_refresh_token, account.encrypted_access_token):
        if encrypted:
            try:
                token_to_revoke = decrypt_token(encrypted)
                break
            except ValueError:
                continue

    if token_to_revoke:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                await client.post(
                    "https://oauth2.googleapis.com/revoke",
                    params={"token": token_to_revoke},
                    headers={"content-type": "application/x-www-form-urlencoded"},
                )
        except httpx.HTTPError:
            logger.warning("Best-effort Google token revocation failed for account id=%s", account.id)

    account.encrypted_access_token = None
    account.encrypted_refresh_token = None
    account.token_expiry = None
    account.connection_status = "disconnected"
    await db.commit()
    logger.info("Disconnected Gmail account id=%s", account.id)


def has_write_scopes(account: GmailAccount | None) -> bool:
    """Check whether the connected Gmail account granted send & modify scopes."""
    if account is None or account.connection_status != "connected":
        return False
    scopes = set(account.scopes or [])
    return (
        "https://www.googleapis.com/auth/gmail.send" in scopes
        and "https://www.googleapis.com/auth/gmail.modify" in scopes
    )


def _build_raw_mime_message(to_email: str, subject: str, body: str) -> str:
    msg = EmailMessage()
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


async def _run_gmail_with_retry(fn: Any, *args: Any, max_attempts: int = 3) -> Any:
    """Run synchronous Gmail API helper with exponential backoff on transient 429/5xx."""
    delay = 0.8
    for attempt in range(1, max_attempts + 1):
        try:
            return await asyncio.to_thread(fn, *args)
        except HttpError as exc:
            status_code = getattr(exc.resp, "status", None)
            if status_code in {429, 500, 502, 503, 504} and attempt < max_attempts:
                await asyncio.sleep(delay)
                delay *= 2
                continue
            if status_code == 403:
                raise GmailAuthError(
                    "Insufficient Gmail permissions. Disconnect and reconnect Gmail to grant Send & Modify scopes."
                ) from exc
            raise GmailServiceError(f"Gmail API error (status={status_code}): {exc}") from exc


def _create_draft_sync(
    credentials: Credentials, to_email: str, subject: str, body: str, thread_id: str
) -> str:
    service = _build_gmail_client(credentials)
    raw = _build_raw_mime_message(to_email, subject, body)
    resp = (
        service.users()
        .drafts()
        .create(
            userId="me",
            body={"message": {"raw": raw, "threadId": thread_id}},
        )
        .execute()
    )
    return str(resp["id"])


async def create_gmail_draft(
    db: AsyncSession,
    account: GmailAccount,
    *,
    to_email: str,
    subject: str,
    body: str,
    thread_id: str,
) -> str:
    """Create a real Gmail draft in the user's mailbox."""
    credentials = await get_valid_credentials(db, account)
    return await _run_gmail_with_retry(
        _create_draft_sync, credentials, to_email, subject, body, thread_id
    )


def _send_message_sync(
    credentials: Credentials, to_email: str, subject: str, body: str, thread_id: str
) -> str:
    service = _build_gmail_client(credentials)
    raw = _build_raw_mime_message(to_email, subject, body)
    resp = (
        service.users()
        .messages()
        .send(
            userId="me",
            body={"raw": raw, "threadId": thread_id},
        )
        .execute()
    )
    return str(resp["id"])


async def send_gmail_reply(
    db: AsyncSession,
    account: GmailAccount,
    *,
    to_email: str,
    subject: str,
    body: str,
    thread_id: str,
) -> str:
    """Send an explicitly approved reply through Gmail API."""
    credentials = await get_valid_credentials(db, account)
    return await _run_gmail_with_retry(
        _send_message_sync, credentials, to_email, subject, body, thread_id
    )


def _modify_message_sync(
    credentials: Credentials,
    gmail_message_id: str,
    label_names: list[str],
    archive: bool,
) -> list[str]:
    service = _build_gmail_client(credentials)
    add_ids: list[str] = []
    if label_names:
        existing_resp = service.users().labels().list(userId="me").execute()
        by_name = {
            lbl["name"].lower(): lbl["id"]
            for lbl in (existing_resp.get("labels") or [])
        }
        for name in label_names:
            clean = name.strip()
            if not clean:
                continue
            existing_id = by_name.get(clean.lower())
            if existing_id:
                add_ids.append(existing_id)
            else:
                created = (
                    service.users()
                    .labels()
                    .create(
                        userId="me",
                        body={
                            "name": clean,
                            "labelListVisibility": "labelShow",
                            "messageListVisibility": "show",
                        },
                    )
                    .execute()
                )
                add_ids.append(created["id"])

    remove_ids = ["INBOX"] if archive else []
    if add_ids or remove_ids:
        service.users().messages().modify(
            userId="me",
            id=gmail_message_id,
            body={"addLabelIds": add_ids, "removeLabelIds": remove_ids},
        ).execute()
    return add_ids


async def apply_labels_and_archive(
    db: AsyncSession,
    account: GmailAccount,
    *,
    gmail_message_id: str,
    label_names: list[str],
    archive: bool,
) -> list[str]:
    """Apply Gmail labels and/or remove INBOX label (archive) after approval."""
    credentials = await get_valid_credentials(db, account)
    return await _run_gmail_with_retry(
        _modify_message_sync, credentials, gmail_message_id, label_names, archive
    )


async def check_thread_for_newer_message(
    db: AsyncSession,
    account: GmailAccount,
    *,
    gmail_thread_id: str,
    known_gmail_message_id: str,
) -> bool:
    """Return True if Gmail thread now has a newer message after known_gmail_message_id."""
    credentials = await get_valid_credentials(db, account)
    raw_messages = await _run_gmail_with_retry(
        _fetch_thread_sync, credentials, gmail_thread_id
    )
    if not raw_messages:
        return False
    latest_id = str(raw_messages[-1].get("id") or "")
    return bool(latest_id and latest_id != known_gmail_message_id)


def _send_new_sync(
    credentials: Credentials,
    to_email: str,
    subject: str,
    body: str,
    thread_id: str | None = None,
) -> dict[str, Any]:
    service = _build_gmail_client(credentials)
    raw = _build_raw_mime_message(to_email, subject, body)
    payload: dict[str, Any] = {"raw": raw}
    if thread_id:
        payload["threadId"] = thread_id
    return service.users().messages().send(userId="me", body=payload).execute()


async def send_new_email(
    db: AsyncSession,
    account: GmailAccount,
    *,
    to_email: str,
    subject: str,
    body: str,
    thread_id: str | None = None,
) -> dict[str, Any]:
    """Send a newly composed or reply email through Gmail API."""
    credentials = await get_valid_credentials(db, account)
    return await _run_gmail_with_retry(
        _send_new_sync, credentials, to_email, subject, body, thread_id
    )


def _modify_system_labels_sync(
    credentials: Credentials,
    gmail_message_id: str,
    add_labels: list[str],
    remove_labels: list[str],
) -> None:
    service = _build_gmail_client(credentials)
    if add_labels or remove_labels:
        service.users().messages().modify(
            userId="me",
            id=gmail_message_id,
            body={"addLabelIds": add_labels, "removeLabelIds": remove_labels},
        ).execute()


async def modify_system_labels(
    db: AsyncSession,
    account: GmailAccount,
    *,
    gmail_message_id: str,
    add_labels: list[str],
    remove_labels: list[str],
) -> None:
    """Apply or remove system labels (UNREAD, STARRED, INBOX, TRASH) on Gmail."""
    credentials = await get_valid_credentials(db, account)
    await _run_gmail_with_retry(
        _modify_system_labels_sync,
        credentials,
        gmail_message_id,
        add_labels,
        remove_labels,
    )
