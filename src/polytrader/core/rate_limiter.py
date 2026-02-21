"""
Rate limiting infrastructure for API clients.

Implements token bucket algorithm to prevent API rate limit violations.

Supports both synchronous and asynchronous contexts:
- acquire() / blocking: Uses time.sleep() for sync code
- acquire_async(): Uses asyncio.sleep() for async code
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from threading import Lock
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class TokenBucketRateLimiter:
    """Token bucket rate limiter for controlling request rates.
    
    Thread-safe implementation that allows burst capacity while maintaining
    a steady average rate.
    
    Example:
        ```python
        # Allow 10 requests per second with burst capacity of 20
        limiter = TokenBucketRateLimiter(rate=10, capacity=20)
        
        if limiter.acquire():
            make_api_call()
        else:
            # Rate limited
            wait_time = limiter.time_until_ready()
            time.sleep(wait_time)
        ```
    """

    def __init__(self, rate: float, capacity: int, name: Optional[str] = None):
        """Initialize rate limiter.

        Args:
            rate: Token refill rate (tokens per second).
            capacity: Maximum token capacity (burst size).
            name: Optional name for logging/debugging.
        """
        self.rate = rate
        self.capacity = capacity
        self.name = name or "rate_limiter"
        self.tokens = float(capacity)
        self.last_update = time.time()
        self.lock = Lock()
        
        logger.debug(
            "rate_limiter_initialized",
            name=self.name,
            rate=rate,
            capacity=capacity,
        )

    def acquire(self, tokens: int = 1, blocking: bool = False) -> bool:
        """Attempt to acquire tokens (synchronous version).

        Args:
            tokens: Number of tokens to acquire.
            blocking: If True, wait until tokens are available (uses time.sleep).

        Returns:
            True if tokens were acquired, False otherwise.
            
        Note:
            For async contexts, use acquire_async() instead to avoid
            blocking the event loop.
        """
        if blocking:
            while not self._try_acquire(tokens):
                time.sleep(0.01)  # Short sleep to avoid busy waiting
            return True
        return self._try_acquire(tokens)

    async def acquire_async(self, tokens: int = 1, blocking: bool = False) -> bool:
        """Attempt to acquire tokens (async version).

        Uses asyncio.sleep() instead of time.sleep() to avoid blocking
        the event loop.

        Args:
            tokens: Number of tokens to acquire.
            blocking: If True, wait until tokens are available.

        Returns:
            True if tokens were acquired, False otherwise.
        """
        if blocking:
            while not self._try_acquire(tokens):
                await asyncio.sleep(0.01)  # Non-blocking sleep
            return True
        return self._try_acquire(tokens)

    async def wait_and_acquire_async(self, tokens: int = 1) -> None:
        """Wait until tokens are available, then acquire (async version).

        This is a convenience method for the common pattern of waiting
        for rate limit availability before making an API call.

        Args:
            tokens: Number of tokens to acquire.
        """
        wait_time = self.time_until_ready(tokens)
        if wait_time > 0:
            logger.debug(
                "rate_limiter_waiting",
                name=self.name,
                wait_time=wait_time,
                tokens_requested=tokens,
            )
            await asyncio.sleep(wait_time)
        
        # Try to acquire (should succeed after waiting)
        while not self._try_acquire(tokens):
            await asyncio.sleep(0.01)  # Brief retry sleep

    def _try_acquire(self, tokens: int) -> bool:
        """Try to acquire tokens (internal method).

        Args:
            tokens: Number of tokens to acquire.

        Returns:
            True if tokens were acquired, False otherwise.
        """
        with self.lock:
            self._refill()
            if self.tokens >= tokens:
                self.tokens -= tokens
                logger.debug(
                    "rate_limiter_acquired",
                    name=self.name,
                    tokens_acquired=tokens,
                    tokens_remaining=self.tokens,
                )
                return True
            
            logger.debug(
                "rate_limiter_rejected",
                name=self.name,
                tokens_requested=tokens,
                tokens_available=self.tokens,
            )
            return False

    def _refill(self) -> None:
        """Refill tokens based on elapsed time."""
        now = time.time()
        elapsed = now - self.last_update
        self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
        self.last_update = now

    def time_until_ready(self, tokens: int = 1) -> float:
        """Calculate time until requested tokens will be available.

        Args:
            tokens: Number of tokens needed.

        Returns:
            Time in seconds until tokens will be available.
        """
        with self.lock:
            self._refill()
            if self.tokens >= tokens:
                return 0.0
            
            tokens_needed = tokens - self.tokens
            return tokens_needed / self.rate

    def reset(self) -> None:
        """Reset the rate limiter to full capacity."""
        with self.lock:
            self.tokens = float(self.capacity)
            self.last_update = time.time()
            logger.info("rate_limiter_reset", name=self.name)

    @property
    def available_tokens(self) -> float:
        """Get current number of available tokens."""
        with self.lock:
            self._refill()
            return self.tokens


class SlidingWindowRateLimiter:
    """Sliding window rate limiter for tracking requests over time.
    
    Useful for enforcing limits like "100 requests per hour".
    
    Example:
        ```python
        # Allow 100 requests per hour
        limiter = SlidingWindowRateLimiter(max_requests=100, window_seconds=3600)
        
        if limiter.allow_request():
            make_api_call()
        ```
    """

    def __init__(
        self,
        max_requests: int,
        window_seconds: int,
        name: Optional[str] = None
    ):
        """Initialize sliding window rate limiter.

        Args:
            max_requests: Maximum requests allowed in window.
            window_seconds: Time window in seconds.
            name: Optional name for logging/debugging.
        """
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.name = name or "sliding_window"
        self.requests: deque[float] = deque()
        self.lock = Lock()
        
        logger.debug(
            "sliding_window_initialized",
            name=self.name,
            max_requests=max_requests,
            window_seconds=window_seconds,
        )

    def allow_request(self) -> bool:
        """Check if a request is allowed and record it if so.

        Returns:
            True if request is allowed, False if rate limited.
        """
        with self.lock:
            now = time.time()
            cutoff = now - self.window_seconds
            
            # Remove old requests outside window
            while self.requests and self.requests[0] < cutoff:
                self.requests.popleft()
            
            if len(self.requests) < self.max_requests:
                self.requests.append(now)
                logger.debug(
                    "request_allowed",
                    name=self.name,
                    requests_in_window=len(self.requests),
                )
                return True
            
            logger.debug(
                "request_rate_limited",
                name=self.name,
                requests_in_window=len(self.requests),
                max_requests=self.max_requests,
            )
            return False

    async def wait_for_slot_async(self) -> None:
        """Wait until a request slot is available (async version).
        
        Uses asyncio.sleep() to avoid blocking the event loop.
        """
        while not self.allow_request():
            # Estimate wait time (oldest request will expire first)
            with self.lock:
                if self.requests:
                    oldest = self.requests[0]
                    wait_time = max(0.01, (oldest + self.window_seconds) - time.time())
                else:
                    wait_time = 0.1  # Default wait time
            
            logger.debug(
                "sliding_window_waiting",
                name=self.name,
                wait_time=wait_time,
            )
            await asyncio.sleep(wait_time)

    def reset(self) -> None:
        """Reset the rate limiter (clear all recorded requests)."""
        with self.lock:
            self.requests.clear()
            logger.info("sliding_window_reset", name=self.name)

    @property
    def requests_in_window(self) -> int:
        """Get current number of requests in the window."""
        with self.lock:
            now = time.time()
            cutoff = now - self.window_seconds

            # Remove old requests
            while self.requests and self.requests[0] < cutoff:
                self.requests.popleft()

            return len(self.requests)


# =============================================================================
# Global Rate Limiter Registry
# =============================================================================
# Ensures all client instances share the same rate limiter per API.
# This prevents multiple instances from collectively exceeding rate limits.

_RATE_LIMITER_REGISTRY: dict[str, TokenBucketRateLimiter] = {}
_REGISTRY_LOCK = Lock()


def get_rate_limiter(
    name: str,
    rate: float,
    capacity: int,
) -> TokenBucketRateLimiter:
    """Get or create a shared rate limiter by name.

    This ensures all client instances (CLOBClient, GammaClient, etc.) share
    the same rate limiter, preventing collective rate limit violations.

    Args:
        name: Unique identifier for the rate limiter (e.g., "clob_api", "gamma_api").
        rate: Token refill rate (tokens per second).
        capacity: Maximum token capacity (burst size).

    Returns:
        Shared TokenBucketRateLimiter instance.

    Example:
        ```python
        # Multiple CLOBClient instances will share the same limiter
        limiter = get_rate_limiter("clob_api", rate=15.0, capacity=30)
        ```
    """
    with _REGISTRY_LOCK:
        if name not in _RATE_LIMITER_REGISTRY:
            _RATE_LIMITER_REGISTRY[name] = TokenBucketRateLimiter(
                rate=rate,
                capacity=capacity,
                name=name,
            )
            logger.info(
                "rate_limiter_registry_created",
                name=name,
                rate=rate,
                capacity=capacity,
            )
        return _RATE_LIMITER_REGISTRY[name]


def clear_rate_limiter_registry() -> None:
    """Clear all registered rate limiters (for testing)."""
    with _REGISTRY_LOCK:
        _RATE_LIMITER_REGISTRY.clear()
        logger.info("rate_limiter_registry_cleared")
