"""
analysis_callback.py
--------------------
Receives the final AI analysis text from the Hugging Face Space
and delivers it to Telegram.

This exists because HF Docker Spaces cannot resolve api.telegram.org
(DNS limitation). So HF sends the result HERE, and WE deliver it.

Endpoint: POST /api/deliver-analysis

Who calls it: Hugging Face Space (after ML + OpenAI processing)
"""

import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.services.telegram_service import send_message

logger = logging.getLogger("plant-monitor.analysis-callback")

router = APIRouter()


class AnalysisResult(BaseModel):
    """Payload from HF Space containing the final analysis."""
    chat_id: str = Field(..., description="Telegram chat ID")
    text: str = Field(..., description="Formatted analysis text")
    parse_mode: str = Field(
        default="Markdown",
        description="Telegram parse mode"
    )


class CallbackResponse(BaseModel):
    status: str
    delivered: bool


@router.post(
    "/api/deliver-analysis",
    response_model=CallbackResponse,
    summary="Deliver AI Analysis to Telegram",
    description="Called by HF Space to deliver the final analysis message.",
    tags=["HuggingFace Callback"],
)
async def deliver_analysis(result: AnalysisResult):
    """
    Receives analysis text from HF Space and sends it to Telegram.

    Flow:
        HF Space (ML + OpenAI done) → POST here → we send to Telegram
    """
    logger.info(
        f"Received analysis callback for chat {result.chat_id} "
        f"({len(result.text)} chars)"
    )

    try:
        success = await send_message(
            chat_id=result.chat_id,
            text=result.text,
            parse_mode=result.parse_mode,
        )

        if success:
            logger.info(f"✓ Analysis delivered to chat {result.chat_id}")
        else:
            logger.error(
                f"✗ Failed to deliver analysis to chat {result.chat_id}"
            )

            # Try plain text fallback
            clean_text = result.text.replace("*", "").replace("_", "").replace("`", "")
            success = await send_message(
                chat_id=result.chat_id,
                text=clean_text,
            )

            if success:
                logger.info("✓ Plain-text fallback delivered")

        return CallbackResponse(status="ok", delivered=success)

    except Exception as e:
        logger.error(f"Delivery error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))