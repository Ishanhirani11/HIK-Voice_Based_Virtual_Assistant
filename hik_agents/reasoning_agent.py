"""
HIK AI — Reasoning Agent

Connects to the local Ollama instance and streams LLM responses.
Handles system prompt injection and conversation context.
"""

import asyncio
import structlog
from typing import AsyncGenerator, Optional

from hik_core.config import config

logger = structlog.get_logger(__name__)


class ReasoningAgent:
    """
    The LLM interface for HIK. Streams responses from Ollama
    for low-latency voice output.
    """

    def __init__(self, model: Optional[str] = None) -> None:
        self._model = model or config.llm.primary_model
        self._system_prompt = config.llm.system_prompt
        self._conversation_context: list[dict] = []
        self._max_context_messages = 6  # Keep context window small for RAM

    async def think(self, user_input: str) -> AsyncGenerator[str, None]:
        """
        Send user input to Ollama and yield response tokens as they arrive.

        This is an async generator — the caller can process tokens
        one by one (e.g., feed them to StreamingBuffer).
        """
        import ollama as ollama_client

        # Build messages
        messages = [{"role": "system", "content": self._system_prompt}]

        # Add recent conversation context
        messages.extend(self._conversation_context[-self._max_context_messages:])

        # Add current user message
        messages.append({"role": "user", "content": user_input})

        logger.info(
            "reasoning.thinking",
            model=self._model,
            input=user_input[:80],
            context_messages=len(self._conversation_context),
        )

        full_response = ""

        try:
            # Stream response from Ollama
            stream = await asyncio.to_thread(
                lambda: ollama_client.chat(
                    model=self._model,
                    messages=messages,
                    stream=True,
                    options={
                        "temperature": config.llm.temperature,
                        "num_predict": config.llm.max_tokens,
                    },
                )
            )

            for chunk in stream:
                token = chunk.get("message", {}).get("content", "")
                if token:
                    full_response += token
                    yield token

        except Exception as e:
            logger.error("reasoning.error", error=str(e))
            err_str = str(e)
            if any(p in err_str.lower() for p in ["connection refused", "errno 61", "connect", "connection error"]):
                error_msg = "Ollama is not running. Please start the Ollama application on your Mac to enable offline conversations."
            elif "not found" in err_str.lower() or "404" in err_str:
                error_msg = f"The model {self._model} was not found in Ollama. Please run 'ollama run {self._model}' in a terminal to download it."
            else:
                error_msg = "I'm having trouble thinking right now. Let me try again."
            yield error_msg
            full_response = error_msg

        # Update conversation context
        self._conversation_context.append({"role": "user", "content": user_input})
        self._conversation_context.append({"role": "assistant", "content": full_response})

        # Trim context to prevent unbounded growth
        if len(self._conversation_context) > self._max_context_messages * 2:
            self._conversation_context = self._conversation_context[-self._max_context_messages:]

        logger.info(
            "reasoning.complete",
            response_length=len(full_response),
            context_size=len(self._conversation_context),
        )

    def clear_context(self) -> None:
        """Clear conversation history."""
        self._conversation_context.clear()
        logger.info("reasoning.context_cleared")

    def set_model(self, model_name: str) -> None:
        """Switch to a different model (e.g., for advanced reasoning)."""
        self._model = model_name
        logger.info("reasoning.model_switched", model=model_name)

    def get_context_summary(self) -> dict:
        """Return context state for debugging."""
        return {
            "model": self._model,
            "context_messages": len(self._conversation_context),
            "max_context": self._max_context_messages,
        }
