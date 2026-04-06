"""
huggingface_service.py
----------------------
Handles the "fire-and-forget" HTTP POST to the Hugging Face Space.

The backend sends the sensor data + chat_id to Hugging Face and
immediately disconnects once it gets the 200 OK acknowledgment.
It does NOT wait for the ML inference or OpenAI response.

Hugging Face handles:
  1. Running the ML model
  2. Calling OpenAI for natural language generation
  3. Delivering the final result to Telegram
"""

import logging
import httpx
from app.config import settings

logger = logging.getLogger("plant-monitor.huggingface")


async def fire_to_hf(chat_id: str, sensor_data: dict) -> bool:
    """
    Fire-and-forget: send sensor data to the Hugging Face Space
    for ML inference and AI analysis.

    The HF Space will:
      1. Run ML model on the sensor data
      2. Send the result to OpenAI for a human-readable summary
      3. Deliver the final message to the user via Telegram

    Args:
        chat_id:     Telegram chat ID (so HF knows where to send the result).
        sensor_data: Dict with temperature, humidity, soil_moisture.

    Returns:
        True if the HF Space acknowledged receipt (200 OK).
        False if the request failed.

    IMPORTANT:
        A True return does NOT mean the analysis is complete.
        It only means HF received the request and will process it
        in a background task.
    """
    url = settings.HF_PREDICT_URL

    payload = {
        "chat_id": str(chat_id),
        "sensor_data": sensor_data,
    }

    logger.info(f"Firing to HF: {url}")
    logger.info(f"Payload: {payload}")

    try:
        # Increased timeout because HF Spaces can have cold starts
        # (especially on free tier — first request after inactivity
        # can take 20-30 seconds to wake up the container)
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(url, json=payload)

            if response.status_code == 200:
                logger.info(
                    f"HF acknowledged request for chat {chat_id} — "
                    f"response: {response.json()}"
                )
                return True
            else:
                logger.error(
                    f"HF returned unexpected status: {response.status_code} — "
                    f"{response.text}"
                )
                return False

    except httpx.TimeoutException:
        logger.error(
            "HF Space timeout — the Space might be sleeping (cold start). "
            "Free-tier Spaces go to sleep after ~15 min of inactivity."
        )
        return False

    except httpx.ConnectError:
        logger.error(
            f"Cannot connect to HF Space at {url}. "
            "Check that the Space is running and the URL is correct."
        )
        return False

    except httpx.RequestError as e:
        logger.error(f"HF request error: {e}")
        return False

    except Exception as e:
        logger.error(f"Unexpected error calling HF: {e}")
        return False