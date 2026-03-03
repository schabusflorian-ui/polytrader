"""
Unit tests for order rate limiting.
"""

from datetime import datetime, timedelta, timezone

import pytest

from polytrader.safety.config import SafetyConfig
from polytrader.safety.order_rate_limiter import OrderRateLimiter


class TestOrderRateLimiter:
    """Test OrderRateLimiter class."""

    def test_initial_state_allows_orders(self):
        """Test that initial state allows orders."""
        config = SafetyConfig(max_orders_per_minute=10)
        limiter = OrderRateLimiter(config)

        allowed, reason = limiter.check()

        assert allowed
        assert reason == "Rate limits satisfied"

    def test_order_size_within_limit(self):
        """Test that order size within limit is allowed (percentage-based)."""
        config = SafetyConfig(max_order_size_pct=0.10)  # 10% of portfolio
        limiter = OrderRateLimiter(config)

        # Portfolio = $5000, max order = $500, order = $400
        allowed, reason = limiter.check(order_size=400.0, portfolio_value=5000.0)

        assert allowed

    def test_order_size_exceeds_limit(self):
        """Test that order size exceeding limit is rejected (percentage-based)."""
        config = SafetyConfig(max_order_size_pct=0.10)  # 10% of portfolio
        limiter = OrderRateLimiter(config)

        # Portfolio = $5000, max order = $500, order = $600
        allowed, reason = limiter.check(order_size=600.0, portfolio_value=5000.0)

        assert not allowed
        assert "Order size $600.00 exceeds maximum $500.00" in reason

    def test_order_size_skipped_without_portfolio_value(self):
        """Test that order size check is skipped when portfolio_value not provided."""
        config = SafetyConfig(max_order_size_pct=0.10)
        limiter = OrderRateLimiter(config)

        # No portfolio_value → size check skipped
        allowed, reason = limiter.check(order_size=100000.0)

        assert allowed

    def test_orders_per_minute_within_limit(self):
        """Test that orders within per-minute limit are allowed."""
        config = SafetyConfig(max_orders_per_minute=5)
        limiter = OrderRateLimiter(config)

        # Submit 4 orders (within limit of 5)
        for i in range(4):
            allowed, reason = limiter.check()
            assert allowed
            limiter.record_order()

        # 5th order should still be allowed
        allowed, reason = limiter.check()
        assert allowed

    def test_orders_per_minute_exceeds_limit(self):
        """Test that orders exceeding per-minute limit are rejected."""
        config = SafetyConfig(
            max_orders_per_minute=5,
            rate_limit_cooldown_minutes=5,
        )
        limiter = OrderRateLimiter(config)

        # Submit 5 orders (at limit)
        for i in range(5):
            limiter.record_order()

        # 6th order should be rejected
        allowed, reason = limiter.check()

        assert not allowed
        assert "Orders per minute limit exceeded" in reason
        assert limiter.in_cooldown

    def test_orders_per_hour_within_limit(self):
        """Test that orders within per-hour limit are allowed."""
        config = SafetyConfig(
            max_orders_per_minute=100,  # High enough to not block
            max_orders_per_hour=100,
        )
        limiter = OrderRateLimiter(config)

        # Submit 50 orders (within limit of 100)
        for i in range(50):
            limiter.record_order()

        # Should still allow orders
        allowed, reason = limiter.check()
        assert allowed, f"Expected to pass but got: {reason}"

    def test_orders_per_hour_exceeds_limit(self):
        """Test that orders exceeding per-hour limit are rejected."""
        config = SafetyConfig(
            max_orders_per_minute=20,  # High enough to not block
            max_orders_per_hour=10,
        )
        limiter = OrderRateLimiter(config)

        # Submit 10 orders (at limit)
        for i in range(10):
            limiter.record_order()

        # 11th order should be rejected
        allowed, reason = limiter.check()

        assert not allowed
        assert "Orders per hour limit exceeded" in reason

    def test_old_orders_removed_from_minute_window(self):
        """Test that orders older than 1 minute are removed from tracking."""
        config = SafetyConfig(max_orders_per_minute=5)
        limiter = OrderRateLimiter(config)

        # Add orders manually to past
        now = datetime.now(timezone.utc)
        for i in range(5):
            limiter.orders_last_minute.append(now - timedelta(seconds=90))  # 90s ago

        # Check should allow order (old orders cleaned up)
        allowed, reason = limiter.check()

        assert allowed
        assert len(limiter.orders_last_minute) == 0  # Cleaned up

    def test_old_orders_removed_from_hour_window(self):
        """Test that orders older than 1 hour are removed from tracking."""
        config = SafetyConfig(max_orders_per_hour=10)
        limiter = OrderRateLimiter(config)

        # Add orders manually to past
        now = datetime.now(timezone.utc)
        for i in range(10):
            limiter.orders_last_hour.append(now - timedelta(hours=2))  # 2 hours ago

        # Check should allow order (old orders cleaned up)
        allowed, reason = limiter.check()

        assert allowed
        assert len(limiter.orders_last_hour) == 0  # Cleaned up

    def test_cooldown_blocks_orders(self):
        """Test that cooldown period blocks orders."""
        config = SafetyConfig(
            max_orders_per_minute=2,
            rate_limit_cooldown_minutes=5,
        )
        limiter = OrderRateLimiter(config)

        # Trigger cooldown by exceeding limit
        limiter.record_order()
        limiter.record_order()
        allowed, reason = limiter.check()  # Triggers cooldown

        assert not allowed
        assert limiter.in_cooldown

        # Try again immediately (should still be blocked)
        allowed, reason = limiter.check()

        assert not allowed
        assert "Rate limiter in cooldown" in reason

    def test_cooldown_expires(self):
        """Test that cooldown expires after duration."""
        config = SafetyConfig(
            max_orders_per_minute=2,
            rate_limit_cooldown_minutes=0,  # Instant cooldown for test
        )
        limiter = OrderRateLimiter(config)

        # Trigger cooldown
        limiter.record_order()
        limiter.record_order()
        limiter.check()  # Triggers cooldown

        # Manually expire cooldown
        limiter.cooldown_end_time = datetime.now(timezone.utc) - timedelta(seconds=1)

        # Should allow orders again (cooldown expired, but still need to clean old orders)
        # First check triggers exit from cooldown
        limiter.check()

        # Manually clear old orders to simulate time passing
        limiter.orders_last_minute.clear()
        limiter.orders_last_hour.clear()

        # Now should allow
        allowed, reason = limiter.check()
        assert allowed

    def test_manual_cooldown_reset(self):
        """Test that manual cooldown reset works."""
        config = SafetyConfig(
            max_orders_per_minute=2,
            rate_limit_cooldown_minutes=60,
        )
        limiter = OrderRateLimiter(config)

        # Trigger cooldown
        limiter.record_order()
        limiter.record_order()
        limiter.check()  # Triggers cooldown

        assert limiter.in_cooldown

        # Manual reset
        limiter.manually_reset_cooldown(authorized_by="test_user")

        assert not limiter.in_cooldown
        assert limiter.cooldown_end_time is None

    def test_get_rate_limit_status(self):
        """Test that rate limit status is correctly returned."""
        config = SafetyConfig(
            max_orders_per_minute=10,
            max_orders_per_hour=100,
        )
        limiter = OrderRateLimiter(config)

        # Submit some orders
        limiter.record_order()
        limiter.record_order()
        limiter.record_order()

        status = limiter.get_rate_limit_status()

        assert status["orders_last_minute"] == 3
        assert status["max_orders_per_minute"] == 10
        assert status["orders_last_hour"] == 3
        assert status["max_orders_per_hour"] == 100
        assert status["in_cooldown"] is False
        assert status["cooldown_end_time"] is None

    def test_record_order_updates_both_windows(self):
        """Test that recording order updates both minute and hour windows."""
        config = SafetyConfig()
        limiter = OrderRateLimiter(config)

        limiter.record_order()

        assert len(limiter.orders_last_minute) == 1
        assert len(limiter.orders_last_hour) == 1

    def test_manual_reset_when_not_in_cooldown(self):
        """Test that manual reset when not in cooldown handles gracefully."""
        config = SafetyConfig()
        limiter = OrderRateLimiter(config)

        # Reset when not in cooldown (should handle gracefully)
        limiter.manually_reset_cooldown(authorized_by="test_user")

        # No error
        assert not limiter.in_cooldown


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
