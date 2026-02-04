"""
Comprehensive tests for regime detector consolidation.

Tests the unified regime types and all conversion functions across:
- core/types.py (unified types)
- signals/polymarket/regime_detector.py (canonical detector)
- analytics/factors/regime_detector.py (factor analysis)
- backtest/regime_detector.py (backtesting)
- analytics/regime/markov_regime_model.py (Markov model)
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

# =============================================================================
# Test Unified Types from core/types.py
# =============================================================================


class TestUnifiedMarketRegime:
    """Test unified MarketRegime enum from core/types.py."""

    def test_all_values_exist(self):
        """Verify all expected regime values exist."""
        from polytrader.core.types import MarketRegime

        expected_values = [
            "calm", "volatile", "high_volatility", "low_volatility", "stable",
            "trending", "trending_up", "trending_down", "mean_reverting", "trending_volatile",
            "efficient", "inefficient",
            "crisis", "stress", "breakout",
            "normal", "unknown",
        ]
        
        for value in expected_values:
            assert hasattr(MarketRegime, value.upper()), f"Missing MarketRegime.{value.upper()}"
            assert MarketRegime(value) is not None

    def test_from_legacy_string(self):
        """Test converting legacy string formats."""
        from polytrader.core.types import MarketRegime

        # Test direct values
        assert MarketRegime.from_legacy_string("calm") == MarketRegime.CALM
        assert MarketRegime.from_legacy_string("CALM") == MarketRegime.CALM
        assert MarketRegime.from_legacy_string("  Calm  ") == MarketRegime.CALM

        # Test legacy mappings
        assert MarketRegime.from_legacy_string("high_vol") == MarketRegime.HIGH_VOLATILITY
        assert MarketRegime.from_legacy_string("low_vol") == MarketRegime.LOW_VOLATILITY
        assert MarketRegime.from_legacy_string("default") == MarketRegime.NORMAL

        # Test unknown fallback
        assert MarketRegime.from_legacy_string("nonexistent") == MarketRegime.UNKNOWN

    def test_string_representation(self):
        """Test that string representation works correctly."""
        from polytrader.core.types import MarketRegime

        # StrEnum value is the string
        assert MarketRegime.CALM.value == "calm"
        assert MarketRegime.TRENDING.value == "trending"
        # Can use in string contexts (comparison with value)
        assert MarketRegime.CALM == "calm"


class TestUnifiedRiskRegime:
    """Test unified RiskRegime enum from core/types.py."""

    def test_all_values_exist(self):
        """Verify all expected risk regime values exist."""
        from polytrader.core.types import RiskRegime

        expected = ["normal", "elevated", "volatile", "stress", "crisis"]
        for value in expected:
            assert hasattr(RiskRegime, value.upper())

    def test_get_limit_multiplier(self):
        """Test limit multiplier calculation."""
        from polytrader.core.types import RiskRegime

        assert RiskRegime.NORMAL.get_limit_multiplier() == 1.0
        assert RiskRegime.ELEVATED.get_limit_multiplier() == 0.85
        assert RiskRegime.VOLATILE.get_limit_multiplier() == 0.75
        assert RiskRegime.STRESS.get_limit_multiplier() == 0.5
        assert RiskRegime.CRISIS.get_limit_multiplier() == 0.25

    def test_from_volatility(self):
        """Test auto-detection from volatility."""
        from polytrader.core.types import RiskRegime

        assert RiskRegime.from_volatility(0.1) == RiskRegime.NORMAL
        assert RiskRegime.from_volatility(0.2) == RiskRegime.ELEVATED
        assert RiskRegime.from_volatility(0.3) == RiskRegime.VOLATILE
        assert RiskRegime.from_volatility(0.5) == RiskRegime.STRESS
        assert RiskRegime.from_volatility(0.7) == RiskRegime.CRISIS


class TestUnifiedKellyRegime:
    """Test unified KellyRegime enum from core/types.py."""

    def test_all_values_exist(self):
        """Verify all expected Kelly regime values exist."""
        from polytrader.core.types import KellyRegime

        expected = ["calm", "volatile", "crisis"]
        for value in expected:
            assert hasattr(KellyRegime, value.upper())

    def test_get_kelly_multiplier(self):
        """Test Kelly multiplier calculation."""
        from polytrader.core.types import KellyRegime

        assert KellyRegime.CALM.get_kelly_multiplier() == 1.0
        assert KellyRegime.VOLATILE.get_kelly_multiplier() == 0.7
        assert KellyRegime.CRISIS.get_kelly_multiplier() == 0.4

    def test_from_market_regime(self):
        """Test conversion from MarketRegime."""
        from polytrader.core.types import MarketRegime, KellyRegime

        # Crisis indicators
        assert KellyRegime.from_market_regime(MarketRegime.CRISIS) == KellyRegime.CRISIS
        assert KellyRegime.from_market_regime(MarketRegime.STRESS) == KellyRegime.CRISIS

        # Volatile indicators
        assert KellyRegime.from_market_regime(MarketRegime.VOLATILE) == KellyRegime.VOLATILE
        assert KellyRegime.from_market_regime(MarketRegime.HIGH_VOLATILITY) == KellyRegime.VOLATILE
        assert KellyRegime.from_market_regime(MarketRegime.BREAKOUT) == KellyRegime.VOLATILE

        # Calm indicators (default)
        assert KellyRegime.from_market_regime(MarketRegime.CALM) == KellyRegime.CALM
        assert KellyRegime.from_market_regime(MarketRegime.STABLE) == KellyRegime.CALM
        assert KellyRegime.from_market_regime(MarketRegime.NORMAL) == KellyRegime.CALM


# =============================================================================
# Test Conversion Functions in signals/polymarket/regime_detector.py
# =============================================================================


class TestSignalsRegimeConversion:
    """Test conversion functions in signals/polymarket/regime_detector.py."""

    def test_market_regime_to_unified(self):
        """Test conversion from local to unified MarketRegime."""
        from polytrader.signals.polymarket.regime_detector import (
            MarketRegime,
            market_regime_to_unified,
        )
        from polytrader.core.types import MarketRegime as UnifiedMarketRegime

        assert market_regime_to_unified(MarketRegime.TRENDING) == UnifiedMarketRegime.TRENDING
        assert market_regime_to_unified(MarketRegime.MEAN_REVERTING) == UnifiedMarketRegime.MEAN_REVERTING
        assert market_regime_to_unified(MarketRegime.VOLATILE) == UnifiedMarketRegime.VOLATILE
        assert market_regime_to_unified(MarketRegime.STABLE) == UnifiedMarketRegime.STABLE
        assert market_regime_to_unified(MarketRegime.NORMAL) == UnifiedMarketRegime.NORMAL

    def test_market_regime_from_unified(self):
        """Test conversion from unified to local MarketRegime."""
        from polytrader.signals.polymarket.regime_detector import (
            MarketRegime,
            market_regime_from_unified,
        )
        from polytrader.core.types import MarketRegime as UnifiedMarketRegime

        # Direct mappings
        assert market_regime_from_unified(UnifiedMarketRegime.TRENDING) == MarketRegime.TRENDING
        assert market_regime_from_unified(UnifiedMarketRegime.MEAN_REVERTING) == MarketRegime.MEAN_REVERTING
        assert market_regime_from_unified(UnifiedMarketRegime.VOLATILE) == MarketRegime.VOLATILE
        assert market_regime_from_unified(UnifiedMarketRegime.STABLE) == MarketRegime.STABLE
        assert market_regime_from_unified(UnifiedMarketRegime.NORMAL) == MarketRegime.NORMAL

        # Approximate mappings
        assert market_regime_from_unified(UnifiedMarketRegime.CALM) == MarketRegime.STABLE
        assert market_regime_from_unified(UnifiedMarketRegime.HIGH_VOLATILITY) == MarketRegime.VOLATILE
        assert market_regime_from_unified(UnifiedMarketRegime.CRISIS) == MarketRegime.VOLATILE

    def test_risk_market_regime_to_unified(self):
        """Test RiskMarketRegime.to_unified() method."""
        from polytrader.signals.polymarket.regime_detector import RiskMarketRegime
        from polytrader.core.types import RiskRegime as UnifiedRiskRegime

        assert RiskMarketRegime.NORMAL.to_unified() == UnifiedRiskRegime.NORMAL
        assert RiskMarketRegime.VOLATILE.to_unified() == UnifiedRiskRegime.VOLATILE
        assert RiskMarketRegime.STRESS.to_unified() == UnifiedRiskRegime.STRESS
        assert RiskMarketRegime.CRISIS.to_unified() == UnifiedRiskRegime.CRISIS

    def test_risk_market_regime_from_unified(self):
        """Test RiskMarketRegime.from_unified() classmethod."""
        from polytrader.signals.polymarket.regime_detector import RiskMarketRegime
        from polytrader.core.types import RiskRegime as UnifiedRiskRegime

        assert RiskMarketRegime.from_unified(UnifiedRiskRegime.NORMAL) == RiskMarketRegime.NORMAL
        assert RiskMarketRegime.from_unified(UnifiedRiskRegime.VOLATILE) == RiskMarketRegime.VOLATILE
        assert RiskMarketRegime.from_unified(UnifiedRiskRegime.STRESS) == RiskMarketRegime.STRESS
        assert RiskMarketRegime.from_unified(UnifiedRiskRegime.CRISIS) == RiskMarketRegime.CRISIS
        # ELEVATED maps to NORMAL (no direct equivalent)
        assert RiskMarketRegime.from_unified(UnifiedRiskRegime.ELEVATED) == RiskMarketRegime.NORMAL

    def test_kelly_regime_to_unified(self):
        """Test kelly_regime_to_unified() function."""
        from polytrader.signals.polymarket.regime_detector import kelly_regime_to_unified
        from polytrader.core.types import KellyRegime as UnifiedKellyRegime

        assert kelly_regime_to_unified("calm") == UnifiedKellyRegime.CALM
        assert kelly_regime_to_unified("volatile") == UnifiedKellyRegime.VOLATILE
        assert kelly_regime_to_unified("crisis") == UnifiedKellyRegime.CRISIS
        assert kelly_regime_to_unified("CALM") == UnifiedKellyRegime.CALM  # Case insensitive


# =============================================================================
# Test Conversion Functions in analytics/factors/regime_detector.py
# =============================================================================


class TestFactorsRegimeConversion:
    """Test conversion functions in analytics/factors/regime_detector.py."""

    def test_regime_to_unified(self):
        """Test regime_to_unified() function."""
        from polytrader.analytics.factors.regime_detector import (
            regime_to_unified,
            REGIME_TRENDING,
            REGIME_MEAN_REVERTING,
            REGIME_HIGH_VOL,
            REGIME_LOW_VOL,
            REGIME_DEFAULT,
        )
        from polytrader.core.types import MarketRegime as UnifiedMarketRegime

        assert regime_to_unified(REGIME_TRENDING) == UnifiedMarketRegime.TRENDING
        assert regime_to_unified(REGIME_MEAN_REVERTING) == UnifiedMarketRegime.MEAN_REVERTING
        assert regime_to_unified(REGIME_HIGH_VOL) == UnifiedMarketRegime.HIGH_VOLATILITY
        assert regime_to_unified(REGIME_LOW_VOL) == UnifiedMarketRegime.LOW_VOLATILITY
        assert regime_to_unified(REGIME_DEFAULT) == UnifiedMarketRegime.NORMAL

    def test_regime_constants(self):
        """Test that regime constants are defined correctly."""
        from polytrader.analytics.factors.regime_detector import (
            REGIME_TRENDING,
            REGIME_MEAN_REVERTING,
            REGIME_HIGH_VOL,
            REGIME_LOW_VOL,
            REGIME_DEFAULT,
        )

        assert REGIME_TRENDING == "TRENDING"
        assert REGIME_MEAN_REVERTING == "MEAN_REVERTING"
        assert REGIME_HIGH_VOL == "HIGH_VOL"
        assert REGIME_LOW_VOL == "LOW_VOL"
        assert REGIME_DEFAULT == "DEFAULT"


# =============================================================================
# Test Conversion in backtest/regime_detector.py
# =============================================================================


class TestBacktestRegimeConversion:
    """Test conversion in backtest/regime_detector.py."""

    def test_market_regime_to_unified(self):
        """Test MarketRegime.to_unified() method."""
        from polytrader.backtest.regime_detector import MarketRegime
        from polytrader.core.types import MarketRegime as UnifiedMarketRegime

        assert MarketRegime.TRENDING_UP.to_unified() == UnifiedMarketRegime.TRENDING_UP
        assert MarketRegime.TRENDING_DOWN.to_unified() == UnifiedMarketRegime.TRENDING_DOWN
        assert MarketRegime.MEAN_REVERTING.to_unified() == UnifiedMarketRegime.MEAN_REVERTING
        assert MarketRegime.HIGH_VOLATILITY.to_unified() == UnifiedMarketRegime.HIGH_VOLATILITY
        assert MarketRegime.LOW_VOLATILITY.to_unified() == UnifiedMarketRegime.LOW_VOLATILITY
        assert MarketRegime.BREAKOUT.to_unified() == UnifiedMarketRegime.BREAKOUT
        assert MarketRegime.UNKNOWN.to_unified() == UnifiedMarketRegime.UNKNOWN


# =============================================================================
# Test Conversion in analytics/regime/markov_regime_model.py
# =============================================================================


class TestMarkovRegimeConversion:
    """Test conversion in analytics/regime/markov_regime_model.py."""

    def test_market_regime_to_unified(self):
        """Test MarketRegime.to_unified() method."""
        from polytrader.analytics.regime.markov_regime_model import MarketRegime
        from polytrader.core.types import MarketRegime as UnifiedMarketRegime

        assert MarketRegime.CALM.to_unified() == UnifiedMarketRegime.CALM
        assert MarketRegime.TRENDING.to_unified() == UnifiedMarketRegime.TRENDING
        assert MarketRegime.VOLATILE.to_unified() == UnifiedMarketRegime.VOLATILE
        assert MarketRegime.CRISIS.to_unified() == UnifiedMarketRegime.CRISIS
        assert MarketRegime.EFFICIENT.to_unified() == UnifiedMarketRegime.EFFICIENT
        assert MarketRegime.INEFFICIENT.to_unified() == UnifiedMarketRegime.INEFFICIENT


# =============================================================================
# Test RegimeDetector Still Functions Correctly
# =============================================================================


class TestRegimeDetectorFunctionality:
    """Test that the canonical RegimeDetector still functions correctly."""

    @pytest.fixture
    def detector(self):
        """Create a RegimeDetector instance."""
        from polytrader.signals.polymarket.regime_detector import RegimeDetector
        return RegimeDetector()

    def test_detect_regime_with_price_data(self, detector):
        """Test regime detection with price data."""
        # Create sample price data
        np.random.seed(42)
        prices = 0.5 + np.cumsum(np.random.normal(0, 0.01, 100))
        df = pd.DataFrame({"close": prices})

        detection = detector.detect_regime(df)

        assert detection is not None
        assert detection.regime is not None
        assert 0 <= detection.confidence <= 1.0
        assert detection.metrics is not None

    def test_detect_regime_trending(self, detector):
        """Test detection of trending regime."""
        # Create trending price data (clear uptrend)
        prices = [0.5 + i * 0.01 for i in range(100)]
        df = pd.DataFrame({"close": prices})

        detection = detector.detect_regime(df)

        # Trending should be detected with high trend strength
        assert detection.metrics.trend_strength > 0.5

    def test_detect_regime_volatile(self, detector):
        """Test detection of volatile regime."""
        # Create volatile price data
        np.random.seed(42)
        prices = 0.5 + np.cumsum(np.random.normal(0, 0.05, 100))
        df = pd.DataFrame({"close": prices})

        detection = detector.detect_regime(df)

        # Should have high volatility
        assert detection.metrics.volatility > 0.01

    def test_kelly_regime_interface(self, detector):
        """Test Kelly regime interface."""
        regime = detector.get_kelly_regime()
        assert regime in ["calm", "volatile", "crisis"]

        adjustment = detector.get_regime_adjustment(regime)
        assert 0 < adjustment <= 1.0

    def test_risk_regime_interface(self, detector):
        """Test risk regime interface."""
        from polytrader.signals.polymarket.regime_detector import RiskMarketRegime

        metrics = detector.get_risk_regime(current_volatility=0.3)

        assert metrics.regime in list(RiskMarketRegime)
        assert 0 <= metrics.confidence <= 1.0
        assert metrics.volatility == 0.3


# =============================================================================
# Test Backtest RegimeDetector Functionality
# =============================================================================


class TestBacktestRegimeDetectorFunctionality:
    """Test that backtest/regime_detector.py still functions correctly."""

    @pytest.fixture
    def detector(self):
        """Create a backtest RegimeDetector instance."""
        from polytrader.backtest.regime_detector import RegimeDetector
        return RegimeDetector()

    def test_calculate_indicators(self, detector):
        """Test indicator calculation."""
        # Create sample OHLCV data
        np.random.seed(42)
        n = 100
        close = 0.5 + np.cumsum(np.random.normal(0, 0.01, n))
        df = pd.DataFrame({
            "open": close - 0.001,
            "high": close + 0.01,
            "low": close - 0.01,
            "close": close,
            "volume": np.random.uniform(1000, 10000, n),
        })

        indicators = detector.calculate_indicators(df)

        assert indicators is not None
        assert indicators.adx >= 0
        assert indicators.volatility >= 0
        assert 0 <= indicators.volatility_percentile <= 1
        assert 0 <= indicators.hurst_exponent <= 1
        assert indicators.trend_direction in [-1, 0, 1]

    def test_classify_regime(self, detector):
        """Test regime classification."""
        from polytrader.backtest.regime_detector import MarketRegime

        np.random.seed(42)
        n = 100
        close = 0.5 + np.cumsum(np.random.normal(0, 0.01, n))
        df = pd.DataFrame({
            "open": close - 0.001,
            "high": close + 0.01,
            "low": close - 0.01,
            "close": close,
            "volume": np.random.uniform(1000, 10000, n),
        })

        classification = detector.classify_regime(df, market_id="test-market")

        assert classification is not None
        assert classification.regime in list(MarketRegime)
        assert classification.market_id == "test-market"
        assert 0 <= classification.confidence <= 1.0
        assert isinstance(classification.suggested_strategies, list)


# =============================================================================
# Integration Tests - Cross-Module Compatibility
# =============================================================================


class TestCrossModuleCompatibility:
    """Test that all regime detectors can interoperate via unified types."""

    def test_unified_type_roundtrip(self):
        """Test converting between different regime detectors via unified types."""
        from polytrader.core.types import MarketRegime as UnifiedMarketRegime
        from polytrader.signals.polymarket.regime_detector import (
            MarketRegime as SignalsRegime,
            market_regime_to_unified,
            market_regime_from_unified,
        )
        from polytrader.backtest.regime_detector import MarketRegime as BacktestRegime

        # Signals → Unified → Backtest (where compatible)
        unified = market_regime_to_unified(SignalsRegime.MEAN_REVERTING)
        assert unified == UnifiedMarketRegime.MEAN_REVERTING

        backtest_regime = BacktestRegime.MEAN_REVERTING
        backtest_unified = backtest_regime.to_unified()
        assert backtest_unified == UnifiedMarketRegime.MEAN_REVERTING

        # Both should convert to the same unified type
        assert unified == backtest_unified

    def test_kelly_regime_from_any_source(self):
        """Test Kelly regime can be derived from any source."""
        from polytrader.core.types import (
            MarketRegime as UnifiedMarketRegime,
            KellyRegime,
        )
        from polytrader.signals.polymarket.regime_detector import (
            MarketRegime as SignalsRegime,
            market_regime_to_unified,
        )

        # From signals regime
        signals_volatile = SignalsRegime.VOLATILE
        unified = market_regime_to_unified(signals_volatile)
        kelly = KellyRegime.from_market_regime(unified)
        assert kelly == KellyRegime.VOLATILE
        assert kelly.get_kelly_multiplier() == 0.7

    def test_risk_regime_from_any_source(self):
        """Test risk regime can be derived from volatility."""
        from polytrader.core.types import RiskRegime
        from polytrader.signals.polymarket.regime_detector import RiskMarketRegime

        # From unified type
        unified_risk = RiskRegime.from_volatility(0.5)
        assert unified_risk == RiskRegime.STRESS

        # Convert to local type
        local_risk = RiskMarketRegime.from_unified(unified_risk)
        assert local_risk == RiskMarketRegime.STRESS

        # And back
        back_to_unified = local_risk.to_unified()
        assert back_to_unified == unified_risk
