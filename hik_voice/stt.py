"""
HIK AI — Speech-to-Text (STT)

Uses Faster-Whisper (CTranslate2 backend) for fast, offline transcription.
The model is lazy-loaded and can be unloaded to free RAM.
"""

import asyncio
import numpy as np
import structlog
from typing import Optional

from hik_core.config import config

logger = structlog.get_logger(__name__)

# Lazy-loaded model
_whisper_model = None


def _get_model():
    """Lazy-load the Faster-Whisper model, prioritizing local cache first."""
    global _whisper_model
    if _whisper_model is None:
        from faster_whisper import WhisperModel
        try:
            logger.info("stt.loading_model_local", model=config.stt.model_size)
            _whisper_model = WhisperModel(
                config.stt.model_size,
                device=config.stt.device,
                compute_type=config.stt.compute_type,
                local_files_only=True
            )
        except Exception as e:
            logger.info("stt.local_model_missing_or_failed", error=str(e))
            _whisper_model = WhisperModel(
                config.stt.model_size,
                device=config.stt.device,
                compute_type=config.stt.compute_type,
            )
        logger.info(
            "stt.model_loaded",
            model=config.stt.model_size,
            device=config.stt.device,
            compute_type=config.stt.compute_type,
        )
    return _whisper_model


def unload_model() -> None:
    """Unload the Whisper model to free RAM."""
    global _whisper_model
    if _whisper_model is not None:
        del _whisper_model
        _whisper_model = None
        logger.info("stt.model_unloaded")


class SpeechToText:
    """
    Records audio from the AudioRouter until silence is detected,
    then transcribes the complete utterance using Faster-Whisper.
    """

    def __init__(self) -> None:
        self._stt_config = config.stt
        self._audio_config = config.audio

    async def record_and_transcribe(self, audio_router) -> Optional[str]:
        """
        Record audio until silence is detected, then transcribe.

        Two-phase approach:
        Phase 1 (Grace Period): Wait up to `no_speech_timeout_seconds` for the
                user to START speaking. This prevents premature sleep when the
                user is still thinking of what to say next.
        Phase 2 (Recording):   Once speech is detected, record until sustained
                silence indicates the user has finished their sentence.

        Args:
            audio_router: AudioRouter instance to get audio chunks from.

        Returns:
            Transcribed text string, or None if nothing was captured.
        """
        logger.info("stt.recording_started")
        audio_chunks: list[np.ndarray] = []
        silence_count = 0
        max_silence_chunks = int(
            self._stt_config.vad_min_silence_duration_ms
            / self._audio_config.chunk_duration_ms
        )
        max_total_chunks = int(
            self._audio_config.max_recording_seconds
            * 1000
            / self._audio_config.chunk_duration_ms
        )

        # Grace period: how long to wait for the user to start speaking
        # before giving up (in chunks). Default: 8 seconds.
        no_speech_timeout_seconds = 8
        no_speech_timeout_chunks = int(
            no_speech_timeout_seconds * 1000 / self._audio_config.chunk_duration_ms
        )

        chunk_count = 0
        speech_started = False
        # Use pre-calibrated continuous noise floor from audio_router
        noise_floor = getattr(audio_router, "noise_floor", 150.0)
        silence_threshold = max(350.0, min(1200.0, noise_floor * 1.6))
        logger.info(
            "stt.vad_threshold",
            noise_floor=round(float(noise_floor), 2),
            threshold=round(float(silence_threshold), 2),
        )

        async for chunk in audio_router.audio_stream():
            audio_chunks.append(chunk)
            chunk_count += 1

            # Simple energy-based VAD
            energy = np.abs(chunk.astype(np.float32)).mean()

            if energy < silence_threshold:
                if speech_started:
                    silence_count += 1
            else:
                speech_started = True
                silence_count = 0

            # Phase 2: Stop if we have enough silence AFTER speech was detected
            if speech_started and silence_count >= max_silence_chunks:
                break

            # Phase 1: If no speech detected yet and grace period is over, give up
            if not speech_started and chunk_count >= no_speech_timeout_chunks:
                logger.info("stt.no_speech_in_grace_period", timeout_seconds=no_speech_timeout_seconds)
                return None

            # Safety cap
            if chunk_count >= max_total_chunks:
                logger.warning("stt.max_duration_reached")
                break

        if not audio_chunks:
            logger.warning("stt.no_audio_captured")
            return None

        # If we never detected speech, don't bother transcribing
        if not speech_started:
            logger.info("stt.no_speech_detected")
            return None

        # Concatenate all chunks into a single audio buffer
        audio_data = np.concatenate(audio_chunks)

        # Flatten to mono if needed
        if audio_data.ndim > 1:
            audio_data = audio_data[:, 0]

        # Convert to float32 normalized [-1, 1] for Faster-Whisper
        audio_float = audio_data.astype(np.float32) / 32768.0

        logger.info("stt.transcribing", duration_seconds=round(len(audio_float) / self._audio_config.sample_rate, 2))

        # Run transcription in a thread to avoid blocking the event loop
        text = await asyncio.to_thread(self._transcribe, audio_float)
        return text

    def _transcribe(self, audio: np.ndarray) -> Optional[str]:
        """Run Faster-Whisper inference (blocking, runs in thread)."""
        model = _get_model()

        segments, info = model.transcribe(
            audio,
            beam_size=self._stt_config.beam_size,
            language=self._stt_config.language,
            vad_filter=self._stt_config.vad_filter,
        )

        # Collect all segment texts
        full_text = " ".join(segment.text.strip() for segment in segments)

        if full_text.strip():
            logger.info("stt.result", text=full_text[:100])
            return full_text.strip()
        else:
            logger.info("stt.empty_result")
            return None
