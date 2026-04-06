"""
telegram_service.py
-------------------
Helper functions for sending messages to the Telegram Bot API.

Used by:
  - telegram_webhook.py  → sends "please wait" and error messages
  - NOT used by ESP32 (it sends directly from hardware)
  - NOT used by HuggingFace (it sends from its own server)
"""

import logging
import httpx
from app.config import settings

logger = logging.getLogger("plant-monitor.telegram")


async def send_message(chat_id: str | int, text: str, parse_mode: str = "Markdown") -> bool:
    """
    Send a text message to a Telegram chat via the Bot API.

    Args:
        chat_id:    The unique identifier for the target chat.
        text:       The message text (supports Markdown/HTML based on parse_mode).
        parse_mode: "Markdown", "MarkdownV2", or "HTML". Default: "Markdown".

    Returns:
        True if the message was sent successfully, False otherwise.

    API Reference:
        https://core.telegram.org/bots/api#sendmessage
    """
    url = f"{settings.TELEGRAM_API_BASE}/sendMessage"

    payload = {
        "chat_id": str(chat_id),
        "text": text,
        "parse_mode": parse_mode,
    }

    try:
        async with httpx.AsyncClient(timeout=settings.HTTP_TIMEOUT) as client:
            response = await client.post(url, json=payload)

            if response.status_code == 200:
                logger.info(f"Message sent to chat {chat_id}")
                return True
            else:
                logger.error(
                    f"Telegram API error: {response.status_code} — {response.text}"
                )
                return False

    except httpx.TimeoutException:
        logger.error(f"Telegram API timeout sending to chat {chat_id}")
        return False

    except httpx.RequestError as e:
        logger.error(f"Telegram API request error: {e}")
        return False

    except Exception as e:
        logger.error(f"Unexpected error sending Telegram message: {e}")
        return False


async def send_plain_message(chat_id: str | int, text: str) -> bool:
    """
    Send a plain text message (no Markdown parsing).
    Useful when the text might contain special characters that
    break Markdown formatting.
    """
    url = f"{settings.TELEGRAM_API_BASE}/sendMessage"

    payload = {
        "chat_id": str(chat_id),
        "text": text,
    }

    try:
        async with httpx.AsyncClient(timeout=settings.HTTP_TIMEOUT) as client:
            response = await client.post(url, json=payload)
            return response.status_code == 200
    except Exception as e:
        logger.error(f"Failed to send plain message: {e}")
        return False