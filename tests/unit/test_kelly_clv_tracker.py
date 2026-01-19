"""
Unit tests for CLVTracker.
"""

from decimal import Decimal

import pytest

from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.clv_tracker import CLVTracker


class TestCLVTracker:
    """Test CLVTracker."""

    @pytest.fixture
    def config(self):
        """Create test config."""
        return KellyConfig()

    @pytest.fixture
    def tracker(self, config):
        """Create tracker."""
        return CLVTracker(config)

    def test_record_entry(self, tracker):
        """Test recording entry."""
        tracker.record_entry(
            bet_id="bet1",
            entry_price=Decimal("0.60"),
            strategy_name="test_strategy",
        )

        # Should record without error
        assert True

    def test_update_closing_line(self, tracker):
        """Test updating closing line."""
        tracker.record_entry(
            bet_id="bet1",
            entry_price=Decimal("0.60"),
            strategy_name="test_strategy",
        )

        tracker.update_closing_line(
            bet_id="bet1",
            closing_price=Decimal("0.65"),
            strategy_name="test_strategy",
        )

        # Should update without error
        assert True

    def test_get_clv_metrics(self, tracker):
        """Test getting CLV metrics."""
        tracker.record_entry(
            bet_id="bet1",
            entry_price=Decimal("0.60"),
            strategy_name="test_strategy",
        )

        tracker.update_closing_line(
            bet_id="bet1",
            closing_price=Decimal("0.65"),
            strategy_name="test_strategy",
        )

        metrics = tracker.get_clv("bet1")

        assert metrics is not None
        assert metrics.clv > 0  # Positive CLV (entry was better)
        assert metrics.entry_price == Decimal("0.60")
        assert metrics.closing_price == Decimal("0.65")
        assert metrics.is_positive is True

    def test_negative_clv(self, tracker):
        """Test negative CLV (entry was worse than closing)."""
        tracker.record_entry(
            bet_id="bet1",
            entry_price=Decimal("0.65"),
            strategy_name="test_strategy",
        )

        tracker.update_closing_line(
            bet_id="bet1",
            closing_price=Decimal("0.60"),
            strategy_name="test_strategy",
        )

        metrics = tracker.get_clv("bet1")

        assert metrics.clv < 0  # Negative CLV
        assert metrics.is_positive is False

    def test_get_strategy_avg_clv(self, tracker):
        """Test getting strategy average CLV."""
        # Record multiple bets for same strategy
        for i in range(5):
            tracker.record_entry(
                bet_id=f"bet{i}",
                entry_price=Decimal("0.60"),
                strategy_name="test_strategy",
            )
            tracker.update_closing_line(
                bet_id=f"bet{i}",
                closing_price=Decimal("0.65"),  # All positive CLV
                strategy_name="test_strategy",
            )

        avg_clv = tracker.get_strategy_avg_clv("test_strategy")

        assert avg_clv > 0  # Should be positive
        assert avg_clv < 0.1  # Reasonable range

    def test_adjust_probability_for_clv(self, tracker):
        """Test probability adjustment based on CLV."""
        # Record positive CLV
        tracker.record_entry(
            bet_id="bet1",
            entry_price=Decimal("0.60"),
            strategy_name="test_strategy",
        )
        tracker.update_closing_line(
            bet_id="bet1",
            closing_price=Decimal("0.65"),
            strategy_name="test_strategy",
        )

        original_prob = 0.6
        adjusted = tracker.adjust_probability_for_clv(
            original_prob, Decimal("0.60"), Decimal("0.65"), "test_strategy"
        )

        # Positive CLV should increase confidence (slightly increase probability)
        assert adjusted >= original_prob
        assert adjusted <= 1.0

    def test_no_clv_data(self, tracker):
        """Test with no CLV data."""
        metrics = tracker.get_clv("nonexistent")

        assert metrics is None

        # Should return original probability (no strategy CLV history)
        original_prob = 0.6
        adjusted = tracker.adjust_probability_for_clv(
            original_prob, Decimal("0.60"), Decimal("0.65"), "unknown_strategy"
        )

        # May have small adjustment based on current price vs entry, but should be close
        assert abs(adjusted - original_prob) < 0.1
