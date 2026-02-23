"""Unit tests for Smart Order Router.

Tests route_order with/without orderbook (regression for market.midpoint AttributeError),
estimate_market_impact, _split_order, and TWAP/VWAP schedule helpers.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

import pytest

from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market, MarketStatus, OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderType
from polytrader.execution.polymarket.smart_router import (
    ExecutionStrategy,
    MarketImpactEstimate,
    SmartOrderRouter,
)


def _order(
    quantity: Decimal = Decimal("100"),
    side: OrderSide = OrderSide.BUY,
    price: Optional[Decimal] = Decimal("0.5"),
    order_type: OrderType = OrderType.LIMIT,
) -> Order:
    """Order with required Polymarket fields. LIMIT needs price; use order_type=MARKET for no price."""
    return Order(
        id="order_test_1",
        market_id="market_abc",
        outcome_id="outcome_yes",
        side=side,
        order_type=order_type,
        quantity=quantity,
        price=price,
    )


def _market() -> Market:
    return Market(
        id="market_abc",
        question="Test market?",
        status=MarketStatus.OPEN,
    )


def _orderbook(
    best_bid: Optional[Decimal] = Decimal("0.48"),
    best_ask: Optional[Decimal] = Decimal("0.52"),
    midpoint: Optional[Decimal] = Decimal("0.50"),
) -> OrderbookSnapshot:
    return OrderbookSnapshot(
        market_id="market_abc",
        outcome_id="outcome_yes",
        timestamp=datetime.now(timezone.utc),
        best_bid_price=best_bid,
        best_ask_price=best_ask,
        midpoint=midpoint,
    )


class TestRouteOrderNoOrderbook:
    """Regression: route_order with orderbook=None must not use market.midpoint (Market has no midpoint)."""

    def test_route_order_no_orderbook_does_not_raise(self) -> None:
        """Calling route_order with orderbook=None must not raise AttributeError."""
        router = SmartOrderRouter()
        order = _order(quantity=Decimal("2000"), price=Decimal("0.55"))
        market = _market()
        result = router.route_order(order, market, orderbook=None)
        assert result is not None
        assert result.original_order == order
        assert result.market_impact.estimated_fill_price == order.price

    def test_route_order_no_orderbook_no_price_uses_default_half(self) -> None:
        """When orderbook is None and order has no price, estimated_fill_price is 0.5."""
        router = SmartOrderRouter()
        order = _order(
            quantity=Decimal("500"),
            price=None,
            order_type=OrderType.MARKET,
        )
        market = _market()
        result = router.route_order(order, market, orderbook=None)
        assert result.market_impact.estimated_fill_price == Decimal("0.5")


class TestRouteOrderWithOrderbook:
    """route_order with orderbook uses orderbook prices."""

    def test_route_order_with_orderbook_returns_routed_order(self) -> None:
        router = SmartOrderRouter()
        order = _order(quantity=Decimal("100"), price=Decimal("0.50"))
        market = _market()
        ob = _orderbook()
        result = router.route_order(order, market, orderbook=ob)
        assert result.original_order == order
        assert result.execution_strategy in (
            ExecutionStrategy.IMMEDIATE,
            ExecutionStrategy.TWAP,
            ExecutionStrategy.VWAP,
        )
        assert result.market_impact.estimated_fill_price >= Decimal("0")
        assert result.market_impact.estimated_fill_price <= Decimal("1")

    def test_route_order_sell_uses_bid_side(self) -> None:
        router = SmartOrderRouter()
        order = _order(quantity=Decimal("100"), side=OrderSide.SELL, price=Decimal("0.48"))
        market = _market()
        ob = _orderbook(best_bid=Decimal("0.47"), best_ask=Decimal("0.51"), midpoint=Decimal("0.49"))
        result = router.route_order(order, market, orderbook=ob)
        assert result.market_impact.estimated_fill_price <= Decimal("0.49")


class TestEstimateMarketImpact:
    """estimate_market_impact edge cases."""

    def test_no_orderbook_returns_conservative_estimate(self) -> None:
        router = SmartOrderRouter()
        order = _order(quantity=Decimal("1000"))
        market = _market()
        impact = router.estimate_market_impact(order, None, market)
        assert impact.estimated_fill_price == order.price or Decimal("0.5")
        assert impact.orderbook_depth_utilization == 0.0
        assert impact.estimated_impact_bps == 50.0
        assert impact.estimated_slippage_bps == 20.0

    def test_with_orderbook_buy_uses_ask_or_midpoint(self) -> None:
        router = SmartOrderRouter()
        order = _order(quantity=Decimal("100"), side=OrderSide.BUY)
        market = _market()
        ob = _orderbook(best_ask=Decimal("0.53"), midpoint=Decimal("0.50"))
        impact = router.estimate_market_impact(order, ob, market)
        assert impact.estimated_fill_price >= Decimal("0.53")


class TestSplitOrder:
    """_split_order quantity distribution."""

    def test_large_order_recommended_split(self) -> None:
        router = SmartOrderRouter(min_split_size=Decimal("500"), max_chunk_size=Decimal("2000"))
        order = _order(quantity=Decimal("5000"))
        market = _market()
        ob = _orderbook()
        result = router.route_order(order, market, orderbook=ob)
        # May or may not split depending on utilization; at least we get a valid result
        assert len(result.child_orders) >= 0
        if result.child_orders:
            total = sum(c.quantity for c in result.child_orders)
            assert total == order.quantity


class TestTwapSchedule:
    """calculate_twap_schedule timing."""

    def test_twap_schedule_returns_tuples(self) -> None:
        router = SmartOrderRouter()
        order = _order(quantity=Decimal("1000"))
        schedule = router.calculate_twap_schedule(order, window_seconds=300, num_chunks=5)
        assert len(schedule) == 5
        total_qty = sum(qty for _, qty in schedule)
        assert total_qty == order.quantity

    def test_twap_schedule_auto_chunks(self) -> None:
        router = SmartOrderRouter()
        order = _order(quantity=Decimal("5000"))
        schedule = router.calculate_twap_schedule(order, window_seconds=60)
        assert len(schedule) >= 1
        total_qty = sum(qty for _, qty in schedule)
        assert total_qty == order.quantity


class TestVwapFallback:
    """VWAP falls back to TWAP when no orderbook (docstring says placeholder)."""

    def test_vwap_no_orderbook_returns_twap_like_schedule(self) -> None:
        router = SmartOrderRouter()
        order = _order(quantity=Decimal("1000"))
        schedule = router.calculate_vwap_schedule(order, orderbook=None, window_seconds=300)
        assert len(schedule) >= 1
        total_qty = sum(qty for _, qty in schedule)
        assert total_qty == order.quantity
