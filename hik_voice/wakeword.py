"""
HIK AI — Wake Word Detection

Continuously listens for the wake phrase using OpenWakeWord.
Fires an event on the EventBus when the wake word is detected.
Runs at minimal CPU — typically ~1-3%.
"""

import asyncio
import numpy as np
import structlog
from typing import Optional

from hik_core.config import config

logger = structlog.get_logger(__name__)

# Lazy-loaded model
_oww_model = None


def _get_model():
    """Lazy-load the OpenWakeWord model to save RAM at startup."""
    global _oww_model
    if _oww_model is None:
        from openwakeword.model import Model
        import os
        import openwakeword

        # Resolve the absolute path to the local model to ensure 100% offline loading
        model_dir = os.path.join(os.path.dirname(openwakeword.__file__), "resources", "models")
        model_path = os.path.join(model_dir, "hey_jarvis_v0.1.onnx")

        if not os.path.exists(model_path):
            # Fallback to the configured model name if local file is missing
            model_path = config.wakeword.model_name
            logger.info("wakeword.local_model_missing", fallback=model_path)
        else:
            logger.info("wakeword.local_model_found", path=model_path)

        _oww_model = Model(
            wakeword_models=[model_path],
            inference_framework=config.wakeword.inference_framework,
        )
        logger.info(
            "wakeword.model_loaded",
            model=model_path,
        )
    return _oww_model


class WakeWordDetector:
    """
    Listens to audio chunks from the AudioRouter and fires
    a callback when the wake word confidence exceeds the threshold.
    """

    def __init__(self, threshold: Optional[float] = None) -> None:
        self._threshold = threshold or config.wakeword.threshold
        self._active = False

    def set_threshold(self, threshold: float) -> None:
        """Update the detection threshold dynamically."""
        self._threshold = threshold
        logger.info("wakeword.threshold_updated", threshold=self._threshold)

    async def listen(
        self,
        audio_stream,
        on_detected: callable,
    ) -> None:
        """
        Continuously process audio chunks and check for wake word.

        Args:
            audio_stream: An async generator yielding np.ndarray chunks.
            on_detected: Async callback to fire when wake word is detected.
        """
        model = _get_model()

        # Reset model state to clear residual activations from previous sessions
        model.reset()

        self._active = True
        logger.info("wakeword.listening_started", threshold=self._threshold)

        async for chunk in audio_stream:
            if not self._active:
                break

            # OpenWakeWord expects int16 mono audio
            if chunk.dtype != np.int16:
                chunk = (chunk * 32767).astype(np.int16)

            # Flatten multi-channel to mono if needed
            if chunk.ndim > 1:
                chunk = chunk[:, 0]

            # Run prediction directly — predict() is fast enough (~1ms)
            # and avoids thread pool saturation that causes audio drops
            prediction = model.predict(chunk)

            # Check all wake word scores
            for ww_name, score in prediction.items():
                # Log non-trivial scores for debugging
                if score > 0.05:
                    logger.debug(
                        "wakeword.score",
                        word=ww_name,
                        confidence=round(float(score), 3),
                        threshold=self._threshold
                    )

                if score >= self._threshold:
                    logger.info(
                        "wakeword.DETECTED",
                        word=ww_name,
                        confidence=round(float(score), 3),
                    )
                    # Reset model state to avoid double-triggers
                    model.reset()
                    await on_detected({"word": ww_name, "confidence": float(score)})
                    break

    def stop(self) -> None:
        """Stop listening for wake word."""
        self._active = False
        logger.info("wakeword.listening_stopped")

    def reset(self) -> None:
        """Reset the model state after detection."""
        model = _get_model()
        model.reset()
