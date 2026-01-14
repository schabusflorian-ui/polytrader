"""Tests for core domain models."""

from decimal import Decimal
from datetime import datetime, UTC
from uuid import uuid4

import pytest

from polytrader.core import (
    Balance,
    Market,
    MarketStatus,
    Order,
    OrderBook,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    Quote,
    Signal,
    Trade,
)


class TestOrder:
    """Tests for Order model."""

    def test_create_market_order(self) -> None:
        """Test creating a market order."""
        order = Order(
            market_id="test-market",
            exchange="test",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            size=Decimal("10"),
        )
        assert order.market_id == "test-market"
        assert order.side == OrderSide.BUY
        assert order.order_type == OrderType.MARKET
        assert order.size == Decimal("10")
        assert order.price is None
        assert order.status == OrderStatus.PENDING

    def test_create_limit_order(self) -> None:
        """Test creating a limit order."""
        order = Order(
            market_id="test-market",
            exchange="test",
            side=OrderSide.SELL,
            order_type=OrderType.LIMIT,
            size=Decimal("5"),
            price=Decimal("0.75"),
        )
        assert order.price == Decimal("0.75")
        assert order.order_type == OrderType.LIMIT

    def test_limit_order_requires_price(self) -> None:
        """Test that limit orders require a price."""
        with pytest.raises(ValueError, match="Limit orders must have a price"):
            Order(
                market_id="test-market",
                exchange="test",
                side=OrderSide.BUY,
                order_type=OrderType.LIMIT,
                size=Decimal("10"),
            )

    def test_order_fill(self) -> None:
        """Test updating order with fill."""
        order = Order(
            market_id="test-market",
            exchange="test",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            size=Decimal("10"),
        )

        filled_order = order.with_fill(Decimal("5"), Decimal("0.50"))
        assert filled_order.filled_size == Decimal("5")
        assert filled_order.average_fill_price == Decimal("0.50")
        assert filled_order.status == OrderStatus.PARTIALLY_FILLED

        fully_filled = filled_order.with_fill(Decimal("5"), Decimal("0.52"))
        assert fully_filled.filled_size == Decimal("10")
        assert fully_filled.status == OrderStatus.FILLED
        # Average price should be weighted
        assert fully_filled.average_fill_price == Decimal("0.51")


class TestPosition:
    """Tests for Position model."""

    def test_create_position(self) -> None:
        """Test creating a position."""
        position = Position(
            market_id="test-market",
            exchange="test",
        )
        assert position.size == Decimal("0")
        assert position.is_flat
        assert position.side.value == "flat"

    def test_position_with_trade(self) -> None:
        """Test updating position with trade."""
        position = Position(
            market_id="test-market",
            exchange="test",
        )

        trade = Trade(
            order_id=uuid4(),
            market_id="test-market",
            exchange="test",
            side=OrderSide.BUY,
            size=Decimal("10"),
            price=Decimal("0.50"),
        )

        new_position = position.with_trade(trade)
        assert new_position.size == Decimal("10")
        assert new_position.average_entry_price == Decimal("0.50")
        assert not new_position.is_flat
        assert new_position.side.value == "long"

    def test_position_unrealized_pnl(self) -> None:
        """Test unrealized P&L calculation."""
        position = Position(
            market_id="test-market",
            exchange="test",
            size=Decimal("10"),
            average_entry_price=Decimal("0.50"),
        )

        # Price went up
        pnl = position.unrealized_pnl(Decimal("0.60"))
        assert pnl == Decimal("1.0")  # 10 * (0.60 - 0.50)

        # Price went down
        pnl = position.unrealized_pnl(Decimal("0.40"))
        assert pnl == Decimal("-1.0")


class TestOrderBook:
    """Tests for OrderBook model."""

    def test_orderbook_properties(self) -> None:
        """Test order book properties."""
        orderbook = OrderBook(
            market_id="test-market",
            bids=[(Decimal("0.49"), Decimal("100")), (Decimal("0.48"), Decimal("200"))],
            asks=[(Decimal("0.51"), Decimal("100")), (Decimal("0.52"), Decimal("200"))],
        )

        assert orderbook.best_bid == Decimal("0.49")
        assert orderbook.best_ask == Decimal("0.51")
        assert orderbook.spread == Decimal("0.02")
        assert orderbook.mid_price == Decimal("0.50")


class TestBalance:
    """Tests for Balance model."""

    def test_create_balance(self) -> None:
        """Test creating a balance."""
        balance = Balance(
            total=Decimal("1000"),
            available=Decimal("800"),
            reserved=Decimal("200"),
        )
        assert balance.total == Decimal("1000")
        assert balance.available == Decimal("800")
        assert balance.reserved == Decimal("200")

    def test_balance_validation(self) -> None:
        """Test balance validation."""
        with pytest.raises(ValueError, match="Available balance cannot exceed total"):
            Balance(
                total=Decimal("1000"),
                available=Decimal("1500"),
            )


class TestSignal:
    """Tests for Signal model."""

    def test_create_signal(self) -> None:
        """Test creating a signal."""
        signal = Signal(
            strategy_id="momentum_1",
            market_id="test-market",
            side=OrderSide.BUY,
            strength=Decimal("0.8"),
            reason="Strong momentum detected",
        )
        assert signal.side == OrderSide.BUY
        assert signal.strength == Decimal("0.8")
        assert signal.reason == "Strong momentum detected"


class TestEnums:
    """Tests for enums."""

    def test_order_side_opposite(self) -> None:
        """Test OrderSide opposite property."""
        assert OrderSide.BUY.opposite == OrderSide.SELL
        assert OrderSide.SELL.opposite == OrderSide.BUY

    def test_order_status_terminal(self) -> None:
        """Test OrderStatus terminal property."""
        assert OrderStatus.FILLED.is_terminal
        assert OrderStatus.CANCELLED.is_terminal
        assert not OrderStatus.OPEN.is_terminal
        assert not OrderStatus.PENDING.is_terminal

    def test_order_status_active(self) -> None:
        """Test OrderStatus active property."""
        assert OrderStatus.OPEN.is_active
        assert OrderStatus.PENDING.is_active
        assert OrderStatus.PARTIALLY_FILLED.is_active
        assert not OrderStatus.FILLED.is_active
