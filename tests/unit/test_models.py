"""
Tests for core domain models.
"""

from __future__ import annotations

from decimal import Decimal
from datetime import datetime

import pytest
from pydantic import ValidationError as PydanticValidationError

from polytrader.core.exceptions import ValidationError as PolytraderValidationError
from polytrader.core.models import Account, OHLCVBar, Order, Position, Signal, Trade
from polytrader.core.types import (
    OrderSide,
    OrderStatus,
    OrderType,
    PositionDirection,
    SignalDirection,
    Timeframe,
)


class TestOHLCVBar:
    """Tests for OHLCVBar model."""

    def test_create_valid_bar(self, sample_ohlcv_bar: OHLCVBar) -> None:
        """Test creating a valid OHLCV bar."""
        assert sample_ohlcv_bar.symbol == "BTCUSD"
        assert sample_ohlcv_bar.open == Decimal("50000")
        assert sample_ohlcv_bar.high == Decimal("51000")
        assert sample_ohlcv_bar.low == Decimal("49000")
        assert sample_ohlcv_bar.close == Decimal("50500")
        assert sample_ohlcv_bar.volume == Decimal("100")

    def test_high_must_be_highest(self) -> None:
        """Test that high must be >= all other prices."""
        with pytest.raises(PolytraderValidationError, match="high.*must be >= max"):
            OHLCVBar(
                symbol="BTCUSD",
                timestamp=datetime(2024, 1, 1, 12, 0, 0),
                timeframe=Timeframe.HOUR_1,
                open=Decimal("50000"),
                high=Decimal("49000"),  # Invalid: high < open
                low=Decimal("49000"),
                close=Decimal("50500"),
                volume=Decimal("100"),
            )

    def test_low_must_be_lowest(self) -> None:
        """Test that low must be <= all other prices."""
        # When low > high, the high validation fails first (checks high >= max)
        # So we check for either validation error message
        with pytest.raises(PolytraderValidationError, match="(low.*must be <= min|high.*must be >= max)"):
            OHLCVBar(
                symbol="BTCUSD",
                timestamp=datetime(2024, 1, 1, 12, 0, 0),
                timeframe=Timeframe.HOUR_1,
                open=Decimal("50000"),
                high=Decimal("51000"),
                low=Decimal("52000"),  # Invalid: low > high
                close=Decimal("50500"),
                volume=Decimal("100"),
            )

    def test_volume_can_be_zero(self) -> None:
        """Test that volume can be zero."""
        bar = OHLCVBar(
            symbol="BTCUSD",
            timestamp=datetime(2024, 1, 1, 12, 0, 0),
            timeframe=Timeframe.HOUR_1,
            open=Decimal("50000"),
            high=Decimal("51000"),
            low=Decimal("49000"),
            close=Decimal("50500"),
            volume=Decimal("0"),
        )
        assert bar.volume == Decimal("0")

    def test_bar_is_immutable(self, sample_ohlcv_bar: OHLCVBar) -> None:
        """Test that OHLCVBar is immutable."""
        with pytest.raises(Exception):  # Pydantic frozen model raises exception
            sample_ohlcv_bar.symbol = "ETHUSD"  # type: ignore


