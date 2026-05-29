"""
HIK AI — Vision Analyzer

High-level vision module that combines screenshot capture + OCR + LLM
to answer "What's on my screen?" style questions.

Uses the LLM to interpret OCR output and provide intelligent responses.
"""

import asyncio
import structlog
from typing import Optional

from hik_core.config import config
from hik_vision.screen_capture import ScreenCapture
from hik_vision.ocr_engine import OCREngine

logger = structlog.get_logger(__name__)


class VisionAnalyzer:
    """
    Combines screen capture, OCR, and LLM reasoning
    to understand what's on the user's screen.

    Usage:
        vision = VisionAnalyzer()
        answer = await vision.analyze_screen("What app is open?")
    """

    def __init__(self) -> None:
        self._capture = ScreenCapture()
        self._ocr = OCREngine()

    async def analyze_screen(self, question: str) -> str:
        """
        Capture the screen, OCR it, and answer the user's question.

        Args:
            question: What the user wants to know about their screen.

        Returns:
            LLM-generated answer based on screen content.
        """
        logger.info("vision.analyzing_screen", question=question[:60])

        # Step 1: Capture screenshot
        screenshot_path = await self._capture.capture_full_screen()
        if not screenshot_path:
            return "I couldn't capture your screen. You may need to grant Screen Recording permission."

        # Step 2: OCR the screenshot
        if not await self._ocr.is_available():
            return (
                "Vision is not fully set up yet. "
                "Please install: pip install pytesseract Pillow && brew install tesseract"
            )

        screen_text = await self._ocr.extract_text(screenshot_path)

        if not screen_text or screen_text == "No text found in image.":
            return "I captured your screen but couldn't read any text from it."

        # Step 3: Ask the LLM to interpret
        prompt = (
            f"The user asked: \"{question}\"\n\n"
            f"Here is the text visible on their screen:\n"
            f"---\n{screen_text[:2000]}\n---\n\n"
            f"Based on the screen content, answer the user's question concisely. "
            f"Keep your response short and suitable for voice output."
        )

        try:
            import ollama as ollama_client

            response = await asyncio.to_thread(
                ollama_client.chat,
                model=config.llm.primary_model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are HIK, analyzing what's on the user's screen based on OCR text. Be concise.",
                    },
                    {"role": "user", "content": prompt},
                ],
                options={
                    "temperature": 0.3,
                    "num_predict": 200,
                },
            )

            answer = response.get("message", {}).get("content", "").strip()
            logger.info("vision.analysis_complete", answer_length=len(answer))
            return answer if answer else "I couldn't determine what's on your screen."

        except Exception as e:
            logger.error("vision.llm_error", error=str(e))
            # Fallback: return raw OCR text
            return f"I see this text on your screen: {screen_text[:300]}"

    async def read_screen(self) -> str:
        """
        Simply capture and OCR the screen without LLM interpretation.
        Returns raw text visible on screen.
        """
        screenshot_path = await self._capture.capture_full_screen()
        if not screenshot_path:
            return "Couldn't capture screen."

        if not await self._ocr.is_available():
            return "OCR not available."

        return await self._ocr.extract_text(screenshot_path)

    async def is_available(self) -> bool:
        """Check if vision capabilities are ready."""
        return await self._ocr.is_available()
