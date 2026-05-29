"""
HIK AI — Task Queue

Async task queue with priority, cancellation, and interrupt support.
Enables HIK to handle multi-step tasks and remain responsive.
"""

import asyncio
import structlog
from enum import IntEnum
from dataclasses import dataclass, field
from typing import Any, Callable, Coroutine, Optional

logger = structlog.get_logger(__name__)


class Priority(IntEnum):
    """Task priority levels."""
    CRITICAL = 0    # Wake word, interrupts
    HIGH = 1        # User commands
    NORMAL = 2      # Background tasks
    LOW = 3         # Maintenance, cleanup


@dataclass(order=True)
class Task:
    """A queued task with priority ordering."""
    priority: int
    name: str = field(compare=False)
    coro: Callable = field(compare=False, repr=False)
    args: tuple = field(default=(), compare=False, repr=False)
    kwargs: dict = field(default_factory=dict, compare=False, repr=False)
    cancellable: bool = field(default=True, compare=False)


class TaskQueue:
    """
    Priority-based async task queue.

    Features:
    - Priority ordering (critical > high > normal > low)
    - Cancellation support
    - Maximum concurrent tasks
    - Interrupt handling
    """

    def __init__(self, max_concurrent: int = 3) -> None:
        self._queue: asyncio.PriorityQueue[Task] = asyncio.PriorityQueue()
        self._running_tasks: dict[str, asyncio.Task] = {}
        self._max_concurrent = max_concurrent
        self._active = False
        self._processor_task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """Start the task processor."""
        self._active = True
        self._processor_task = asyncio.create_task(self._process_loop())
        logger.info("task_queue.started", max_concurrent=self._max_concurrent)

    async def stop(self) -> None:
        """Stop the queue and cancel all running tasks."""
        self._active = False

        # Cancel running tasks
        for name, task in self._running_tasks.items():
            task.cancel()
            logger.info("task_queue.cancelled", task=name)

        self._running_tasks.clear()

        if self._processor_task:
            self._processor_task.cancel()
            try:
                await self._processor_task
            except asyncio.CancelledError:
                pass

        logger.info("task_queue.stopped")

    async def enqueue(
        self,
        name: str,
        coro: Callable,
        priority: Priority = Priority.NORMAL,
        *args,
        **kwargs,
    ) -> None:
        """Add a task to the queue."""
        task = Task(
            priority=priority.value,
            name=name,
            coro=coro,
            args=args,
            kwargs=kwargs,
        )
        await self._queue.put(task)
        logger.debug("task_queue.enqueued", task=name, priority=priority.name)

    async def cancel_task(self, name: str) -> bool:
        """Cancel a running task by name."""
        if name in self._running_tasks:
            self._running_tasks[name].cancel()
            del self._running_tasks[name]
            logger.info("task_queue.cancelled", task=name)
            return True
        return False

    async def cancel_all(self) -> None:
        """Cancel all running tasks."""
        for name, task in self._running_tasks.items():
            task.cancel()
        self._running_tasks.clear()
        logger.info("task_queue.all_cancelled")

    async def _process_loop(self) -> None:
        """Main processing loop."""
        while self._active:
            # Wait for space in concurrent tasks
            while len(self._running_tasks) >= self._max_concurrent:
                # Clean up completed tasks
                done = [
                    name for name, task in self._running_tasks.items()
                    if task.done()
                ]
                for name in done:
                    del self._running_tasks[name]

                if len(self._running_tasks) >= self._max_concurrent:
                    await asyncio.sleep(0.1)

            try:
                task = await asyncio.wait_for(self._queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue

            # Execute the task
            async_task = asyncio.create_task(self._execute_task(task))
            self._running_tasks[task.name] = async_task

    async def _execute_task(self, task: Task) -> None:
        """Execute a single task with error handling."""
        try:
            logger.info("task_queue.executing", task=task.name)
            await task.coro(*task.args, **task.kwargs)
            logger.info("task_queue.completed", task=task.name)
        except asyncio.CancelledError:
            logger.info("task_queue.task_cancelled", task=task.name)
        except Exception as e:
            logger.error("task_queue.task_error", task=task.name, error=str(e))
        finally:
            self._running_tasks.pop(task.name, None)

    @property
    def pending_count(self) -> int:
        return self._queue.qsize()

    @property
    def running_count(self) -> int:
        return len(self._running_tasks)
