"""
telegram_webhook.py — UPDATED: Extracts plant name from /analysis command

Examples:
  "/analysis"           → plant_name = None
  "/analysis cactus"    → plant_name = "cactus"
  "/analysis Snake Plant" → plant_name = "Snake Plant"
  "/analysis  "         → plant_name = None (whitespace only)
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
#  HELPER: Extract plant name from message text
# =====================================================================
def extract_plant_name(text: str) -> str | None:
    """
    Extract the plant name from an /analysis command.

    Args:
        text: Full message text, e.g. "/analysis cactus"

    Returns:
        Plant name string or None if not provided.

    Examples:
        "/analysis"              → None
        "/analysis cactus"       → "cactus"
        "/analysis Snake Plant"  → "Snake Plant"
        "/analysis   "           → None
        "/analysis@botname rose" → "rose"
    """
    if not text:
        return None

    # Remove the /analysis command (handle @botname suffix too)
    # e.g., "/analysis@PlantMonitorBot cactus"
    parts = text.strip().split(maxsplit=1)

    # parts[0] is "/analysis" or "/analysis@botname"
    # parts[1] (if exists) is the plant name
    if len(parts) < 2:
        return None

    plant_name = parts[1].strip()

    # Return None if empty after stripping
    if not plant_name:
        return None

    # Capitalize nicely for display
    # "cactus" → "Cactus", "snake plant" → "Snake Plant"
    plant_name = plant_name.title()

    return plant_name


# =====================================================================
#  BACKGROUND TASK: Handle /analysis pipeline
# =====================================================================
async def handle_analysis_pipeline(chat_id: str, plant_name: str | None = None):
    """
    Background task for /analysis.
    Now carries optional plant_name through to HF.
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

        await manager.set_pending_request(chat_id)
        sent = await manager.send_to_esp32("COMMAND:GATHER_DATA")

        if not sent:
            await send_message(
                chat_id,
                "⚠️ *Communication Error*\n\n"
                "Failed to reach the plant monitor. Please try again."
            )
            return

        sensor_data = await manager.wait_for_sensor_data(timeout=10.0)

        if sensor_data is None:
            await manager.get_and_clear_pending()
            await send_message(
                chat_id,
                "⏱ *Timeout*\n\n"
                "The plant monitor didn't respond in time.\n\n"
                "Please try /analysis again."
            )
            return

        logger.info(f"Sensor data received, firing to HF for chat {chat_id}")
        logger.info(f"Sensor data: {sensor_data}")
        if plant_name:
            logger.info(f"Plant name: {plant_name}")

        # ── Fire to HF with plant_name ───────────────────────────────
        hf_success = await fire_to_hf(chat_id, sensor_data, plant_name)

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

        await manager.get_and_clear_pending()
        logger.info(f"Analysis pipeline complete for chat {chat_id}")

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
            pass


# =====================================================================
#  BACKGROUND TASK: Handle /data pipeline (unchanged)
# =====================================================================
async def handle_data_request(chat_id: str):
    """Send COMMAND:SEND_DATA to ESP32 for direct Telegram delivery."""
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
)
async def telegram_webhook(request: Request, background_tasks: BackgroundTasks):
    """
    Main entry point for all Telegram messages.
    Now parses plant name from /analysis commands.
    """
    try:
        raw_body = await request.json()
        logger.info(f"Webhook received: {raw_body}")

        update = TelegramUpdate(**raw_body)

        if update.message is None or update.message.text is None:
            logger.info("Received non-text update, ignoring")
            return WebhookResponse(status="ok")

        chat_id = str(update.message.chat.id)
        raw_text = update.message.text.strip()
        text_lower = raw_text.lower()

        logger.info(f"Chat {chat_id} sent: '{raw_text}'")

        # ── ROUTE: /start ────────────────────────────────────────────
        if text_lower == "/start":
            await send_message(
                chat_id,
                "🌱 *Welcome to Plant Monitor Bot!*\n\n"
                "I help you keep your plants happy and healthy.\n\n"
                "📋 *Available Commands:*\n"
                "/data — Get live sensor readings\n"
                "/analysis — Run AI plant health analysis\n"
                "/analysis cactus — Personalized analysis for your plant\n\n"
                "💡 *Tip:* Add your plant name after /analysis for "
                "species-specific care advice!\n\n"
                f"{'🟢 ESP32 is online' if manager.is_esp32_connected else '🔴 ESP32 is offline'}"
            )

        # ── ROUTE: /data ─────────────────────────────────────────────
        elif text_lower == "/data":
            logger.info(f"Processing /data for chat {chat_id}")
            background_tasks.add_task(handle_data_request, chat_id)

        # ── ROUTE: /analysis [plant_name] ────────────────────────────
        elif text_lower.startswith("/analysis"):
            # Extract optional plant name from the raw (non-lowered) text
            plant_name = extract_plant_name(raw_text)

            logger.info(
                f"Processing /analysis for chat {chat_id}"
                f"{f' (plant: {plant_name})' if plant_name else ''}"
            )

            # Send personalized "please wait" message
            if plant_name:
                await send_message(
                    chat_id,
                    f"🔬 *Analyzing your {plant_name}...*\n"
                    f"Gathering sensor data and waking up the AI, please wait..."
                )
            else:
                await send_message(
                    chat_id,
                    "🔬 *Gathering data and waking up the AI, please wait...*\n\n"
                    "💡 _Tip: Use_ `/analysis cactus` _for plant-specific advice!_"
                )

            # Run pipeline with plant_name
            background_tasks.add_task(
                handle_analysis_pipeline, chat_id, plant_name
            )

        # ── ROUTE: Unknown ───────────────────────────────────────────
        else:
            await send_message(
                chat_id,
                "🤖 I don't understand that command.\n\n"
                "📋 *Available Commands:*\n"
                "/data — Get live sensor readings\n"
                "/analysis — Run AI plant health analysis\n"
                "/analysis cactus — Personalized analysis for your plant"
            )

    except Exception as e:
        logger.error(f"Webhook processing error: {e}", exc_info=True)

    return WebhookResponse(status="ok")