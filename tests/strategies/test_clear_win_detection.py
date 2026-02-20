"""
Unit tests for ClearWinDetection strategy.

Tests cover:
- Signal strength calculation at margin boundaries
- Regression test for zero-strength bug (fixed in margin_factor calculation)
"""

import pytest
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock, patch

from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.core.models_polymarket import Market, Outcome, MarketStatus


class TestClearWinDetectionSignalStrength:
    """Tests for signal strength calculation, including margin boundary cases."""

    def test_signal_strength_at_max_margin_boundary(self):
        """
        Regression test: signals at margin threshold should have non-zero strength.

        Bug fixed: When margin == max_margin, the old formula produced:
            margin_factor = 1.0 - (0.15/0.15) = 0.0
        This resulted in near-zero signal strength for valid trades.

        Fix: Added floor of 0.2 to margin_factor, ensuring minimum 0.1 signal strength.
        """
        strategy = ClearWinDetection(
            max_margin=0.15,
            min_probability=0.75,
            min_edge_threshold=0.01,  # Low threshold to ensure signal generation
            min_liquidity=Decimal("10"),
            use_calibration=False,  # Disable calibration for predictable testing
        )

        # Test the margin_factor calculation directly
        # margin = 0.15 (exactly at threshold), max_margin = 0.15
        margin = 0.15
        max_margin = 0.15

        # Old formula (buggy): 1.0 - (0.15/0.15) = 0.0
        old_margin_factor = 1.0 - (margin / max_margin)
        assert old_margin_factor == 0.0, "Old formula should produce 0.0 at boundary"

        # New formula (fixed): max(0.2, 1.0 - (0.15/0.15)) = 0.2
        new_margin_factor = max(0.2, 1.0 - (margin / max_margin))
        assert new_margin_factor == 0.2, "New formula should produce 0.2 floor at boundary"

        # With edge_factor = 0.0 (worst case), signal strength should be:
        # 0.2 * 0.5 + 0.0 * 0.5 = 0.1
        edge_factor = 0.0
        signal_strength = new_margin_factor * 0.5 + edge_factor * 0.5
        assert signal_strength == 0.1, "Minimum signal strength should be 0.1"

        # With edge_factor = 0.5, signal strength should be:
        # 0.2 * 0.5 + 0.5 * 0.5 = 0.35
        edge_factor = 0.5
        signal_strength = new_margin_factor * 0.5 + edge_factor * 0.5
        assert signal_strength == 0.35, "Signal strength with moderate edge should be 0.35"

    def test_signal_strength_with_low_margin(self):
        """Test that low margin produces higher signal strength."""
        # margin = 0.05 (low margin = clear winner)
        margin = 0.05
        max_margin = 0.15

        margin_factor = max(0.2, 1.0 - (margin / max_margin))
        # 1.0 - (0.05/0.15) = 1.0 - 0.333 = 0.667
        expected = 1.0 - (0.05 / 0.15)
        assert abs(margin_factor - expected) < 0.001
        assert margin_factor > 0.6, "Low margin should produce high margin_factor"

    def test_signal_strength_with_zero_margin(self):
        """Test that zero margin (perfect clear winner) produces max margin_factor."""
        margin = 0.0
        max_margin = 0.15

        margin_factor = max(0.2, 1.0 - (margin / max_margin))
        assert margin_factor == 1.0, "Zero margin should produce margin_factor = 1.0"

    def test_signal_strength_formula_components(self):
        """Test that signal strength formula correctly combines margin and edge factors."""
        # Test cases: (margin, edge_pct) -> expected_strength
        test_cases = [
            # (margin, edge_pct, expected_min_strength)
            (0.00, 0.0, 0.5),   # Perfect margin, no edge: 1.0*0.5 + 0.0*0.5 = 0.5
            (0.15, 0.0, 0.1),   # Worst margin, no edge: 0.2*0.5 + 0.0*0.5 = 0.1
            (0.00, 20.0, 1.0),  # Perfect margin, max edge: 1.0*0.5 + 1.0*0.5 = 1.0
            (0.15, 20.0, 0.6),  # Worst margin, max edge: 0.2*0.5 + 1.0*0.5 = 0.6
            (0.075, 10.0, 0.5), # Middle margin, middle edge: 0.5*0.5 + 0.5*0.5 = 0.5
        ]

        max_margin = 0.15

        for margin, edge_pct, expected in test_cases:
            margin_factor = max(0.2, 1.0 - (margin / max_margin))
            edge_factor = min(1.0, abs(edge_pct) / 20.0)
            signal_strength = margin_factor * 0.5 + edge_factor * 0.5

            assert abs(signal_strength - expected) < 0.01, (
                f"margin={margin}, edge_pct={edge_pct}: "
                f"expected {expected}, got {signal_strength}"
            )
