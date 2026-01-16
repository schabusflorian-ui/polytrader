"""
Tests for core types and enumerations.
"""

from __future__ import annotations

import pytest

from polytrader.core.types import (
    OrderSide,
    OrderStatus,
    OrderType,
    PositionDirection,
    SignalDirection,
    Timeframe,
)


class TestOrderSide:
    """Tests for OrderSide enum."""

    def test_buy_side(self) -> None:
        """Test BUY side value and string representation."""
        assert OrderSide.BUY == 1
        assert str(OrderSide.BUY) == "BUY"

    def test_sell_side(self) -> None:
        """Test SELL side value and string representation."""
        assert OrderSide.SELL == -1
        assert str(OrderSide.SELL) == "SELL"


class TestOrderType:
    """Tests for OrderType enum."""

    def test_order_types(self) -> None:
        """Test all order types exist and have correct values."""
        assert OrderType.MARKET.value == "MARKET"
        assert OrderType.LIMIT.value == "LIMIT"
        assert OrderType.STOP.value == "STOP"
        assert OrderType.STOP_LIMIT.value == "STOP_LIMIT"

    def test_string_representation(self) -> None:
        """Test string representation of order types."""
        assert str(OrderType.MARKET) == "MARKET"
        assert str(OrderType.LIMIT) == "LIMIT"


class TestOrderStatus:
    """Tests for OrderStatus enum."""

    def test_all_statuses_exist(self) -> None:
        """Test all order statuses are defined."""
        assert OrderStatus.PENDING
        assert OrderStatus.SUBMITTED
        assert OrderStatus.ACKNOWLEDGED
        assert OrderStatus.PARTIALLY_FILLED
        assert OrderStatus.FILLED
        assert OrderStatus.CANCELLED
        assert OrderStatus.REJECTED
        assert OrderStatus.EXPIRED

    def test_terminal_statuses(self) -> None:
        """Test terminal status detection."""
        assert OrderStatus.FILLED.is_terminal()
        assert OrderStatus.CANCELLED.is_terminal()
        assert OrderStatus.REJECTED.is_terminal()
        assert OrderStatus.EXPIRED.is_terminal()
        assert not OrderStatus.PENDING.is_terminal()
        assert not OrderStatus.SUBMITTED.is_terminal()

    def test_active_statuses(self) -> None:
        """Test active status detection."""
        assert OrderStatus.SUBMITTED.is_active()
        assert OrderStatus.ACKNOWLEDGED.is_active()
        assert OrderStatus.PARTIALLY_FILLED.is_active()
        assert not OrderStatus.PENDING.is_active()
        assert not OrderStatus.FILLED.is_active()


class TestPositionDirection:
    """Tests for PositionDirection enum."""

    def test_from_quantity_long(self) -> None:
        """Test direction from positive quantity."""
        assert PositionDirection.from_quantity(1.0) == PositionDirection.LONG
        assert PositionDirection.from_quantity(0.5) == PositionDirection.LONG

    def test_from_quantity_short(self) -> None:
        """Test direction from negative quantity."""
        assert PositionDirection.from_quantity(-1.0) == PositionDirection.SHORT
        assert PositionDirection.from_quantity(-0.5) == PositionDirection.SHORT

    def test_from_quantity_flat(self) -> None:
        """Test direction from zero quantity."""
        assert PositionDirection.from_quantity(0.0) == PositionDirection.FLAT

    def test_string_representation(self) -> None:
        """Test string representation."""
        assert str(PositionDirection.LONG) == "LONG"
        assert str(PositionDirection.SHORT) == "SHORT"
        assert str(PositionDirection.FLAT) == "FLAT"


class TestSignalDirection:
    """Tests for SignalDirection enum."""

    def test_signal_directions(self) -> None:
        """Test all signal directions."""
        assert SignalDirection.LONG == 1
        assert SignalDirection.SHORT == -1
        assert SignalDirection.NEUTRAL == 0

    def test_string_representation(self) -> None:
        """Test string representation."""
        assert str(SignalDirection.LONG) == "LONG"
        assert str(SignalDirection.SHORT) == "SHORT"
        assert str(SignalDirection.NEUTRAL) == "NEUTRAL"


class TestTimeframe:
    """Tests for Timeframe enum."""

    def test_timeframes_exist(self) -> None:
        """Test common timeframes are defined."""
        assert Timeframe.MINUTE_1
        assert Timeframe.MINUTE_5
        assert Timeframe.HOUR_1
        assert Timeframe.DAY_1

    def test_string_representation(self) -> None:
        """Test string representation."""
        assert str(Timeframe.MINUTE_1) == "1m"
        assert str(Timeframe.HOUR_1) == "1h"
        assert str(Timeframe.DAY_1) == "1d"
