from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    monid_api_key: str = ""
    monid_base_url: str = "https://api.monid.ai"
    # Drafting runs through the local Claude Code CLI (no API key needed).
    claude_code_model: str = "claude-sonnet-5-5"
    claude_code_effort: str = "medium"
    claude_code_timeout: float = 180.0
    profile_path: Path = BACKEND_DIR / "profile.md"
    frontend_origin: str = "http://localhost:5173"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'app.db').as_posix()}"

    # Seconds between calls to the same Monid endpoint (free tier allows 3/min).
    monid_min_interval: float = 21.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
