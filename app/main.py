"""
main.py
-------
Entry point for the Smart Plant Monitor backend server.

RENDER DEPLOYMENT:
    - Render injects PORT env var (e.g., 10000)
    - Render provides HTTPS via *.onrender.com
    - Render sets RENDER=true and RENDER_EXTERNAL_URL automatically
    - Free tier spins down after 15 min — use Starter (\$7/mo) for WebSockets

Run locally:
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

On Render:
    Dockerfile CMD handles this automatically using $PORT

NOTE: --workers MUST be 1 because the WebSocket state (ConnectionManager)
is stored in memory. Multiple workers would each have their own instance.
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
    logger.info(f"  Telegram API: {settings.TELEGRAM_API_BASE[:50]}...")
    logger.info(f"  HF Space:     {settings.HF_SPACE_URL}")
    logger.info(f"  Port:         {settings.PORT}")

    # ── Render-specific startup info ─────────────────────────────────
    if settings.is_render:
        logger.info(f"  Platform:     Render")
        logger.info(f"  Public URL:   {settings.PUBLIC_URL}")
        logger.info(f"  Webhook URL:  {settings.WEBHOOK_URL}")
    else:
        logger.info(f"  Platform:     Local / Other")

    logger.info("=" * 60)

    # ── Verify Telegram bot token ────────────────────────────────────
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(f"{settings.TELEGRAM_API_BASE}/getMe")
            if response.status_code == 200:
                bot_info = response.json().get("result", {})
                bot_username = bot_info.get("username", "unknown")
                logger.info(f"  Telegram Bot: @{bot_username} ✓")
            else:
                logger.warning("  Telegram Bot token verification failed!")
    except Exception as e:
        logger.warning(f"  Could not verify Telegram bot: {e}")

    # ── Auto-register Telegram webhook on Render ─────────────────────
    if settings.is_render and settings.RENDER_EXTERNAL_URL:
        try:
            webhook_url = settings.WEBHOOK_URL
            logger.info(f"  Auto-registering webhook: {webhook_url}")

            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(
                    f"{settings.TELEGRAM_API_BASE}/setWebhook",
                    json={"url": webhook_url},
                )
                result = response.json()
                if result.get("ok"):
                    logger.info("  ✓ Telegram webhook registered automatically")
                else:
                    logger.warning(
                        f"  Webhook registration failed: {result.get('description')}"
                    )
        except Exception as e:
            logger.warning(f"  Auto webhook registration failed: {e}")

    logger.info("  Startup complete — waiting for connections...")
    logger.info("")

    yield  # ← Server is running

    # ── SHUTDOWN ─────────────────────────────────────────────────────
    logger.info("")
    logger.info("Shutting down...")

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
        "and Hugging Face for IoT plant health monitoring. "
        "Deployed on Render."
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
#  Render pings this to verify the service is alive.
#  Configure in render.yaml: healthCheckPath: /health
# =====================================================================
@app.get(
    "/health",
    summary="Health Check",
    description="Returns server status. Used by Render's health checks.",
)
async def health_check():
    """
    Health check endpoint.
    Render pings this periodically to ensure the service is running.
    Also useful for UptimeRobot, Freshping, etc.
    """
    return {
        "status": "ok",
        "esp32_connected": manager.is_esp32_connected,
        "pending_requests": manager.pending_count,
        "platform": "render" if settings.is_render else "local",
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
        "platform": "render" if settings.is_render else "local",
        "docs": "/docs",
        "health": "/health",
        "esp32_connected": manager.is_esp32_connected,
    }


# =====================================================================
#  UTILITY: Register Telegram Webhook (Manual)
# =====================================================================
@app.get(
    "/setup/register-webhook",
    summary="Register Telegram Webhook",
    description=(
        "Manually register this server's URL with Telegram. "
        "On Render, this happens automatically on startup."
    ),
    tags=["Setup"],
)
async def register_webhook(url: str = None):
    """
    Registers the Telegram webhook.

    Usage (manual):
        GET /setup/register-webhook?url=https://your-app.onrender.com/api/telegram-webhook

    Usage (auto — uses Render's URL):
        GET /setup/register-webhook
        (Only works when deployed on Render)
    """
    # If no URL provided, try to use Render's auto-detected URL
    if url is None:
        if settings.is_render and settings.RENDER_EXTERNAL_URL:
            url = settings.WEBHOOK_URL
        else:
            return {
                "status": "error",
                "detail": (
                    "No URL provided. Pass ?url=https://your-domain/api/telegram-webhook "
                    "or deploy on Render for auto-detection."
                ),
            }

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
        return {"status": "error", "detail": str(e)}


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