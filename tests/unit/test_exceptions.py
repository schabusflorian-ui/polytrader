"""
Tests for exception hierarchy.
"""

from __future__ import annotations

import pytest

from polytrader.core.exceptions import (
    BrokerConnectionError,
    BrokerTimeoutError,
    ConfigurationError,
    DataError,
    DataNotFoundError,
    DataQualityError,
    ExecutionError,
    InsufficientEquityError,
    OrderRejectedError,
    PolytraderError,
    RiskError,
    RiskLimitExceededError,
    SignalError,
    ValidationError,
)


class TestExceptionHierarchy:
    """Tests for exception inheritance."""

    def test_base_exception(self) -> None:
        """Test PolytraderError is base exception."""
        error = PolytraderError("Test error")
        assert isinstance(error, Exception)
        assert str(error) == "Test error"

    def test_exception_with_context(self) -> None:
        """Test exception with context dictionary."""
        error = PolytraderError(
            "Test error",
            context={"symbol": "BTCUSD", "price": "50000"},
        )
        assert "symbol=BTCUSD" in str(error)
        assert "price=50000" in str(error)

    def test_data_error_inheritance(self) -> None:
        """Test DataError inherits from PolytraderError."""
        error = DataError("Data error")
        assert isinstance(error, PolytraderError)

    def test_data_not_found_error_inheritance(self) -> None:
        """Test DataNotFoundError inherits from DataError."""
        error = DataNotFoundError("Data not found")
        assert isinstance(error, DataError)
        assert isinstance(error, PolytraderError)

    def test_data_quality_error_inheritance(self) -> None:
        """Test DataQualityError inherits from DataError."""
        error = DataQualityError("Data quality issue")
        assert isinstance(error, DataError)
        assert isinstance(error, PolytraderError)

    def test_signal_error_inheritance(self) -> None:
        """Test SignalError inherits from PolytraderError."""
        error = SignalError("Signal error")
        assert isinstance(error, PolytraderError)

    def test_risk_error_inheritance(self) -> None:
        """Test RiskError inherits from PolytraderError."""
        error = RiskError("Risk error")
        assert isinstance(error, PolytraderError)

    def test_risk_limit_exceeded_error_inheritance(self) -> None:
        """Test RiskLimitExceededError inherits from RiskError."""
        error = RiskLimitExceededError("Limit exceeded")
        assert isinstance(error, RiskError)
        assert isinstance(error, PolytraderError)

    def test_insufficient_equity_error_inheritance(self) -> None:
        """Test InsufficientEquityError inherits from RiskError."""
        error = InsufficientEquityError("Insufficient equity")
        assert isinstance(error, RiskError)
        assert isinstance(error, PolytraderError)

    def test_execution_error_inheritance(self) -> None:
        """Test ExecutionError inherits from PolytraderError."""
        error = ExecutionError("Execution error")
        assert isinstance(error, PolytraderError)

    def test_order_rejected_error_inheritance(self) -> None:
        """Test OrderRejectedError inherits from ExecutionError."""
        error = OrderRejectedError("Order rejected")
        assert isinstance(error, ExecutionError)
        assert isinstance(error, PolytraderError)

    def test_broker_connection_error_inheritance(self) -> None:
        """Test BrokerConnectionError inherits from ExecutionError."""
        error = BrokerConnectionError("Connection failed")
        assert isinstance(error, ExecutionError)
        assert isinstance(error, PolytraderError)

    def test_broker_timeout_error_inheritance(self) -> None:
        """Test BrokerTimeoutError inherits from ExecutionError."""
        error = BrokerTimeoutError("Timeout")
        assert isinstance(error, ExecutionError)
        assert isinstance(error, PolytraderError)

    def test_configuration_error_inheritance(self) -> None:
        """Test ConfigurationError inherits from PolytraderError."""
        error = ConfigurationError("Config error")
        assert isinstance(error, PolytraderError)

    def test_validation_error_inheritance(self) -> None:
        """Test ValidationError inherits from PolytraderError."""
        error = ValidationError("Validation error")
        assert isinstance(error, PolytraderError)
