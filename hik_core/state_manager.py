"""
HIK AI — State Manager

Tracks the current state of HIK (listening, thinking, speaking, idle)
and manages session lifecycle.
"""

import asyncio
import uuid
import structlog
from enum import Enum
from datetime import datetime, timezone
from typing import Optional

logger = structlog.get_logger(__name__)


class HIKState(Enum):
    """HIK's current operational state."""
    IDLE = "idle"                     # Waiting for wake word
    LISTENING = "listening"           # Recording user speech
    THINKING = "thinking"             # LLM processing
    SPEAKING = "speaking"             # TTS playing
    EXECUTING = "executing"           # Running a tool/automation
    ERROR = "error"                   # Something went wrong
    SHUTTING_DOWN = "shutting_down"   # Graceful shutdown


class StateManager:
    """
    Manages HIK's operational state and session tracking.
    """

    def __init__(self) -> None:
        self._state = HIKState.IDLE
        self._session_id = self._new_session_id()
        self._session_start = datetime.now(timezone.utc)
        self._state_history: list[dict] = []
        self._interaction_count = 0
        self._listeners = []

    def add_listener(self, callback) -> None:
        """Register a callback for state transitions."""
        self._listeners.append(callback)

    def _new_session_id(self) -> str:
        """Generate a short session ID."""
        return f"session_{uuid.uuid4().hex[:8]}"

    @property
    def state(self) -> HIKState:
        return self._state

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def interaction_count(self) -> int:
        return self._interaction_count

    def set_state(self, new_state: HIKState) -> None:
        """Transition to a new state."""
        old_state = self._state
        self._state = new_state

        self._state_history.append({
            "from": old_state.value,
            "to": new_state.value,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

        # Keep history bounded
        if len(self._state_history) > 200:
            self._state_history = self._state_history[-100:]

        logger.debug("state.transition", old=old_state.value, new=new_state.value)
        
        for listener in self._listeners:
            try:
                listener(new_state.value)
            except Exception as e:
                logger.error("state.listener_error", error=str(e))

    def increment_interaction(self) -> None:
        """Count a completed interaction cycle."""
        self._interaction_count += 1

    def new_session(self) -> str:
        """Start a new session (e.g., after long idle)."""
        self._session_id = self._new_session_id()
        self._session_start = datetime.now(timezone.utc)
        self._interaction_count = 0
        logger.info("state.new_session", session_id=self._session_id)
        return self._session_id

    def get_status(self) -> dict:
        """Full state snapshot for debugging."""
        return {
            "state": self._state.value,
            "session_id": self._session_id,
            "session_start": self._session_start.isoformat(),
            "interactions": self._interaction_count,
            "recent_transitions": self._state_history[-5:],
        }
