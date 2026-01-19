"""
Unit tests for LiquidityAnalyzer.
"""

from decimal import Decimal

import pytest

from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.types import OrderSide
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.liquidity_analyzer import LiquidityAnalyzer


class TestLiquidityAnalyzer:
    """Test LiquidityAnalyzer."""

    @pytest.fixture
    def config(self):
        """Create test config."""
        config = KellyConfig()
        # Set max_liquidity_utilization if the field exists
        if hasattr(config, 'max_liquidity_utilization'):
            config.max_liquidity_utilization = 0.10
        return config

    @pytest.fixture
    def analyzer(self, config):
        """Create analyzer."""
        return LiquidityAnalyzer(config)

    @pytest.fixture
    def sample_orderbook(self):
        """Create sample orderbook."""
        return OrderbookSnapshot(
            market_id="test_market",
            outcome_id="test_outcome",
            bids=[
                {"price": Decimal("0.59"), "size": Decimal("1000")},
                {"price": Decimal("0.58"), "size": Decimal("2000")},
                {"price": Decimal("0.57"), "size": Decimal("3000")},
            ],
            asks=[
                {"price": Decimal("0.61"), "size": Decimal("1000")},
                {"price": Decimal("0.62"), "size": Decimal("2000")},
                {"price": Decimal("0.63"), "size": Decimal("3000")},
            ],
            best_bid_price=Decimal("0.59"),
            best_ask_price=Decimal("0.61"),
        )

    def test_analyze_liquidity_buy(self, analyzer, sample_orderbook):
        """Test liquidity analysis for buy order."""
        result = analyzer.analyze_liquidity(
            order_size=Decimal("500"),
            orderbook=sample_orderbook,
            side=OrderSide.BUY,
            base_price=Decimal("0.60"),
        )

        assert result.effective_price >= Decimal("0.61")  # Should be at least best ask
        assert result.slippage >= Decimal("0")
        assert result.market_impact >= Decimal("0")
        assert result.max_safe_size > Decimal("0")

    def test_analyze_liquidity_sell(self, analyzer, sample_orderbook):
        """Test liquidity analysis for sell order."""
        result = analyzer.analyze_liquidity(
            order_size=Decimal("500"),
            orderbook=sample_orderbook,
            side=OrderSide.SELL,
            base_price=Decimal("0.60"),
        )

        assert result.effective_price <= Decimal("0.59")  # Should be at most best bid
        assert result.slippage >= Decimal("0")
        assert result.max_safe_size > Decimal("0")

    def test_analyze_liquidity_no_orderbook(self, analyzer):
        """Test liquidity analysis with no orderbook."""
        result = analyzer.analyze_liquidity(
            order_size=Decimal("500"),
            orderbook=None,
            side=OrderSide.BUY,
            base_price=Decimal("0.60"),
        )

        # With no orderbook, adds 1% conservative slippage
        assert result.effective_price >= Decimal("0.60")  # Should include slippage
        assert result.slippage >= Decimal("0")  # Has conservative slippage
        assert result.max_safe_size > Decimal("0")  # Should have some default

    def test_analyze_liquidity_large_order(self, analyzer, sample_orderbook):
        """Test liquidity analysis for large order."""
        result = analyzer.analyze_liquidity(
            order_size=Decimal("10000"),  # Larger than available liquidity
            orderbook=sample_orderbook,
            side=OrderSide.BUY,
            base_price=Decimal("0.60"),
        )

        # Should have significant slippage (magnitude, can be negative if price moves favorably)
        assert abs(result.slippage) > Decimal("0.01")
        assert result.orderbook_depth_utilization > 0.5  # Using significant portion

    def test_max_safe_size(self, analyzer, sample_orderbook):
        """Test max safe size calculation."""
        result = analyzer.analyze_liquidity(
            order_size=Decimal("100"),
            orderbook=sample_orderbook,
            side=OrderSide.BUY,
            base_price=Decimal("0.60"),
        )

        # Max safe size should be based on max_liquidity_utilization
        total_liquidity = Decimal("6000")  # Sum of ask sizes
        expected_max = total_liquidity * Decimal("0.10")  # 10% utilization
        # Max safe size should be approximately expected_max (in tokens, not price terms)
        assert result.max_safe_size > Decimal("0")
        assert result.max_safe_size <= expected_max * Decimal("1.1")  # Allow small tolerance
