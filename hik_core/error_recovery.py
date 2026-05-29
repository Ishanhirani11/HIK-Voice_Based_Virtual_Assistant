"""
HIK AI — Error Recovery

Self-healing system that catches failures and attempts recovery.
Prevents HIK from crashing due to transient errors.
"""

import asyncio
import traceback
import structlog
from typing import Callable, Coroutine, Optional, Any
from functools import wraps

logger = structlog.get_logger(__name__)


class ErrorRecovery:
    """
    Central error handler with retry logic and graceful degradation.
    """

    def __init__(self, max_retries: int = 3, tts=None) -> None:
        self._max_retries = max_retries
        self._tts = tts
        self._error_counts: dict[str, int] = {}
        self._total_errors = 0

    async def execute_with_retry(
        self,
        coro: Coroutine,
        task_name: str = "task",
        max_retries: Optional[int] = None,
        fallback: Optional[Callable] = None,
    ) -> Any:
        """
        Execute a coroutine with automatic retry on failure.

        Args:
            coro: The coroutine to execute.
            task_name: Name for logging.
            max_retries: Override default max retries.
            fallback: Optional fallback function if all retries fail.

        Returns:
            Result of the coroutine, or fallback result.
        """
        retries = max_retries or self._max_retries

        for attempt in range(1, retries + 1):
            try:
                result = await coro
                # Reset error count on success
                self._error_counts.pop(task_name, None)
                return result

            except asyncio.CancelledError:
                raise  # Don't retry cancellations

            except Exception as e:
                self._total_errors += 1
                self._error_counts[task_name] = self._error_counts.get(task_name, 0) + 1

                logger.warning(
                    "error_recovery.retry",
                    task=task_name,
                    attempt=attempt,
                    max_retries=retries,
                    error=str(e),
                )

                if attempt < retries:
                    # Exponential backoff: 0.5s, 1s, 2s
                    wait = 0.5 * (2 ** (attempt - 1))
                    await asyncio.sleep(wait)
                else:
                    logger.error(
                        "error_recovery.all_retries_failed",
                        task=task_name,
                        error=str(e),
                        traceback=traceback.format_exc(),
                    )

                    if fallback:
                        logger.info("error_recovery.using_fallback", task=task_name)
                        return await fallback() if asyncio.iscoroutinefunction(fallback) else fallback()

                    # Notify user if TTS available
                    if self._tts:
                        await self._tts.speak(
                            f"I encountered an error with {task_name}. Let me try something else."
                        )

                    return None

    def get_health_report(self) -> dict:
        """Return error statistics for monitoring."""
        return {
            "total_errors": self._total_errors,
            "error_counts_by_task": dict(self._error_counts),
            "most_failing": max(self._error_counts, key=self._error_counts.get)
            if self._error_counts
            else None,
        }


def resilient(task_name: str, max_retries: int = 2):
    """
    Decorator to make an async function resilient with automatic retry.

    Usage:
        @resilient("stt_transcription")
        async def transcribe(audio):
            ...
    """
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            for attempt in range(1, max_retries + 1):
                try:
                    return await func(*args, **kwargs)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logger.warning(
                        "resilient.retry",
                        task=task_name,
                        attempt=attempt,
                        error=str(e),
                    )
                    if attempt == max_retries:
                        logger.error(
                            "resilient.failed",
                            task=task_name,
                            error=str(e),
                        )
                        return None
                    await asyncio.sleep(0.5 * attempt)
        return wrapper
    return decorator
