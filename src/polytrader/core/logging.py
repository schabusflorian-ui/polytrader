"""
Structured logging configuration for polytrader.

Uses structlog for structured, contextual logging throughout the application.
Logs are formatted consistently with timestamps, log levels, and context.
"""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog
from structlog.types import EventDict, Processor

# Import get_settings lazily to avoid circular import


def add_timestamp(logger: logging.Logger, method_name: str, event_dict: EventDict) -> EventDict:
    """Add ISO 8601 timestamp to log event.

    Args:
        logger: Logger instance.
        method_name: Log method name (info, error, etc.).
        event_dict: Event dictionary.

    Returns:
        Event dictionary with timestamp added.
    """
    import datetime
    from datetime import timezone

    event_dict["timestamp"] = datetime.datetime.now(timezone.utc).isoformat() + "Z"
    return event_dict


def add_log_level(logger: logging.Logger, method_name: str, event_dict: EventDict) -> EventDict:
    """Add log level to event dictionary.

    Args:
        logger: Logger instance.
        method_name: Log method name (info, error, etc.).
        event_dict: Event dictionary.

    Returns:
        Event dictionary with log level added.
    """
    # Map structlog method names to standard log levels
    level_map = {
        "debug": "DEBUG",
        "info": "INFO",
        "warning": "WARNING",
        "error": "ERROR",
        "critical": "CRITICAL",
    }
    event_dict["level"] = level_map.get(method_name, method_name.upper())
    return event_dict


# Keys to include in one-line message for log UIs that only show message (e.g. Railway)
_MESSAGE_CONTEXT_KEYS = ("market_id", "error", "outcome_id", "reason", "count")

def filter_by_level(logger: logging.Logger, method_name: str, event_dict: EventDict) -> EventDict:
    """Filter log events by level on Railway.

    Drops DEBUG and INFO logs when on Railway to prevent rate limiting.
    Railway has a 500 logs/sec limit. High-frequency operations (market discovery,
    signal generation, factor calculation) easily exceed this with INFO logs.

    Set RAILWAY_LOG_LEVEL=INFO or DEBUG to override for debugging.

    Raises DropEvent for logs below the threshold.
    """
    import os

    # Check if we're on Railway (cached after first check)
    if not hasattr(filter_by_level, "_is_railway"):
        filter_by_level._is_railway = bool(
            os.environ.get("RAILWAY_SERVICE_NAME")
            or os.environ.get("RAILWAY_ENVIRONMENT_NAME")
            or os.environ.get("RAILWAY_PROJECT_NAME")
        )
        override = os.environ.get("RAILWAY_LOG_LEVEL", "").upper()
        # Default to WARNING on Railway, meaning drop DEBUG and INFO
        filter_by_level._min_level = override if override in ("DEBUG", "INFO", "WARNING") else "WARNING"

    if filter_by_level._is_railway:
        # Drop DEBUG logs unless RAILWAY_LOG_LEVEL=DEBUG
        if method_name == "debug" and filter_by_level._min_level != "DEBUG":
            raise structlog.DropEvent
        # Drop INFO logs unless RAILWAY_LOG_LEVEL=DEBUG or INFO
        if method_name == "info" and filter_by_level._min_level not in ("DEBUG", "INFO"):
            raise structlog.DropEvent

    return event_dict


def add_message_from_event(logger: logging.Logger, method_name: str, event_dict: EventDict) -> EventDict:
    """Ensure 'message' key exists for log aggregators that display it.

    Structlog uses the first positional arg as 'event'. Many log UIs (e.g. Railway)
    show the 'message' field; when missing, warnings appear as empty lines.
    Build a short one-line message from event + key context so it displays correctly.
    """
    if "message" in event_dict:
        return event_dict
    if "event" not in event_dict:
        return event_dict
    event = str(event_dict["event"])
    parts = [event]
    for key in _MESSAGE_CONTEXT_KEYS:
        if key in event_dict:
            val = event_dict[key]
            if isinstance(val, str) and len(val) > 40:
                val = val[:37] + "..."
            parts.append(f"{key}={val}")
    event_dict["message"] = " ".join(parts)
    return event_dict




