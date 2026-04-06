"""
config.py
---------
Centralized configuration using pydantic-settings.
Loads all values from environment variables / .env file.

RENDER-SPECIFIC:
    Render injects the PORT env var at runtime (e.g., 10000).
    We read it here so the entire app respects it.
    The .env file PORT is only used for local development.

All other modules import `settings` from here:
    from app.config import settings
"""

from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables / .env file.
    Pydantic automatically reads matching env vars (case-insensitive).

    Priority order:
        1. System environment variables (Render sets these)
        2. .env file (local development)
        3. Default values defined here
    """

    # ── Telegram ─────────────────────────────────────────────────────
    TELEGRAM_BOT_TOKEN: str

    # ── Hugging Face ─────────────────────────────────────────────────
    HF_SPACE_URL: str

    # ── Server ───────────────────────────────────────────────────────
    # Render injects PORT automatically (e.g., 10000)
    # Locally, defaults to 8000
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # ── Timeouts ─────────────────────────────────────────────────────
    HTTP_TIMEOUT: int = 15  # seconds for outbound HTTP calls

    # ── Render-specific ──────────────────────────────────────────────
    # Render sets RENDER=true and RENDER_EXTERNAL_URL automatically
    RENDER: bool = False
    RENDER_EXTERNAL_URL: str = ""

    # ── Computed Properties ──────────────────────────────────────────
    @property
    def TELEGRAM_API_BASE(self) -> str:
        """Full base URL for all Telegram Bot API calls."""
        return f"https://api.telegram.org/bot{self.TELEGRAM_BOT_TOKEN}"

    @property
    def HF_PREDICT_URL(self) -> str:
        """Full URL for the Hugging Face prediction endpoint."""
        return f"{self.HF_SPACE_URL}/api/predict"

    @property
    def PUBLIC_URL(self) -> str:
        """
        The public-facing URL of this server.
        On Render: uses RENDER_EXTERNAL_URL (auto-set by Render).
        Locally: constructed from HOST:PORT.
        """
        if self.RENDER_EXTERNAL_URL:
            return self.RENDER_EXTERNAL_URL
        return f"http://{self.HOST}:{self.PORT}"

    @property
    def WEBHOOK_URL(self) -> str:
        """
        The full webhook URL to register with Telegram.
        On Render: https://your-app.onrender.com/api/telegram-webhook
        """
        return f"{self.PUBLIC_URL}/api/telegram-webhook"

    @property
    def is_render(self) -> bool:
        """Check if running on Render."""
        return self.RENDER or bool(self.RENDER_EXTERNAL_URL)

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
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