"""
telegram_webhook.py
-------------------
Handles incoming webhook POST requests from Telegram's servers.

Endpoint: POST /api/telegram-webhook

This is the URL you register with Telegram via:
  https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://your-server.com/api/telegram-webhook

Telegram sends ALL messages to this endpoint. We inspect the text
and route accordingly:

  /data      → Tell ESP32 to read sensors and send directly to Telegram
  /analysis  → Send "please wait", tell ESP32 to gather data for AI pipeline
  /start     → Welcome message
  (anything) → Help message

CRITICAL: Always return 200 OK to Telegram, even if something fails
internally. If you return 4xx/5xx, Telegram will retry the webhook
repeatedly and flood your server.
"""

import logging
from fastapi import APIRouter, Request, BackgroundTasks
from app.models.schemas import TelegramUpdate, WebhookResponse
from app.services.connection_manager import manager
from app.services.telegram_service import send_message
from app.services.huggingface_service import fire_to_hf

logger = logging.getLogger("plant-monitor.webhook")

router = APIRouter()


# =====================================================================
#  BACKGROUND TASK: Handle /analysis pipeline
#  This runs after the 200 OK is returned to Telegram.
#  It orchestrates: ESP32 command → wait for data → fire to HF
# =====================================================================
async def handle_analysis_pipeline(chat_id: str):
    """
    Background task that manages the full /analysis flow:
      1. Send GATHER_DATA command to ESP32
      2. Wait for ESP32 to respond with sensor data
      3. Fire sensor data + chat_id to Hugging Face
      4. Handle errors at each step
    """
    try:
        # ── Step 1: Check ESP32 is connected ─────────────────────────
        if not manager.is_esp32_connected:
            await send_message(
                chat_id,
                "⚠️ *ESP32 Offline*\n\n"
                "The plant monitor hardware is not connected. "
                "Please check that it's powered on and connected to WiFi."
            )
            return

        # ── Step 2: Set up pending request and send command ──────────
        await manager.set_pending_request(chat_id)
        sent = await manager.send_to_esp32("COMMAND:GATHER_DATA")

        if not sent:
            await send_message(
                chat_id,
                "⚠️ *Communication Error*\n\n"
                "Failed to reach the plant monitor. Please try again."
            )
            return

        # ── Step 3: Wait for ESP32 to send data back ────────────────
        sensor_data = await manager.wait_for_sensor_data(timeout=10.0)

        if sensor_data is None:
            # Clean up the pending request
            await manager.get_and_clear_pending()
            await send_message(
                chat_id,
                "⏱ *Timeout*\n\n"
                "The plant monitor didn't respond in time. "
                "It may be busy or experiencing connectivity issues.\n\n"
                "Please try /analysis again."
            )
            return

        # ── Step 4: Fire to Hugging Face ─────────────────────────────
        logger.info(f"Sensor data received, firing to HF for chat {chat_id}")
        logger.info(f"Sensor data: {sensor_data}")

        hf_success = await fire_to_hf(chat_id, sensor_data)

        if not hf_success:
            await send_message(
                chat_id,
                "⚠️ *AI Service Unavailable*\n\n"
                "Sensor data was collected successfully, but the AI "
                "analysis service is not responding.\n\n"
                "📊 *Raw Data:*\n"
                f"🌡 Temperature: {sensor_data.get('temperature', 'N/A')}°C\n"
                f"💧 Humidity: {sensor_data.get('humidity', 'N/A')}%\n"
                f"🪴 Soil Moisture: {sensor_data.get('soil_moisture', 'N/A')}%\n\n"
                "Please try /analysis again later."
            )
            return

        # Clean up
        await manager.get_and_clear_pending()
        logger.info(f"Analysis pipeline complete for chat {chat_id} — handed off to HF")

    except Exception as e:
        logger.error(f"Analysis pipeline error: {e}", exc_info=True)
        try:
            await send_message(
                chat_id,
                "❌ *Unexpected Error*\n\n"
                f"Something went wrong: `{str(e)}`\n\n"
                "Please try /analysis again."
            )
        except Exception:
            pass  # Last resort — don't crash the background task


