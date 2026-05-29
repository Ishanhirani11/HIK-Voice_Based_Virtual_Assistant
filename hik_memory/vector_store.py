"""
HIK AI — Vector Store (FAISS)

Lightweight vector storage for semantic memory.
Uses FAISS (CPU) + all-MiniLM-L6-v2 embeddings for fast similarity search.
Both are lazy-loaded to save RAM when not in use.
"""

import asyncio
import json
import numpy as np
import structlog
from pathlib import Path
from typing import Optional

from hik_core.config import DATA_DIR

logger = structlog.get_logger(__name__)

# Lazy-loaded globals
_faiss_index = None
_embedding_model = None
_VECTOR_DIM = 384  # all-MiniLM-L6-v2 output dimension
_STORE_PATH = DATA_DIR / "vector_store"
_INDEX_FILE = _STORE_PATH / "index.faiss"
_META_FILE = _STORE_PATH / "metadata.json"


def _get_embedding_model():
    """Lazy-load the sentence-transformers embedding model, prioritizing local cache first."""
    global _embedding_model
    if _embedding_model is None:
        import os
        os.environ["TOKENIZERS_PARALLELISM"] = "false"
        os.environ["OMP_NUM_THREADS"] = "1"
        from sentence_transformers import SentenceTransformer
        try:
            logger.info("vector_store.loading_embedding_model_local", model="all-MiniLM-L6-v2")
            _embedding_model = SentenceTransformer(
                "all-MiniLM-L6-v2",
                device="cpu",
                local_files_only=True
            )
        except Exception as e:
            logger.info("vector_store.local_embedding_missing_or_failed", error=str(e))
            _embedding_model = SentenceTransformer(
                "all-MiniLM-L6-v2",
                device="cpu",
            )
        logger.info("vector_store.embedding_model_loaded", model="all-MiniLM-L6-v2")
    return _embedding_model


def unload_embedding_model() -> None:
    """Unload the embedding model to free ~90MB RAM."""
    global _embedding_model
    if _embedding_model is not None:
        del _embedding_model
        _embedding_model = None
        logger.info("vector_store.embedding_model_unloaded")


class VectorStore:
    """
    FAISS-based vector store for semantic memory.
    Stores text chunks with embeddings for similarity retrieval.
    """

    def __init__(self) -> None:
        self._metadata: list[dict] = []  # Parallel list of metadata for each vector
        self._initialized = False
        _STORE_PATH.mkdir(parents=True, exist_ok=True)

    async def initialize(self) -> None:
        """Load or create the FAISS index."""
        global _faiss_index
        import faiss

        if _INDEX_FILE.exists() and _META_FILE.exists():
            # Load existing index
            _faiss_index = await asyncio.to_thread(
                faiss.read_index, str(_INDEX_FILE)
            )
            with open(_META_FILE, "r") as f:
                self._metadata = json.load(f)
            logger.info(
                "vector_store.loaded",
                vectors=_faiss_index.ntotal,
                metadata_count=len(self._metadata),
            )
        else:
            # Create new index (Inner Product for cosine similarity with normalized vectors)
            _faiss_index = faiss.IndexFlatIP(_VECTOR_DIM)
            self._metadata = []
            logger.info("vector_store.created_new")

        self._initialized = True

    async def add(self, text: str, metadata: Optional[dict] = None) -> None:
        """
        Add a text chunk to the vector store.

        Args:
            text: The text to embed and store.
            metadata: Optional metadata dict (source, timestamp, type, etc.)
        """
        if not self._initialized:
            await self.initialize()

        global _faiss_index

        # Generate embedding
        model = _get_embedding_model()
        embedding = model.encode([text], normalize_embeddings=True)

        # Add to FAISS
        _faiss_index.add(embedding.astype(np.float32))

        # Store metadata
        entry = {
            "text": text,
            **(metadata or {}),
        }
        self._metadata.append(entry)

        logger.debug("vector_store.added", text=text[:60], total=_faiss_index.ntotal)

    async def search(self, query: str, top_k: int = 5) -> list[dict]:
        """
        Search for the most similar text chunks.

        Args:
            query: The search query.
            top_k: Number of results to return.

        Returns:
            List of dicts with 'text', 'score', and any metadata.
        """
        if not self._initialized:
            await self.initialize()

        global _faiss_index

        if _faiss_index.ntotal == 0:
            return []

        # Generate query embedding
        model = _get_embedding_model()
        query_embedding = model.encode([query], normalize_embeddings=True)

        # Search
        k = min(top_k, _faiss_index.ntotal)
        scores, indices = _faiss_index.search(query_embedding.astype(np.float32), k)

        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < len(self._metadata) and idx >= 0:
                result = {
                    **self._metadata[idx],
                    "score": float(score),
                }
                results.append(result)

        logger.info("vector_store.search", query=query[:60], results=len(results))
        return results

    async def save(self) -> None:
        """Persist the FAISS index and metadata to disk."""
        global _faiss_index
        if _faiss_index is None:
            return

        import faiss
        await asyncio.to_thread(faiss.write_index, _faiss_index, str(_INDEX_FILE))

        with open(_META_FILE, "w") as f:
            json.dump(self._metadata, f, indent=2, default=str)

        logger.info("vector_store.saved", vectors=_faiss_index.ntotal)

    @property
    def count(self) -> int:
        """Number of vectors in the store."""
        global _faiss_index
        return _faiss_index.ntotal if _faiss_index else 0
