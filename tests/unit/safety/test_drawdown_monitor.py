"""
Unit tests for drawdown monitoring and circuit breaker.
"""

from datetime import datetime, timedelta, timezone

import pytest

from polytrader.safety.config import SafetyConfig
from polytrader.safety.drawdown_monitor import DrawdownMonitor


class TestDrawdownMonitor:
    """Test DrawdownMonitor class."""

    def test_initial_state_allows_trading(self):
        """Test that initial state allows trading."""
        config = SafetyConfig(max_drawdown_pct=0.20)
        monitor = DrawdownMonitor(config)

        allowed, reason = monitor.check(current_portfolio_value=10000.0)

        assert allowed
        assert reason == "Drawdown within limits"
        assert monitor.all_time_high == 10000.0

    def test_increasing_value_updates_highs(self):
        """Test that increasing portfolio value updates high water marks."""
        config = SafetyConfig()
        monitor = DrawdownMonitor(config)

        monitor.check(current_portfolio_value=10000.0)
        assert monitor.all_time_high == 10000.0

        monitor.check(current_portfolio_value=12000.0)
        assert monitor.all_time_high == 12000.0
        assert monitor.daily_high == 12000.0

    def test_daily_drawdown_within_limit(self):
        """Test that drawdown within daily limit is allowed."""
        config = SafetyConfig(max_daily_drawdown_pct=0.05)  # 5%
        monitor = DrawdownMonitor(config)

        # Set daily high
        monitor.check(current_portfolio_value=10000.0)

        # Drop 4% (within 5% limit)
        allowed, reason = monitor.check(current_portfolio_value=9600.0)

        assert allowed

    def test_daily_drawdown_exceeds_limit(self):
        """Test that drawdown exceeding daily limit trips circuit breaker."""
        config = SafetyConfig(max_daily_drawdown_pct=0.05)  # 5%
        monitor = DrawdownMonitor(config)

        # Set daily high
        monitor.check(current_portfolio_value=10000.0)

        # Drop 6% (exceeds 5% limit)
        allowed, reason = monitor.check(current_portfolio_value=9400.0)

        assert not allowed
        assert "Daily drawdown limit exceeded" in reason
        assert monitor.circuit_breaker_tripped

    def test_weekly_drawdown_within_limit(self):
        """Test that drawdown within weekly limit is allowed."""
        config = SafetyConfig(
            max_daily_drawdown_pct=0.15,  # Higher than test value
            max_weekly_drawdown_pct=0.10,  # 10%
        )
        monitor = DrawdownMonitor(config)

        # Set weekly high
        monitor.check(current_portfolio_value=10000.0)

        # Drop 8% (within 10% limit)
        allowed, reason = monitor.check(current_portfolio_value=9200.0)

        assert allowed

    def test_weekly_drawdown_exceeds_limit(self):
        """Test that drawdown exceeding weekly limit trips circuit breaker."""
        config = SafetyConfig(
            max_daily_drawdown_pct=0.15,  # Higher than test value
            max_weekly_drawdown_pct=0.10,  # 10%
            max_drawdown_pct=0.20,  # Higher than test value
        )
        monitor = DrawdownMonitor(config)

        # Set weekly high
        monitor.check(current_portfolio_value=10000.0)

        # Drop 12% (exceeds 10% limit)
        allowed, reason = monitor.check(current_portfolio_value=8800.0)

        assert not allowed
        assert "Weekly drawdown limit exceeded" in reason
        assert monitor.circuit_breaker_tripped

    def test_max_drawdown_within_limit(self):
        """Test that drawdown within max limit is allowed."""
        config = SafetyConfig(
            max_daily_drawdown_pct=0.25,  # Higher than test value
            max_weekly_drawdown_pct=0.25,  # Higher than test value
            max_drawdown_pct=0.20,  # 20%
        )
        monitor = DrawdownMonitor(config)

        # Set all-time high
        monitor.check(current_portfolio_value=10000.0)

        # Drop 15% (within 20% limit)
        allowed, reason = monitor.check(current_portfolio_value=8500.0)

        assert allowed

    def test_max_drawdown_exceeds_limit(self):
        """Test that drawdown exceeding max limit trips circuit breaker."""
        config = SafetyConfig(
            max_daily_drawdown_pct=0.30,  # Higher than test value
            max_weekly_drawdown_pct=0.30,  # Higher than test value
            max_drawdown_pct=0.20,  # 20%
        )
        monitor = DrawdownMonitor(config)

        # Set all-time high
        monitor.check(current_portfolio_value=10000.0)

        # Drop 25% (exceeds 20% limit)
        allowed, reason = monitor.check(current_portfolio_value=7500.0)

        assert not allowed
        assert "Maximum drawdown limit exceeded" in reason
        assert monitor.circuit_breaker_tripped

    def test_circuit_breaker_remains_tripped(self):
        """Test that circuit breaker stays tripped after initial trip."""
        config = SafetyConfig(max_daily_drawdown_pct=0.05)
        monitor = DrawdownMonitor(config)

        # Trip circuit breaker
        monitor.check(current_portfolio_value=10000.0)
        monitor.check(current_portfolio_value=9400.0)  # Trips

        # Even if value recovers, circuit breaker stays tripped
        allowed, reason = monitor.check(current_portfolio_value=9900.0)

        assert not allowed
        assert "Circuit breaker tripped" in reason
        assert monitor.circuit_breaker_tripped

    def test_manual_circuit_breaker_reset_during_cooldown_fails(self):
        """Test that manual reset during cooldown fails."""
        config = SafetyConfig(
            max_daily_drawdown_pct=0.05,
            circuit_breaker_cooldown_minutes=60,
        )
        monitor = DrawdownMonitor(config)

        # Trip circuit breaker
        monitor.check(current_portfolio_value=10000.0)
        monitor.check(current_portfolio_value=9400.0)

        # Try to reset immediately (should fail)
        with pytest.raises(ValueError, match="cooldown"):
            monitor.manually_reset_circuit_breaker(authorized_by="test_user")

        assert monitor.circuit_breaker_tripped

    def test_manual_circuit_breaker_reset_after_cooldown_succeeds(self):
        """Test that manual reset after cooldown succeeds."""
        config = SafetyConfig(
            max_daily_drawdown_pct=0.05,
            circuit_breaker_cooldown_minutes=0,  # No cooldown for test
        )
        monitor = DrawdownMonitor(config)

        # Trip circuit breaker
        monitor.check(current_portfolio_value=10000.0)
        monitor.check(current_portfolio_value=9400.0)

        # Reset (no cooldown)
        monitor.manually_reset_circuit_breaker(authorized_by="test_user")

        assert not monitor.circuit_breaker_tripped
        assert monitor.circuit_breaker_reason is None

    def test_get_drawdown_metrics(self):
        """Test that drawdown metrics are correctly calculated."""
        config = SafetyConfig()
        monitor = DrawdownMonitor(config)

        monitor.check(current_portfolio_value=10000.0)
        monitor.check(current_portfolio_value=9000.0)

        metrics = monitor.get_drawdown_metrics(current_value=9000.0)

        assert metrics["current_value"] == 9000.0
        assert metrics["all_time_high"] == 10000.0
        assert metrics["drawdown_from_ath_pct"] == 0.10  # 10%
        assert metrics["daily_drawdown_pct"] == 0.10
        assert metrics["weekly_drawdown_pct"] == 0.10

    def test_daily_high_resets_at_midnight(self):
        """Test that daily high resets at day boundary."""
        config = SafetyConfig()
        monitor = DrawdownMonitor(config)

        # Set initial daily high
        monitor.check(current_portfolio_value=10000.0)
        assert monitor.daily_high == 10000.0

        # Simulate day passing by manipulating reset time
        monitor.daily_reset_time = datetime.now(timezone.utc) - timedelta(days=1)

        # Check with lower value - should reset daily high to current
        monitor.check(current_portfolio_value=8000.0)
        assert monitor.daily_high == 8000.0  # Reset to current value

    def test_weekly_high_resets_on_monday(self):
        """Test that weekly high resets on Monday."""
        config = SafetyConfig()
        monitor = DrawdownMonitor(config)

        # Set initial weekly high
        monitor.check(current_portfolio_value=10000.0)
        assert monitor.weekly_high == 10000.0

        # Simulate week passing by manipulating reset time
        monitor.weekly_reset_time = datetime.now(timezone.utc) - timedelta(days=8)

        # Check with lower value - should reset weekly high to current
        monitor.check(current_portfolio_value=8000.0)
        assert monitor.weekly_high == 8000.0  # Reset to current value

    def test_all_time_high_never_decreases(self):
        """Test that all-time high only increases, never decreases."""
        config = SafetyConfig()
        monitor = DrawdownMonitor(config)

        monitor.check(current_portfolio_value=10000.0)
        assert monitor.all_time_high == 10000.0

        monitor.check(current_portfolio_value=8000.0)
        assert monitor.all_time_high == 10000.0  # Unchanged

        monitor.check(current_portfolio_value=12000.0)
        assert monitor.all_time_high == 12000.0  # Increased

        monitor.check(current_portfolio_value=9000.0)
        assert monitor.all_time_high == 12000.0  # Unchanged

    def test_circuit_breaker_not_tripped_when_not_active(self):
        """Test that manually_reset_circuit_breaker handles not-tripped case."""
        config = SafetyConfig()
        monitor = DrawdownMonitor(config)

        # Reset when not tripped (should handle gracefully)
        monitor.manually_reset_circuit_breaker(authorized_by="test_user")

        # No error, still not tripped
        assert not monitor.circuit_breaker_tripped


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
