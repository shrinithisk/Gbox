import json
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def _get_fernet() -> Fernet:
    key = get_settings().fernet_key
    if not key or key.startswith("REPLACE_WITH"):
        raise ValueError(
            "FERNET_KEY is not configured. Generate one with Fernet.generate_key()."
        )
    return Fernet(key.encode("utf-8"))


def encrypt_token(plain_token: str) -> str:
    """Encrypt a sensitive OAuth token at rest using Fernet symmetric encryption."""
    return _get_fernet().encrypt(plain_token.encode("utf-8")).decode("utf-8")


def decrypt_token(encrypted_token: str) -> str:
    """Decrypt a Fernet-encrypted OAuth token."""
    try:
        return _get_fernet().decrypt(encrypted_token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored OAuth token.") from exc


def create_oauth_state(payload: dict[str, str]) -> str:
    """Create a tamper-proof, time-bounded OAuth state token."""
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return _get_fernet().encrypt(raw).decode("utf-8")


def verify_oauth_state(state: str, max_age_seconds: int = 600) -> dict[str, str]:
    """Verify and decode an OAuth state token within its TTL."""
    try:
        raw = _get_fernet().decrypt(state.encode("utf-8"), ttl=max_age_seconds)
        return json.loads(raw.decode("utf-8"))
    except (InvalidToken, json.JSONDecodeError) as exc:
        raise ValueError("Invalid or expired OAuth state parameter.") from exc
