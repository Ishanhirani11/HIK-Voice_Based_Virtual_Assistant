"""
HIK AI — OCR Engine

Extracts text from images using Tesseract OCR.
Lazy-loaded — only consumes RAM when actively in use.

Requires: pytesseract, Pillow
System dependency: tesseract (brew install tesseract)
"""

import asyncio
import structlog
from pathlib import Path
from typing import Optional

logger = structlog.get_logger(__name__)

# Availability flag
_TESSERACT_AVAILABLE: Optional[bool] = None


def _check_tesseract() -> bool:
    """Check if Tesseract OCR is installed on the system."""
    global _TESSERACT_AVAILABLE
    if _TESSERACT_AVAILABLE is not None:
        return _TESSERACT_AVAILABLE

    try:
        import subprocess
        result = subprocess.run(
            ["tesseract", "--version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        _TESSERACT_AVAILABLE = result.returncode == 0
        if _TESSERACT_AVAILABLE:
            version = result.stdout.split("\n")[0] if result.stdout else "unknown"
            logger.info("ocr.tesseract_found", version=version)
        return _TESSERACT_AVAILABLE
    except (FileNotFoundError, subprocess.TimeoutExpired):
        _TESSERACT_AVAILABLE = False
        logger.warning("ocr.tesseract_not_found")
        return False


class OCREngine:
    """
    Extracts text from screenshots and images using Tesseract.

    Usage:
        ocr = OCREngine()
        text = await ocr.extract_text("/path/to/screenshot.png")
    """

    def __init__(self) -> None:
        self._available: Optional[bool] = None

    async def is_available(self) -> bool:
        """Check if OCR dependencies are installed."""
        if self._available is not None:
            return self._available

        try:
            import pytesseract  # noqa: F401
            from PIL import Image  # noqa: F401
            self._available = await asyncio.to_thread(_check_tesseract)
        except ImportError:
            self._available = False
            logger.warning(
                "ocr.dependencies_missing",
                hint="Run: pip install pytesseract Pillow && brew install tesseract",
            )

        return self._available

    async def extract_text(self, image_path: str) -> str:
        """
        Extract text from an image file.

        Args:
            image_path: Path to the image file.

        Returns:
            Extracted text, or error message if OCR is unavailable.
        """
        if not await self.is_available():
            return "⚠️ OCR not available. Install: pip install pytesseract Pillow && brew install tesseract"

        path = Path(image_path)
        if not path.exists():
            return f"Image not found: {image_path}"

        try:
            import pytesseract
            from PIL import Image

            def _ocr():
                img = Image.open(str(path))
                text = pytesseract.image_to_string(img)
                return text.strip()

            text = await asyncio.to_thread(_ocr)
            logger.info(
                "ocr.extracted",
                image=path.name,
                chars=len(text),
            )
            return text if text else "No text found in image."

        except Exception as e:
            logger.error("ocr.error", error=str(e))
            return f"OCR error: {str(e)}"

    async def extract_structured(self, image_path: str) -> dict:
        """
        Extract text with bounding box data (for GUI understanding).

        Returns:
            Dict with 'text' and 'boxes' (list of {text, x, y, w, h}).
        """
        if not await self.is_available():
            return {"text": "", "boxes": [], "error": "OCR not available"}

        try:
            import pytesseract
            from PIL import Image

            def _ocr_data():
                img = Image.open(image_path)
                data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)

                boxes = []
                for i in range(len(data["text"])):
                    text = data["text"][i].strip()
                    if text and int(data["conf"][i]) > 30:  # Confidence threshold
                        boxes.append({
                            "text": text,
                            "x": data["left"][i],
                            "y": data["top"][i],
                            "w": data["width"][i],
                            "h": data["height"][i],
                            "confidence": int(data["conf"][i]),
                        })

                full_text = " ".join(
                    data["text"][i].strip()
                    for i in range(len(data["text"]))
                    if data["text"][i].strip()
                )
                return {"text": full_text, "boxes": boxes}

            result = await asyncio.to_thread(_ocr_data)
            logger.info(
                "ocr.structured_extracted",
                boxes=len(result["boxes"]),
                chars=len(result["text"]),
            )
            return result

        except Exception as e:
            logger.error("ocr.structured_error", error=str(e))
            return {"text": "", "boxes": [], "error": str(e)}
