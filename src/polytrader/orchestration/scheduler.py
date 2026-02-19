"""
Task scheduler for periodic operations.

Uses APScheduler for cron-like scheduling with async support.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any, Callable, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# Suppress APScheduler's noisy "missed job" warnings
# These fire when a job is late by >1 second, which is normal for busy async systems
# We use a 30-second misfire_grace_time, so warnings only appear for serious delays
logging.getLogger("apscheduler.executors.default").setLevel(logging.ERROR)
logging.getLogger("apscheduler.scheduler").setLevel(logging.ERROR)


class TaskScheduler:
    """Task scheduler using APScheduler with async support."""

    # Default grace period for missed jobs (30 seconds)
    # Jobs missed by less than this are silently rescheduled
    # Jobs missed by more than this are logged and skipped
    DEFAULT_MISFIRE_GRACE_TIME = 30

    def __init__(self) -> None:
        """Initialize task scheduler."""
        # Configure scheduler with reasonable defaults for trading workloads
        self.scheduler = AsyncIOScheduler(
            job_defaults={
                # If a job is late by <30s, run it anyway
                "misfire_grace_time": self.DEFAULT_MISFIRE_GRACE_TIME,
                # If multiple runs were missed, only run once (don't pile up)
                "coalesce": True,
                # Don't allow same job to run concurrently
                "max_instances": 1,
            }
        )
        self._running = False
        self._tasks: dict[str, Any] = {}

    async def start(self) -> None:
        """Start the scheduler."""
        if self._running:
            logger.warning("scheduler_already_running")
            return

        self.scheduler.start()
        self._running = True
        logger.info("task_scheduler_started")

    async def stop(self, wait: bool = True) -> None:
        """Stop the scheduler.

        Args:
            wait: Whether to wait for running tasks to complete.
        """
        if not self._running:
            return

        self.scheduler.shutdown(wait=wait)
        self._running = False
        logger.info("task_scheduler_stopped", wait=wait)

    def add_periodic_task(
        self,
        task_id: str,
        func: Callable[..., Any],
        interval_seconds: int,
        args: Optional[tuple[Any, ...]] = None,
        kwargs: Optional[dict[str, Any]] = None,
    ) -> None:
        """Add a periodic task.

        Args:
            task_id: Unique task identifier.
            func: Async function to execute.
            interval_seconds: Interval in seconds.
            args: Positional arguments for the function.
            kwargs: Keyword arguments for the function.
        """
        if task_id in self._tasks:
            logger.warning("task_already_exists", task_id=task_id)
            self.remove_task(task_id)

        trigger = IntervalTrigger(seconds=interval_seconds)
        job = self.scheduler.add_job(
            func=func,
            trigger=trigger,
            id=task_id,
            args=args or (),
            kwargs=kwargs or {},
            replace_existing=True,
        )

        self._tasks[task_id] = job
        logger.info(
            "periodic_task_added",
            task_id=task_id,
            interval_seconds=interval_seconds,
        )

    def add_cron_task(
        self,
        task_id: str,
        func: Callable[..., Any],
        minute: Optional[str] = None,
        hour: Optional[str] = None,
        day: Optional[str] = None,
        args: Optional[tuple[Any, ...]] = None,
        kwargs: Optional[dict[str, Any]] = None,
    ) -> None:
        """Add a cron-style task.

        Args:
            task_id: Unique task identifier.
            func: Async function to execute.
            minute: Minute expression (e.g., '*/5' for every 5 minutes).
            hour: Hour expression.
            day: Day expression.
            args: Positional arguments for the function.
            kwargs: Keyword arguments for the function.
        """
        if task_id in self._tasks:
            logger.warning("task_already_exists", task_id=task_id)
            self.remove_task(task_id)

        from apscheduler.triggers.cron import CronTrigger

        trigger = CronTrigger(minute=minute, hour=hour, day=day)
        job = self.scheduler.add_job(
            func=func,
            trigger=trigger,
            id=task_id,
            args=args or (),
            kwargs=kwargs or {},
            replace_existing=True,
        )

        self._tasks[task_id] = job
        logger.info(
            "cron_task_added",
            task_id=task_id,
            minute=minute,
            hour=hour,
            day=day,
        )

    def remove_task(self, task_id: str) -> None:
        """Remove a scheduled task.

        Args:
            task_id: Task identifier.
        """
        if task_id in self._tasks:
            self.scheduler.remove_job(task_id)
            del self._tasks[task_id]
            logger.info("task_removed", task_id=task_id)
        else:
            logger.warning("task_not_found", task_id=task_id)

    def get_task_count(self) -> int:
        """Get number of scheduled tasks.

        Returns:
            Number of tasks.
        """
        return len(self._tasks)

    def is_running(self) -> bool:
        """Check if scheduler is running.

        Returns:
            True if scheduler is running.
        """
        return self._running
