"""
Unit tests for Liquidity Modeling.
"""

from decimal import Decimal

import pytest

from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.core.types import OrderType
from polytrader.risk.polymarket.liquidity_modeling import LiquidityModel


class TestLiquidityModel:
    """Test LiquidityModel."""

    def test_estimate_market_impact_high_liquidity(self):
        """Test market impact estimation for high liquidity market."""
        model = LiquidityModel()

        market = Market(
            id="test_market",
            question="Test?",
            status=MarketStatus.OPEN,
            liquidity=Decimal("100000"),  # High liquidity
        )

        impact = model.estimate_market_impact(
            position_size=Decimal("1000"),
            market=market,
            order_type=OrderType.LIMIT,
        )

        # Small position relative to liquidity = low impact
        assert impact.expected_price_impact_bps < 50  # < 0.5%
        assert impact.confidence > 0.5

    def test_estimate_market_impact_low_liquidity(self):
        """Test market impact estimation for low liquidity market."""
        model = LiquidityModel()

        market = Market(
            id="test_market",
            question="Test?",
            status=MarketStatus.OPEN,
            liquidity=Decimal("1000"),  # Low liquidity
        )

        impact = model.estimate_market_impact(
            position_size=Decimal("500"),  # 50% of liquidity
            market=market,
            order_type=OrderType.LIMIT,
        )

        # Large position relative to liquidity = high impact
        assert impact.expected_price_impact_bps > 100  # > 1%

    def test_market_orders_have_higher_impact(self):
        """Test that market orders have higher impact than limit orders."""
        model = LiquidityModel()

        market = Market(
            id="test_market",
            question="Test?",
            status=MarketStatus.OPEN,
            liquidity=Decimal("10000"),
        )

        limit_impact = model.estimate_market_impact(
            position_size=Decimal("1000"),
            market=market,
            order_type=OrderType.LIMIT,
        )

        market_impact = model.estimate_market_impact(
            position_size=Decimal("1000"),
            market=market,
            order_type=OrderType.MARKET,
        )

        assert market_impact.expected_price_impact_bps > limit_impact.expected_price_impact_bps

    def test_calculate_liquidity_adjusted_size_no_adjustment_needed(self):
        """Test that size is not adjusted when impact is acceptable."""
        model = LiquidityModel(max_impact_bps=50.0)

        market = Market(
            id="test_market",
            question="Test?",
            status=MarketStatus.OPEN,
            liquidity=Decimal("100000"),  # High liquidity
        )

        adjusted = model.calculate_liquidity_adjusted_size(
            desired_size=Decimal("100"),  # Small size
            market=market,
        )

        # Should return desired size (impact is low)
        assert adjusted == Decimal("100")

    def test_calculate_liquidity_adjusted_size_reduces_for_high_impact(self):
        """Test that size is reduced when impact is too high."""
        model = LiquidityModel(max_impact_bps=10.0)  # Very strict

        market = Market(
            id="test_market",
            question="Test?",
            status=MarketStatus.OPEN,
            liquidity=Decimal("1000"),  # Low liquidity
        )

        adjusted = model.calculate_liquidity_adjusted_size(
            desired_size=Decimal("500"),  # Large size
            market=market,
        )

        # Should reduce size
        assert adjusted < Decimal("500")

    def test_calculate_max_position_size(self):
        """Test max position size calculation."""
        model = LiquidityModel(
            max_impact_bps=10.0,
            min_liquidity_ratio=0.1,
        )

        market = Market(
            id="test_market",
            question="Test?",
            status=MarketStatus.OPEN,
            liquidity=Decimal("10000"),
        )

        max_size = model.calculate_max_position_size(market)

        # Should be <= 10% of liquidity (1000)
        assert max_size <= Decimal("1000")
        assert max_size > Decimal("0")
