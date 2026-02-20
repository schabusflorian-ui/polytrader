"""
Unit tests for Kelly configuration.
"""

import pytest

from polytrader.core.exceptions import ConfigurationError
from polytrader.risk.polymarket.kelly.config import KellyConfig


class TestKellyConfig:
    """Test Kelly configuration."""

    def test_default_config(self):
        """Test default configuration values.

        Note: Values are optimized for paper trading:
        - Higher base_fraction (0.50) for more aggressive sizing
        - Higher max_bet_fraction (0.15) for larger positions
        - Higher max_total_exposure (0.50) for testing portfolio effects
        - Drawdown adjustment disabled to see full position sizes
        """
        config = KellyConfig()

        assert config.base_fraction == 0.50  # Paper trading: raised from 0.35
        assert config.max_bet_fraction == 0.15  # Paper trading: raised from 0.07
        assert config.max_total_exposure == 0.50  # Paper trading: raised from 0.30
        assert config.min_edge_threshold == 0.01
        assert config.rebalance_interval_seconds == 300
        assert config.drawdown_adjustment_enabled is False  # Disabled for paper trading

    def test_custom_config(self):
        """Test custom configuration."""
        config = KellyConfig(
            base_fraction=0.25,
            max_bet_fraction=0.05,
            max_total_exposure=0.15,
        )
        
        assert config.base_fraction == 0.25
        assert config.max_bet_fraction == 0.05
        assert config.max_total_exposure == 0.15

    def test_validate_base_fraction(self):
        """Test base_fraction validation."""
        # Valid
        config = KellyConfig(base_fraction=0.5)
        config.validate()
        
        # Invalid: too high
        with pytest.raises(ValueError, match="base_fraction must be in"):
            config = KellyConfig(base_fraction=1.5)
            config.validate()
        
        # Invalid: zero or negative
        with pytest.raises(ValueError, match="base_fraction must be in"):
            config = KellyConfig(base_fraction=0.0)
            config.validate()

    def test_validate_max_bet_fraction(self):
        """Test max_bet_fraction validation."""
        # Valid
        config = KellyConfig(max_bet_fraction=0.1)
        config.validate()
        
        # Invalid: exceeds total exposure
        with pytest.raises(ValueError, match="max_bet_fraction.*must be <="):
            config = KellyConfig(
                max_bet_fraction=0.3,
                max_total_exposure=0.2,
            )
            config.validate()

    def test_validate_calibration_alpha(self):
        """Test calibration_alpha validation."""
        # Valid
        config = KellyConfig(calibration_alpha=0.7)
        config.validate()
        
        # Invalid: out of range
        with pytest.raises(ValueError, match="calibration_alpha must be in"):
            config = KellyConfig(calibration_alpha=1.5)
            config.validate()

    def test_validate_correlation_decay_rate(self):
        """Test correlation_decay_rate validation."""
        # Valid
        config = KellyConfig(correlation_decay_rate=0.95)
        config.validate()
        
        # Invalid: out of range
        with pytest.raises(ValueError, match="correlation_decay_rate must be in"):
            config = KellyConfig(correlation_decay_rate=1.5)
            config.validate()
