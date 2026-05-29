"""
HIK AI — Text-to-Speech (TTS)

Uses macOS native `say` command for zero-RAM-cost speech synthesis.
Falls back to Piper TTS on Windows.
"""

import asyncio
import platform
import subprocess
import structlog
from typing import Optional

from hik_core.config import config

logger = structlog.get_logger(__name__)


class TextToSpeech:
    """
    Cross-platform TTS wrapper.
    - macOS: Uses the native `say` command (zero additional RAM).
    - Windows: Uses Piper TTS (future implementation).
    """

    def __init__(self, audio_router=None) -> None:
        self._tts_config = config.tts
        self._audio_router = audio_router
        self._current_process: Optional[asyncio.subprocess.Process] = None
        self._is_speaking = False
        self.on_speech = None

    def set_speed(self, speed: float) -> None:
        """Update the speaking rate dynamically based on a speed factor (e.g. 1.0)."""
        rate = int(config.tts.macos_rate * speed)
        self._rate_override = rate
        logger.info("tts.speed_updated", speed=speed, rate=rate)

    async def speak(self, text: str) -> None:
        """
        Speak the given text aloud.
        Locks the mic via AudioRouter during playback to prevent echo.
        """
        if not text or not text.strip():
            return

        # Clean text for speech (remove markdown artifacts)
        clean_text = self._clean_for_speech(text)
        if not clean_text:
            return

        logger.info("tts.speaking", text=clean_text[:80])
        if self.on_speech:
            self.on_speech(clean_text)

        # Lock mic to prevent echo
        if self._audio_router:
            self._audio_router.lock_mic()

        self._is_speaking = True

        try:
            if platform.system() == "Darwin":
                await self._speak_macos(clean_text)
            elif platform.system() == "Windows":
                await self._speak_windows(clean_text)
            else:
                logger.warning("tts.unsupported_platform", platform=platform.system())
        finally:
            self._is_speaking = False
            # Unlock mic after speech finishes
            if self._audio_router:
                self._audio_router.unlock_mic()

    async def _speak_macos(self, text: str) -> None:
        """Use macOS native `say` command."""
        rate = getattr(self, "_rate_override", self._tts_config.macos_rate)
        cmd = [
            "say",
            "-v", self._tts_config.macos_voice,
            "-r", str(rate),
            text,
        ]

        self._current_process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await self._current_process.wait()
        self._current_process = None

    async def _speak_windows(self, text: str) -> None:
        """
        Windows TTS fallback.
        Uses PowerShell's built-in speech synthesizer for now.
        Piper TTS integration planned for Phase 2.
        """
        ps_script = f'''
        Add-Type -AssemblyName System.Speech
        $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
        $synth.Rate = 2
        $synth.Speak("{text.replace('"', "'")}")
        '''
        self._current_process = await asyncio.create_subprocess_exec(
            "powershell", "-Command", ps_script,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await self._current_process.wait()
        self._current_process = None

    async def stop(self) -> None:
        """Interrupt current speech (for barge-in support)."""
        if self._current_process:
            try:
                self._current_process.terminate()
                await self._current_process.wait()
            except ProcessLookupError:
                pass
            self._current_process = None
            self._is_speaking = False

            if self._audio_router:
                self._audio_router.unlock_mic()

            logger.info("tts.interrupted")

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking

    @staticmethod
    def _clean_for_speech(text: str) -> str:
        """Remove markdown and special characters that sound weird when spoken."""
        import re
        # Remove markdown formatting
        text = re.sub(r'[*_`#\[\]()]', '', text)
        # Remove URLs
        text = re.sub(r'https?://\S+', '', text)
        # Remove multiple spaces
        text = re.sub(r'\s+', ' ', text)
        return text.strip()
