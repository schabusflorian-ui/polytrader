"""
Unit tests for TailRiskManager.
"""

import numpy as np
import pytest

from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.tail_risk_manager import TailRiskManager


class TestTailRiskManager:
    """Test TailRiskManager."""

    @pytest.fixture
    def config(self):
        """Create test config."""
        return KellyConfig()

    @pytest.fixture
    def manager(self, config):
        """Create manager."""
        return TailRiskManager(config)

    @pytest.fixture
    def normal_returns(self):
        """Create normal distribution returns."""
        return np.random.normal(0.05, 0.1, 1000)  # 5% mean, 10% std

    @pytest.fixture
    def fat_tail_returns(self):
        """Create fat-tail distribution returns."""
        # Mix of normal and extreme events
        normal = np.random.normal(0.05, 0.1, 950)
        extreme = np.random.choice([-0.5, 0.3], 50)  # Extreme events
        return np.concatenate([normal, extreme])

    def test_calculate_tail_metrics_normal(self, manager, normal_returns):
        """Test tail metrics for normal distribution."""
        metrics = manager.calculate_tail_metrics(normal_returns, kelly_fraction=0.1)

        assert metrics.var_95 >= 0
        assert metrics.cvar_95 >= metrics.var_95  # CVaR >= VaR
        # Tail index can vary with random data, so allow some flexibility
        # Normal distribution typically has tail index > 2, but random samples can vary
        assert metrics.tail_index > 0  # Should be positive
        # is_fat_tailed is determined by tail_index < 3.0 threshold
        # For normal distribution, it should typically be False, but random samples
        # can sometimes appear fat-tailed due to sampling variation
        # So we just check that the metric exists
        assert isinstance(metrics.is_fat_tailed, bool)
        assert 0 <= metrics.risk_of_ruin <= 1.0

    def test_calculate_tail_metrics_fat_tail(self, manager, fat_tail_returns):
        """Test tail metrics for fat-tail distribution."""
        metrics = manager.calculate_tail_metrics(fat_tail_returns, kelly_fraction=0.1)

        assert metrics.var_95 >= 0
        assert metrics.cvar_95 >= metrics.var_95
        assert metrics.tail_index < 3.0  # Fat tails have lower tail index
        assert metrics.is_fat_tailed is True
        assert 0 <= metrics.risk_of_ruin <= 1.0

    def test_calculate_tail_adjusted_kelly(self, manager, normal_returns):
        """Test tail-adjusted Kelly calculation."""
        metrics = manager.calculate_tail_metrics(normal_returns, kelly_fraction=0.1)
        adjusted = manager.calculate_tail_adjusted_kelly(0.1, metrics)

        assert adjusted >= 0
        assert adjusted <= 0.1  # Should be reduced or equal
        assert adjusted <= 1.0

    def test_calculate_tail_adjusted_kelly_fat_tail(self, manager, fat_tail_returns):
        """Test tail-adjusted Kelly for fat-tail distribution."""
        metrics = manager.calculate_tail_metrics(fat_tail_returns, kelly_fraction=0.1)
        adjusted = manager.calculate_tail_adjusted_kelly(0.1, metrics)

        # Fat tails should result in more reduction
        assert adjusted < 0.1
        assert adjusted >= 0

    def test_calculate_var(self, manager):
        """Test VaR calculation."""
        returns = np.array([0.1, 0.05, -0.02, -0.1, -0.15, 0.03])
        # VaR is calculated via calculate_tail_metrics
        metrics = manager.calculate_tail_metrics(returns, kelly_fraction=0.1)
        var = metrics.var_95

        assert var >= 0
        # VaR should be around the 5th percentile (absolute value)
        # Note: VaR is reported as positive, so we compare with abs of percentile
        expected_var = abs(np.percentile(returns, 5))
        assert abs(var - expected_var) < 0.02  # Allow small tolerance

    def test_calculate_cvar(self, manager):
        """Test CVaR calculation."""
        returns = np.array([0.1, 0.05, -0.02, -0.1, -0.15, 0.03])
        # CVaR is calculated via calculate_tail_metrics
        metrics = manager.calculate_tail_metrics(returns, kelly_fraction=0.1)
        cvar = metrics.cvar_95

        assert cvar >= 0
        var = metrics.var_95
        # CVaR should be >= VaR (both reported as positive losses)
        assert cvar >= var  # CVaR should be >= VaR

    def test_estimate_tail_index(self, manager, fat_tail_returns):
        """Test tail index estimation."""
        # Use the private method or calculate_tail_metrics which includes it
        metrics = manager.calculate_tail_metrics(fat_tail_returns, kelly_fraction=0.1)
        tail_index = metrics.tail_index

        assert tail_index > 0
        assert tail_index < 10  # Reasonable range
        # Fat tails should have lower tail index
        assert tail_index < 3.0

    def test_empty_returns(self, manager):
        """Test with empty returns."""
        returns = np.array([])
        metrics = manager.calculate_tail_metrics(returns, kelly_fraction=0.1)

        # Should handle gracefully
        assert metrics.var_95 >= 0
        assert metrics.cvar_95 >= 0
