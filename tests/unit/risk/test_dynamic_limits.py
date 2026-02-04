"""
Unit tests for Dynamic Limits and Regime Detection.

Tests the risk-focused interface of the consolidated RegimeDetector.
"""

from decimal import Decimal

import pytest

from polytrader.risk.polymarket.dynamic_limits import (
    DynamicLimitAdjuster,
    MarketRegime,
    RegimeDetector,
)
from polytrader.risk.polymarket.risk_policy import RiskPolicy


class TestRegimeDetector:
    """Test RegimeDetector risk interface."""

    def test_detect_normal_regime(self):
        """Test detection of normal regime."""
        detector = RegimeDetector()
        metrics = detector.get_risk_regime(current_volatility=0.15)

        assert metrics.regime == MarketRegime.NORMAL
        assert metrics.volatility == 0.15

    def test_detect_volatile_regime(self):
        """Test detection of volatile regime."""
        detector = RegimeDetector()
        metrics = detector.get_risk_regime(current_volatility=0.35)

        assert metrics.regime == MarketRegime.VOLATILE
        assert metrics.volatility == 0.35

    def test_detect_stress_regime(self):
        """Test detection of stress regime."""
        detector = RegimeDetector()
        metrics = detector.get_risk_regime(current_volatility=0.50)

        assert metrics.regime == MarketRegime.STRESS

    def test_detect_crisis_regime(self):
        """Test detection of crisis regime."""
        detector = RegimeDetector()
        metrics = detector.get_risk_regime(current_volatility=0.70)

        assert metrics.regime == MarketRegime.CRISIS


class TestDynamicLimitAdjuster:
    """Test DynamicLimitAdjuster."""

    def test_adjust_limits_for_normal_regime(self):
        """Test that normal regime uses 100% of base limits."""
        base_policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=0.2,
            max_leverage=2.0,
            max_position_size=Decimal("1000"),
            max_position_per_market=Decimal("1000"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("5000"),
        )

        adjuster = DynamicLimitAdjuster()
        adjusted = adjuster.get_adjusted_limits(
            base_policy=base_policy,
            regime=MarketRegime.NORMAL,
        )

        # Normal regime: 100% of base
        assert adjusted.max_portfolio_exposure == Decimal("10000")
        assert adjusted.max_position_size == Decimal("1000")

    def test_adjust_limits_for_volatile_regime(self):
        """Test that volatile regime uses 75% of base limits."""
        base_policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=0.2,
            max_leverage=2.0,
            max_position_size=Decimal("1000"),
            max_position_per_market=Decimal("1000"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("5000"),
        )

        adjuster = DynamicLimitAdjuster()
        adjusted = adjuster.get_adjusted_limits(
            base_policy=base_policy,
            regime=MarketRegime.VOLATILE,
        )

        # Volatile regime: 75% of base
        assert adjusted.max_portfolio_exposure == Decimal("7500")
        assert adjusted.max_position_size == Decimal("750")

    def test_adjust_limits_for_crisis_regime(self):
        """Test that crisis regime uses 25% of base limits."""
        base_policy = RiskPolicy(
            max_portfolio_exposure=Decimal("10000"),
            max_drawdown_threshold=0.2,
            max_leverage=2.0,
            max_position_size=Decimal("1000"),
            max_position_per_market=Decimal("1000"),
            risk_per_trade=0.02,
            max_category_exposure=Decimal("5000"),
        )

        adjuster = DynamicLimitAdjuster()
        adjusted = adjuster.get_adjusted_limits(
            base_policy=base_policy,
            regime=MarketRegime.CRISIS,
        )

        # Crisis regime: 25% of base
        assert adjusted.max_portfolio_exposure == Decimal("2500")
        assert adjusted.max_position_size == Decimal("250")

    def test_should_reduce_exposure_in_volatile_regime(self):
        """Test that volatile regime triggers exposure reduction."""
        adjuster = DynamicLimitAdjuster()

        assert adjuster.should_reduce_exposure(MarketRegime.NORMAL) is False
        assert adjuster.should_reduce_exposure(MarketRegime.VOLATILE) is True
        assert adjuster.should_reduce_exposure(MarketRegime.STRESS) is True
        assert adjuster.should_reduce_exposure(MarketRegime.CRISIS) is True
