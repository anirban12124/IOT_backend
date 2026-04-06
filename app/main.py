"""
main.py
-------
Entry point for the Smart Plant Monitor backend server.

Creates the FastAPI application, includes all route modules,
sets up logging, and defines startup/shutdown lifecycle events.

Run locally:
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

Run in production:
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1

NOTE: --workers MUST be 1 because we maintain a single WebSocket
connection to the ESP32 in memory. Multiple workers would each
have their own ConnectionManager instance, breaking the architecture.
"""

import logging
import httpx
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routes import telegram_webhook, esp32_websocket
from app.services.connection_manager import manager

# =====================================================================
#  LOGGING CONFIGURATION
# =====================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("plant-monitor")


# =====================================================================
#  LIFESPAN: Startup & Shutdown Events
# =====================================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Manages the application lifecycle.
    Code before `yield` runs on startup.
    Code after `yield` runs on shutdown.
    """
    # ── STARTUP ──────────────────────────────────────────────────────
    logger.info("=" * 60)
    logger.info("  Smart Plant Monitor — Backend Starting")
    logger.info("=" * 60)
    logger.info(f"  Telegram API Base: {settings.TELEGRAM_API_BASE[:50]}...")
    logger.info(f"  HF Space URL:      {settings.HF_SPACE_URL}")
    logger.info(f"  Listening on:      {settings.HOST}:{settings.PORT}")
    logger.info("=" * 60)

    # Optionally verify the Telegram bot token on startup
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(f"{settings.TELEGRAM_API_BASE}/getMe")
            if response.status_code == 200:
                bot_info = response.json().get("result", {})
                logger.info(
                    f"  Telegram Bot: @{bot_info.get('username', 'unknown')} ✓"
                )
            else:
                logger.warning("  Telegram Bot token verification failed!")
    except Exception as e:
        logger.warning(f"  Could not verify Telegram bot: {e}")

    logger.info("  Startup complete — waiting for connections...")
    logger.info("")

    yield  # ← Server is running, handling requests

    # ── SHUTDOWN ─────────────────────────────────────────────────────
    logger.info("")
    logger.info("Shutting down...")

    # Gracefully close ESP32 WebSocket if connected
    if manager.is_esp32_connected:
        logger.info("Closing ESP32 WebSocket connection...")
        await manager.disconnect_esp32()

    logger.info("Shutdown complete.")


# =====================================================================
#  CREATE THE FASTAPI APPLICATION
# =====================================================================
app = FastAPI(
    title="Smart Plant Monitor — Backend",
    description=(
        "Relay server that bridges Telegram, ESP32 (via WebSocket), "
        "and Hugging Face for IoT plant health monitoring."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# =====================================================================
#  MIDDLEWARE
# =====================================================================
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],      # Lock this down in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =====================================================================
#  INCLUDE ROUTE MODULES
# =====================================================================
app.include_router(
    telegram_webhook.router,
    tags=["Telegram"],
)

app.include_router(
    esp32_websocket.router,
    tags=["ESP32"],
)


# =====================================================================
#  HEALTH CHECK ENDPOINT
# =====================================================================
@app.get(
    "/health",
    summary="Health Check",
    description="Returns server status and ESP32 connection state.",
)
async def health_check():
    """
    Simple health check endpoint.
    Useful for monitoring services (UptimeRobot, Railway health checks, etc.)
    """
    return {
        "status": "ok",
        "esp32_connected": manager.is_esp32_connected,
        "pending_requests": manager.pending_count,
    }


@app.get(
    "/",
    summary="Root",
    description="Basic info about the server.",
)
async def root():
    """Root endpoint — confirms the server is running."""
    return {
        "service": "Smart Plant Monitor Backend",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health",
    }


# =====================================================================
#  UTILITY ENDPOINT: Register Telegram Webhook
# =====================================================================
@app.get(
    "/setup/register-webhook",
    summary="Register Telegram Webhook",
    description="One-time utility to register this server's URL with Telegram.",
    tags=["Setup"],
)
async def register_webhook(url: str):
    """
    Registers the Telegram webhook.

    Usage:
        GET /setup/register-webhook?url=https://your-server.com/api/telegram-webhook

    After calling this, Telegram will send all bot messages to the specified URL.
    You only need to call this ONCE (or when you change your server URL).
    """
    telegram_url = f"{settings.TELEGRAM_API_BASE}/setWebhook"
    payload = {"url": url}

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(telegram_url, json=payload)
            result = response.json()

            logger.info(f"Webhook registration result: {result}")

            return {
                "telegram_response": result,
                "webhook_url": url,
                "status": "success" if result.get("ok") else "failed",
            }

    except Exception as e:
        logger.error(f"Webhook registration error: {e}")
        return {
            "status": "error",
            "detail": str(e),
        }


@app.get(
    "/setup/webhook-info",
    summary="Get Current Webhook Info",
    description="Check what webhook URL is currently registered with Telegram.",
    tags=["Setup"],
)
async def webhook_info():
    """Returns the currently registered webhook URL from Telegram."""
    url = f"{settings.TELEGRAM_API_BASE}/getWebhookInfo"

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(url)
            return response.json()
    except Exception as e:
        return {"status": "error", "detail": str(e)}