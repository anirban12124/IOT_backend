"""
main.py — UPDATED: Added analysis_callback route
"""

import logging
import httpx
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routes import telegram_webhook, esp32_websocket, analysis_callback  # ← ADDED
from app.services.connection_manager import manager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("plant-monitor")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("=" * 60)
    logger.info("  Smart Plant Monitor — Backend Starting")
    logger.info("=" * 60)
    logger.info(f"  Telegram API: {settings.TELEGRAM_API_BASE[:50]}...")
    logger.info(f"  HF Space:     {settings.HF_SPACE_URL}")
    logger.info(f"  Port:         {settings.PORT}")

    if settings.is_render:
        logger.info(f"  Platform:     Render")
        logger.info(f"  Public URL:   {settings.PUBLIC_URL}")
        logger.info(f"  Webhook URL:  {settings.WEBHOOK_URL}")
    else:
        logger.info(f"  Platform:     Local / Other")

    logger.info("=" * 60)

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

    yield

    logger.info("")
    logger.info("Shutting down...")
    if manager.is_esp32_connected:
        logger.info("Closing ESP32 WebSocket connection...")
        await manager.disconnect_esp32()
    logger.info("Shutdown complete.")


app = FastAPI(
    title="Smart Plant Monitor — Backend",
    description=(
        "Relay server that bridges Telegram, ESP32 (via WebSocket), "
        "and Hugging Face for IoT plant health monitoring."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── INCLUDE ALL ROUTES ───────────────────────────────────────────────
app.include_router(telegram_webhook.router, tags=["Telegram"])
app.include_router(esp32_websocket.router, tags=["ESP32"])
app.include_router(analysis_callback.router, tags=["HuggingFace Callback"])   # ← ADDED


@app.get("/health", summary="Health Check")
async def health_check():
    return {
        "status": "ok",
        "esp32_connected": manager.is_esp32_connected,
        "pending_requests": manager.pending_count,
        "platform": "render" if settings.is_render else "local",
    }


@app.get("/", summary="Root")
async def root():
    return {
        "service": "Smart Plant Monitor Backend",
        "version": "1.0.0",
        "platform": "render" if settings.is_render else "local",
        "docs": "/docs",
        "health": "/health",
        "esp32_connected": manager.is_esp32_connected,
    }


@app.get("/setup/register-webhook", summary="Register Telegram Webhook", tags=["Setup"])
async def register_webhook(url: str = None):
    if url is None:
        if settings.is_render and settings.RENDER_EXTERNAL_URL:
            url = settings.WEBHOOK_URL
        else:
            return {
                "status": "error",
                "detail": "No URL provided. Pass ?url=https://your-domain/api/telegram-webhook",
            }

    telegram_url = f"{settings.TELEGRAM_API_BASE}/setWebhook"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(telegram_url, json={"url": url})
            result = response.json()
            return {
                "telegram_response": result,
                "webhook_url": url,
                "status": "success" if result.get("ok") else "failed",
            }
    except Exception as e:
        return {"status": "error", "detail": str(e)}


@app.get("/setup/webhook-info", summary="Get Webhook Info", tags=["Setup"])
async def webhook_info():
    url = f"{settings.TELEGRAM_API_BASE}/getWebhookInfo"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(url)
            return response.json()
    except Exception as e:
        return {"status": "error", "detail": str(e)}