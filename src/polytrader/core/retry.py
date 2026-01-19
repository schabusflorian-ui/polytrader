"""
Retry utilities for API calls and external operations.
"""

from __future__ import annotations

from functools import wraps
from typing import Any, Callable, TypeVar

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from polytrader.core.exceptions import BrokerConnectionError, BrokerTimeoutError, DataError

F = TypeVar("F", bound=Callable[..., Any])


def retry_api_call(
    max_attempts: int = 3,
    min_wait: float = 1.0,
    max_wait: float = 10.0,
    exponential_base: float = 2.0,
) -> Callable[[F], F]:
    """Decorator for retrying API calls with exponential backoff.

    Args:
        max_attempts: Maximum number of retry attempts.
        min_wait: Minimum wait time between retries (seconds).
        max_wait: Maximum wait time between retries (seconds).
        exponential_base: Base for exponential backoff.

    Returns:
        Decorated function with retry logic.
    """
    return retry(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=exponential_base, min=min_wait, max=max_wait),
        retry=retry_if_exception_type((BrokerConnectionError, BrokerTimeoutError, DataError)),
        reraise=True,
    )


def retry_network_call(
    max_attempts: int = 3,
    min_wait: float = 1.0,
    max_wait: float = 10.0,
) -> Callable[[F], F]:
    """Decorator for retrying network calls (broader exception handling).

    Args:
        max_attempts: Maximum number of retry attempts.
        min_wait: Minimum wait time between retries (seconds).
        max_wait: Maximum wait time between retries (seconds).

    Returns:
        Decorated function with retry logic.
    """
    return retry(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=2.0, min=min_wait, max=max_wait),
        retry=retry_if_exception_type((BrokerConnectionError, BrokerTimeoutError, ConnectionError, TimeoutError)),
        reraise=True,
    )