class TestOrder:
    """Tests for Order model."""

    def test_create_market_order(self) -> None:
        """Test creating a market order."""
        order = Order(
            symbol="BTCUSD",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("1.0"),
        )
        assert order.symbol == "BTCUSD"
        assert order.side == OrderSide.BUY
        assert order.order_type == OrderType.MARKET
        assert order.status == OrderStatus.PENDING
        assert order.price is None  # Market orders don't need price

    def test_create_limit_order_requires_price(self) -> None:
        """Test that limit orders require a price."""
        with pytest.raises(PolytraderValidationError, match="price is required"):
            Order(
                symbol="BTCUSD",
                side=OrderSide.BUY,
                order_type=OrderType.LIMIT,
                quantity=Decimal("1.0"),
                # price is missing
            )

    def test_create_limit_order_with_price(self) -> None:
        """Test creating a limit order with price."""
        order = Order(
            symbol="BTCUSD",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("1.0"),
            price=Decimal("50000"),
        )
        assert order.price == Decimal("50000")

    def test_remaining_quantity(self, sample_order: Order) -> None:
        """Test remaining quantity calculation."""
        assert sample_order.remaining_quantity() == Decimal("1.0")
        sample_order.filled_quantity = Decimal("0.5")
        assert sample_order.remaining_quantity() == Decimal("0.5")

    def test_is_filled(self, sample_order: Order) -> None:
        """Test is_filled method."""
        assert not sample_order.is_filled()
        sample_order.filled_quantity = Decimal("1.0")
        assert sample_order.is_filled()
        sample_order.filled_quantity = Decimal("1.5")  # Over-filled
        assert sample_order.is_filled()

    def test_filled_quantity_cannot_exceed_quantity(self) -> None:
        """Test that filled quantity cannot exceed order quantity."""
        with pytest.raises(PolytraderValidationError, match="filled_quantity.*cannot exceed"):
            Order(
                symbol="BTCUSD",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=Decimal("1.0"),
                filled_quantity=Decimal("1.5"),  # Invalid
            )

    def test_order_is_mutable(self, sample_order: Order) -> None:
        """Test that Order is mutable (can update status)."""
        sample_order.status = OrderStatus.FILLED
        assert sample_order.status == OrderStatus.FILLED


class TestPosition:
    """Tests for Position model."""

    def test_create_long_position(self) -> None:
        """Test creating a long position."""
        position = Position(
            symbol="BTCUSD",
            quantity=Decimal("1.0"),
            entry_price=Decimal("50000"),
            current_price=Decimal("50500"),
        )
        assert position.direction() == PositionDirection.LONG
        assert not position.is_flat()

    def test_create_short_position(self) -> None:
        """Test creating a short position."""
        position = Position(
            symbol="BTCUSD",
            quantity=Decimal("-1.0"),
            entry_price=Decimal("50000"),
            current_price=Decimal("49500"),
        )
        assert position.direction() == PositionDirection.SHORT
        assert not position.is_flat()

    def test_create_flat_position(self) -> None:
        """Test creating a flat position."""
        position = Position(
            symbol="BTCUSD",
            quantity=Decimal("0"),
        )
        assert position.direction() == PositionDirection.FLAT
        assert position.is_flat()

    def test_unrealized_pnl_long_profit(self) -> None:
        """Test unrealized P&L calculation for profitable long position."""
        position = Position(
            symbol="BTCUSD",
            quantity=Decimal("1.0"),
            entry_price=Decimal("50000"),
            current_price=Decimal("50500"),
        )
        pnl = position.unrealized_pnl()
        assert pnl == Decimal("500")  # (50500 - 50000) * 1.0

    def test_unrealized_pnl_short_profit(self) -> None:
        """Test unrealized P&L calculation for profitable short position."""
        position = Position(
            symbol="BTCUSD",
            quantity=Decimal("-1.0"),
            entry_price=Decimal("50000"),
            current_price=Decimal("49500"),
        )
        pnl = position.unrealized_pnl()
        assert pnl == Decimal("500")  # (49500 - 50000) * -1.0 = 500

    def test_unrealized_pnl_requires_prices(self) -> None:
        """Test that unrealized P&L requires entry and current prices."""
        position = Position(
            symbol="BTCUSD",
            quantity=Decimal("1.0"),
        )
        assert position.unrealized_pnl() is None

    def test_unrealized_pnl_flat_position(self) -> None:
        """Test that flat positions have no P&L."""
        position = Position(
            symbol="BTCUSD",
            quantity=Decimal("0"),
            entry_price=Decimal("50000"),
            current_price=Decimal("50500"),
        )
        assert position.unrealized_pnl() is None


