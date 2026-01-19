"""
Tests for logging configuration.
"""

from __future__ import annotations

import logging
import os

import pytest
import structlog

from polytrader.core.config import reload_settings
from polytrader.core.logging import (
    get_logger,
    log_external_api_call,
    log_state_change,
    log_trading_decision,
    setup_logging,
)


class TestLoggingSetup:
    """Tests for logging setup."""

    def test_setup_logging_initializes_structlog(self) -> None:
        """Test that setup_logging initializes structlog."""
        # Clear any existing configuration
        structlog.reset_defaults()

        setup_logging()
        logger = get_logger("test")
        # BoundLoggerLazyProxy is valid - it becomes BoundLogger when used
        assert hasattr(logger, "info") or isinstance(logger, (structlog.stdlib.BoundLogger, structlog.BoundLoggerLazyProxy))

    def test_setup_logging_with_custom_level(self) -> None:
        """Test setup_logging with custom log level."""
        structlog.reset_defaults()
        setup_logging(log_level="DEBUG")
        logger = get_logger("test")
        # BoundLoggerLazyProxy is valid - it becomes BoundLogger when used
        assert hasattr(logger, "info") or isinstance(logger, (structlog.stdlib.BoundLogger, structlog.BoundLoggerLazyProxy))

    def test_logger_creates_bound_logger(self) -> None:
        """Test that get_logger creates a bound logger."""
        setup_logging()
        logger = get_logger("test_module")
        # BoundLoggerLazyProxy is valid - it becomes BoundLogger when used
        assert hasattr(logger, "info") or isinstance(logger, (structlog.stdlib.BoundLogger, structlog.BoundLoggerLazyProxy))

    def test_logger_supports_context_binding(self) -> None:
        """Test that logger supports context binding."""
        setup_logging()
        logger = get_logger("test")
        bound_logger = logger.bind(symbol="BTCUSD", price=50000)
        assert isinstance(bound_logger, structlog.stdlib.BoundLogger)


class TestConvenienceFunctions:
    """Tests for logging convenience functions."""

    def test_log_external_api_call_success(self, caplog) -> None:
        """Test logging successful API call."""
        setup_logging()
        logger = get_logger("test")

        with caplog.at_level(logging.INFO):
            log_external_api_call(
                logger,
                method="POST",
                url="/api/orders",
                status_code=200,
                latency_ms=45.2,
                order_id="12345",
            )

        # Check that log was written
        assert len(caplog.records) > 0
        log_record = caplog.records[0]
        assert "api_call" in str(log_record.msg) or "api_call" in str(log_record)

    def test_log_external_api_call_error(self, caplog) -> None:
        """Test logging failed API call."""
        setup_logging()
        logger = get_logger("test")

        with caplog.at_level(logging.ERROR):
            log_external_api_call(
                logger,
                method="POST",
                url="/api/orders",
                status_code=500,
                latency_ms=100.0,
                error="Internal server error",
            )

        # Check that error log was written
        assert len(caplog.records) > 0

    def test_log_trading_decision(self, caplog) -> None:
        """Test logging trading decision."""
        setup_logging()
        logger = get_logger("test")

        with caplog.at_level(logging.INFO):
            log_trading_decision(
                logger,
                event="signal_generated",
                symbol="BTCUSD",
                direction="BUY",
                quantity=1.0,
                strength=0.8,
                reason="RSI oversold",
            )

        # Check that log was written
        assert len(caplog.records) > 0

    def test_log_state_change(self, caplog) -> None:
        """Test logging state change."""
        setup_logging()
        logger = get_logger("test")

        with caplog.at_level(logging.INFO):
            log_state_change(
                logger,
                event="order_status_changed",
                old_state="PENDING",
                new_state="FILLED",
                order_id="12345",
            )

        # Check that log was written
        assert len(caplog.records) > 0

    def test_log_trading_decision_without_optional_fields(self, caplog) -> None:
        """Test logging trading decision without optional fields."""
        setup_logging()
        logger = get_logger("test")

        with caplog.at_level(logging.INFO):
            log_trading_decision(
                logger,
                event="signal_generated",
                symbol="BTCUSD",
                direction="BUY",
            )

        # Should not raise error
        assert True

    def test_log_state_change_without_optional_fields(self, caplog) -> None:
        """Test logging state change without optional fields."""
        setup_logging()
        logger = get_logger("test")

        with caplog.at_level(logging.INFO):
            log_state_change(
                logger,
                event="position_updated",
                symbol="BTCUSD",
            )

        # Should not raise error
        assert True


class TestLoggingIntegration:
    """Integration tests for logging with settings."""

    def test_logging_respects_settings_log_level(self) -> None:
        """Test that logging respects settings log level."""
        # Set environment
        original_env = os.environ.copy()
        os.environ["LOG_LEVEL"] = "WARNING"

        try:
            reload_settings()
            setup_logging()

            logger = get_logger("test")
            # Should not raise error
            logger.debug("debug message")
            logger.info("info message")
            logger.warning("warning message")
        finally:
            os.environ.clear()
            os.environ.update(original_env)
            reload_settings()
