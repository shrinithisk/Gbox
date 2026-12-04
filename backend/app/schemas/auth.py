from datetime import datetime
from pydantic import BaseModel


class AuthStatusResponse(BaseModel):
    connected: bool
    email: str | None = None
    connection_status: str = "disconnected"
    scopes: list[str] = []
    has_write_scopes: bool = False
    last_synced_at: datetime | None = None


class OAuthLoginResponse(BaseModel):
    authorization_url: str


class DisconnectResponse(BaseModel):
    disconnected: bool
    message: str
