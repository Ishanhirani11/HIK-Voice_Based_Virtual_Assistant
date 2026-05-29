"""
HIK AI — Streaming Buffer

Intercepts the LLM's async token stream and chunks it by sentence
boundaries. Each completed sentence is dispatched to TTS immediately
while the LLM continues generating.

This is what makes HIK feel "alive" — it starts speaking before
the full response is generated.
"""

import asyncio
import re
import structlog
from typing import AsyncGenerator, Optional

logger = structlog.get_logger(__name__)

# Sentence-ending patterns
_SENTENCE_ENDINGS = re.compile(r'[.!?]\s*')
_CLAUSE_ENDINGS = re.compile(r'[,;:]\s*')


class StreamingBuffer:
    """
    Buffers LLM tokens and yields complete sentences for TTS.

    Usage:
        buffer = StreamingBuffer(tts)
        async for token in llm_stream:
            await buffer.feed(token)
        await buffer.flush()
    """

    def __init__(self, tts, min_chunk_length: int = 20) -> None:
        """
        Args:
            tts: TextToSpeech instance.
            min_chunk_length: Minimum characters before considering a flush.
                              Prevents speaking tiny fragments.
        """
        self._tts = tts
        self._buffer = ""
        self._min_chunk_length = min_chunk_length
        self._full_response = ""
        self._sentence_queue: asyncio.Queue[str] = asyncio.Queue()
        self._speaking_task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """Start the background speaker task."""
        self._speaking_task = asyncio.create_task(self._speaker_loop())

    async def feed(self, token: str) -> None:
        """
        Feed a token from the LLM stream.
        When a sentence boundary is detected, queue it for TTS.
        """
        self._buffer += token
        self._full_response += token

        # Check for sentence boundaries
        if len(self._buffer) >= self._min_chunk_length:
            # Try to split on sentence endings first
            match = _SENTENCE_ENDINGS.search(self._buffer)
            if match:
                end_pos = match.end()
                sentence = self._buffer[:end_pos].strip()
                self._buffer = self._buffer[end_pos:]

                if sentence:
                    logger.debug("streaming_buffer.sentence_ready", text=sentence[:60])
                    await self._sentence_queue.put(sentence)
                return

            # For very long buffers, split on clause boundaries
            if len(self._buffer) > 100:
                match = _CLAUSE_ENDINGS.search(self._buffer)
                if match:
                    end_pos = match.end()
                    clause = self._buffer[:end_pos].strip()
                    self._buffer = self._buffer[end_pos:]

                    if clause:
                        logger.debug("streaming_buffer.clause_ready", text=clause[:60])
                        await self._sentence_queue.put(clause)

    async def flush(self) -> None:
        """Flush any remaining text in the buffer to TTS."""
        remaining = self._buffer.strip()
        if remaining:
            logger.debug("streaming_buffer.flushing", text=remaining[:60])
            await self._sentence_queue.put(remaining)
        self._buffer = ""

        # Signal end of stream
        await self._sentence_queue.put(None)

        # Wait for speaker to finish
        if self._speaking_task:
            await self._speaking_task

    async def _speaker_loop(self) -> None:
        """Background loop that speaks queued sentences sequentially."""
        while True:
            sentence = await self._sentence_queue.get()
            if sentence is None:
                break
            await self._tts.speak(sentence)

    def get_full_response(self) -> str:
        """Return the complete response that was streamed."""
        return self._full_response.strip()

    def reset(self) -> None:
        """Reset the buffer for the next interaction."""
        self._buffer = ""
        self._full_response = ""
