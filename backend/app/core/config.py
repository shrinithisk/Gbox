from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


_ENV_CANDIDATES = (
    Path(__file__).resolve().parents[2] / ".env",  # backend/.env
    Path(__file__).resolve().parents[3] / ".env",  # mailmate/.env
)
_ENV_FILE = next((p for p in _ENV_CANDIDATES if p.exists()), ".env")


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Gbox"
    database_url: str = (
        "postgresql+psycopg://mailmate:mailmate_dev_password@localhost:5432/mailmate"
    )
    fernet_key: str = ""

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/auth/google/callback"
    # Staged scopes expanded in Phase 3 for drafts, sending, labels, and archiving
    gmail_scopes: list[str] = [
        "openid",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/userinfo.profile",
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.send",
        "https://www.googleapis.com/auth/gmail.modify",
    ]

    frontend_url: str = "http://localhost:5173"
    gemini_api_key: str = ""
    gemini_classify_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    @property
    def psycopg_dsn(self) -> str:
        """Return libpq-compatible PostgreSQL DSN for AsyncPostgresSaver."""
        return self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
