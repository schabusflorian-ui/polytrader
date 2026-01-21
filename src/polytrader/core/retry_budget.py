"""
Retry budget system to prevent retry storms.

Implements global retry budgets to limit total retries across the system,
preventing cascading failures during outages.
"""

from __future__ import annotations

import time
from collections import deque
from threading import Lock
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class RetryBudget:
    """Global retry budget to prevent retry storms.
    
    Tracks retries across the system and enforces limits to prevent
    excessive retry attempts during outages that could exacerbate problems.
    
    Example:
        ```python
        budget = RetryBudget(max_retries_per_minute=100)
        
        if budget.can_retry("api_call"):
            # Retry is allowed
            retry_operation()
        else:
            # Budget exhausted, fail fast
            raise Exception("Retry budget exhausted")
        ```
    """

    def __init__(
        self,
        max_retries_per_minute: int = 100,
        window_seconds: int = 60,
        name: Optional[str] = None
    ):
        """Initialize retry budget.

        Args:
            max_retries_per_minute: Maximum retries allowed in window.
            window_seconds: Time window in seconds.
            name: Optional name for logging/debugging.
        """
        self.max_retries = max_retries_per_minute
        self.window_seconds = window_seconds
        self.name = name or "global"
        self.retries: deque[tuple[float, str]] = deque()  # (timestamp, operation)
        self.lock = Lock()
        
        logger.info(
            "retry_budget_initialized",
            name=self.name,
            max_retries=max_retries_per_minute,
            window_seconds=window_seconds,
        )

    def can_retry(self, operation: str = "unknown") -> bool:
        """Check if retry is allowed and record it if so.

        Args:
            operation: Name of the operation being retried.

        Returns:
            True if retry is allowed, False if budget exhausted.
        """
        with self.lock:
            now = time.time()
            cutoff = now - self.window_seconds
            
            # Remove old retries outside window
            while self.retries and self.retries[0][0] < cutoff:
                self.retries.popleft()
            
            if len(self.retries) < self.max_retries:
                self.retries.append((now, operation))
                logger.debug(
                    "retry_allowed",
                    budget_name=self.name,
                    operation=operation,
                    retries_in_window=len(self.retries),
                    budget_remaining=self.max_retries - len(self.retries),
                )
                return True
            
            logger.warning(
                "retry_budget_exhausted",
                budget_name=self.name,
                operation=operation,
                retries_in_window=len(self.retries),
                max_retries=self.max_retries,
            )
            return False

    def get_stats(self) -> dict:
        """Get current retry budget statistics.

        Returns:
            Dictionary with budget statistics.
        """
        with self.lock:
            now = time.time()
            cutoff = now - self.window_seconds
            
            # Remove old retries
            while self.retries and self.retries[0][0] < cutoff:
                self.retries.popleft()
            
            # Count retries by operation
            operation_counts: dict[str, int] = {}
            for _, operation in self.retries:
                operation_counts[operation] = operation_counts.get(operation, 0) + 1
            
            return {
                "name": self.name,
                "retries_in_window": len(self.retries),
                "max_retries": self.max_retries,
                "budget_remaining": self.max_retries - len(self.retries),
                "utilization": len(self.retries) / self.max_retries,
                "operation_counts": operation_counts,
            }

    def reset(self) -> None:
        """Reset retry budget (clear all recorded retries)."""
        with self.lock:
            self.retries.clear()
            logger.info("retry_budget_reset", budget_name=self.name)


# Global retry budget instance
_global_budget: Optional[RetryBudget] = None
_budget_lock = Lock()


def get_retry_budget(
    max_retries_per_minute: int = 100,
    window_seconds: int = 60
) -> RetryBudget:
    """Get or create the global retry budget.

    Args:
        max_retries_per_minute: Maximum retries per minute (only used on first call).
        window_seconds: Time window in seconds (only used on first call).

    Returns:
        Global RetryBudget instance.
    """
    global _global_budget
    
    if _global_budget is None:
        with _budget_lock:
            if _global_budget is None:
                _global_budget = RetryBudget(
                    max_retries_per_minute=max_retries_per_minute,
                    window_seconds=window_seconds,
                    name="global"
                )
    
    return _global_budget


def reset_retry_budget() -> None:
    """Reset the global retry budget (useful for testing)."""
    global _global_budget
    _global_budget = None
