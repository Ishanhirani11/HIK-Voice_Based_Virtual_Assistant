"""
HIK AI — Memory Retrieval

Unified retrieval interface that combines semantic search
with conversation context to build rich prompts for the LLM.
"""

import asyncio
import structlog
from typing import Optional

from hik_memory.semantic_memory import SemanticMemory

logger = structlog.get_logger(__name__)


class MemoryRetrieval:
    """
    Builds context-enriched prompts by combining:
    1. Recent conversation history (episodic)
    2. Relevant past memories (semantic/vector)
    3. User preferences (structured)

    This is injected into the LLM prompt to give HIK "memory".
    """

    def __init__(self, semantic_memory: SemanticMemory) -> None:
        self._memory = semantic_memory

    async def build_context(
        self,
        query: str,
        session_id: str,
        max_memories: int = 3,
        max_turns: int = 4,
    ) -> str:
        """
        Build a context string to inject into the LLM prompt.

        Args:
            query: The current user query.
            session_id: Current session ID.
            max_memories: Max number of semantic memories to include.
            max_turns: Max recent conversation turns.

        Returns:
            Formatted context string for prompt injection.
        """
        parts = []

        # 1. Retrieve user preferences
        preferences = await self._memory.episodic.get_all_preferences()
        if preferences:
            pref_text = ", ".join(f"{k}: {v}" for k, v in list(preferences.items())[:5])
            parts.append(f"[User Preferences] {pref_text}")

        # 2. Retrieve relevant memories
        memories = await self._memory.recall(query, top_k=max_memories)
        if memories:
            for mem in memories:
                if mem.get("score", 0) > 0.3:  # Only include relevant matches
                    parts.append(f"[Memory] {mem['text']}")

        # 3. Get recent conversation context
        recent_turns = await self._memory.get_conversation_context(
            session_id, limit=max_turns
        )
        if recent_turns:
            for turn in recent_turns:
                role = turn["role"].capitalize()
                content = turn["content"][:200]  # Truncate long messages
                parts.append(f"[{role}] {content}")

        context = "\n".join(parts)

        if context:
            logger.info(
                "retrieval.context_built",
                query=query[:40],
                parts=len(parts),
                chars=len(context),
            )

        return context

    async def enrich_prompt(
        self,
        system_prompt: str,
        query: str,
        session_id: str,
    ) -> str:
        """
        Enrich the system prompt with memory context.

        Returns a modified system prompt with injected context.
        """
        context = await self.build_context(query, session_id)

        if context:
            enriched = (
                f"{system_prompt}\n\n"
                f"--- Relevant Context ---\n"
                f"{context}\n"
                f"--- End Context ---"
            )
            return enriched

        return system_prompt