# =====================================================================
#  BACKGROUND TASK: Handle /data pipeline
# =====================================================================
async def handle_data_request(chat_id: str):
    """
    Background task for the /data command.
    Sends COMMAND:SEND_DATA:<chat_id> to ESP32.
    ESP32 handles reading sensors and sending to Telegram directly.
    """
    try:
        if not manager.is_esp32_connected:
            await send_message(
                chat_id,
                "⚠️ *ESP32 Offline*\n\n"
                "The plant monitor hardware is not connected. "
                "Please check that it's powered on and connected to WiFi."
            )
            return

        command = f"COMMAND:SEND_DATA:{chat_id}"
        sent = await manager.send_to_esp32(command)

        if not sent:
            await send_message(
                chat_id,
                "⚠️ *Communication Error*\n\n"
                "Failed to reach the plant monitor. Please try again."
            )

    except Exception as e:
        logger.error(f"Data request error: {e}", exc_info=True)
        try:
            await send_message(
                chat_id,
                "❌ *Error*\n\n"
                f"Something went wrong: `{str(e)}`"
            )
        except Exception:
            pass


# =====================================================================
#  THE WEBHOOK ENDPOINT
# =====================================================================
@router.post(
    "/api/telegram-webhook",
    response_model=WebhookResponse,
    summary="Telegram Webhook Receiver",
    description="Receives all messages from Telegram and routes them.",
)
async def telegram_webhook(request: Request, background_tasks: BackgroundTasks):
    """
    Main entry point for all Telegram messages.

    ALWAYS returns 200 OK — never return errors to Telegram
    or it will retry and flood the server.
    """
    try:
        # ── Parse the raw JSON ───────────────────────────────────────
        raw_body = await request.json()
        logger.info(f"Webhook received: {raw_body}")

        # Validate with Pydantic
        update = TelegramUpdate(**raw_body)

        # ── Check if this is a message with text ─────────────────────
        if update.message is None or update.message.text is None:
            logger.info("Received non-text update, ignoring")
            return WebhookResponse(status="ok")

        chat_id = str(update.message.chat.id)
        text = update.message.text.strip().lower()

        logger.info(f"Chat {chat_id} sent: '{text}'")

        # ── ROUTE: /start ────────────────────────────────────────────
        if text == "/start":
            await send_message(
                chat_id,
                "🌱 *Welcome to Plant Monitor Bot!*\n\n"
                "I help you keep your plants happy and healthy.\n\n"
                "📋 *Available Commands:*\n"
                "/data — Get live sensor readings\n"
                "/analysis — Run AI-powered plant health analysis\n\n"
                f"{'🟢 ESP32 is online' if manager.is_esp32_connected else '🔴 ESP32 is offline'}"
            )

        # ── ROUTE: /data ─────────────────────────────────────────────
        elif text == "/data":
            logger.info(f"Processing /data for chat {chat_id}")
            # Run in background so we return 200 immediately
            background_tasks.add_task(handle_data_request, chat_id)

        # ── ROUTE: /analysis ─────────────────────────────────────────
        elif text == "/analysis":
            logger.info(f"Processing /analysis for chat {chat_id}")

            # Send the "buying time" message immediately
            await send_message(
                chat_id,
                "🔬 *Gathering data and waking up the AI, please wait...*"
            )

            # Run the heavy pipeline in the background
            background_tasks.add_task(handle_analysis_pipeline, chat_id)

        # ── ROUTE: Unknown command ───────────────────────────────────
        else:
            await send_message(
                chat_id,
                "🤖 I don't understand that command.\n\n"
                "📋 *Available Commands:*\n"
                "/data — Get live sensor readings\n"
                "/analysis — Run AI-powered plant health analysis"
            )

    except Exception as e:
        # Log the error but STILL return 200 to Telegram
        logger.error(f"Webhook processing error: {e}", exc_info=True)

    # ALWAYS return 200 OK to Telegram
    return WebhookResponse(status="ok")