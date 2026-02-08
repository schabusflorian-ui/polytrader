"""
Unit tests for position limits enforcement.
"""

import pytest

from polytrader.safety.config import SafetyConfig
from polytrader.safety.position_limits import PositionLimits


class TestPositionLimits:
    """Test PositionLimits class."""

    def test_market_limit_not_exceeded(self):
        """Test that position within market limit is allowed."""
        config = SafetyConfig(max_position_size_per_market=100.0)
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 50.0, "category": "Politics"}
        ]

        allowed, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="NO",
            proposed_position_size=30.0,
            current_positions=current_positions,
            portfolio_value=5000.0,
        )

        assert allowed
        assert reason == "All position limits satisfied"

    def test_market_limit_exceeded(self):
        """Test that position exceeding market limit is rejected."""
        config = SafetyConfig(max_position_size_per_market=100.0)
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 80.0, "category": "Politics"}
        ]

        allowed, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="NO",
            proposed_position_size=30.0,
            current_positions=current_positions,
            portfolio_value=5000.0,
        )

        assert not allowed
        assert "Market position limit exceeded" in reason
        assert "$110.00" in reason  # 80 + 30

    def test_total_exposure_not_exceeded(self):
        """Test that total exposure within limit is allowed."""
        config = SafetyConfig(
            max_position_size_per_market=2000.0,  # High enough to not block
            max_total_exposure=10000.0,
            max_category_exposure_pct=0.50,  # High enough to not block
            max_single_position_pct=0.20,  # High enough to not block
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 5000.0, "category": "Politics"},
            {"market_id": "0x456", "outcome_id": "YES", "value": 3000.0, "category": "Sports"},
        ]

        allowed, reason = limits.check(
            signal_market_id="0x789",
            signal_outcome_id="YES",
            proposed_position_size=1000.0,
            current_positions=current_positions,
            portfolio_value=20000.0,
        )

        assert allowed, f"Expected to pass but got: {reason}"

    def test_total_exposure_exceeded(self):
        """Test that total exposure exceeding limit is rejected."""
        config = SafetyConfig(
            max_position_size_per_market=7000.0,  # High enough to not block
            max_total_exposure=10000.0,
            max_category_exposure_pct=0.50,  # High enough to not block
            max_single_position_pct=0.20,  # High enough to not block
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 6000.0, "category": "Politics"},
            {"market_id": "0x456", "outcome_id": "YES", "value": 3000.0, "category": "Sports"},
        ]

        allowed, reason = limits.check(
            signal_market_id="0x789",
            signal_outcome_id="YES",
            proposed_position_size=2000.0,
            current_positions=current_positions,
            portfolio_value=20000.0,
        )

        assert not allowed
        assert "Total exposure limit exceeded" in reason
        assert "$11000.00" in reason  # 6000 + 3000 + 2000

    def test_category_concentration_not_exceeded(self):
        """Test that category concentration within limit is allowed."""
        config = SafetyConfig(
            max_position_size_per_market=5000.0,  # High enough to not block
            max_total_exposure=20000.0,  # High enough to not block
            max_category_exposure_pct=0.30,  # 30%
            max_single_position_pct=0.20,  # High enough to not block
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 1000.0, "category": "Politics"},
            {"market_id": "0x456", "outcome_id": "YES", "value": 500.0, "category": "Politics"},
        ]

        # Portfolio value: 10000, max politics: 3000, current: 1500, proposed: 1000, total: 2500
        allowed, reason = limits.check(
            signal_market_id="0x123",  # Same market as first position (Politics)
            signal_outcome_id="NO",
            proposed_position_size=1000.0,
            current_positions=current_positions,
            portfolio_value=10000.0,
        )

        assert allowed, f"Expected to pass but got: {reason}"

    def test_category_concentration_exceeded(self):
        """Test that category concentration exceeding limit is rejected."""
        config = SafetyConfig(
            max_position_size_per_market=5000.0,  # High enough to not block
            max_total_exposure=20000.0,  # High enough to not block
            max_category_exposure_pct=0.30,  # 30%
            max_single_position_pct=0.20,  # High enough to not block
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 2000.0, "category": "Politics"},
            {"market_id": "0x456", "outcome_id": "YES", "value": 500.0, "category": "Politics"},
        ]

        # Portfolio value: 10000, max politics: 3000, current: 2500, proposed: 1000, total: 3500
        allowed, reason = limits.check(
            signal_market_id="0x123",  # Same market (Politics category)
            signal_outcome_id="NO",
            proposed_position_size=1000.0,
            current_positions=current_positions,
            portfolio_value=10000.0,
        )

        assert not allowed
        assert "Category concentration limit exceeded" in reason
        assert "Politics" in reason

    def test_single_position_concentration_not_exceeded(self):
        """Test that single position concentration within limit is allowed."""
        config = SafetyConfig(
            max_position_size_per_market=5000.0,  # High enough to not block
            max_total_exposure=20000.0,  # High enough to not block
            max_category_exposure_pct=0.50,  # High enough to not block
            max_single_position_pct=0.10,  # 10%
        )
        limits = PositionLimits(config)

        # Portfolio value: 10000, max single position: 1000, proposed: 800
        allowed, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="YES",
            proposed_position_size=800.0,
            current_positions=[],
            portfolio_value=10000.0,
        )

        assert allowed, f"Expected to pass but got: {reason}"

    def test_single_position_concentration_exceeded(self):
        """Test that single position concentration exceeding limit is rejected."""
        config = SafetyConfig(
            max_position_size_per_market=5000.0,  # High enough to not block
            max_total_exposure=20000.0,  # High enough to not block
            max_category_exposure_pct=0.50,  # High enough to not block
            max_single_position_pct=0.10,  # 10%
        )
        limits = PositionLimits(config)

        # Portfolio value: 10000, max single position: 1000, proposed: 1500
        allowed, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="YES",
            proposed_position_size=1500.0,
            current_positions=[],
            portfolio_value=10000.0,
        )

        assert not allowed
        assert "Single position concentration limit exceeded" in reason
        assert "15.0%" in reason  # 1500 / 10000

    def test_multiple_outcomes_same_market(self):
        """Test that multiple positions in same market are aggregated."""
        config = SafetyConfig(max_position_size_per_market=100.0)
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 40.0, "category": "Politics"},
            {"market_id": "0x123", "outcome_id": "NO", "value": 40.0, "category": "Politics"},
        ]

        # Current total in market: 80, proposed: 30, total: 110 (exceeds 100)
        allowed, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="MAYBE",
            proposed_position_size=30.0,
            current_positions=current_positions,
            portfolio_value=5000.0,
        )

        assert not allowed
        assert "Market position limit exceeded" in reason

    def test_zero_portfolio_value_allows_trade(self):
        """Test that zero portfolio value doesn't block trades (percentage checks skipped)."""
        config = SafetyConfig(
            max_single_position_pct=0.10,
            max_category_exposure_pct=0.30,
        )
        limits = PositionLimits(config)

        # With zero portfolio, percentage checks should be skipped
        allowed, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="YES",
            proposed_position_size=100.0,
            current_positions=[],
            portfolio_value=0.0,
        )

        assert allowed

    def test_all_limits_checked_in_order(self):
        """Test that all limits are checked and first violation is returned."""
        config = SafetyConfig(
            max_position_size_per_market=50.0,  # Will fail here first
            max_total_exposure=1000.0,
            max_category_exposure_pct=0.30,
            max_single_position_pct=0.10,
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 40.0, "category": "Politics"}
        ]

        allowed, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="NO",
            proposed_position_size=20.0,  # 40 + 20 = 60 > 50
            current_positions=current_positions,
            portfolio_value=10000.0,
        )

        assert not allowed
        # Should fail on market limit (first check)
        assert "Market position limit exceeded" in reason


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
