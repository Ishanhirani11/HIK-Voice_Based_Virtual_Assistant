"""
HIK AI — Semantic Memory

Combines vector search (FAISS) with structured storage (SQLite) to provide
context-aware memory retrieval. This is what makes HIK "remember" things.
"""

import asyncio
import structlog
from typing import Optional
from datetime import datetime, timezone

from hik_memory.vector_store import VectorStore
from hik_memory.episodic_memory import EpisodicMemory

logger = structlog.get_logger(__name__)


class SemanticMemory:
    """
    High-level memory interface that coordinates vector search
    and structured storage to provide intelligent recall.

    Usage:
        memory = SemanticMemory()
        await memory.initialize()
        await memory.remember("User prefers dark mode", category="preference")
        results = await memory.recall("What theme does the user like?")
    """

    def __init__(self) -> None:
        self._vector_store = VectorStore()
        self._episodic = EpisodicMemory()
        self._initialized = False

    async def initialize(self) -> None:
        """Initialize both memory backends."""
        await self._vector_store.initialize()
        await self._episodic.initialize()
        self._initialized = True
        logger.info("semantic_memory.initialized")

    async def remember(
        self,
        text: str,
        category: str = "general",
        metadata: Optional[dict] = None,
    ) -> None:
        """
        Store a piece of information in both vector and structured memory.

        Args:
            text: The information to remember.
            category: Type of memory (preference, fact, task, etc.)
            metadata: Additional metadata.
        """
        if not self._initialized:
            await self.initialize()

        now = datetime.now(timezone.utc).isoformat()
        meta = {
            "category": category,
            "timestamp": now,
            **(metadata or {}),
        }

        # Store in vector DB for semantic search
        await self._vector_store.add(text, meta)

        # If it's a preference, also store in structured DB
        if category == "preference":
            await self._episodic.set_preference(text, now)

        logger.info("semantic_memory.remembered", text=text[:60], category=category)

    async def recall(self, query: str, top_k: int = 3) -> list[dict]:
        """
        Recall relevant memories based on a query.

        Args:
            query: The search query.
            top_k: Number of results.

        Returns:
            List of memory dicts with 'text', 'score', 'category', etc.
        """
        if not self._initialized:
            await self.initialize()

        results = await self._vector_store.search(query, top_k=top_k)
        logger.info("semantic_memory.recalled", query=query[:60], results=len(results))
        return results

    async def save_conversation_turn(
        self,
        session_id: str,
        role: str,
        content: str,
        intent_type: Optional[str] = None,
    ) -> None:
        """Save a conversation turn to episodic memory."""
        await self._episodic.save_turn(session_id, role, content, intent_type)

    async def get_conversation_context(
        self,
        session_id: str,
        limit: int = 6,
    ) -> list[dict]:
        """Get recent conversation turns."""
        return await self._episodic.get_recent_turns(session_id, limit)

    async def save(self) -> None:
        """Persist all memory to disk."""
        await self._vector_store.save()
        logger.info("semantic_memory.saved")

    async def get_stats(self) -> dict:
        """Get memory statistics."""
        episodic_stats = await self._episodic.get_stats()
        return {
            "vector_count": self._vector_store.count,
            **episodic_stats,
        }

    @property
    def episodic(self) -> EpisodicMemory:
        """Access the episodic memory directly."""
        return self._episodic

    @property
    def vector_store(self) -> VectorStore:
        """Access the vector store directly."""
        return self._vector_store
