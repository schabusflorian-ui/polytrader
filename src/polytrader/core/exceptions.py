"""
Exception hierarchy for polytrader.

All polytrader-specific exceptions inherit from PolytraderError.
Domain-specific exceptions provide context about what went wrong.
"""

from __future__ import annotations


class PolytraderError(Exception):
    """Base exception for all polytrader errors."""

    def __init__(self, message: str, context: dict[str, str] | None = None) -> None:
        """Initialize error with message and optional context.

        Args:
            message: Human-readable error message.
            context: Additional context as key-value pairs.
        """
        super().__init__(message)
        self.message = message
        self.context = context or {}

    def __str__(self) -> str:
        """Return formatted error message with context."""
        if self.context:
            context_str = ", ".join(f"{k}={v}" for k, v in self.context.items())
            return f"{self.message} ({context_str})"
        return self.message


class DataError(PolytraderError):
    """Data ingestion, storage, or quality issues."""

    pass


class DatabaseError(DataError):
    """Database operation failures."""

    pass


class DataNotFoundError(DataError):
    """Requested data not found in storage."""

    pass


class DataQualityError(DataError):
    """Data quality issue (missing values, invalid format, etc.)."""

    pass


class SignalError(PolytraderError):
    """Signal generation failures."""

    pass


class RiskError(PolytraderError):
    """Risk limit violations or risk calculation errors."""

    pass


class RiskLimitExceededError(RiskError):
    """Attempted action would exceed risk limits."""

    pass


class InsufficientEquityError(RiskError):
    """Insufficient equity for requested operation."""

    pass


class ExecutionError(PolytraderError):
    """Order execution failures."""

    pass


class OrderRejectedError(ExecutionError):
    """Order was rejected by broker."""

    pass


class BrokerConnectionError(ExecutionError):
    """Failed to connect to broker API."""

    pass


class BrokerTimeoutError(ExecutionError):
    """Broker API request timed out."""

    pass


class ConfigurationError(PolytraderError):
    """Configuration or settings errors."""

    pass


class ValidationError(PolytraderError):
    """Input validation errors."""

    pass


class BetSizingError(RiskError):
    """Bet sizing calculation errors."""

    pass


class CalibrationError(BetSizingError):
    """Probability calibration errors."""

    pass


class OptimizationError(BetSizingError):
    """Portfolio optimization errors."""

    pass


# ============================================================================
# Extended Exception Hierarchy for Production Hardening (Phase 4.3)
# ============================================================================


class APIError(DataError):
    """External API errors."""

    pass


class APITimeoutError(APIError):
    """API request timed out."""

    pass


class APIRateLimitError(APIError):
    """API rate limit exceeded."""

    pass


class APIAuthenticationError(APIError):
    """API authentication failed."""

    pass


# Alias for simpler import
AuthenticationError = APIAuthenticationError


class DataValidationError(DataError):
    """Data validation failed."""

    pass


class MissingDataError(DataError):
    """Required data is missing."""

    pass


class StaleDataError(DataError):
    """Data is too old to use."""

    pass


class StrategyError(SignalError):
    """Strategy execution failed."""

    pass


class StrategyTimeoutError(StrategyError):
    """Strategy execution timed out."""

    pass


class InsufficientDataError(SignalError):
    """Insufficient data to generate signal."""

    pass


class SignalValidationError(SignalError):
    """Signal validation failed."""

    pass


class OrderError(ExecutionError):
    """Order operation failed."""

    pass


class OrderTimeoutError(OrderError):
    """Order execution timed out."""

    pass


class InsufficientFundsError(OrderError):
    """Insufficient funds to place order."""

    pass


class PositionError(ExecutionError):
    """Position management error."""

    pass


class PositionSyncError(PositionError):
    """Position synchronization failed."""

    pass


class ExposureLimitExceededError(RiskError):
    """Exposure limit exceeded."""

    pass


class DrawdownLimitExceededError(RiskError):
    """Drawdown limit exceeded."""

    pass


class ConcentrationLimitExceededError(RiskError):
    """Position concentration limit exceeded."""

    pass


class InvalidConfigurationError(ConfigurationError):
    """Configuration is invalid."""

    pass


class MissingConfigurationError(ConfigurationError):
    """Required configuration is missing."""

    pass


class SystemError(PolytraderError):
    """Base exception for system-level errors."""

    pass


class CircuitBreakerOpenError(SystemError):
    """Circuit breaker is open, operation not allowed."""

    pass


class DegradedModeError(SystemError):
    """System is in degraded mode."""

    pass


class ResourceExhaustedError(SystemError):
    """System resources exhausted (memory, connections, etc.)."""

    pass


class DatabaseConnectionError(DatabaseError):
    """Cannot connect to database."""

    pass


# ============================================================================
# Utility Functions
# ============================================================================


def wrap_exception(
    exc: Exception,
    message: str,
    context: dict[str, str] | None = None,
) -> PolytraderError:
    """Wrap a generic exception in a Polytrader exception.

    Args:
        exc: Original exception.
        message: Descriptive message.
        context: Additional context.

    Returns:
        PolytraderError with appropriate type based on exception.

    Example:
        try:
            risky_operation()
        except Exception as e:
            raise wrap_exception(e, "Operation failed", {"market_id": "123"})
    """
    exc_str = str(exc).lower()

    # Map common exceptions to Polytrader exceptions
    if "connection" in exc_str or "connection refused" in exc_str:
        return DatabaseConnectionError(message, context=context)
    elif "timeout" in exc_str:
        if "order" in message.lower():
            return OrderTimeoutError(message, context=context)
        else:
            return APITimeoutError(message, context=context)
    elif "rate limit" in exc_str or "429" in exc_str:
        return APIRateLimitError(message, context=context)
    elif "auth" in exc_str or "401" in exc_str or "403" in exc_str:
        return APIAuthenticationError(message, context=context)
    elif "validation" in exc_str:
        return DataValidationError(message, context=context)
    elif "not found" in exc_str or "404" in exc_str:
        return DataNotFoundError(message, context=context)
    else:
        # Generic wrapping - preserve original exception type info
        error = PolytraderError(message, context=context)
        error.__cause__ = exc  # Preserve exception chain
        return error
