"""
HIK AI — Production Logger

Structured JSON logging for production observability.
Writes human-readable logs to console and machine-parseable JSON to file.
"""

import sys
import structlog
from pathlib import Path
from datetime import datetime

from hik_core.config import LOGS_DIR


def setup_logging(debug: bool = False, log_to_file: bool = True) -> None:
    """
    Configure structured logging for HIK.

    Args:
        debug: Enable DEBUG level (verbose). Default is INFO.
        log_to_file: Also write JSON logs to file for analysis.
    """
    min_level = 10 if debug else 20  # DEBUG=10, INFO=20

    processors = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        structlog.processors.StackInfoRenderer(),
    ]

    if log_to_file:
        # Set up file logger
        log_file = LOGS_DIR / f"hik_{datetime.now().strftime('%Y%m%d')}.jsonl"
        _setup_file_logger(str(log_file))

    # Console: colored, human-readable
    processors.append(structlog.dev.ConsoleRenderer(colors=True))

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(min_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def _setup_file_logger(log_file: str) -> None:
    """Set up a file handler for JSON log lines."""
    import logging

    file_handler = logging.FileHandler(log_file, mode="a")
    file_handler.setLevel(logging.DEBUG)

    # JSON formatter
    formatter = logging.Formatter(
        '{"timestamp": "%(asctime)s", "level": "%(levelname)s", "message": "%(message)s"}'
    )
    file_handler.setFormatter(formatter)

    # Add to root logger
    root_logger = logging.getLogger()
    root_logger.addHandler(file_handler)
    root_logger.setLevel(logging.DEBUG)


class SessionLogger:
    """
    High-level session logging for tracking user interactions.
    Writes a separate interaction log for analytics.
    """

    def __init__(self) -> None:
        self._session_log_path = LOGS_DIR / f"sessions_{datetime.now().strftime('%Y%m%d')}.jsonl"
        self._interaction_count = 0

    def log_interaction(
        self,
        session_id: str,
        user_input: str,
        intent_type: str,
        response: str,
        duration_ms: int = 0,
    ) -> None:
        """Log a complete interaction cycle."""
        import json

        self._interaction_count += 1

        entry = {
            "timestamp": datetime.now().isoformat(),
            "session_id": session_id,
            "interaction_number": self._interaction_count,
            "user_input": user_input[:200],
            "intent_type": intent_type,
            "response": response[:200],
            "duration_ms": duration_ms,
        }

        try:
            with open(self._session_log_path, "a") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception:
            pass  # Logging should never crash the app

    def log_error(self, session_id: str, error: str, context: str = "") -> None:
        """Log an error event."""
        import json

        entry = {
            "timestamp": datetime.now().isoformat(),
            "session_id": session_id,
            "type": "error",
            "error": error[:500],
            "context": context[:200],
        }

        try:
            with open(self._session_log_path, "a") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception:
            pass

    @property
    def total_interactions(self) -> int:
        return self._interaction_count
