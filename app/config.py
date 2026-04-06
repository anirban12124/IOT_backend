"""
config.py
---------
Centralized configuration using pydantic-settings.
Loads all values from the .env file at the project root.

All other modules import `settings` from here:
    from app.config import settings
"""

from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables / .env file.
    Pydantic automatically reads matching env vars (case-insensitive).
    """

    # ── Telegram ─────────────────────────────────────────────────────
    TELEGRAM_BOT_TOKEN: str

    # ── Hugging Face ─────────────────────────────────────────────────
    HF_SPACE_URL: str

    # ── Server ───────────────────────────────────────────────────────
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # ── Timeouts ─────────────────────────────────────────────────────
    HTTP_TIMEOUT: int = 15  # seconds for outbound HTTP calls

    # ── Computed Properties ──────────────────────────────────────────
    @property
    def TELEGRAM_API_BASE(self) -> str:
        """Full base URL for all Telegram Bot API calls."""
        return f"https://api.telegram.org/bot{self.TELEGRAM_BOT_TOKEN}"

    @property
    def HF_PREDICT_URL(self) -> str:
        """Full URL for the Hugging Face prediction endpoint."""
        return f"{self.HF_SPACE_URL}/api/predict"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        # If an env var exists in both .env and the system environment,
        # the system environment takes priority (useful for Docker).
        extra = "ignore"


@lru_cache()
def get_settings() -> Settings:
    """
    Returns a cached singleton of Settings.
    Using lru_cache so the .env file is only read once.
    """
    return Settings()


# ── Global singleton ─────────────────────────────────────────────────
settings = get_settings()