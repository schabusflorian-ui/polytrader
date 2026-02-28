"""
Circuit Breaker Pattern.

Implements circuit breakers for external services to prevent cascading failures
and improve system resilience.

Supports both synchronous and asynchronous operations.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from functools import wraps
from pathlib import Path
from typing import Awaitable, Callable, Optional, TypeVar, Union

from polytrader.core.logging import get_logger
# Import metrics lazily to avoid circular import with storage/database
# Metrics are only used when initializing circuit breaker metrics, not at module level

logger = get_logger(__name__)

# Metrics (lazy initialization)
_metrics_initialized = False
_circuit_breaker_state_gauge = None
_circuit_breaker_failures_counter = None
_circuit_breaker_opens_counter = None
_circuit_breaker_requests_rejected_counter = None


def _init_circuit_breaker_metrics() -> None:
    """Initialize circuit breaker metrics.
    
    Uses lazy import of metrics to avoid circular import with storage/database.
    """
    global _metrics_initialized
    global _circuit_breaker_state_gauge
    global _circuit_breaker_failures_counter
    global _circuit_breaker_opens_counter
    global _circuit_breaker_requests_rejected_counter

    if _metrics_initialized:
        return

    # Lazy import to break circular dependency:
    # circuit_breaker -> observability.metrics -> observability.alerts -> storage.models -> storage.database -> circuit_breaker
    from polytrader.observability.metrics import get_counter, get_gauge

    _circuit_breaker_state_gauge = get_gauge(
        "polytrader_circuit_breaker_state",
        "Circuit breaker state (0=closed, 1=open, 2=half-open)",
    )
    _circuit_breaker_failures_counter = get_counter(
        "polytrader_circuit_breaker_failures",
        "Total circuit breaker failures",
    )
    _circuit_breaker_opens_counter = get_counter(
        "polytrader_circuit_breaker_opens",
        "Circuit breaker opened count",
    )
    _circuit_breaker_requests_rejected_counter = get_counter(
        "polytrader_circuit_breaker_requests_rejected",
        "Requests rejected due to open circuit breaker",
    )

    _metrics_initialized = True

T = TypeVar("T")


class CircuitState(str, Enum):
    """Circuit breaker state."""

    CLOSED = "closed"
    """Normal operation - requests pass through."""

    OPEN = "open"
    """Circuit is open - requests fail fast."""

    HALF_OPEN = "half_open"
    """Testing recovery - limited requests allowed."""


@dataclass
class CircuitBreakerConfig:
    """Circuit breaker configuration."""

    failure_threshold: int = 5
    """Number of failures before opening circuit."""

    success_threshold: int = 2
    """Number of successes in half-open state before closing."""

    timeout_seconds: int = 60
    """Time to wait before attempting recovery (half-open)."""

    expected_exception: type[Exception] = Exception
    """Exception type that counts as failure."""


@dataclass
class CircuitBreakerState:
    """Current circuit breaker state."""

    state: CircuitState
    """Current state."""

    failure_count: int
    """Current failure count."""

    success_count: int
    """Current success count (in half-open state)."""

    last_failure_time: Optional[datetime]
    """Time of last failure."""

    opened_at: Optional[datetime]
    """Time when circuit was opened."""


class CircuitBreaker:
    """Circuit breaker for external service calls.
    
    Implements the circuit breaker pattern:
    - CLOSED: Normal operation
    - OPEN: Failing fast after threshold failures
    - HALF_OPEN: Testing recovery with limited requests
    
    Usage:
        breaker = CircuitBreaker("database", failure_threshold=5)
        
        @breaker.protect
        def database_query():
            # ... database operation ...
            pass
    """

    def __init__(
        self,
        name: str,
        config: Optional[CircuitBreakerConfig] = None,
        manager: Optional["CircuitBreakerManager"] = None,
    ):
        """Initialize circuit breaker.

        Args:
            name: Circuit breaker name (for logging).
            config: Optional configuration (uses defaults if None).
            manager: Optional manager reference for state persistence.
        """
        self.name = name
        self.config = config or CircuitBreakerConfig()
        self._manager = manager
        self._state = CircuitBreakerState(
            state=CircuitState.CLOSED,
            failure_count=0,
            success_count=0,
            last_failure_time=None,
            opened_at=None,
        )

    def protect(self, func: Callable[..., T]) -> Callable[..., T]:
        """Decorator to protect a function with circuit breaker.
        
        Automatically detects async functions and wraps appropriately.
        
        Args:
            func: Function to protect.
        
        Returns:
            Wrapped function.
        """
        if asyncio.iscoroutinefunction(func):
            @wraps(func)
            async def async_wrapper(*args, **kwargs) -> T:
                return await self.call_async(func, *args, **kwargs)
            return async_wrapper
        else:
            @wraps(func)
            def sync_wrapper(*args, **kwargs) -> T:
                return self.call(func, *args, **kwargs)
            return sync_wrapper

    def _check_state_and_prepare(self) -> None:
        """Check circuit state and prepare for call.
        
        Raises:
            CircuitBreakerOpenError: If circuit is open and not ready for recovery.
        """
        _init_circuit_breaker_metrics()
        
        # Check circuit state
        if self._state.state == CircuitState.OPEN:
            # Check if timeout has passed
            if self._should_attempt_recovery():
                self._transition_to_half_open()
            else:
                # Record rejected request
                _circuit_breaker_requests_rejected_counter.inc(labels={"service": self.name})
                raise CircuitBreakerOpenError(
                    f"Circuit breaker '{self.name}' is OPEN. "
                    f"Last failure: {self._state.last_failure_time}"
                )

        # Update metrics
        state_value = 0 if self._state.state == CircuitState.CLOSED else (1 if self._state.state == CircuitState.OPEN else 2)
        _circuit_breaker_state_gauge.set(state_value, labels={"service": self.name})

    def call(self, func: Callable[..., T], *args, **kwargs) -> T:
        """Call function with circuit breaker protection (synchronous).

        Args:
            func: Function to call.
            *args: Function arguments.
            **kwargs: Function keyword arguments.

        Returns:
            Function result.

        Raises:
            CircuitBreakerOpenError: If circuit is open.
            Exception: Original exception from function.
        """
        self._check_state_and_prepare()

        # Call function
        try:
            result = func(*args, **kwargs)
            self._on_success()
            return result
        except self.config.expected_exception as e:
            # Don't count rate limit errors as circuit breaker failures
            # Rate limiting is a backpressure signal, not a service failure
            if self._is_rate_limit_error(e):
                logger.debug(
                    "circuit_breaker_rate_limit_passthrough",
                    name=self.name,
                    error=str(e)[:100],
                )
                # Don't call _on_failure() - just re-raise for retry logic
                raise

            # Normal failure handling
            self._on_failure()
            _circuit_breaker_failures_counter.inc(labels={"service": self.name})
            raise

    async def call_async(self, func: Callable[..., Awaitable[T]], *args, **kwargs) -> T:
        """Call async function with circuit breaker protection.

        Args:
            func: Async function to call.
            *args: Function arguments.
            **kwargs: Function keyword arguments.

        Returns:
            Function result.

        Raises:
            CircuitBreakerOpenError: If circuit is open.
            Exception: Original exception from function.
        """
        self._check_state_and_prepare()

        # Call async function
        try:
            result = await func(*args, **kwargs)
            self._on_success()
            return result
        except self.config.expected_exception as e:
            # Don't count rate limit errors as circuit breaker failures
            # Rate limiting is a backpressure signal, not a service failure
            if self._is_rate_limit_error(e):
                logger.debug(
                    "circuit_breaker_rate_limit_passthrough",
                    name=self.name,
                    error=str(e)[:100],
                )
                # Don't call _on_failure() - just re-raise for retry logic
                raise

            # Normal failure handling
            self._on_failure()
            _circuit_breaker_failures_counter.inc(labels={"service": self.name})
            raise

    def _is_rate_limit_error(self, exception: BaseException) -> bool:
        """Check if exception is a rate limit error.

        Rate limit errors (429 Too Many Requests) should not count as
        circuit breaker failures. They indicate backpressure, not service failure.

        Args:
            exception: The exception to check.

        Returns:
            True if this is a rate limit error.
        """
        exc_str = str(exception).lower()
        return "429" in exc_str or "rate limit" in exc_str

    def _should_attempt_recovery(self) -> bool:
        """Check if we should attempt recovery (transition to half-open).

        Returns:
            True if timeout has passed.
        """
        if self._state.opened_at is None:
            return False

        timeout = timedelta(seconds=self.config.timeout_seconds)
        return datetime.now(timezone.utc) - self._state.opened_at >= timeout

    def _transition_to_half_open(self) -> None:
        """Transition circuit to half-open state."""
        self._state.state = CircuitState.HALF_OPEN
        self._state.success_count = 0
        _init_circuit_breaker_metrics()
        _circuit_breaker_state_gauge.set(2, labels={"service": self.name})
        logger.info("circuit_breaker_half_open", name=self.name)

    def _on_success(self) -> None:
        """Handle successful call."""
        if self._state.state == CircuitState.HALF_OPEN:
            self._state.success_count += 1
            if self._state.success_count >= self.config.success_threshold:
                self._transition_to_closed()
        elif self._state.state == CircuitState.CLOSED:
            # Reset failure count on success
            self._state.failure_count = 0

    def _on_failure(self) -> None:
        """Handle failed call."""
        self._state.failure_count += 1
        self._state.last_failure_time = datetime.now(timezone.utc)

        if self._state.state == CircuitState.HALF_OPEN:
            # Failure in half-open state - open circuit again
            self._transition_to_open()
        elif self._state.state == CircuitState.CLOSED:
            # Check if we've exceeded threshold
            if self._state.failure_count >= self.config.failure_threshold:
                self._transition_to_open()

    def _transition_to_open(self) -> None:
        """Transition circuit to open state."""
        self._state.state = CircuitState.OPEN
        self._state.opened_at = datetime.now(timezone.utc)
        _init_circuit_breaker_metrics()
        _circuit_breaker_opens_counter.inc(labels={"service": self.name})
        _circuit_breaker_state_gauge.set(1, labels={"service": self.name})
        logger.critical(
            "circuit_breaker_opened",
            name=self.name,
            failure_count=self._state.failure_count,
            timeout_seconds=self.config.timeout_seconds,
            alert_channel="slack",
            alert_severity="high",
            message=(
                f"Circuit breaker '{self.name}' OPENED after "
                f"{self._state.failure_count} failures. "
                f"Requests will be rejected for {self.config.timeout_seconds}s."
            ),
        )
        self._persist_state()

    def _transition_to_closed(self) -> None:
        """Transition circuit to closed state."""
        self._state.state = CircuitState.CLOSED
        self._state.failure_count = 0
        self._state.success_count = 0
        self._state.opened_at = None
        _init_circuit_breaker_metrics()
        _circuit_breaker_state_gauge.set(0, labels={"service": self.name})
        logger.info("circuit_breaker_closed", name=self.name)
        self._persist_state()

    def _persist_state(self) -> None:
        """Notify manager to persist state on transitions."""
        if self._manager is not None:
            self._manager._save_state()

    def get_state(self) -> CircuitBreakerState:
        """Get current circuit breaker state.
        
        Returns:
            Current state.
        """
        return self._state

    def reset(self) -> None:
        """Manually reset circuit breaker to closed state.
        
        Use with caution - only for testing or manual intervention.
        """
        self._transition_to_closed()
        logger.warning("circuit_breaker_manually_reset", name=self.name)


class CircuitBreakerOpenError(Exception):
    """Raised when circuit breaker is open."""

    pass


class CircuitBreakerManager:
    """Manages multiple circuit breakers.

    Persists OPEN circuit breaker states to a JSON file so that breakers
    remain open across Railway service restarts, preventing retry storms
    against services that were failing before restart.
    """

    STATE_FILE = "logs/circuit_breaker_state.json"

    def __init__(self):
        """Initialize circuit breaker manager."""
        self._breakers: dict[str, CircuitBreaker] = {}
        self._persisted_states: dict[str, dict] = self._load_state()

    def get_breaker(
        self,
        name: str,
        config: Optional[CircuitBreakerConfig] = None,
    ) -> CircuitBreaker:
        """Get or create circuit breaker.

        If a persisted OPEN state exists for this breaker, restore it so
        the breaker doesn't reset to CLOSED after a service restart.

        Args:
            name: Breaker name.
            config: Optional configuration.

        Returns:
            CircuitBreaker instance.
        """
        if name not in self._breakers:
            breaker = CircuitBreaker(name, config, manager=self)
            # Restore persisted OPEN state if available
            if name in self._persisted_states:
                self._restore_breaker_state(breaker, self._persisted_states[name])
            self._breakers[name] = breaker
        return self._breakers[name]

    def get_all_breakers(self) -> dict[str, CircuitBreaker]:
        """Get all circuit breakers.

        Returns:
            Dictionary of breaker name to CircuitBreaker.
        """
        return self._breakers.copy()

    def reset_all(self) -> None:
        """Reset all circuit breakers."""
        for breaker in self._breakers.values():
            breaker.reset()
        self._save_state()

    def save_state(self) -> None:
        """Public method to persist current circuit breaker states."""
        self._save_state()

    def _load_state(self) -> dict[str, dict]:
        """Load persisted circuit breaker states from file.

        Returns:
            Dictionary of breaker name to persisted state data.
        """
        state_file = Path(self.STATE_FILE)
        if not state_file.exists():
            return {}

        try:
            with open(state_file, "r") as f:
                data = json.load(f)
            logger.info("circuit_breaker_state_loaded", breakers=len(data))
            return data
        except Exception as e:
            logger.warning("circuit_breaker_state_load_failed", error=str(e))
            return {}

    def _save_state(self) -> None:
        """Persist OPEN circuit breaker states to file.

        Only saves breakers in OPEN state — CLOSED breakers don't need
        persistence since CLOSED is the default.
        """
        state_file = Path(self.STATE_FILE)
        state_file.parent.mkdir(parents=True, exist_ok=True)

        try:
            state = {}
            for name, breaker in self._breakers.items():
                bs = breaker.get_state()
                if bs.state == CircuitState.OPEN:
                    state[name] = {
                        "state": bs.state.value,
                        "failure_count": bs.failure_count,
                        "opened_at": bs.opened_at.isoformat() if bs.opened_at else None,
                        "last_failure_time": bs.last_failure_time.isoformat() if bs.last_failure_time else None,
                    }
            with open(state_file, "w") as f:
                json.dump(state, f, indent=2)
        except Exception as e:
            logger.warning("circuit_breaker_state_save_failed", error=str(e))

    def _restore_breaker_state(self, breaker: CircuitBreaker, data: dict) -> None:
        """Restore a breaker's state from persisted data.

        Only restores OPEN state. If the timeout has already elapsed since
        the breaker opened, transitions to HALF_OPEN instead.

        Args:
            breaker: The circuit breaker to restore.
            data: Persisted state data.
        """
        if data.get("state") != CircuitState.OPEN.value:
            return

        opened_at = (
            datetime.fromisoformat(data["opened_at"])
            if data.get("opened_at")
            else None
        )
        last_failure = (
            datetime.fromisoformat(data["last_failure_time"])
            if data.get("last_failure_time")
            else None
        )

        # If the timeout has elapsed, go to HALF_OPEN instead of OPEN
        if opened_at:
            elapsed = datetime.now(timezone.utc) - opened_at
            if elapsed >= timedelta(seconds=breaker.config.timeout_seconds):
                breaker._state.state = CircuitState.HALF_OPEN
                breaker._state.success_count = 0
                logger.info(
                    "circuit_breaker_restored_half_open",
                    name=breaker.name,
                    opened_at=opened_at.isoformat(),
                    elapsed_seconds=elapsed.total_seconds(),
                )
                return

        # Restore OPEN state
        breaker._state.state = CircuitState.OPEN
        breaker._state.failure_count = data.get("failure_count", 0)
        breaker._state.opened_at = opened_at
        breaker._state.last_failure_time = last_failure
        logger.warning(
            "circuit_breaker_restored_open",
            name=breaker.name,
            failure_count=breaker._state.failure_count,
            opened_at=opened_at.isoformat() if opened_at else None,
        )


# Global circuit breaker manager instance
_global_manager: Optional["CircuitBreakerManager"] = None


def get_circuit_breaker_manager() -> "CircuitBreakerManager":
    """Get global circuit breaker manager instance.
    
    Returns:
        Global CircuitBreakerManager instance.
    """
    global _global_manager
    if _global_manager is None:
        _global_manager = CircuitBreakerManager()
    return _global_manager


def get_circuit_breaker(
    name: str,
    config: Optional[CircuitBreakerConfig] = None,
) -> CircuitBreaker:
    """Get circuit breaker by name.
    
    Args:
        name: Breaker name.
        config: Optional configuration.
    
    Returns:
        CircuitBreaker instance.
    """
    return get_circuit_breaker_manager().get_breaker(name, config)
