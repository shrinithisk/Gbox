from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.schemas.auth import (
    AuthStatusResponse,
    DisconnectResponse,
    OAuthLoginResponse,
)
from app.services import gmail_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/google/login", response_model=OAuthLoginResponse)
async def google_login(
    redirect: bool = Query(
        default=False,
        description="Set true in browser to redirect immediately to Google consent screen.",
    ),
    next: str | None = Query(
        default=None,
        description="Optional post-callback destination (e.g. 'frontend').",
    ),
):
    """Generate the Google OAuth 2.0 consent URL."""
    try:
        auth_url = gmail_service.get_authorization_url(next_target=next)
    except (gmail_service.GmailAuthError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    if redirect:
        return RedirectResponse(url=auth_url)
    return OAuthLoginResponse(authorization_url=auth_url)


@router.get("/google/callback", response_model=AuthStatusResponse)
async def google_callback(
    code: str = Query(...),
    state: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    """Handle Google OAuth callback, encrypt tokens, and persist the Gmail account."""
    try:
        account, state_payload = await gmail_service.handle_oauth_callback(
            db, code=code, state=state
        )
    except gmail_service.GmailAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if state_payload.get("next") == "frontend":
        frontend_url = get_settings().frontend_url.rstrip("/")
        return RedirectResponse(url=f"{frontend_url}/?gmail=connected")

    return AuthStatusResponse(
        connected=True,
        email=account.google_email,
        connection_status=account.connection_status,
        scopes=account.scopes,
        has_write_scopes=gmail_service.has_write_scopes(account),
        last_synced_at=account.last_synced_at,
    )


@router.get("/status", response_model=AuthStatusResponse)
async def auth_status(db: AsyncSession = Depends(get_db)):
    """Return current Gmail OAuth connection status."""
    account = await gmail_service.get_latest_account(db)
    if account is None:
        return AuthStatusResponse(connected=False, connection_status="disconnected")

    return AuthStatusResponse(
        connected=account.connection_status == "connected",
        email=account.google_email,
        connection_status=account.connection_status,
        scopes=account.scopes,
        has_write_scopes=gmail_service.has_write_scopes(account),
        last_synced_at=account.last_synced_at,
    )


@router.post("/google/disconnect", response_model=DisconnectResponse)
async def google_disconnect(db: AsyncSession = Depends(get_db)):
    """Disconnect Gmail account, revoke tokens, and clear stored credentials."""
    account = await gmail_service.get_connected_account(db)
    if account is None:
        return DisconnectResponse(
            disconnected=True,
            message="No active Gmail account was connected.",
        )

    await gmail_service.disconnect_account(db, account)
    return DisconnectResponse(
        disconnected=True,
        message=f"Disconnected {account.google_email} and removed stored tokens.",
    )
