"""
schemas.py
----------
Pydantic models that validate every piece of data flowing through
the backend. These enforce type safety and provide automatic
documentation in the FastAPI /docs page.
"""

from pydantic import BaseModel, Field
from typing import Optional


# =====================================================================
#  SENSOR DATA — from ESP32
# =====================================================================
class SensorData(BaseModel):
    """
    The JSON structure the ESP32 sends back up the WebSocket
    after receiving COMMAND:GATHER_DATA.

    Example:
        {"temperature": 24.5, "humidity": 60.2, "soil_moisture": 45.3}
    """
    temperature: float = Field(..., description="Temperature in °C from DHT22")
    humidity: float = Field(..., description="Relative humidity % from DHT22")
    soil_moisture: float = Field(..., description="Soil moisture 0-100%")


# =====================================================================
#  TELEGRAM WEBHOOK — Incoming from Telegram servers
#  Telegram sends deeply nested JSON. We only extract what we need.
# =====================================================================
class TelegramChat(BaseModel):
    """The chat object inside a Telegram message."""
    id: int = Field(..., description="Unique chat identifier")


class TelegramMessage(BaseModel):
    """A single message object from Telegram."""
    message_id: int
    chat: TelegramChat
    text: Optional[str] = None


class TelegramUpdate(BaseModel):
    """
    Top-level object Telegram sends to our webhook.

    Telegram can send various update types (message, edited_message,
    callback_query, etc.). We only care about 'message' for now.

    Example payload from Telegram:
    {
        "update_id": 123456,
        "message": {
            "message_id": 789,
            "chat": {"id": 123456789},
            "text": "/analysis"
        }
    }
    """
    update_id: int
    message: Optional[TelegramMessage] = None


# =====================================================================
#  HUGGING FACE PAYLOAD — Outbound to HF Space
# =====================================================================
class HFPayload(BaseModel):
    """
    The JSON we fire to the Hugging Face /api/predict endpoint.
    Contains the user's chat_id (so HF can deliver the result)
    and the raw sensor data from the ESP32.
    """
    chat_id: str = Field(..., description="Telegram chat ID for result delivery")
    sensor_data: SensorData


# =====================================================================
#  GENERIC RESPONSES
# =====================================================================
class HealthResponse(BaseModel):
    """Response from the /health endpoint."""
    status: str = "ok"
    esp32_connected: bool = False
    pending_requests: int = 0


class WebhookResponse(BaseModel):
    """Response back to Telegram (always 200 OK)."""
    status: str = "ok"