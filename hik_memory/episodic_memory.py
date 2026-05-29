"""
HIK AI — Episodic Memory (SQLite)

Structured storage for conversations, user preferences, and task history.
Uses SQLite for zero-dependency, offline-capable persistence.
"""

import asyncio
import sqlite3
import json
import structlog
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from contextlib import contextmanager

from hik_core.config import DATA_DIR

logger = structlog.get_logger(__name__)

_DB_PATH = DATA_DIR / "hik_memory.db"


class EpisodicMemory:
    """
    SQLite-backed memory for structured data:
    - Conversation turns (episodic memory)
    - User preferences (semantic memory)
    - Task history (task memory)
    - Short-term context (working memory)
    """

    def __init__(self) -> None:
        self._db_path = _DB_PATH
        self._initialized = False

    async def initialize(self) -> None:
        """Create tables if they don't exist."""
        await asyncio.to_thread(self._create_tables)
        self._initialized = True
        logger.info("episodic_memory.initialized", db=str(self._db_path))

    def _create_tables(self) -> None:
        """Create the schema."""
        with self._get_conn() as conn:
            conn.executescript("""
                -- Conversation history (episodic memory)
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,           -- 'user' or 'assistant'
                    content TEXT NOT NULL,
                    intent_type TEXT,
                    timestamp TEXT NOT NULL
                );

                -- User preferences (semantic memory)
                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                -- Task history
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    description TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    result TEXT,
                    created_at TEXT NOT NULL,
                    completed_at TEXT
                );

                -- Conversation summaries (compressed episodic memory)
                CREATE TABLE IF NOT EXISTS summaries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    turn_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );

                -- Create indices for fast lookups
                CREATE INDEX IF NOT EXISTS idx_conv_session
                    ON conversations(session_id);
                CREATE INDEX IF NOT EXISTS idx_conv_timestamp
                    ON conversations(timestamp);
                CREATE INDEX IF NOT EXISTS idx_tasks_status
                    ON tasks(status);
            """)

    @contextmanager
    def _get_conn(self):
        """Thread-safe SQLite connection context manager."""
        conn = sqlite3.connect(str(self._db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ─── Conversation Memory ────────────────────────────────────────────

    async def save_turn(
        self,
        session_id: str,
        role: str,
        content: str,
        intent_type: Optional[str] = None,
    ) -> None:
        """Save a conversation turn."""
        now = datetime.now(timezone.utc).isoformat()

        def _insert():
            with self._get_conn() as conn:
                conn.execute(
                    "INSERT INTO conversations (session_id, role, content, intent_type, timestamp) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (session_id, role, content, intent_type, now),
                )

        await asyncio.to_thread(_insert)
        logger.debug("episodic_memory.turn_saved", role=role, content=content[:40])

    async def get_recent_turns(self, session_id: str, limit: int = 10) -> list[dict]:
        """Get recent conversation turns for a session."""
        def _query():
            with self._get_conn() as conn:
                rows = conn.execute(
                    "SELECT role, content, intent_type, timestamp FROM conversations "
                    "WHERE session_id = ? ORDER BY timestamp DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
                return [dict(row) for row in reversed(rows)]

        return await asyncio.to_thread(_query)

    # ─── User Preferences ───────────────────────────────────────────────

    async def set_preference(self, key: str, value: str) -> None:
        """Set or update a user preference."""
        now = datetime.now(timezone.utc).isoformat()

        def _upsert():
            with self._get_conn() as conn:
                conn.execute(
                    "INSERT INTO preferences (key, value, updated_at) "
                    "VALUES (?, ?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                    (key, value, now),
                )

        await asyncio.to_thread(_upsert)
        logger.debug("episodic_memory.preference_set", key=key)

    async def get_preference(self, key: str) -> Optional[str]:
        """Get a user preference value."""
        def _query():
            with self._get_conn() as conn:
                row = conn.execute(
                    "SELECT value FROM preferences WHERE key = ?", (key,)
                ).fetchone()
                return row["value"] if row else None

        return await asyncio.to_thread(_query)

    async def get_all_preferences(self) -> dict:
        """Get all user preferences as a dict."""
        def _query():
            with self._get_conn() as conn:
                rows = conn.execute("SELECT key, value FROM preferences").fetchall()
                return {row["key"]: row["value"] for row in rows}

        return await asyncio.to_thread(_query)

    # ─── Task History ────────────────────────────────────────────────────

    async def log_task(self, description: str) -> int:
        """Log a new task and return its ID."""
        now = datetime.now(timezone.utc).isoformat()

        def _insert():
            with self._get_conn() as conn:
                cursor = conn.execute(
                    "INSERT INTO tasks (description, status, created_at) VALUES (?, 'pending', ?)",
                    (description, now),
                )
                return cursor.lastrowid

        task_id = await asyncio.to_thread(_insert)
        logger.debug("episodic_memory.task_logged", id=task_id, desc=description[:40])
        return task_id

    async def complete_task(self, task_id: int, result: str) -> None:
        """Mark a task as completed."""
        now = datetime.now(timezone.utc).isoformat()

        def _update():
            with self._get_conn() as conn:
                conn.execute(
                    "UPDATE tasks SET status='completed', result=?, completed_at=? WHERE id=?",
                    (result, now, task_id),
                )

        await asyncio.to_thread(_update)

    async def get_recent_tasks(self, limit: int = 10) -> list[dict]:
        """Get recent tasks."""
        def _query():
            with self._get_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
                return [dict(row) for row in rows]

        return await asyncio.to_thread(_query)

    # ─── Conversation Summaries ──────────────────────────────────────────

    async def save_summary(self, session_id: str, summary: str, turn_count: int) -> None:
        """Save a compressed session summary."""
        now = datetime.now(timezone.utc).isoformat()

        def _insert():
            with self._get_conn() as conn:
                conn.execute(
                    "INSERT INTO summaries (session_id, summary, turn_count, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (session_id, summary, turn_count, now),
                )

        await asyncio.to_thread(_insert)

    async def get_latest_summary(self, session_id: str) -> Optional[str]:
        """Get the most recent summary for a session."""
        def _query():
            with self._get_conn() as conn:
                row = conn.execute(
                    "SELECT summary FROM summaries WHERE session_id = ? "
                    "ORDER BY created_at DESC LIMIT 1",
                    (session_id,),
                ).fetchone()
                return row["summary"] if row else None

        return await asyncio.to_thread(_query)

    # ─── Stats ───────────────────────────────────────────────────────────

    async def get_stats(self) -> dict:
        """Get memory statistics."""
        def _query():
            with self._get_conn() as conn:
                conv_count = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
                pref_count = conn.execute("SELECT COUNT(*) FROM preferences").fetchone()[0]
                task_count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
                return {
                    "conversations": conv_count,
                    "preferences": pref_count,
                    "tasks": task_count,
                }

        return await asyncio.to_thread(_query)
