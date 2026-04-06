"""
huggingface_service.py — UPDATED: Includes plant_name in HF payload
"""

import logging
import httpx
from app.config import settings

logger = logging.getLogger("plant-monitor.huggingface")


async def fire_to_hf(
    chat_id: str,
    sensor_data: dict,
    plant_name: str | None = None,
) -> bool:
    """
    Fire-and-forget: send sensor data to HF Space for analysis.
    Now includes optional plant_name for personalized results.

    Args:
        chat_id:     Telegram chat ID.
        sensor_data: Dict with temperature, humidity, soil_moisture.
        plant_name:  Optional plant name (e.g., "Cactus", "Monstera").

    Returns:
        True if HF acknowledged receipt (200 OK).
    """
    url = settings.HF_PREDICT_URL

    payload = {
        "chat_id": str(chat_id),
        "sensor_data": sensor_data,
    }

    # Only include plant_name if provided
    if plant_name:
        payload["plant_name"] = plant_name

    logger.info(f"Firing to HF: {url}")
    logger.info(f"Payload: {payload}")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(url, json=payload)

            if response.status_code == 200:
                logger.info(
                    f"HF acknowledged request for chat {chat_id}"
                    f"{f' (plant: {plant_name})' if plant_name else ''}"
                )
                return True
            else:
                logger.error(
                    f"HF returned: {response.status_code} — {response.text}"
                )
                return False

    except httpx.TimeoutException:
        logger.error("HF Space timeout — may be sleeping (cold start)")
        return False

    except httpx.ConnectError:
        logger.error(f"Cannot connect to HF Space at {url}")
        return False

    except httpx.RequestError as e:
        logger.error(f"HF request error: {e}")
        return False

    except Exception as e:
        logger.error(f"Unexpected error calling HF: {e}")
        return False