class TestTrade:
    """Tests for Trade model."""

    def test_create_trade(self) -> None:
        """Test creating a trade."""
        trade = Trade(
            order_id="order-123",
            symbol="BTCUSD",
            side=OrderSide.BUY,
            quantity=Decimal("1.0"),
            price=Decimal("50000"),
            fee=Decimal("10"),
        )
        assert trade.order_id == "order-123"
        assert trade.symbol == "BTCUSD"
        assert trade.quantity == Decimal("1.0")
        assert trade.price == Decimal("50000")
        assert trade.fee == Decimal("10")

    def test_gross_value(self) -> None:
        """Test gross value calculation."""
        trade = Trade(
            order_id="order-123",
            symbol="BTCUSD",
            side=OrderSide.BUY,
            quantity=Decimal("1.0"),
            price=Decimal("50000"),
        )
        assert trade.gross_value() == Decimal("50000")

    def test_net_value(self) -> None:
        """Test net value calculation (after fees)."""
        trade = Trade(
            order_id="order-123",
            symbol="BTCUSD",
            side=OrderSide.BUY,
            quantity=Decimal("1.0"),
            price=Decimal("50000"),
            fee=Decimal("10"),
        )
        assert trade.net_value() == Decimal("49990")  # 50000 - 10

    def test_trade_is_immutable(self) -> None:
        """Test that Trade is immutable."""
        trade = Trade(
            order_id="order-123",
            symbol="BTCUSD",
            side=OrderSide.BUY,
            quantity=Decimal("1.0"),
            price=Decimal("50000"),
        )
        with pytest.raises(Exception):  # Pydantic frozen model
            trade.quantity = Decimal("2.0")  # type: ignore


class TestSignal:
    """Tests for Signal model."""

    def test_create_signal(self) -> None:
        """Test creating a signal."""
        signal = Signal(
            symbol="BTCUSD",
            direction=SignalDirection.LONG,
            strength=0.8,
        )
        assert signal.symbol == "BTCUSD"
        assert signal.direction == SignalDirection.LONG
        assert signal.strength == 0.8
        assert signal.is_actionable()

    def test_signal_strength_range(self) -> None:
        """Test that signal strength must be in [0.0, 1.0]."""
        # Valid strength
        signal = Signal(
            symbol="BTCUSD",
            direction=SignalDirection.LONG,
            strength=0.5,
        )
        assert signal.strength == 0.5

        # Invalid: strength > 1.0
        with pytest.raises(PydanticValidationError):
            Signal(
                symbol="BTCUSD",
                direction=SignalDirection.LONG,
                strength=1.5,  # Invalid
            )

        # Invalid: strength < 0.0
        with pytest.raises(PydanticValidationError):
            Signal(
                symbol="BTCUSD",
                direction=SignalDirection.LONG,
                strength=-0.1,  # Invalid
            )

    def test_neutral_signal_not_actionable(self) -> None:
        """Test that neutral signals are not actionable."""
        signal = Signal(
            symbol="BTCUSD",
            direction=SignalDirection.NEUTRAL,
            strength=0.0,
        )
        assert not signal.is_actionable()

    def test_signal_is_immutable(self) -> None:
        """Test that Signal is immutable."""
        signal = Signal(
            symbol="BTCUSD",
            direction=SignalDirection.LONG,
            strength=0.8,
        )
        with pytest.raises(Exception):  # Pydantic frozen model
            signal.strength = 0.9  # type: ignore


class TestAccount:
    """Tests for Account model."""

    def test_create_account(self) -> None:
        """Test creating an account."""
        account = Account(
            account_id="acc-123",
            equity=Decimal("100000"),
            cash=Decimal("50000"),
            margin_used=Decimal("0"),
            margin_available=Decimal("50000"),
        )
        assert account.account_id == "acc-123"
        assert account.equity == Decimal("100000")
        assert account.cash == Decimal("50000")

    def test_buying_power(self) -> None:
        """Test buying power calculation."""
        account = Account(
            account_id="acc-123",
            equity=Decimal("100000"),
            cash=Decimal("50000"),
            margin_available=Decimal("50000"),
        )
        assert account.buying_power() == Decimal("100000")  # 50000 + 50000

    def test_account_is_mutable(self) -> None:
        """Test that Account is mutable."""
        account = Account(
            account_id="acc-123",
            equity=Decimal("100000"),
            cash=Decimal("100000"),
        )
        account.equity = Decimal("110000")
        assert account.equity == Decimal("110000")
