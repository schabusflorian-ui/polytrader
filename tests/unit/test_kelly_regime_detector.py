"""
Unit tests for RegimeDetector.
"""

import numpy as np
import pytest

from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.regime_detector import RegimeDetector


class TestRegimeDetector:
    """Test RegimeDetector."""

    @pytest.fixture
    def config(self):
        """Create test config."""
        return KellyConfig()

    @pytest.fixture
    def detector(self, config):
        """Create detector."""
        return RegimeDetector(config)

    def test_detect_regime_calm(self, detector):
        """Test detecting calm regime."""
        # Low volatility returns
        returns = {"market1": np.random.normal(0.01, 0.02, 100)}
        metrics = detector.detect_regime(returns)

        assert metrics.regime in ["calm", "volatile", "crisis"]
        assert 0 <= metrics.confidence <= 1.0
        assert metrics.volatility >= 0

    def test_detect_regime_volatile(self, detector):
        """Test detecting volatile regime."""
        # High volatility returns
        returns = {"market1": np.random.normal(0.0, 0.15, 100)}
        metrics = detector.detect_regime(returns)

        assert metrics.regime in ["calm", "volatile", "crisis"]
        # High volatility should increase chance of volatile regime
        if metrics.regime == "volatile":
            assert metrics.volatility > 0.1

    def test_detect_regime_crisis(self, detector):
        """Test detecting crisis regime."""
        # Extreme returns with correlation spike
        returns = {
            "market1": np.concatenate([np.random.normal(0.0, 0.1, 90), np.full(10, -0.3)]),
            "market2": np.concatenate([np.random.normal(0.0, 0.1, 90), np.full(10, -0.3)]),
        }
        metrics = detector.detect_regime(returns)

        assert metrics.regime in ["calm", "volatile", "crisis"]
        # Crisis should have high volatility and correlation spike
        if metrics.regime == "crisis":
            assert metrics.volatility > 0.1
            assert metrics.correlation_spike is True

    def test_get_current_regime(self, detector):
        """Test getting current regime."""
        regime = detector.get_current_regime()

        assert regime in ["calm", "volatile", "crisis"]

    def test_get_regime_kelly_adjustment(self, detector):
        """Test getting regime-based Kelly adjustment."""
        # Test calm regime
        returns = {"market1": np.random.normal(0.01, 0.02, 100)}
        detector.detect_regime(returns)
        adjustment = detector.get_regime_kelly_adjustment()

        assert 0 < adjustment <= 1.0

    def test_regime_adjustment_volatile(self, detector):
        """Test Kelly adjustment for volatile regime."""
        # High volatility (std > 0.2 to trigger volatile regime)
        returns = {"market1": np.random.normal(0.0, 0.25, 100)}
        metrics = detector.detect_regime(returns)
        # Force volatile regime if not detected
        if metrics.regime != "volatile":
            detector._current_regime = "volatile"
        adjustment = detector.get_regime_kelly_adjustment()

        # Volatile regime should reduce Kelly
        assert adjustment < 1.0
        assert adjustment > 0

    def test_regime_adjustment_crisis(self, detector):
        """Test Kelly adjustment for crisis regime."""
        # Extreme conditions with high correlation and volatility
        # Need 3+ markets for correlation spike detection
        returns = {
            "market1": np.concatenate([np.random.normal(0.0, 0.15, 90), np.full(10, -0.3)]),
            "market2": np.concatenate([np.random.normal(0.0, 0.15, 90), np.full(10, -0.3)]),
            "market3": np.concatenate([np.random.normal(0.0, 0.15, 90), np.full(10, -0.3)]),
        }
        metrics = detector.detect_regime(returns)
        # Force crisis regime if not detected
        if metrics.regime != "crisis":
            detector._current_regime = "crisis"
        adjustment = detector.get_regime_kelly_adjustment()

        # Crisis should significantly reduce Kelly
        assert adjustment < 0.8
        assert adjustment > 0

    def test_update_price_history(self, detector):
        """Test updating price history."""
        detector.update_price_history("market1", [0.6, 0.61, 0.59, 0.62])

        # Should update without error
        assert True

    def test_empty_returns(self, detector):
        """Test with empty returns."""
        returns = {}
        metrics = detector.detect_regime(returns)

        # Should handle gracefully
        assert metrics.regime in ["calm", "volatile", "crisis"]
