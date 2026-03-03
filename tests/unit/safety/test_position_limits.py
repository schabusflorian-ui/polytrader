"""
Unit tests for position limits enforcement.

Position limits are now percentage-based and return remaining capacity
instead of just pass/fail. The return type is (allowed, remaining_capacity, reason).
"""

import pytest

from polytrader.safety.config import SafetyConfig
from polytrader.safety.position_limits import PositionLimits


class TestPositionLimits:
    """Test PositionLimits class."""

    def test_market_limit_has_capacity(self):
        """Test that position within market limit returns remaining capacity."""
        config = SafetyConfig(
            max_position_size_pct=0.10,  # 10% of portfolio
            min_order_size=1.0,
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 50.0, "category": "Politics"}
        ]

        # Portfolio = $1000, max per market = $100, current = $50, remaining = $50
        allowed, remaining, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="NO",
            proposed_position_size=30.0,
            current_positions=current_positions,
            portfolio_value=1000.0,
        )

        assert allowed
        assert remaining > 0
        assert reason == ""

    def test_market_at_capacity(self):
        """Test that market at capacity returns no remaining capacity."""
        config = SafetyConfig(
            max_position_size_pct=0.10,  # 10% of portfolio
            min_order_size=1.0,
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 100.0, "category": "Politics"}
        ]

        # Portfolio = $1000, max per market = $100, current = $100 → at capacity
        allowed, remaining, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="NO",
            proposed_position_size=30.0,
            current_positions=current_positions,
            portfolio_value=1000.0,
        )

        assert not allowed
        assert remaining == 0.0
        assert "at capacity" in reason

    def test_remaining_capacity_is_minimum_across_limits(self):
        """Test that remaining capacity is the min across all limit checks."""
        config = SafetyConfig(
            max_position_size_pct=0.20,     # 20% per market = $2000
            max_total_exposure_pct=0.50,    # 50% total = $5000
            max_category_exposure_pct=0.30, # 30% per category = $3000
            max_single_position_pct=0.15,   # 15% single position = $1500
            min_order_size=1.0,
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 1000.0, "category": "Politics"},
            {"market_id": "0x456", "outcome_id": "YES", "value": 2000.0, "category": "Sports"},
        ]

        # Portfolio = $10000
        # Market limit remaining: $2000 - $1000 = $1000
        # Total exposure remaining: $5000 - $3000 = $2000
        # Category remaining: $3000 - $1000 = $2000 (Politics)
        # Single position max: $1500
        # Minimum = $1000 (market limit)
        allowed, remaining, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="NO",
            proposed_position_size=500.0,
            current_positions=current_positions,
            portfolio_value=10000.0,
        )

        assert allowed
        assert remaining == pytest.approx(1000.0, abs=1.0)

    def test_total_exposure_at_capacity(self):
        """Test that total exposure at capacity returns not allowed."""
        config = SafetyConfig(
            max_position_size_pct=0.50,     # High enough to not block
            max_total_exposure_pct=0.50,    # 50% total = $5000
            max_category_exposure_pct=0.50, # High enough to not block
            max_single_position_pct=0.50,   # High enough to not block
            min_order_size=1.0,
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 3000.0, "category": "Politics"},
            {"market_id": "0x456", "outcome_id": "YES", "value": 2000.0, "category": "Sports"},
        ]

        # Portfolio = $10000, max total = $5000, current total = $5000 → at capacity
        allowed, remaining, reason = limits.check(
            signal_market_id="0x789",
            signal_outcome_id="YES",
            proposed_position_size=1000.0,
            current_positions=current_positions,
            portfolio_value=10000.0,
        )

        assert not allowed
        assert remaining == 0.0
        assert "at capacity" in reason

    def test_category_concentration_at_capacity(self):
        """Test that category at capacity returns not allowed."""
        config = SafetyConfig(
            max_position_size_pct=0.50,     # High enough to not block
            max_total_exposure_pct=0.80,    # High enough to not block
            max_category_exposure_pct=0.30, # 30% per category = $3000
            max_single_position_pct=0.50,   # High enough to not block
            min_order_size=1.0,
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 2000.0, "category": "Politics"},
            {"market_id": "0x456", "outcome_id": "YES", "value": 1000.0, "category": "Politics"},
        ]

        # Portfolio = $10000, max Politics = $3000, current Politics = $3000 → at capacity
        allowed, remaining, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="NO",
            proposed_position_size=500.0,
            current_positions=current_positions,
            portfolio_value=10000.0,
        )

        assert not allowed
        assert remaining == 0.0
        assert "at capacity" in reason

    def test_single_position_concentration_limit(self):
        """Test single position concentration returns max position as remaining."""
        config = SafetyConfig(
            max_position_size_pct=0.50,     # High enough to not block
            max_total_exposure_pct=0.80,    # High enough to not block
            max_category_exposure_pct=0.50, # High enough to not block
            max_single_position_pct=0.10,   # 10% = $1000
            min_order_size=1.0,
        )
        limits = PositionLimits(config)

        # Portfolio = $10000, max single position = $1000
        allowed, remaining, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="YES",
            proposed_position_size=800.0,
            current_positions=[],
            portfolio_value=10000.0,
        )

        assert allowed
        assert remaining <= 1000.0  # Capped by single position limit

    def test_portfolio_too_small_for_min_order(self):
        """Test that very small portfolio returns not allowed."""
        config = SafetyConfig(
            max_position_size_pct=0.10,    # 10% = $0.50 on $5 portfolio
            max_single_position_pct=0.10,  # 10% = $0.50 on $5 portfolio
            min_order_size=1.0,
        )
        limits = PositionLimits(config)

        # Portfolio = $5, all limits yield < $1 min_order_size → rejected
        allowed, remaining, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="YES",
            proposed_position_size=1.0,
            current_positions=[],
            portfolio_value=5.0,
        )

        assert not allowed
        assert remaining == 0.0
        assert "at capacity" in reason or "too small" in reason

    def test_multiple_outcomes_same_market_aggregated(self):
        """Test that multiple positions in same market are aggregated."""
        config = SafetyConfig(
            max_position_size_pct=0.10,  # 10% = $100 on $1000
            min_order_size=1.0,
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 40.0, "category": "Politics"},
            {"market_id": "0x123", "outcome_id": "NO", "value": 55.0, "category": "Politics"},
        ]

        # Current total in market = $95, limit = $100, remaining = $5
        allowed, remaining, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="MAYBE",
            proposed_position_size=30.0,
            current_positions=current_positions,
            portfolio_value=1000.0,
        )

        assert allowed
        assert remaining == pytest.approx(5.0, abs=0.1)

    def test_ceiling_caps_percentage(self):
        """Test that max_position_size_ceiling caps the percentage-based limit."""
        config = SafetyConfig(
            max_position_size_pct=0.10,  # 10% = $100,000 on $1M portfolio
            max_position_size_ceiling=50000.0,  # But ceiling is $50k
            min_order_size=1.0,
        )
        limits = PositionLimits(config)

        # Portfolio = $1M, 10% = $100k, but ceiling = $50k
        allowed, remaining, reason = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="YES",
            proposed_position_size=10000.0,
            current_positions=[],
            portfolio_value=1000000.0,
        )

        assert allowed
        # Remaining should be capped by ceiling, not percentage
        assert remaining <= 50000.0

    def test_get_remaining_capacity(self):
        """Test convenience method for capacity pre-check."""
        config = SafetyConfig(
            max_position_size_pct=0.10,  # 10% = $100 on $1000
            min_order_size=1.0,
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 60.0, "category": "Politics"},
        ]

        remaining = limits.get_remaining_capacity(
            signal_market_id="0x123",
            current_positions=current_positions,
            portfolio_value=1000.0,
        )

        assert remaining == pytest.approx(40.0, abs=1.0)

    def test_get_remaining_capacity_at_capacity(self):
        """Test that get_remaining_capacity returns 0 when at capacity."""
        config = SafetyConfig(
            max_position_size_pct=0.10,
            min_order_size=1.0,
        )
        limits = PositionLimits(config)

        current_positions = [
            {"market_id": "0x123", "outcome_id": "YES", "value": 100.0, "category": "Politics"},
        ]

        remaining = limits.get_remaining_capacity(
            signal_market_id="0x123",
            current_positions=current_positions,
            portfolio_value=1000.0,
        )

        assert remaining == 0.0

    def test_scales_with_portfolio_size(self):
        """Test that limits scale with portfolio size."""
        config = SafetyConfig(
            max_position_size_pct=0.15,  # 15%
            min_order_size=1.0,
        )
        limits = PositionLimits(config)

        # Small portfolio: $100 → max $15/market
        allowed_small, remaining_small, _ = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="YES",
            proposed_position_size=10.0,
            current_positions=[],
            portfolio_value=100.0,
        )

        # Large portfolio: $10000 → max $1500/market
        allowed_large, remaining_large, _ = limits.check(
            signal_market_id="0x123",
            signal_outcome_id="YES",
            proposed_position_size=10.0,
            current_positions=[],
            portfolio_value=10000.0,
        )

        assert allowed_small and allowed_large
        assert remaining_large > remaining_small
        assert remaining_small <= 15.0
        assert remaining_large <= 1500.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
