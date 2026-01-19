"""
Unit tests for OrderbookAwareSizer.
"""

from decimal import Decimal

import pytest

from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderType
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.liquidity_analyzer import LiquidityAnalyzer
from polytrader.risk.polymarket.kelly.orderbook_aware_sizer import OrderbookAwareSizer


class TestOrderbookAwareSizer:
    """Test OrderbookAwareSizer."""

    @pytest.fixture
    def config(self):
        """Create test config."""
        return KellyConfig()

    @pytest.fixture
    def liquidity_analyzer(self, config):
        """Create liquidity analyzer."""
        return LiquidityAnalyzer(config)

    @pytest.fixture
    def sizer(self, config):
        """Create sizer."""
        liquidity_analyzer = LiquidityAnalyzer(config)
        return OrderbookAwareSizer(config, liquidity_analyzer)

    @pytest.fixture
    def sample_orderbook(self):
        """Create sample orderbook."""
        return OrderbookSnapshot(
            market_id="test_market",
            outcome_id="test_outcome",
            bids=[
                {"price": Decimal("0.59"), "size": Decimal("1000")},
                {"price": Decimal("0.58"), "size": Decimal("2000")},
            ],
            asks=[
                {"price": Decimal("0.61"), "size": Decimal("1000")},
                {"price": Decimal("0.62"), "size": Decimal("2000")},
            ],
            best_bid_price=Decimal("0.59"),
            best_ask_price=Decimal("0.61"),
        )

    def test_calculate_optimal_entry_buy(self, sizer, sample_orderbook):
        """Test optimal entry for buy order."""
        result = sizer.calculate_optimal_entry(
            desired_size=Decimal("500"),
            orderbook=sample_orderbook,
            side=OrderSide.BUY,
            urgency=0.5,
            base_price=Decimal("0.60"),
        )

        assert result.size == Decimal("500")
        # For market orders, price >= best ask; for limit orders, can be below best ask
        if result.order_type == OrderType.MARKET:
            assert result.price >= Decimal("0.61")  # Should be at least best ask
        else:
            assert result.price > Decimal("0")  # Limit order price should be valid
        assert result.order_type in [OrderType.MARKET, OrderType.LIMIT]
        assert 0 <= result.urgency <= 1.0
        assert result.expected_slippage >= Decimal("0")

    def test_calculate_optimal_entry_sell(self, sizer, sample_orderbook):
        """Test optimal entry for sell order."""
        result = sizer.calculate_optimal_entry(
            desired_size=Decimal("500"),
            orderbook=sample_orderbook,
            side=OrderSide.SELL,
            urgency=0.5,
            base_price=Decimal("0.60"),
        )

        assert result.size == Decimal("500")
        # For market orders, price <= best bid; for limit orders, can be above best bid
        if result.order_type == OrderType.MARKET:
            assert result.price <= Decimal("0.59")  # Should be at most best bid
        else:
            assert result.price > Decimal("0")  # Limit order price should be valid
        assert result.order_type in [OrderType.MARKET, OrderType.LIMIT]

    def test_high_urgency_market_order(self, sizer, sample_orderbook):
        """Test that high urgency uses market order."""
        result = sizer.calculate_optimal_entry(
            desired_size=Decimal("500"),
            orderbook=sample_orderbook,
            side=OrderSide.BUY,
            urgency=0.9,  # High urgency
            base_price=Decimal("0.60"),
        )

        # High urgency should prefer market orders
        assert result.order_type == OrderType.MARKET

    def test_low_urgency_limit_order(self, sizer, sample_orderbook):
        """Test that low urgency uses limit order."""
        result = sizer.calculate_optimal_entry(
            desired_size=Decimal("500"),
            orderbook=sample_orderbook,
            side=OrderSide.BUY,
            urgency=0.1,  # Low urgency
            base_price=Decimal("0.60"),
        )

        # Low urgency should prefer limit orders
        assert result.order_type == OrderType.LIMIT

    def test_order_splitting(self, sizer, sample_orderbook):
        """Test order splitting for large orders."""
        result = sizer.calculate_optimal_entry(
            desired_size=Decimal("5000"),  # Large order
            orderbook=sample_orderbook,
            side=OrderSide.BUY,
            urgency=0.5,
            base_price=Decimal("0.60"),
        )

        # Large orders might be split
        if result.should_split:
            assert len(result.split_sizes) > 1
            assert sum(result.split_sizes) == result.size

    def test_no_orderbook(self, sizer):
        """Test with no orderbook."""
        result = sizer.calculate_optimal_entry(
            desired_size=Decimal("500"),
            orderbook=None,
            side=OrderSide.BUY,
            urgency=0.5,
            base_price=Decimal("0.60"),
        )

        # Should fallback to market order
        assert result.order_type == OrderType.MARKET
        assert result.price == Decimal("0.60")  # Uses base price

    def test_zero_size(self, sizer, sample_orderbook):
        """Test with zero size."""
        result = sizer.calculate_optimal_entry(
            desired_size=Decimal("0"),
            orderbook=sample_orderbook,
            side=OrderSide.BUY,
            urgency=0.5,
            base_price=Decimal("0.60"),
        )

        assert result.size == Decimal("0")
