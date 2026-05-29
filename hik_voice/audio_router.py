"""
HIK AI — Audio Router

Manages the microphone stream, prevents echo loops (HIK hearing itself),
and coordinates the mic lock between wake-word listening and STT recording.
"""

import asyncio
import numpy as np
import sounddevice as sd
import structlog
from typing import Optional, Callable

from hik_core.config import config

logger = structlog.get_logger(__name__)


class AudioRouter:
    """
    Controls the microphone and speaker state.

    Key responsibilities:
    - Lock mic during TTS playback (echo prevention)
    - Provide audio chunks to wake word and STT systems
    - Handle barge-in (user interrupting HIK)
    """

    def __init__(self) -> None:
        self._audio_config = config.audio
        self._mic_locked = False
        self._tts_playing = False
        self._stream: Optional[sd.InputStream] = None
        self._audio_queue: asyncio.Queue[np.ndarray] = asyncio.Queue(maxsize=100)
        self._running = False
        self._noise_floor = 150.0
        self._calibration_chunks = 0

    # ─── Microphone Control ──────────────────────────────────────────────

    async def start_mic_stream(self) -> None:
        """Start capturing audio from the default microphone."""
        if self._running:
            return

        self._running = True
        loop = asyncio.get_event_loop()

        def _audio_callback(indata: np.ndarray, frames: int, time_info, status) -> None:
            """Called by sounddevice for each audio chunk."""
            if status:
                logger.warning("audio_router.stream_status", status=str(status))

            # Drop audio if mic is locked (HIK is speaking)
            if self._mic_locked:
                return

            # Continuous asymmetric noise floor tracking
            energy = np.abs(indata.astype(np.float32)).mean()
            if self._calibration_chunks < 10:
                self._calibration_chunks += 1
                if self._calibration_chunks == 1:
                    self._noise_floor = energy
                else:
                    self._noise_floor = (self._noise_floor * (self._calibration_chunks - 1) + energy) / self._calibration_chunks
            else:
                if energy < self._noise_floor:
                    self._noise_floor = 0.9 * self._noise_floor + 0.1 * energy
                else:
                    self._noise_floor = 0.999 * self._noise_floor + 0.001 * energy

            # Put audio chunk on the async queue
            try:
                loop.call_soon_threadsafe(
                    self._audio_queue.put_nowait,
                    indata.copy()
                )
            except asyncio.QueueFull:
                pass  # Drop oldest chunk silently

        chunk_samples = int(
            self._audio_config.sample_rate * self._audio_config.chunk_duration_ms / 1000
        )

        self._stream = sd.InputStream(
            samplerate=self._audio_config.sample_rate,
            channels=self._audio_config.channels,
            dtype=self._audio_config.dtype,
            blocksize=chunk_samples,
            callback=_audio_callback,
        )
        self._stream.start()
        logger.info(
            "audio_router.mic_started",
            sample_rate=self._audio_config.sample_rate,
            chunk_ms=self._audio_config.chunk_duration_ms,
        )

    async def stop_mic_stream(self) -> None:
        """Stop the microphone stream."""
        self._running = False
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        logger.info("audio_router.mic_stopped")

    async def get_audio_chunk(self) -> np.ndarray:
        """Get the next audio chunk from the microphone queue."""
        return await self._audio_queue.get()

    def drain_queue(self) -> None:
        """Clear all buffered audio (e.g., after TTS finishes)."""
        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    # ─── Lock Management ─────────────────────────────────────────────────

    def lock_mic(self) -> None:
        """
        Lock the mic — audio chunks will be dropped.
        Call this when TTS starts playing to prevent echo.
        """
        self._mic_locked = True
        self._tts_playing = True
        logger.debug("audio_router.mic_locked")

    def unlock_mic(self) -> None:
        """
        Unlock the mic — resume capturing audio.
        Call this when TTS finishes playing.
        Also drains any residual audio in the queue.
        """
        self._mic_locked = False
        self._tts_playing = False
        self.drain_queue()
        logger.debug("audio_router.mic_unlocked")

    @property
    def is_mic_locked(self) -> bool:
        return self._mic_locked

    @property
    def is_tts_playing(self) -> bool:
        return self._tts_playing

    @property
    def noise_floor(self) -> float:
        return self._noise_floor

    # ─── Continuous Audio Generator ──────────────────────────────────────

    async def audio_stream(self):
        """
        Async generator that yields audio chunks continuously.
        Use this for feeding wake word detection.
        """
        while self._running:
            try:
                chunk = await asyncio.wait_for(self.get_audio_chunk(), timeout=1.0)
                yield chunk
            except asyncio.TimeoutError:
                continue
