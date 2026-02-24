"""
Retry utilities for API calls and external operations.
"""

from __future__ import annotations

import random
from functools import wraps
from typing import Any, Callable, Optional, TypeVar

from tenacity import (
    RetryCallState,
    retry,
    retry_base,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from polytrader.core.exceptions import (
    APIAuthenticationError,
    APIRateLimitError,
    BrokerConnectionError,
    BrokerTimeoutError,
    DataError,
    DataNotFoundError,
    OrderRejectedError,
)
from polytrader.core.logging import get_logger

logger = get_logger(__name__)

F = TypeVar("F", bound=Callable[..., Any])


def _is_rate_limit_error(exception: BaseException) -> bool:
    """Check if an exception is a rate limit (429) error.

    Detects rate limit errors through:
    1. APIRateLimitError exception type
    2. "429" in the error message
    3. "rate limit" in the error message (case-insensitive)

    Args:
        exception: The exception to check.

    Returns:
        True if this is a rate limit error.
    """
    if isinstance(exception, APIRateLimitError):
        return True

    exc_str = str(exception).lower()
    return "429" in exc_str or "rate limit" in exc_str


class RateLimitAwareWait:
    """Custom wait strategy that uses longer backoff for rate limit errors.

    For rate limit (429) errors: 5-30 seconds exponential backoff
    For other errors: standard 1-10 seconds exponential backoff

    This prevents rapid retries that would exacerbate rate limiting,
    giving the API time to reset our quota.
    """

    def __init__(
        self,
        min_wait: float = 1.0,
        max_wait: float = 10.0,
        rate_limit_min_wait: float = 5.0,
        rate_limit_max_wait: float = 30.0,
        exponential_base: float = 2.0,
    ):
        """Initialize wait strategy.

        Args:
            min_wait: Minimum wait for normal errors (seconds).
            max_wait: Maximum wait for normal errors (seconds).
            rate_limit_min_wait: Minimum wait for rate limit errors (seconds).
            rate_limit_max_wait: Maximum wait for rate limit errors (seconds).
            exponential_base: Base for exponential backoff.
        """
        self.min_wait = min_wait
        self.max_wait = max_wait
        self.rate_limit_min_wait = rate_limit_min_wait
        self.rate_limit_max_wait = rate_limit_max_wait
        self.exponential_base = exponential_base

    def __call__(self, retry_state: RetryCallState) -> float:
        """Calculate wait time based on error type with jitter.

        Jitter (±20% randomization) prevents thundering herd when multiple
        requests hit rate limits simultaneously.

        Args:
            retry_state: The current retry state.

        Returns:
            Wait time in seconds (with jitter applied).
        """
        attempt = retry_state.attempt_number
        exception = retry_state.outcome.exception() if retry_state.outcome else None

        if exception and _is_rate_limit_error(exception):
            # Use longer backoff for rate limit errors
            base_wait = min(
                self.rate_limit_min_wait * (self.exponential_base ** (attempt - 1)),
                self.rate_limit_max_wait,
            )
            # Add ±20% jitter to prevent thundering herd
            jitter = random.uniform(0.8, 1.2)
            wait_time = base_wait * jitter

            logger.warning(
                "rate_limit_retry_backoff",
                attempt=attempt,
                base_wait=base_wait,
                actual_wait=round(wait_time, 2),
                error=str(exception)[:100],
            )
            return wait_time
        else:
            # Standard exponential backoff with jitter for other errors
            base_wait = min(
                self.min_wait * (self.exponential_base ** (attempt - 1)),
                self.max_wait,
            )
            # Add ±20% jitter
            return base_wait * random.uniform(0.8, 1.2)


class RetryableDataError(retry_base):
    """Custom retry condition that retries DataError but NOT auth/not-found errors.

    Auth errors (401/403) and not-found errors (404) are permanent conditions
    that retrying won't fix. Rate limit errors (429) ARE retried with longer backoff.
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

        # Retry rate limit errors with longer backoff (handled by RateLimitAwareWait)
        if _is_rate_limit_error(exception):
            return True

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
    rate_limit_min_wait: float = 5.0,
    rate_limit_max_wait: float = 30.0,
) -> Callable[[F], F]:
    """Decorator for retrying API calls with exponential backoff.

    Automatically excludes non-retryable errors:
    - Authentication errors (401/403) - permanent failures
    - Not-found errors (404) - permanent failures
    - Order rejections (400) - business logic failures

    Rate limit errors (429) are retried with longer backoff (5-30s) to allow
    API quota to reset before retrying.

    Args:
        max_attempts: Maximum number of retry attempts.
        min_wait: Minimum wait time between retries (seconds).
        max_wait: Maximum wait time between retries (seconds).
        exponential_base: Base for exponential backoff.
        rate_limit_min_wait: Minimum wait for rate limit errors (seconds).
        rate_limit_max_wait: Maximum wait for rate limit errors (seconds).

    Returns:
        Decorated function with retry logic.
    """
    return retry(
        stop=stop_after_attempt(max_attempts),
        wait=RateLimitAwareWait(
            min_wait=min_wait,
            max_wait=max_wait,
            rate_limit_min_wait=rate_limit_min_wait,
            rate_limit_max_wait=rate_limit_max_wait,
            exponential_base=exponential_base,
        ),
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