def setup_logging(log_level: str | None = None) -> None:
    """Configure structlog and standard logging.

    Sets up structured logging with appropriate processors and formatters
    based on the environment (development vs production).

    Args:
        log_level: Override log level (uses settings if None).

    Example:
        ```python
        from polytrader.core.logging import setup_logging

        setup_logging()
        logger = get_logger(__name__)
        logger.info("application_started", version="0.1.0")
        ```
    """
    import os

    from polytrader.core.config import get_settings
    settings = get_settings()
    level = log_level or settings.log_level

    # CRITICAL: Force WARNING level on Railway to prevent log rate limiting
    # Railway has a 500 logs/sec limit. Even INFO logs from high-frequency operations
    # (market discovery, signal generation, factor calculation) easily exceed this.
    # When rate limited, Railway drops logs which loses critical error visibility.
    # Use WARNING as baseline - important events still logged, routine operations silent.
    # Set RAILWAY_LOG_LEVEL=INFO to override for debugging (but expect rate limiting).
    #
    # Detection: Railway automatically sets these env vars (no manual config needed):
    #   - RAILWAY_SERVICE_NAME: e.g., "paper-trading", "insider-detection"
    #   - RAILWAY_ENVIRONMENT_NAME: e.g., "production"
    #   - RAILWAY_PROJECT_NAME: project name
    is_railway = bool(
        os.environ.get("RAILWAY_SERVICE_NAME")
        or os.environ.get("RAILWAY_ENVIRONMENT_NAME")
        or os.environ.get("RAILWAY_PROJECT_NAME")
    )
    railway_override = os.environ.get("RAILWAY_LOG_LEVEL")
    if is_railway:
        if railway_override:
            level = railway_override.upper()
        elif level in ("DEBUG", "INFO"):
            level = "WARNING"

    # Validate log level - fall back to WARNING if invalid
    valid_levels = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
    if level not in valid_levels:
        print(
            f"WARNING: Invalid log level '{level}'. "
            f"Valid levels are: {', '.join(valid_levels)}. "
            f"Falling back to WARNING.",
            file=sys.stderr,
        )
        level = "WARNING"

    # Configure standard logging
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, level),
    )

    # Suppress noisy third-party library loggers
    # These libraries log at DEBUG/INFO level and can overwhelm log aggregators
    noisy_loggers = [
        "httpx",
        "httpcore",
        "websockets",
        "urllib3",
        "aiohttp",
        "asyncio",
        "hpack",
        "h2",
        "charset_normalizer",
        "apscheduler",  # Logs every job execution
        "sqlalchemy",   # Can be very verbose with queries
    ]
    for logger_name in noisy_loggers:
        logging.getLogger(logger_name).setLevel(logging.WARNING)

    # SQLAlchemy pool pre-ping logs connection resets at WARNING when recycling
    # stale connections. These are handled gracefully (pool_pre_ping=True) and
    # not actionable — suppress to ERROR to avoid log spam on Railway.
    logging.getLogger("sqlalchemy.pool").setLevel(logging.ERROR)

    # Configure structlog processors
    processors: list[Processor] = [
        filter_by_level,  # Drop DEBUG logs early on Railway (before other processors)
        structlog.contextvars.merge_contextvars,  # Merge context variables
        add_timestamp,  # Add timestamp
        add_log_level,  # Add log level
        add_message_from_event,  # So log UIs show event when message is missing
        structlog.stdlib.add_log_level_number,  # Add numeric log level
        structlog.stdlib.add_logger_name,  # Add logger name
        structlog.processors.StackInfoRenderer(),  # Add stack info for exceptions
    ]

    # Add renderer based on environment
    if settings.is_development():
        # Pretty console output for development
        # ConsoleRenderer handles exceptions itself, so don't add format_exc_info
        processors.append(structlog.dev.ConsoleRenderer(colors=True))
    else:
        # JSON output for production (better for log aggregation)
        # format_exc_info needed for JSON renderer to serialize exceptions
        processors.append(structlog.processors.format_exc_info)
        processors.append(structlog.processors.JSONRenderer())

    # Configure structlog
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.stdlib.BoundLogger,  # Use BoundLogger for sync code
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Get a structured logger instance.

    Creates a logger bound to the given name (typically __name__).
    The logger supports structured logging with key-value pairs.

    Args:
        name: Logger name (typically __name__ of the calling module).

    Returns:
        Bound logger instance.

    Example:
        ```python
        from polytrader.core.logging import get_logger

        logger = get_logger(__name__)

        # Structured logging
        logger.info(
            "order_submitted",
            symbol="BTCUSD",
            side="BUY",
            quantity=1.0,
            order_id="12345",
        )

        # With context
        logger = logger.bind(symbol="BTCUSD")
        logger.info("price_updated", price=50000.0)
        ```

    Usage patterns:
        - External API calls: Log request/response with timing
        - Trading decisions: Log signal, size, reason
        - State changes: Log position changes, mode changes
        - Errors: Always include full context
    """
    return structlog.get_logger(name)


def log_external_api_call(
    logger: structlog.stdlib.BoundLogger,
    method: str,
    url: str,
    status_code: int | None = None,
    latency_ms: float | None = None,
    error: str | None = None,
    **kwargs: Any,
) -> None:
    """Log an external API call with standard fields.

    Convenience function for logging external API calls consistently.

    Args:
        logger: Logger instance.
        method: HTTP method (GET, POST, etc.).
        url: API endpoint URL.
        status_code: HTTP status code (if available).
        latency_ms: Request latency in milliseconds.
        error: Error message if call failed.
        **kwargs: Additional context to log.

    Example:
        ```python
        logger = get_logger(__name__)
        log_external_api_call(
            logger,
            method="POST",
            url="/api/orders",
            status_code=200,
            latency_ms=45.2,
            order_id="12345",
        )
        ```
    """
    log_data = {
        "event": "api_call",
        "method": method,
        "url": url,
        **kwargs,
    }

    if status_code is not None:
        log_data["status_code"] = status_code

    if latency_ms is not None:
        log_data["latency_ms"] = latency_ms

    if error:
        log_data["error"] = error
        logger.error(**log_data)
    else:
        logger.info(**log_data)


def log_trading_decision(
    logger: structlog.stdlib.BoundLogger,
    event: str,
    symbol: str,
    direction: str,
    quantity: float | None = None,
    reason: str | None = None,
    **kwargs: Any,
) -> None:
    """Log a trading decision with standard fields.

    Convenience function for logging trading decisions consistently.

    Args:
        logger: Logger instance.
        event: Event type (e.g., "signal_generated", "order_created", "order_filled").
        symbol: Trading symbol.
        direction: Trade direction (BUY, SELL).
        quantity: Order quantity.
        reason: Reason for the decision.
        **kwargs: Additional context to log.

    Example:
        ```python
        logger = get_logger(__name__)
        log_trading_decision(
            logger,
            event="signal_generated",
            symbol="BTCUSD",
            direction="BUY",
            strength=0.8,
            reason="RSI oversold",
        )
        ```
    """
    log_data = {
        "event": event,
        "symbol": symbol,
        "direction": direction,
        **kwargs,
    }

    if quantity is not None:
        log_data["quantity"] = quantity

    if reason:
        log_data["reason"] = reason

    logger.info(**log_data)


def log_state_change(
    logger: structlog.stdlib.BoundLogger,
    event: str,
    old_state: str | None = None,
    new_state: str | None = None,
    **kwargs: Any,
) -> None:
    """Log a state change with standard fields.

    Convenience function for logging state transitions consistently.

    Args:
        logger: Logger instance.
        event: Event type (e.g., "position_updated", "order_status_changed").
        old_state: Previous state.
        new_state: New state.
        **kwargs: Additional context to log.

    Example:
        ```python
        logger = get_logger(__name__)
        log_state_change(
            logger,
            event="order_status_changed",
            old_state="PENDING",
            new_state="FILLED",
            order_id="12345",
        )
        ```
    """
    log_data = {
        "event": event,
        **kwargs,
    }

    if old_state:
        log_data["old_state"] = old_state

    if new_state:
        log_data["new_state"] = new_state

    logger.info(**log_data)


def log_signal_rejection(
    logger: structlog.stdlib.BoundLogger,
    reason: str,
    market_id: str,
    outcome_id: str,
    strategy_name: str,
    threshold_name: str | None = None,
    threshold_value: float | None = None,
    actual_value: float | None = None,
    **kwargs: Any,
) -> None:
    """Log when a signal is rejected/filtered out.

    Use this whenever a signal is filtered out by a threshold check.
    Provides consistent audit trail for debugging signal disappearance.

    Args:
        logger: Logger instance.
        reason: Short reason code (e.g., "below_min_strength", "insufficient_data").
        market_id: Market ID.
        outcome_id: Outcome ID (empty string if not applicable).
        strategy_name: Strategy that rejected (e.g., "trend", "momentum", "arbitrage").
        threshold_name: Name of the threshold (e.g., "min_strength", "min_momentum").
        threshold_value: The threshold value that was not met.
        actual_value: The actual value that was compared.
        **kwargs: Additional context to log.

    Example:
        ```python
        log_signal_rejection(
            logger,
            reason="below_min_strength",
            market_id="abc123",
            outcome_id="yes",
            strategy_name="trend",
            threshold_name="min_strength",
            threshold_value=0.6,
            actual_value=0.45,
        )
        ```
    """
    log_data: dict[str, Any] = {
        "reason": reason,
        "market_id": market_id,
        "outcome_id": outcome_id,
        "strategy_name": strategy_name,
    }

    if threshold_name is not None:
        log_data["threshold_name"] = threshold_name

    if threshold_value is not None:
        log_data["threshold_value"] = threshold_value

    if actual_value is not None:
        log_data["actual_value"] = actual_value

    log_data.update(kwargs)

    logger.info("signal_rejected", **log_data)


def log_risk_block(
    logger: structlog.stdlib.BoundLogger,
    rule_name: str,
    market_id: str,
    outcome_id: str | None = None,
    limit_value: Any = None,
    actual_value: Any = None,
    **kwargs: Any,
) -> None:
    """Log when a trade is blocked by risk limits.

    Call BEFORE raising RiskLimitExceededError to ensure audit trail.
    Uses WARNING level since risk blocks are business-critical events.

    Args:
        logger: Logger instance.
        rule_name: Risk rule that blocked (e.g., "max_position_size", "time_decay").
        market_id: Market ID (or category for category exposure).
        outcome_id: Outcome ID (if applicable).
        limit_value: The limit that was exceeded.
        actual_value: The actual value that exceeded the limit.
        **kwargs: Additional context to log.

    Example:
        ```python
        log_risk_block(
            logger,
            rule_name="max_position_size",
            market_id="abc123",
            outcome_id="yes",
            limit_value=Decimal("1000"),
            actual_value=Decimal("1500"),
        )
        raise RiskLimitExceededError(...)
        ```
    """
    log_data: dict[str, Any] = {
        "rule_name": rule_name,
        "market_id": market_id,
    }

    if outcome_id is not None:
        log_data["outcome_id"] = outcome_id

    if limit_value is not None:
        log_data["limit_value"] = str(limit_value) if hasattr(limit_value, "__str__") else limit_value

    if actual_value is not None:
        log_data["actual_value"] = str(actual_value) if hasattr(actual_value, "__str__") else actual_value

    log_data.update(kwargs)

    logger.warning("trade_blocked_by_risk", **log_data)


def log_position_update(
    logger: structlog.stdlib.BoundLogger,
    event: str,
    market_id: str,
    outcome_id: str,
    old_quantity: Any = None,
    new_quantity: Any = None,
    fill_price: Any = None,
    **kwargs: Any,
) -> None:
    """Log position state change after fill.

    Provides audit trail for position reconciliation and debugging.

    Args:
        logger: Logger instance.
        event: Event type (e.g., "position_updated_after_fill", "position_opened").
        market_id: Market ID.
        outcome_id: Outcome ID.
        old_quantity: Previous position quantity.
        new_quantity: New position quantity.
        fill_price: Price at which the fill occurred.
        **kwargs: Additional context (e.g., order_id, trade_id).

    Example:
        ```python
        log_position_update(
            logger,
            event="position_updated_after_fill",
            market_id="abc123",
            outcome_id="yes",
            old_quantity=Decimal("100"),
            new_quantity=Decimal("150"),
            fill_price=Decimal("0.65"),
            order_id="order123",
        )
        ```
    """
    log_data: dict[str, Any] = {
        "market_id": market_id,
        "outcome_id": outcome_id,
    }

    if old_quantity is not None:
        log_data["old_quantity"] = str(old_quantity)

    if new_quantity is not None:
        log_data["new_quantity"] = str(new_quantity)

    if fill_price is not None:
        log_data["fill_price"] = str(fill_price)

    log_data.update(kwargs)

    logger.info(event, **log_data)


class LogSampler:
    """Sample high-frequency logs to reduce noise.

    Use this for debug logs that fire per-market or per-signal to avoid
    overwhelming log aggregators (e.g., Railway's 500 logs/sec limit).

    Example:
        ```python
        from polytrader.core.logging import get_logger, LogSampler

        logger = get_logger(__name__)
        sampler = LogSampler(sample_rate=100)  # Log every 100th call

        for market in markets:
            # This only logs every 100th call
            sampler.debug(logger, "processing_market", market_id=market.id)
        ```
    """

    def __init__(self, sample_rate: int = 100):
        """Initialize sampler.

        Args:
            sample_rate: Log every Nth call. Default 100 means 1% sampling.
        """
        self.sample_rate = sample_rate
        self._counters: dict[str, int] = {}

    def _should_log(self, event: str) -> bool:
        """Check if this event should be logged based on sampling."""
        # Prevent unbounded growth of counters dict (memory optimization)
        # Each unique event string creates an entry; over time this can accumulate
        # 10K events × ~50 bytes ≈ 500KB - reset when exceeding threshold
        if len(self._counters) > 10000:
            self._counters.clear()
        count = self._counters.get(event, 0) + 1
        self._counters[event] = count
        return count % self.sample_rate == 1  # Log first, then every Nth

    def debug(
        self,
        logger: structlog.stdlib.BoundLogger,
        event: str,
        **kwargs: Any,
    ) -> None:
        """Sampled debug log."""
        if self._should_log(event):
            count = self._counters[event]
            logger.debug(event, _sample_count=count, **kwargs)

    def info(
        self,
        logger: structlog.stdlib.BoundLogger,
        event: str,
        **kwargs: Any,
    ) -> None:
        """Sampled info log."""
        if self._should_log(event):
            count = self._counters[event]
            logger.info(event, _sample_count=count, **kwargs)

    def warning(
        self,
        logger: structlog.stdlib.BoundLogger,
        event: str,
        **kwargs: Any,
    ) -> None:
        """Sampled warning log."""
        if self._should_log(event):
            count = self._counters[event]
            logger.warning(event, _sample_count=count, **kwargs)

    def error(
        self,
        logger: structlog.stdlib.BoundLogger,
        event: str,
        **kwargs: Any,
    ) -> None:
        """Sampled error log.

        Use for high-frequency errors (like cascading DB errors) to prevent
        log storms while still maintaining visibility.
        """
        if self._should_log(event):
            count = self._counters[event]
            logger.error(event, _sample_count=count, **kwargs)

    def get_counts(self) -> dict[str, int]:
        """Get event counts for diagnostics."""
        return self._counters.copy()

    def reset(self) -> None:
        """Reset all counters."""
        self._counters.clear()


# Global sampler for high-frequency logs (1% sampling)
_global_sampler = LogSampler(sample_rate=100)


def sampled_debug(
    logger: structlog.stdlib.BoundLogger,
    event: str,
    **kwargs: Any,
) -> None:
    """Log debug message with 1% sampling using global sampler.

    Use for high-frequency debug logs that would otherwise overwhelm
    log aggregators. Logs the first occurrence and then every 100th.
    """
    _global_sampler.debug(logger, event, **kwargs)


# Error sampler uses 10x lower rate - log every 10th error
# This prevents log storms while maintaining better visibility for errors
_error_sampler = LogSampler(sample_rate=10)


def sampled_warning(
    logger: structlog.stdlib.BoundLogger,
    event: str,
    **kwargs: Any,
) -> None:
    """Log warning message with 10% sampling (every 10th).

    Use for cascading warnings (like retries or transient failures)
    that would otherwise overwhelm log aggregators.
    """
    _error_sampler.warning(logger, event, **kwargs)


def sampled_error(
    logger: structlog.stdlib.BoundLogger,
    event: str,
    **kwargs: Any,
) -> None:
    """Log error message with 10% sampling (every 10th).

    Use for cascading errors (like DB transaction aborted errors)
    that would otherwise overwhelm log aggregators (Railway: 500/sec limit).
    Logs the first occurrence and then every 10th.
    """
    _error_sampler.error(logger, event, **kwargs)
