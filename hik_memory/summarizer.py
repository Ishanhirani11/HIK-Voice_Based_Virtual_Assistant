"""
HIK AI — Memory Summarizer

Compresses long conversation histories into concise summaries
to keep context windows small and RAM usage low.
Uses the local LLM to generate summaries.
"""

import asyncio
import structlog
from typing import Optional

logger = structlog.get_logger(__name__)


class Summarizer:
    """
    Compresses conversation turns into concise summaries.
    This prevents context windows from growing unbounded.
    """

    SUMMARY_PROMPT = (
        "Summarize the following conversation in 2-3 concise sentences. "
        "Focus on key facts, decisions, user preferences, and action items. "
        "Do NOT include greetings or filler.\n\n"
        "Conversation:\n{conversation}\n\n"
        "Summary:"
    )

    async def summarize_turns(
        self,
        turns: list[dict],
        model: str = "llama3.2:3b",
    ) -> str:
        """
        Summarize a list of conversation turns using the local LLM.

        Args:
            turns: List of dicts with 'role' and 'content'.
            model: Ollama model to use for summarization.

        Returns:
            Concise summary string.
        """
        if not turns:
            return ""

        # Format conversation
        conversation = "\n".join(
            f"{turn['role'].capitalize()}: {turn['content']}"
            for turn in turns
        )

        prompt = self.SUMMARY_PROMPT.format(conversation=conversation)

        try:
            import ollama as ollama_client

            response = await asyncio.to_thread(
                ollama_client.generate,
                model=model,
                prompt=prompt,
                options={
                    "temperature": 0.3,  # Low temp for factual summaries
                    "num_predict": 150,  # Keep summaries short
                },
            )

            summary = response.get("response", "").strip()
            logger.info(
                "summarizer.completed",
                input_turns=len(turns),
                summary_length=len(summary),
            )
            return summary

        except Exception as e:
            logger.error("summarizer.failed", error=str(e))
            # Fallback: take the last few turns as-is
            fallback = "; ".join(
                turn["content"][:50] for turn in turns[-3:]
            )
            return f"Recent context: {fallback}"

    @staticmethod
    def should_summarize(turn_count: int, threshold: int = 10) -> bool:
        """Check if the conversation has enough turns to warrant summarization."""
        return turn_count >= threshold
