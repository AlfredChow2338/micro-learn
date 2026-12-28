import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent


def is_production() -> bool:
    """Return True when running on Render or ENVIRONMENT=production."""
    if (os.getenv("RENDER") or "").strip():
        return True
    return (os.getenv("ENVIRONMENT") or "").strip().lower() == "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_api_key: str | None = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    microlearn_data_dir: Path = BACKEND_ROOT / "data"
    trace_log_path: Path = BACKEND_ROOT / "traces" / "generation_traces.jsonl"
    max_upload_bytes: int = 10 * 1024 * 1024
    default_session_cards: int = 5
    session_target_seconds: int = 60
    auth_jwt_secret: str | None = None
    apple_client_id: str | None = None
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str | None = None
    database_url: str | None = None
    cors_allowed_origins: str | None = None

    @property
    def db_path(self) -> Path:
        return self.microlearn_data_dir / "microlearn.db"

    @property
    def uploads_dir(self) -> Path:
        return self.microlearn_data_dir / "uploads"

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key and self.llm_api_key.strip())

    @property
    def google_oauth_configured(self) -> bool:
        client_id = (self.google_client_id or "").strip()
        client_secret = (self.google_client_secret or "").strip()
        return bool(client_id and client_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()
