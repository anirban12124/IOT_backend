"""
connection_manager.py
---------------------
Manages the persistent WebSocket connection to the ESP32 and tracks
pending analysis requests (storing the chat_id while we wait for
the ESP32 to send sensor data back).

This is the MOST CRITICAL service file. It's the bridge between
the Telegram webhook route and the ESP32 WebSocket route.

Architecture:
    - Only ONE ESP32 connection is supported at a time.
    - When /analysis is triggered, the chat_id is stored as a
      "pending request" so that when data arrives from ESP32,
      we know which user to send it to.
    - For /data, no pending request is needed because the ESP32
      delivers directly to Telegram.

Thread Safety:
    FastAPI runs on asyncio, so we use asyncio.Lock instead of
    threading.Lock.
"""

import asyncio
import logging
from typing import Optional
from fastapi import WebSocket

logger = logging.getLogger("plant-monitor.connection-manager")


class ConnectionManager:
    """
    Singleton that holds:
      1. The live ESP32 WebSocket connection
      2. A queue of pending analysis requests (chat_id + asyncio.Event)
    """

    def __init__(self):
        # ── The single ESP32 WebSocket ───────────────────────────────
        self._esp32_ws: Optional[WebSocket] = None

        # ── Pending analysis request ─────────────────────────────────
        # When /analysis is triggered, we store:
        #   { "chat_id": "123456", "event": asyncio.Event }
        # The event is set when the ESP32 sends data back.
        self._pending_chat_id: Optional[str] = None
        self._pending_event: Optional[asyncio.Event] = None
        self._pending_sensor_data: Optional[dict] = None

        # ── Lock for safe concurrent access ──────────────────────────
        self._lock = asyncio.Lock()

    # =================================================================
    #  ESP32 CONNECTION MANAGEMENT
    # =================================================================
    async def connect_esp32(self, websocket: WebSocket):
        """
        Accept and store the ESP32 WebSocket connection.
        If an old connection exists, close it first.
        """
        async with self._lock:
            # Close existing connection if any
            if self._esp32_ws is not None:
                logger.warning("Replacing existing ESP32 connection")
                try:
                    await self._esp32_ws.close()
                except Exception:
                    pass  # Old connection might already be dead

            await websocket.accept()
            self._esp32_ws = websocket
            logger.info("ESP32 connected and accepted")

    async def disconnect_esp32(self):
        """
        Called when the ESP32 WebSocket disconnects.
        Clears the stored connection reference.
        """
        async with self._lock:
            self._esp32_ws = None
            logger.warning("ESP32 disconnected")

    @property
    def is_esp32_connected(self) -> bool:
        """Check if the ESP32 is currently connected."""
        return self._esp32_ws is not None

    # =================================================================
    #  SEND COMMANDS DOWN TO ESP32
    # =================================================================
    async def send_to_esp32(self, message: str) -> bool:
        """
        Send a text message down the WebSocket to the ESP32.

        Args:
            message: The command string (e.g., "COMMAND:GATHER_DATA")

        Returns:
            True if sent successfully, False if ESP32 is not connected.
        """
        if self._esp32_ws is None:
            logger.error("Cannot send to ESP32 — not connected")
            return False

        try:
            await self._esp32_ws.send_text(message)
            logger.info(f"Sent to ESP32: {message}")
            return True
        except Exception as e:
            logger.error(f"Failed to send to ESP32: {e}")
            self._esp32_ws = None  # Mark as disconnected
            return False

    # =================================================================
    #  PENDING ANALYSIS REQUEST MANAGEMENT
    # =================================================================
    async def set_pending_request(self, chat_id: str):
        """
        Store a pending analysis request.
        Called when /analysis webhook is received.

        Args:
            chat_id: The Telegram user's chat ID waiting for analysis.
        """
        async with self._lock:
            self._pending_chat_id = chat_id
            self._pending_event = asyncio.Event()
            self._pending_sensor_data = None
            logger.info(f"Pending analysis request set for chat_id: {chat_id}")

    async def fulfill_pending_request(self, sensor_data: dict) -> Optional[str]:
        """
        Called when the ESP32 sends sensor data back.
        Stores the data and signals the waiting event.

        Args:
            sensor_data: The parsed sensor JSON from ESP32.

        Returns:
            The chat_id of the pending request, or None if no request pending.
        """
        async with self._lock:
            if self._pending_chat_id is None:
                logger.warning("Received sensor data but no pending request")
                return None

            self._pending_sensor_data = sensor_data
            chat_id = self._pending_chat_id

            # Signal that data has arrived
            if self._pending_event:
                self._pending_event.set()

            logger.info(f"Fulfilled pending request for chat_id: {chat_id}")
            return chat_id

    async def wait_for_sensor_data(self, timeout: float = 10.0) -> Optional[dict]:
        """
        Block (async) until the ESP32 sends sensor data back,
        or until timeout is reached.

        Args:
            timeout: Max seconds to wait for ESP32 response.

        Returns:
            The sensor data dict, or None if timed out.
        """
        if self._pending_event is None:
            return None

        try:
            await asyncio.wait_for(self._pending_event.wait(), timeout=timeout)
            return self._pending_sensor_data
        except asyncio.TimeoutError:
            logger.error(f"Timed out waiting for ESP32 data ({timeout}s)")
            return None

    async def get_and_clear_pending(self) -> tuple[Optional[str], Optional[dict]]:
        """
        Retrieve and clear the pending request atomically.

        Returns:
            Tuple of (chat_id, sensor_data). Both None if nothing pending.
        """
        async with self._lock:
            chat_id = self._pending_chat_id
            sensor_data = self._pending_sensor_data

            # Clear
            self._pending_chat_id = None
            self._pending_event = None
            self._pending_sensor_data = None

            return chat_id, sensor_data

    @property
    def has_pending_request(self) -> bool:
        """Check if there's a pending analysis request."""
        return self._pending_chat_id is not None

    @property
    def pending_count(self) -> int:
        """Number of pending requests (0 or 1 in this implementation)."""
        return 1 if self._pending_chat_id is not None else 0


# =====================================================================
#  GLOBAL SINGLETON
#  All routes import this same instance.
# =====================================================================
manager = ConnectionManager()