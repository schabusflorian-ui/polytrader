"""
Database Circuit Breaker.

Provides circuit breaker protection for database operations to prevent
cascade failures when the database becomes unavailable or slow.

Usage:
    from polytrader.core.database_circuit_breaker import (
        get_db_circuit_breaker,
        with_db_circuit_breaker,
        with_db_circuit_breaker_async,
    )
    
    # Method 1: Manual wrapping
    breaker = get_db_circuit_breaker()
    result = breaker.call(lambda: session.query(Model).all())
    
    # Method 2: Context manager for sync
    with with_db_circuit_breaker():
        result = session.query(Model).all()
    
    # Method 3: Async context manager
    async with with_db_circuit_breaker_async():
        result = await session.execute(select(Model))
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, contextmanager
from typing import AsyncGenerator, Callable, Generator, Optional, TypeVar

from sqlalchemy.exc import (
    DBAPIError,
    InterfaceError,
    OperationalError,
    TimeoutError as SQLAlchemyTimeoutError,
)

from polytrader.core.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitBreakerOpenError,
    get_circuit_breaker,
)
from polytrader.core.logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T")


# Database-related exceptions that should trigger circuit breaker
DATABASE_EXCEPTIONS = (
    OperationalError,  # Connection failures, timeouts
    InterfaceError,  # Connection interface errors
    DBAPIError,  # Low-level database errors
    SQLAlchemyTimeoutError,  # Query timeouts
    ConnectionError,  # Generic connection errors
    TimeoutError,  # Python timeout errors
)


class DatabaseCircuitBreakerConfig(CircuitBreakerConfig):
    """Database-specific circuit breaker configuration.
    
    Uses more conservative defaults suitable for database operations.
    """
    
    failure_threshold: int = 3
    """Number of failures before opening circuit (lower for DB to fail fast)."""
    
    success_threshold: int = 2
    """Number of successes in half-open state before closing."""
    
    timeout_seconds: int = 30
    """Time to wait before attempting recovery (shorter for DB)."""
    
    expected_exception: type[Exception] = Exception
    """Will be set to DATABASE_EXCEPTIONS tuple."""


def _create_db_circuit_breaker_config() -> CircuitBreakerConfig:
    """Create database circuit breaker config with appropriate exceptions."""
    config = CircuitBreakerConfig(
        failure_threshold=3,
        success_threshold=2,
        timeout_seconds=30,
        expected_exception=DATABASE_EXCEPTIONS,
    )
    return config


# Global database circuit breaker
_db_circuit_breaker: Optional[CircuitBreaker] = None


def get_db_circuit_breaker() -> CircuitBreaker:
    """Get the global database circuit breaker.
    
    Returns:
        CircuitBreaker configured for database operations.
    """
    global _db_circuit_breaker
    if _db_circuit_breaker is None:
        _db_circuit_breaker = get_circuit_breaker(
            "database",
            config=_create_db_circuit_breaker_config(),
        )
    return _db_circuit_breaker


def check_db_circuit_breaker() -> bool:
    """Check if database circuit breaker allows requests.
    
    Returns:
        True if requests are allowed, False if circuit is open.
    """
    breaker = get_db_circuit_breaker()
    from polytrader.core.circuit_breaker import CircuitState
    return breaker.get_state().state != CircuitState.OPEN


@contextmanager
def with_db_circuit_breaker() -> Generator[None, None, None]:
    """Context manager for database operations with circuit breaker protection.
    
    Usage:
        with with_db_circuit_breaker():
            result = session.query(Model).all()
    
    Raises:
        CircuitBreakerOpenError: If circuit is open.
        Exception: Database exceptions will trigger circuit breaker.
    """
    breaker = get_db_circuit_breaker()
    
    # Check if circuit is open before entering
    breaker._check_state_and_prepare()
    
    try:
        yield
        breaker._on_success()
    except DATABASE_EXCEPTIONS as e:
        breaker._on_failure()
        logger.warning(
            "database_circuit_breaker_failure",
            error=str(e),
            error_type=type(e).__name__,
            state=breaker.get_state().state.value,
            failure_count=breaker.get_state().failure_count,
        )
        raise


@asynccontextmanager
async def with_db_circuit_breaker_async() -> AsyncGenerator[None, None]:
    """Async context manager for database operations with circuit breaker protection.
    
    Usage:
        async with with_db_circuit_breaker_async():
            result = await session.execute(select(Model))
    
    Raises:
        CircuitBreakerOpenError: If circuit is open.
        Exception: Database exceptions will trigger circuit breaker.
    """
    breaker = get_db_circuit_breaker()
    
    # Check if circuit is open before entering
    breaker._check_state_and_prepare()
    
    try:
        yield
        breaker._on_success()
    except DATABASE_EXCEPTIONS as e:
        breaker._on_failure()
        logger.warning(
            "database_circuit_breaker_failure_async",
            error=str(e),
            error_type=type(e).__name__,
            state=breaker.get_state().state.value,
            failure_count=breaker.get_state().failure_count,
        )
        raise


def db_circuit_breaker_protected(func: Callable[..., T]) -> Callable[..., T]:
    """Decorator to protect a function with database circuit breaker.
    
    Automatically detects async functions and wraps appropriately.
    
    Usage:
        @db_circuit_breaker_protected
        def query_database():
            return session.query(Model).all()
        
        @db_circuit_breaker_protected
        async def query_database_async():
            result = await session.execute(select(Model))
            return result.scalars().all()
    """
    breaker = get_db_circuit_breaker()
    return breaker.protect(func)


class DatabaseHealthCheck:
    """Health check for database with circuit breaker integration.
    
    Can be used by health check endpoints to report database status.
    """
    
    def __init__(self, database=None):
        """Initialize health check.
        
        Args:
            database: Optional database instance for active health check.
        """
        self.database = database
    
    def is_healthy(self) -> bool:
        """Check if database is healthy based on circuit breaker state.
        
        Returns:
            True if circuit is closed or half-open, False if open.
        """
        return check_db_circuit_breaker()
    
    def get_status(self) -> dict:
        """Get detailed database health status.
        
        Returns:
            Dictionary with health status details.
        """
        breaker = get_db_circuit_breaker()
        state = breaker.get_state()
        
        return {
            "healthy": self.is_healthy(),
            "circuit_state": state.state.value,
            "failure_count": state.failure_count,
            "success_count": state.success_count,
            "last_failure_time": state.last_failure_time.isoformat() if state.last_failure_time else None,
            "opened_at": state.opened_at.isoformat() if state.opened_at else None,
        }
    
    async def active_health_check(self) -> bool:
        """Perform active health check by executing a simple query.
        
        Returns:
            True if database responds, False otherwise.
        """
        if self.database is None:
            return self.is_healthy()
        
        try:
            async with with_db_circuit_breaker_async():
                async with self.database.async_session() as session:
                    from sqlalchemy import text
                    await session.execute(text("SELECT 1"))
                    return True
        except Exception as e:
            logger.warning("database_health_check_failed", error=str(e))
            return False


# Export commonly used functions
__all__ = [
    "get_db_circuit_breaker",
    "check_db_circuit_breaker",
    "with_db_circuit_breaker",
    "with_db_circuit_breaker_async",
    "db_circuit_breaker_protected",
    "DatabaseHealthCheck",
    "DATABASE_EXCEPTIONS",
]
