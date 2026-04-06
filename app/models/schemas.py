"""
schemas.py — UPDATED: Added plant_name to HFPayload
"""

from pydantic import BaseModel, Field
from typing import Optional


class SensorData(BaseModel):
    temperature: float = Field(..., description="Temperature in °C from DHT22")
    humidity: float = Field(..., description="Relative humidity % from DHT22")
    soil_moisture: float = Field(..., description="Soil moisture 0-100%")


class TelegramChat(BaseModel):
    id: int = Field(..., description="Unique chat identifier")


class TelegramMessage(BaseModel):
    message_id: int
    chat: TelegramChat
    text: Optional[str] = None


class TelegramUpdate(BaseModel):
    update_id: int
    message: Optional[TelegramMessage] = None


class HFPayload(BaseModel):
    """
    Payload sent to Hugging Face /api/predict endpoint.
    Now includes optional plant_name for personalized analysis.
    """
    chat_id: str = Field(..., description="Telegram chat ID for result delivery")
    sensor_data: SensorData
    plant_name: Optional[str] = Field(
        default=None,
        description="Optional plant name for personalized AI analysis (e.g., 'cactus', 'monstera')"
    )


class HealthResponse(BaseModel):
    status: str = "ok"
    esp32_connected: bool = False
    pending_requests: int = 0


class WebhookResponse(BaseModel):
    status: str = "ok"