"""
Unit tests for fractional Kelly scaler.
"""

import pytest

from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.fractional_scaler import FractionalKellyScaler


class TestFractionalKellyScaler:
    """Test fractional Kelly scaler."""

    def test_scale_kelly_fraction_base(self):
        """Test base fractional scaling."""
        config = KellyConfig(base_fraction=0.5)
        scaler = FractionalKellyScaler(config)
        
        kelly_fraction = 0.1  # 10% full Kelly
        scaled = scaler.scale_kelly_fraction(
            kelly_fraction=kelly_fraction,
            uncertainty=0.1,
            strategy_confidence=1.0,
            current_drawdown=0.0,
        )
        
        # Should be 0.5 * 0.1 * uncertainty_factor * confidence_factor
        # With uncertainty=0.1, uncertainty_factor reduces it further
        # So it's less than 0.05
        assert scaled > 0
        assert scaled <= 0.05

    def test_scale_kelly_fraction_uncertainty(self):
        """Test uncertainty adjustment."""
        config = KellyConfig(base_fraction=1.0, uncertainty_shrinkage_factor=1.0)
        scaler = FractionalKellyScaler(config)
        
        # Low uncertainty
        scaled_low = scaler.scale_kelly_fraction(
            kelly_fraction=0.1,
            uncertainty=0.05,  # Low uncertainty
            strategy_confidence=1.0,
            current_drawdown=0.0,
        )
        
        # High uncertainty
        scaled_high = scaler.scale_kelly_fraction(
            kelly_fraction=0.1,
            uncertainty=0.3,  # High uncertainty
            strategy_confidence=1.0,
            current_drawdown=0.0,
        )
        
        assert scaled_low > scaled_high  # Lower uncertainty = larger size

    def test_scale_kelly_fraction_drawdown(self):
        """Test drawdown adjustment."""
        config = KellyConfig(
            base_fraction=1.0,
            drawdown_adjustment_enabled=True,
            max_drawdown_threshold=0.20,
        )
        scaler = FractionalKellyScaler(config)
        
        # No drawdown
        scaled_no_dd = scaler.scale_kelly_fraction(
            kelly_fraction=0.1,
            uncertainty=0.1,
            strategy_confidence=1.0,
            current_drawdown=0.0,
        )
        
        # 10% drawdown
        scaled_dd = scaler.scale_kelly_fraction(
            kelly_fraction=0.1,
            uncertainty=0.1,
            strategy_confidence=1.0,
            current_drawdown=0.10,
        )
        
        assert scaled_no_dd > scaled_dd  # Drawdown reduces size

    def test_scale_kelly_fraction_confidence(self):
        """Test confidence adjustment."""
        config = KellyConfig(base_fraction=1.0)
        scaler = FractionalKellyScaler(config)
        
        # High confidence
        scaled_high = scaler.scale_kelly_fraction(
            kelly_fraction=0.1,
            uncertainty=0.1,
            strategy_confidence=1.0,
            current_drawdown=0.0,
        )
        
        # Low confidence
        scaled_low = scaler.scale_kelly_fraction(
            kelly_fraction=0.1,
            uncertainty=0.1,
            strategy_confidence=0.5,
            current_drawdown=0.0,
        )
        
        assert scaled_high > scaled_low  # Higher confidence = larger size

    def test_scale_kelly_fraction_zero_kelly(self):
        """Test scaling with zero Kelly fraction."""
        config = KellyConfig()
        scaler = FractionalKellyScaler(config)
        
        scaled = scaler.scale_kelly_fraction(
            kelly_fraction=0.0,
            uncertainty=0.1,
            strategy_confidence=1.0,
            current_drawdown=0.0,
        )
        
        assert scaled == 0.0

    def test_scale_kelly_fraction_clamps(self):
        """Test that scaling clamps to [0, 1]."""
        config = KellyConfig(base_fraction=2.0)  # Invalid but test clamping
        scaler = FractionalKellyScaler(config)
        
        scaled = scaler.scale_kelly_fraction(
            kelly_fraction=0.6,
            uncertainty=0.1,
            strategy_confidence=1.0,
            current_drawdown=0.0,
        )
        
        assert 0.0 <= scaled <= 1.0

    def test_calculate_current_drawdown(self):
        """Test drawdown calculation."""
        from decimal import Decimal
        
        config = KellyConfig()
        scaler = FractionalKellyScaler(config)
        
        peak = Decimal("10000")
        current = Decimal("9000")
        
        drawdown = scaler.calculate_current_drawdown(peak, current)
        assert drawdown == 0.1  # 10% drawdown
        
        # No drawdown
        drawdown2 = scaler.calculate_current_drawdown(peak, peak)
        assert drawdown2 == 0.0

    def test_drawdown_adjustment_disabled(self):
        """Test that drawdown adjustment can be disabled."""
        config = KellyConfig(
            base_fraction=1.0,
            drawdown_adjustment_enabled=False,
        )
        scaler = FractionalKellyScaler(config)
        
        scaled = scaler.scale_kelly_fraction(
            kelly_fraction=0.1,
            uncertainty=0.1,
            strategy_confidence=1.0,
            current_drawdown=0.20,  # 20% drawdown
        )
        
        # Should not be affected by drawdown
        assert scaled > 0
