"""
Tests for Simulator.
"""

import pytest
from decimal import Decimal

from polytrader.backtest.simulator import Simulator, FillResult
from polytrader.core.models import Order
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderType


def test_calculate_fee():
    """Test fee calculation."""
    simulator = Simulator(fee_rate=Decimal("0.025"), enable_fees=True, gas_fee_per_trade=Decimal("0"))

    trade_value = Decimal("100")
    fee = simulator.calculate_fee(trade_value)

    assert fee == Decimal("2.5")  # 2.5% of 100


def test_calculate_fee_disabled():
    """Test fee calculation when disabled."""
    simulator = Simulator(enable_fees=False, gas_fee_per_trade=Decimal("0"))

    trade_value = Decimal("100")
    fee = simulator.calculate_fee(trade_value)

    assert fee == Decimal("0")


def test_simulate_market_fill_buy():
    """Test market order fill for buy."""
    simulator = Simulator(enable_slippage=False, enable_fees=True)

    order = Order(
        market_id="test_market",
        outcome_id="test_outcome",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("10"),
    )

    orderbook = OrderbookSnapshot(
        market_id="test_market",
        outcome_id="test_outcome",
        best_ask_price=Decimal("0.50"),
        best_ask_size=Decimal("100"),
    )

    result = simulator.simulate_fill(order, orderbook, Decimal("0.50"))

    assert result.trade is not None
    assert result.filled_quantity == Decimal("10")
    assert result.fill_price == Decimal("0.50")
    assert result.fee > Decimal("0")  # Fee should be applied


def test_simulate_market_fill_sell():
    """Test market order fill for sell."""
    simulator = Simulator(enable_slippage=False, enable_fees=True)

    order = Order(
        market_id="test_market",
        outcome_id="test_outcome",
        side=OrderSide.SELL,
        order_type=OrderType.MARKET,
        quantity=Decimal("10"),
    )

    orderbook = OrderbookSnapshot(
        market_id="test_market",
        outcome_id="test_outcome",
        best_bid_price=Decimal("0.50"),
        best_bid_size=Decimal("100"),
    )

    result = simulator.simulate_fill(order, orderbook, Decimal("0.50"))

    assert result.trade is not None
    assert result.filled_quantity == Decimal("10")
    assert result.fill_price == Decimal("0.50")


def test_simulate_limit_fill_better_price():
    """Test limit order fill when limit price is better."""
    simulator = Simulator(enable_slippage=False, enable_fees=True)

    # Buy order with limit price at or better than market
    # For a BUY order, limit price must be >= market ask to fill
    order = Order(
        market_id="test_market",
        outcome_id="test_outcome",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal("10"),
        price=Decimal("0.51"),  # >= market ask of 0.50, so it will fill
    )

    orderbook = OrderbookSnapshot(
        market_id="test_market",
        outcome_id="test_outcome",
        best_ask_price=Decimal("0.50"),
        best_bid_price=Decimal("0.49"),
    )

    result = simulator.simulate_fill(order, orderbook, Decimal("0.50"))

    # Should fill at market price (0.50) or limit price (0.51), whichever is better
    assert result.trade is not None
    assert result.fill_price <= order.price
    assert result.fill_price >= Decimal("0.50")  # Should fill at or better than market


def test_simulate_limit_fill_worse_price():
    """Test limit order that doesn't fill due to worse price."""
    simulator = Simulator(enable_slippage=False, enable_fees=True)

    # Buy order with limit price worse than market
    order = Order(
        market_id="test_market",
        outcome_id="test_outcome",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal("10"),
        price=Decimal("0.45"),  # Worse than market ask of 0.50
    )

    orderbook = OrderbookSnapshot(
        market_id="test_market",
        outcome_id="test_outcome",
        best_ask_price=Decimal("0.50"),
    )

    result = simulator.simulate_fill(order, orderbook, Decimal("0.50"))

    # Should not fill
    assert result.trade is None
    assert result.filled_quantity == Decimal("0")


def test_simulate_partial_fill():
    """Test partial fill when order size exceeds liquidity."""
    simulator = Simulator(enable_slippage=False, enable_fees=True)

    order = Order(
        market_id="test_market",
        outcome_id="test_outcome",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("100"),  # Large order
    )

    orderbook = OrderbookSnapshot(
        market_id="test_market",
        outcome_id="test_outcome",
        best_ask_price=Decimal("0.50"),
        best_ask_size=Decimal("50"),  # Limited liquidity
    )

    result = simulator.simulate_fill(order, orderbook, Decimal("0.50"))

    assert result.trade is not None
    assert result.filled_quantity == Decimal("50")  # Partial fill
    assert result.is_partial is True


def test_slippage_calculation():
    """Test slippage calculation."""
    simulator = Simulator(slippage_bps=10, enable_slippage=True)  # 0.1% slippage

    order = Order(
        market_id="test_market",
        outcome_id="test_outcome",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("10"),
    )

    orderbook = OrderbookSnapshot(
        market_id="test_market",
        outcome_id="test_outcome",
        best_ask_price=Decimal("0.50"),
        best_ask_size=Decimal("100"),
    )

    base_price = Decimal("0.50")
    slippage = simulator.calculate_slippage(order, orderbook, base_price)

    # Slippage should be positive (cost increase)
    assert slippage >= Decimal("0")
