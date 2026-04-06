"""
esp32_websocket.py
------------------
WebSocket endpoint that maintains a persistent connection with the ESP32.

Endpoint: WS /ws/esp32

The ESP32 connects to this endpoint on boot and holds the connection
open indefinitely. This allows the backend to push commands down to
the ESP32 at any time (triggered by Telegram webhooks).

INBOUND messages from ESP32:
  1. {"type": "ESP32_HELLO", "status": "online"}  → Connection announcement
  2. {"temperature": 24.5, "humidity": 60.2, ...}  → Sensor data response

OUTBOUND commands to ESP32:
  1. "COMMAND:GATHER_DATA"          → Read sensors, send JSON back here
  2. "COMMAND:SEND_DATA:<chat_id>"  → Read sensors, send to Telegram directly
"""

import json
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.services.connection_manager import manager
from app.services.huggingface_service import fire_to_hf

logger = logging.getLogger("plant-monitor.esp32-ws")

router = APIRouter()


@router.websocket("/ws/esp32")
async def esp32_websocket_endpoint(websocket: WebSocket):
    """
    Persistent WebSocket connection for the ESP32.

    Lifecycle:
      1. ESP32 connects on boot → accepted and stored
      2. Idle: connection kept alive via ping/pong
      3. On command (from webhook): backend pushes message to ESP32
      4. On data received: backend processes and forwards to HF
      5. On disconnect: connection cleared, ESP32 will auto-reconnect
    """
    # ── Accept the connection ────────────────────────────────────────
    await manager.connect_esp32(websocket)
    logger.info("ESP32 WebSocket connection established")

    try:
        # ── Main receive loop ────────────────────────────────────────
        # This loop runs forever until the ESP32 disconnects.
        # It waits for messages from the ESP32.
        while True:
            # Wait for the next message from ESP32
            raw_message = await websocket.receive_text()
            logger.info(f"Received from ESP32: {raw_message}")

            try:
                # ── Try to parse as JSON ─────────────────────────────
                data = json.loads(raw_message)

                # ── Case 1: ESP32 Hello / handshake ──────────────────
                if isinstance(data, dict) and data.get("type") == "ESP32_HELLO":
                    logger.info(
                        f"ESP32 announced itself: status={data.get('status')}"
                    )
                    # Optionally send an acknowledgment
                    await websocket.send_text("ACK:HELLO")
                    continue

                # ── Case 2: Sensor data (response to GATHER_DATA) ───
                # Check if this looks like sensor data
                if (
                    isinstance(data, dict)
                    and "temperature" in data
                    and "humidity" in data
                    and "soil_moisture" in data
                ):
                    logger.info(f"Sensor data received: {data}")

                    # Check if there's a pending analysis request
                    if manager.has_pending_request:
                        # Fulfill the pending request
                        # This stores the data and signals the waiting
                        # background task in telegram_webhook.py
                        chat_id = await manager.fulfill_pending_request(data)

                        if chat_id:
                            logger.info(
                                f"Pending request fulfilled for chat {chat_id}"
                            )
                        else:
                            logger.warning(
                                "Sensor data received but fulfill returned None"
                            )
                    else:
                        # No pending request — this might be unsolicited data
                        # (e.g., ESP32 sending periodic updates)
                        logger.info(
                            "Sensor data received with no pending request — "
                            "ignoring (or could store for dashboard)"
                        )

                    continue

                # ── Case 3: Unknown JSON ─────────────────────────────
                logger.warning(f"Unknown JSON from ESP32: {data}")

            except json.JSONDecodeError:
                # ── Case 4: Plain text message ───────────────────────
                # ESP32 might send plain text status messages
                logger.info(f"Non-JSON text from ESP32: {raw_message}")

    except WebSocketDisconnect:
        # ── Normal disconnection ─────────────────────────────────────
        logger.warning("ESP32 WebSocket disconnected normally")
        await manager.disconnect_esp32()

    except Exception as e:
        # ── Unexpected error ─────────────────────────────────────────
        logger.error(f"ESP32 WebSocket error: {e}", exc_info=True)
        await manager.disconnect_esp32()