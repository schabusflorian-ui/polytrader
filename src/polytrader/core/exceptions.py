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
