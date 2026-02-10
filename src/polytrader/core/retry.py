"""
Retry utilities for API calls and external operations.
"""

from __future__ import annotations

from functools import wraps
from typing import Any, Callable, Optional, TypeVar

from tenacity import (
    retry,
    retry_base,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from polytrader.core.exceptions import (
    APIAuthenticationError,
    BrokerConnectionError,
    BrokerTimeoutError,
    DataError,
    DataNotFoundError,
    OrderRejectedError,
)

F = TypeVar("F", bound=Callable[..., Any])


class RetryableDataError(retry_base):
    """Custom retry condition that retries DataError but NOT auth/not-found errors.

    Auth errors (401/403) and not-found errors (404) are permanent conditions
    that retrying won't fix.
    """

    def __call__(self, retry_state) -> bool:
        """Check if exception should trigger retry."""
        if retry_state.outcome is None:
            return False

        exception = retry_state.outcome.exception()
        if exception is None:
            return False

        # Don't retry auth errors - they're permanent
        if isinstance(exception, APIAuthenticationError):
            return False

        # Don't retry not-found errors - they're permanent
        if isinstance(exception, DataNotFoundError):
            return False

        # Don't retry order rejections - they're business logic failures
        if isinstance(exception, OrderRejectedError):
            return False

        # Retry connection and timeout errors
        if isinstance(exception, (BrokerConnectionError, BrokerTimeoutError)):
            return True

        # Retry generic data errors (but auth/not-found already excluded)
        if isinstance(exception, DataError):
            return True

        return False


def retry_api_call(
    max_attempts: int = 3,
    min_wait: float = 1.0,
    max_wait: float = 10.0,
    exponential_base: float = 2.0,
) -> Callable[[F], F]:
    """Decorator for retrying API calls with exponential backoff.

    Automatically excludes non-retryable errors:
    - Authentication errors (401/403) - permanent failures
    - Not-found errors (404) - permanent failures
    - Order rejections (400) - business logic failures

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
        retry=RetryableDataError(),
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
