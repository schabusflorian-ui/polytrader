"""
Unit tests for rebalancer.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.rebalancer import Rebalancer, RebalanceTrigger


class TestRebalancer:
    """Test rebalancer."""

    def test_should_rebalance_settlement(self):
        """Test rebalancing trigger for settled bets."""
        config = KellyConfig()
        rebalancer = Rebalancer(config)
        
        should_rebalance, trigger = rebalancer.should_rebalance(
            settled_bet_ids=["bet1", "bet2"]
        )
        
        assert should_rebalance is True
        assert trigger is not None
        assert trigger.trigger_type == "settlement"

    def test_should_rebalance_high_edge_signal(self):
        """Test rebalancing trigger for high-edge signal."""
        config = KellyConfig(min_edge_threshold=0.01)
        rebalancer = Rebalancer(config)
        
        should_rebalance, trigger = rebalancer.should_rebalance(
            new_signal_edge=0.05  # 5x minimum edge
        )
        
        assert should_rebalance is True
        assert trigger is not None
        assert trigger.trigger_type == "signal"

    def test_should_rebalance_bankroll_change(self):
        """Test rebalancing trigger for bankroll change."""
        config = KellyConfig(bankroll_change_threshold=0.05)
        rebalancer = Rebalancer(config)
        
        # Set initial bankroll
        rebalancer._last_bankroll = Decimal("10000")
        
        should_rebalance, trigger = rebalancer.should_rebalance(
            current_bankroll=Decimal("11000")  # 10% change
        )
        
        assert should_rebalance is True
        assert trigger is not None
        assert trigger.trigger_type == "bankroll"

    def test_should_rebalance_time_based(self):
        """Test time-based rebalancing."""
        config = KellyConfig(rebalance_interval_seconds=300)  # 5 minutes
        rebalancer = Rebalancer(config)
        
        # Set last rebalance to 6 minutes ago
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(seconds=360)
        
        should_rebalance, trigger = rebalancer.should_rebalance()
        
        assert should_rebalance is True
        assert trigger is not None
        assert trigger.trigger_type == "time"

    def test_should_rebalance_hysteresis(self):
        """Test that hysteresis prevents over-churn."""
        config = KellyConfig()
        rebalancer = Rebalancer(config)
        
        # Record a rebalance
        rebalancer.record_rebalance()
        
        # Immediately check again
        should_rebalance, trigger = rebalancer.should_rebalance()
        
        # Should not rebalance due to minimum interval
        assert should_rebalance is False

    def test_record_rebalance(self):
        """Test recording a rebalance."""
        config = KellyConfig()
        rebalancer = Rebalancer(config)
        
        trigger = RebalanceTrigger(
            trigger_type="signal",
            reason="Test",
            timestamp=datetime.now(timezone.utc),
        )
        
        rebalancer.record_rebalance(
            bankroll=Decimal("10000"),
            trigger=trigger,
        )
        
        assert rebalancer._last_rebalance is not None
        assert rebalancer._last_bankroll == Decimal("10000")

    def test_reset(self):
        """Test resetting rebalancer state."""
        config = KellyConfig()
        rebalancer = Rebalancer(config)
        
        rebalancer.record_rebalance(bankroll=Decimal("10000"))
        rebalancer.reset()
        
        assert rebalancer._last_rebalance is None
        assert rebalancer._last_bankroll is None

    def test_get_time_until_next_rebalance(self):
        """Test getting time until next rebalance."""
        config = KellyConfig(rebalance_interval_seconds=300)
        rebalancer = Rebalancer(config)
        
        # No previous rebalance
        assert rebalancer.get_time_until_next_rebalance() is None
        
        # Record rebalance
        rebalancer.record_rebalance()
        
        # Should return time until next
        time_until = rebalancer.get_time_until_next_rebalance()
        assert time_until is not None
        assert time_until.total_seconds() > 0
