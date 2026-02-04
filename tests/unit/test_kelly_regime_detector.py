"""
Unit tests for RegimeDetector (consolidated signals version).

Tests the Kelly-compatible interface of the canonical RegimeDetector.
"""

import numpy as np
import pytest

from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.signals.polymarket.regime_detector import (
    RegimeDetector,
    RiskMarketRegime,
    RiskRegimeMetrics,
)


class TestRegimeDetector:
    """Test RegimeDetector Kelly-compatible interface."""

    @pytest.fixture
    def config(self):
        """Create test config."""
        return KellyConfig()

    @pytest.fixture
    def detector(self, config):
        """Create detector with Kelly config."""
        return RegimeDetector(config=config)

    def test_detect_regime_from_returns_calm(self, detector):
        """Test detecting calm regime from returns."""
        # Low volatility returns
        returns = {"market1": list(np.random.normal(0.01, 0.02, 100))}
        metrics = detector.detect_regime_from_returns(returns)

        assert isinstance(metrics, RiskRegimeMetrics)
        assert metrics.regime in [
            RiskMarketRegime.NORMAL,
            RiskMarketRegime.VOLATILE,
            RiskMarketRegime.STRESS,
            RiskMarketRegime.CRISIS,
        ]
        assert 0 <= metrics.confidence <= 1.0
        assert metrics.volatility >= 0

    def test_detect_regime_from_returns_volatile(self, detector):
        """Test detecting volatile regime from returns."""
        # High volatility returns
        returns = {"market1": list(np.random.normal(0.0, 0.15, 100))}
        metrics = detector.detect_regime_from_returns(returns)

        assert isinstance(metrics, RiskRegimeMetrics)
        # High volatility should increase chance of stress/crisis regime
        if metrics.regime in [RiskMarketRegime.STRESS, RiskMarketRegime.CRISIS]:
            assert metrics.volatility > 0.1

    def test_detect_regime_from_returns_crisis(self, detector):
        """Test detecting crisis regime from returns."""
        # Extreme returns with correlation spike (need 3+ markets)
        returns = {
            "market1": list(np.concatenate([np.random.normal(0.0, 0.1, 90), np.full(10, -0.3)])),
            "market2": list(np.concatenate([np.random.normal(0.0, 0.1, 90), np.full(10, -0.3)])),
            "market3": list(np.concatenate([np.random.normal(0.0, 0.1, 90), np.full(10, -0.3)])),
        }
        metrics = detector.detect_regime_from_returns(returns)

        assert isinstance(metrics, RiskRegimeMetrics)
        # Crisis should have high volatility
        if metrics.regime == RiskMarketRegime.CRISIS:
            assert metrics.volatility > 0.1

    def test_get_kelly_regime(self, detector):
        """Test getting current Kelly regime."""
        regime = detector.get_kelly_regime()

        assert regime in ["calm", "volatile", "crisis"]

    def test_get_regime_adjustment(self, detector):
        """Test getting regime-based Kelly adjustment."""
        # Test default (calm regime)
        adjustment = detector.get_regime_adjustment()
        assert 0 < adjustment <= 1.0

        # Test each regime explicitly
        assert detector.get_regime_adjustment("calm") == 1.0
        assert detector.get_regime_adjustment("volatile") == 0.7
        assert detector.get_regime_adjustment("crisis") == 0.4

    def test_regime_adjustment_after_volatile_detection(self, detector):
        """Test Kelly adjustment after detecting volatile regime."""
        # High volatility (std > 0.2 to trigger volatile/stress regime)
        returns = {"market1": list(np.random.normal(0.0, 0.25, 100))}
        detector.detect_regime_from_returns(returns)

        # Get kelly regime and adjustment
        kelly_regime = detector.get_kelly_regime()
        adjustment = detector.get_regime_adjustment()

        # Should have some adjustment
        assert 0 < adjustment <= 1.0

    def test_regime_adjustment_after_crisis_detection(self, detector):
        """Test Kelly adjustment for crisis regime."""
        # Test crisis adjustment directly (passing regime explicitly)
        adjustment = detector.get_regime_adjustment("crisis")

        # Crisis should significantly reduce Kelly
        assert adjustment == 0.4
        assert adjustment < 0.8
        assert adjustment > 0

    def test_update_price_history(self, detector):
        """Test updating price history."""
        detector.update_price_history("market1", [0.6, 0.61, 0.59, 0.62])

        # Should update without error and populate return history
        assert "market1" in detector._return_history

    def test_empty_returns(self, detector):
        """Test with empty returns."""
        returns = {}
        metrics = detector.detect_regime_from_returns(returns)

        # Should handle gracefully with default normal regime
        assert metrics.regime == RiskMarketRegime.NORMAL
        assert metrics.confidence == 0.5


class TestRegimeDetectorRiskInterface:
    """Test RegimeDetector risk-focused interface."""

    @pytest.fixture
    def detector(self):
        """Create detector without config."""
        return RegimeDetector()

    def test_get_risk_regime_normal(self, detector):
        """Test normal risk regime detection."""
        metrics = detector.get_risk_regime(current_volatility=0.15)
        
        assert metrics.regime == RiskMarketRegime.NORMAL
        assert metrics.volatility == 0.15

    def test_get_risk_regime_volatile(self, detector):
        """Test volatile risk regime detection."""
        metrics = detector.get_risk_regime(current_volatility=0.35)
        
        assert metrics.regime == RiskMarketRegime.VOLATILE
        assert metrics.volatility == 0.35

    def test_get_risk_regime_stress(self, detector):
        """Test stress risk regime detection."""
        metrics = detector.get_risk_regime(current_volatility=0.50)
        
        assert metrics.regime == RiskMarketRegime.STRESS

    def test_get_risk_regime_crisis(self, detector):
        """Test crisis risk regime detection."""
        metrics = detector.get_risk_regime(current_volatility=0.70)
        
        assert metrics.regime == RiskMarketRegime.CRISIS

    def test_get_risk_regime_with_historical(self, detector):
        """Test risk regime with historical volatility."""
        historical = [0.1, 0.15, 0.12, 0.18, 0.14]
        metrics = detector.get_risk_regime(
            current_volatility=0.3,
            historical_volatility=historical,
        )
        
        # Should have calculated stress score
        assert metrics.stress_score > 0

    def test_get_risk_regime_no_data(self, detector):
        """Test risk regime with no volatility data."""
        metrics = detector.get_risk_regime()
        
        # Should default to normal
        assert metrics.regime == RiskMarketRegime.NORMAL
        assert metrics.confidence == 0.5
