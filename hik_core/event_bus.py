"""
HIK AI — Async Event Bus

A lightweight publish/subscribe system that decouples all modules.
Any module can emit events, any module can subscribe to them.
This is the nervous system of HIK.
"""

import asyncio
import structlog
from typing import Any, Callable, Coroutine
from collections import defaultdict

logger = structlog.get_logger(__name__)


class EventBus:
    """
    Async event bus for inter-module communication.

    Usage:
        bus = EventBus()
        bus.subscribe("wake_word_detected", my_handler)
        await bus.emit("wake_word_detected", {"confidence": 0.95})
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Callable[..., Coroutine]]] = defaultdict(list)
        self._event_history: list[dict[str, Any]] = []
        self._max_history = 100

    def subscribe(self, event_name: str, handler: Callable[..., Coroutine]) -> None:
        """Register an async handler for a specific event."""
        self._subscribers[event_name].append(handler)
        logger.debug("event_bus.subscribed", event=event_name, handler=handler.__name__)

    def unsubscribe(self, event_name: str, handler: Callable[..., Coroutine]) -> None:
        """Remove a handler from an event."""
        if handler in self._subscribers[event_name]:
            self._subscribers[event_name].remove(handler)
            logger.debug("event_bus.unsubscribed", event=event_name, handler=handler.__name__)

    async def emit(self, event_name: str, data: Any = None) -> None:
        """
        Fire an event to all subscribers.
        Handlers run concurrently via asyncio.gather.
        """
        handlers = self._subscribers.get(event_name, [])
        if not handlers:
            logger.debug("event_bus.no_handlers", event=event_name)
            return

        logger.info("event_bus.emit", event=event_name, handler_count=len(handlers))

        # Record event history
        self._event_history.append({"event": event_name, "data": data})
        if len(self._event_history) > self._max_history:
            self._event_history.pop(0)

        # Fire all handlers concurrently
        tasks = [asyncio.create_task(handler(data)) for handler in handlers]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Log any handler errors
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(
                    "event_bus.handler_error",
                    event=event_name,
                    handler=handlers[i].__name__,
                    error=str(result),
                )

    def get_history(self) -> list[dict[str, Any]]:
        """Return recent event history for debugging."""
        return list(self._event_history)

    def clear(self) -> None:
        """Remove all subscribers and history."""
        self._subscribers.clear()
        self._event_history.clear()
