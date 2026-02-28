"""
Unit tests for Rebalancer.

Tests rebalancing triggers, hysteresis, and scheduling logic.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import time

import pytest

from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet
from polytrader.risk.polymarket.kelly.rebalancer import Rebalancer, RebalanceTrigger


@pytest.fixture
def kelly_config():
    """Standard Kelly configuration for testing."""
    config = KellyConfig(
        base_fraction=0.35,
        max_bet_fraction=0.15,
        max_total_exposure=0.20,
        min_edge_threshold=0.01,  # 1% min edge
        rebalance_interval_seconds=300,  # 5 minutes
        bankroll_change_threshold=0.05,  # 5%
    )
    return config


@pytest.fixture
def rebalancer(kelly_config):
    """Rebalancer instance."""
    return Rebalancer(config=kelly_config)


@pytest.fixture
def sample_bet():
    """Sample active bet."""
    return ActiveBet(
        bet_id="bet1",
        market_id="market1",
        outcome_id="outcome1",
        entry_price=Decimal("0.50"),
        calibrated_probability=0.60,
        uncertainty=0.05,
        expected_payoff=1.0,
        current_fraction=0.10,
        entry_time=datetime.now(timezone.utc),
        strategy_name="test_strategy",
    )


# =============================================================================
# Test: Settlement Triggers
# =============================================================================


class TestSettlementTriggers:
    """Test rebalancing triggers from bet settlements."""

    def test_settled_bet_triggers_rebalance(self, rebalancer):
        """Settled bets should trigger immediate rebalance."""
        should_rebalance, trigger = rebalancer.should_rebalance(
            settled_bet_ids=["bet1", "bet2"]
        )

        assert should_rebalance
        assert trigger is not None
        assert trigger.trigger_type == "settlement"
        assert "bet1" in trigger.reason
        assert "bet2" in trigger.reason

    def test_no_settled_bets_no_trigger(self, rebalancer):
        """Empty settled bet list should not trigger rebalance."""
        should_rebalance, trigger = rebalancer.should_rebalance(
            settled_bet_ids=[]
        )

        # Might trigger for other reasons, but not settlement
        if should_rebalance and trigger:
            assert trigger.trigger_type != "settlement"

    def test_should_rebalance_for_settlement_helper(self, rebalancer):
        """Helper method should return True for any settled bets."""
        assert rebalancer.should_rebalance_for_settlement(["bet1"])
        assert rebalancer.should_rebalance_for_settlement(["bet1", "bet2"])
        assert not rebalancer.should_rebalance_for_settlement([])


# =============================================================================
# Test: High-Edge Signal Triggers
# =============================================================================


class TestHighEdgeSignalTriggers:
    """Test rebalancing triggers from high-edge signals."""

    def test_high_edge_signal_triggers_rebalance(self, rebalancer):
        """Signal with >2x minimum edge should trigger rebalance."""
        # Min edge = 1%, so 2.1% edge should trigger (must be > 2x, not >=)
        should_rebalance, trigger = rebalancer.should_rebalance(
            new_signal_edge=0.021  # 2.1% edge = 2.1x minimum
        )

        assert should_rebalance
        assert trigger is not None
        assert trigger.trigger_type == "signal"

    def test_very_high_edge_signal_triggers(self, rebalancer):
        """Signal with very high edge should trigger rebalance."""
        should_rebalance, trigger = rebalancer.should_rebalance(
            new_signal_edge=0.10  # 10% edge = 10x minimum
        )

        assert should_rebalance
        assert trigger.trigger_type == "signal"

    def test_low_edge_signal_no_trigger(self, rebalancer):
        """Signal below 2x minimum edge should not trigger rebalance."""
        should_rebalance, trigger = rebalancer.should_rebalance(
            new_signal_edge=0.015  # 1.5% edge = 1.5x minimum
        )

        # Should not trigger for this reason
        if should_rebalance and trigger:
            assert trigger.trigger_type != "signal"

    def test_minimum_edge_signal_no_trigger(self, rebalancer):
        """Signal at exactly minimum edge should not trigger rebalance."""
        should_rebalance, trigger = rebalancer.should_rebalance(
            new_signal_edge=0.01  # Exactly minimum edge
        )

        # Should not trigger for signal
        if should_rebalance and trigger:
            assert trigger.trigger_type != "signal"


# =============================================================================
# Test: Bankroll Change Triggers
# =============================================================================


class TestBankrollChangeTriggers:
    """Test rebalancing triggers from bankroll changes."""

    def test_bankroll_increase_triggers_rebalance(self, rebalancer):
        """Bankroll increase >5% should trigger rebalance."""
        # Record initial bankroll
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        # Set last rebalance to 2 minutes ago (beyond hysteresis)
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=2)

        # Increase by 10%
        should_rebalance, trigger = rebalancer.should_rebalance(
            current_bankroll=Decimal("11000")
        )

        assert should_rebalance
        assert trigger is not None
        assert trigger.trigger_type == "bankroll"

    def test_bankroll_decrease_triggers_rebalance(self, rebalancer):
        """Bankroll decrease >5% should trigger rebalance."""
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        # Set last rebalance to 2 minutes ago
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=2)

        # Decrease by 10%
        should_rebalance, trigger = rebalancer.should_rebalance(
            current_bankroll=Decimal("9000")
        )

        assert should_rebalance
        assert trigger.trigger_type == "bankroll"

    def test_small_bankroll_change_no_trigger(self, rebalancer):
        """Bankroll change <5% should not trigger rebalance."""
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        # Set last rebalance to 2 minutes ago
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=2)

        # Change by 3%
        should_rebalance, trigger = rebalancer.should_rebalance(
            current_bankroll=Decimal("10300")
        )

        # Should not trigger for bankroll reason
        if should_rebalance and trigger:
            assert trigger.trigger_type != "bankroll"

    def test_no_previous_bankroll_no_trigger(self, rebalancer):
        """Should not trigger if no previous bankroll to compare."""
        should_rebalance, trigger = rebalancer.should_rebalance(
            current_bankroll=Decimal("10000")
        )

        # Should not trigger for bankroll reason on first call
        if should_rebalance and trigger:
            assert trigger.trigger_type != "bankroll"


# =============================================================================
# Test: Time-Based Triggers
# =============================================================================


class TestTimeBasedTriggers:
    """Test time-based rebalancing triggers."""

    def test_time_interval_triggers_rebalance(self, rebalancer):
        """Should trigger after rebalance interval passes."""
        # Record rebalance 6 minutes ago
        past_time = datetime.now(timezone.utc) - timedelta(minutes=6)
        rebalancer._last_rebalance = past_time

        should_rebalance, trigger = rebalancer.should_rebalance()

        assert should_rebalance
        assert trigger is not None
        assert trigger.trigger_type == "time"

    def test_before_interval_no_trigger(self, rebalancer):
        """Should not trigger before interval passes."""
        # Record rebalance 2 minutes ago (interval is 5 minutes)
        past_time = datetime.now(timezone.utc) - timedelta(minutes=2)
        rebalancer._last_rebalance = past_time

        should_rebalance, trigger = rebalancer.should_rebalance()

        # Should not trigger for time reason
        if should_rebalance and trigger:
            assert trigger.trigger_type != "time"

    def test_first_call_no_time_trigger(self, rebalancer):
        """First call should not trigger time-based rebalance."""
        should_rebalance, trigger = rebalancer.should_rebalance()

        # Should not trigger for time reason on first call
        if should_rebalance and trigger:
            assert trigger.trigger_type != "time"


# =============================================================================
# Test: Hysteresis (Minimum Interval)
# =============================================================================


class TestHysteresis:
    """Test hysteresis to prevent over-churn."""

    def test_hysteresis_prevents_rapid_rebalancing(self, rebalancer):
        """Should not rebalance within minimum interval."""
        # Record rebalance just now
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        # Immediately try to rebalance (even with high-edge signal)
        should_rebalance, trigger = rebalancer.should_rebalance(
            new_signal_edge=0.10,  # Very high edge
            settled_bet_ids=["bet1"],  # Settled bet
        )

        # Should be blocked by hysteresis
        assert not should_rebalance
        assert trigger is None

    def test_hysteresis_expires_after_minimum_interval(self, rebalancer):
        """Should allow rebalance after minimum interval."""
        # Record rebalance 2 minutes ago (minimum is 1 minute)
        past_time = datetime.now(timezone.utc) - timedelta(minutes=2)
        rebalancer._last_rebalance = past_time

        # Should now allow rebalancing
        should_rebalance, trigger = rebalancer.should_rebalance(
            new_signal_edge=0.10
        )

        assert should_rebalance
        assert trigger is not None


# =============================================================================
# Test: Record Rebalance
# =============================================================================


class TestRecordRebalance:
    """Test rebalance recording functionality."""

    def test_record_rebalance_updates_timestamp(self, rebalancer):
        """Recording rebalance should update last rebalance timestamp."""
        assert rebalancer._last_rebalance is None

        rebalancer.record_rebalance()

        assert rebalancer._last_rebalance is not None

    def test_record_rebalance_updates_bankroll(self, rebalancer):
        """Recording rebalance should update last bankroll."""
        assert rebalancer._last_bankroll is None

        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        assert rebalancer._last_bankroll == Decimal("10000")

    def test_record_rebalance_with_trigger(self, rebalancer):
        """Recording rebalance with trigger should log it."""
        trigger = RebalanceTrigger(
            trigger_type="signal",
            reason="High-edge signal",
            timestamp=datetime.now(timezone.utc),
        )

        # Should not crash
        rebalancer.record_rebalance(bankroll=Decimal("10000"), trigger=trigger)


# =============================================================================
# Test: Reset
# =============================================================================


class TestReset:
    """Test rebalancer state reset."""

    def test_reset_clears_state(self, rebalancer):
        """Reset should clear all state."""
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        assert rebalancer._last_rebalance is not None
        assert rebalancer._last_bankroll is not None

        rebalancer.reset()

        assert rebalancer._last_rebalance is None
        assert rebalancer._last_bankroll is None


# =============================================================================
# Test: Time Until Next Rebalance
# =============================================================================


class TestTimeUntilNextRebalance:
    """Test calculation of time until next scheduled rebalance."""

    def test_no_previous_rebalance_returns_none(self, rebalancer):
        """Should return None if no previous rebalance."""
        time_until = rebalancer.get_time_until_next_rebalance()

        assert time_until is None

    def test_time_until_next_rebalance(self, rebalancer):
        """Should return correct time until next rebalance."""
        # Record rebalance 2 minutes ago (interval is 5 minutes)
        past_time = datetime.now(timezone.utc) - timedelta(minutes=2)
        rebalancer._last_rebalance = past_time

        time_until = rebalancer.get_time_until_next_rebalance()

        # Should be approximately 3 minutes
        assert time_until is not None
        assert timedelta(minutes=2, seconds=50) < time_until < timedelta(minutes=3, seconds=10)

    def test_overdue_rebalance_returns_zero(self, rebalancer):
        """Should return zero timedelta if rebalance is overdue."""
        # Record rebalance 10 minutes ago (interval is 5 minutes)
        past_time = datetime.now(timezone.utc) - timedelta(minutes=10)
        rebalancer._last_rebalance = past_time

        time_until = rebalancer.get_time_until_next_rebalance()

        assert time_until is not None
        assert time_until == timedelta(0)


# =============================================================================
# Test: Trigger Priority
# =============================================================================


class TestTriggerPriority:
    """Test that triggers are checked in correct priority order."""

    def test_settlement_highest_priority(self, rebalancer):
        """Settlement should trigger even with other conditions."""
        # Set up conditions for all trigger types
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        # Set last rebalance to 2 minutes ago (bypass hysteresis)
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=2)

        should_rebalance, trigger = rebalancer.should_rebalance(
            settled_bet_ids=["bet1"],  # Settlement (highest priority)
            new_signal_edge=0.10,  # High-edge signal
            current_bankroll=Decimal("11000"),  # Bankroll change
        )

        # Should trigger for settlement (checked first)
        assert should_rebalance
        assert trigger.trigger_type == "settlement"

    def test_signal_second_priority(self, rebalancer):
        """Signal should trigger if no settlement."""
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        # Set last rebalance to 2 minutes ago
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=2)

        should_rebalance, trigger = rebalancer.should_rebalance(
            new_signal_edge=0.10,  # High-edge signal
            current_bankroll=Decimal("11000"),  # Bankroll change
        )

        # Should trigger for signal (checked second)
        assert should_rebalance
        assert trigger.trigger_type == "signal"


# =============================================================================
# Test: RebalanceTrigger Dataclass
# =============================================================================


class TestRebalanceTriggerDataclass:
    """Test RebalanceTrigger dataclass."""

    def test_rebalance_trigger_creation(self):
        """RebalanceTrigger should be created with all fields."""
        timestamp = datetime.now(timezone.utc)

        trigger = RebalanceTrigger(
            trigger_type="signal",
            reason="High-edge signal: 0.10",
            timestamp=timestamp,
        )

        assert trigger.trigger_type == "signal"
        assert trigger.reason == "High-edge signal: 0.10"
        assert trigger.timestamp == timestamp


# =============================================================================
# Test: Edge Cases
# =============================================================================


class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_zero_bankroll(self, rebalancer):
        """Should handle zero bankroll gracefully."""
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        # Set last rebalance to 2 minutes ago
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=2)

        # Should not crash with zero bankroll
        should_rebalance, trigger = rebalancer.should_rebalance(
            current_bankroll=Decimal("0")
        )

        # Might trigger, but shouldn't crash
        assert isinstance(should_rebalance, bool)

    def test_negative_edge_signal(self, rebalancer):
        """Should handle negative edge signals."""
        should_rebalance, trigger = rebalancer.should_rebalance(
            new_signal_edge=-0.05
        )

        # Should not trigger for signal
        if should_rebalance and trigger:
            assert trigger.trigger_type != "signal"

    def test_very_large_bankroll_change(self, rebalancer):
        """Should handle very large bankroll changes."""
        rebalancer.record_rebalance(bankroll=Decimal("1000"))

        # Set last rebalance to 2 minutes ago
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=2)

        # 10x increase
        should_rebalance, trigger = rebalancer.should_rebalance(
            current_bankroll=Decimal("10000")
        )

        assert should_rebalance
        assert trigger.trigger_type == "bankroll"


# =============================================================================
# Test: Integration Scenarios
# =============================================================================


class TestIntegrationScenarios:
    """Test realistic rebalancing scenarios."""

    def test_typical_trading_session(self, rebalancer):
        """Test typical trading session with multiple events."""
        # Start session
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        # Set last rebalance to 2 minutes ago
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=2)

        # High-edge signal arrives
        should_rebalance_1, trigger_1 = rebalancer.should_rebalance(
            new_signal_edge=0.05
        )
        assert should_rebalance_1
        assert trigger_1.trigger_type == "signal"

        # Record rebalance
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        # Set last rebalance to 2 minutes ago
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=2)

        # Small bankroll change - no trigger
        should_rebalance_2, trigger_2 = rebalancer.should_rebalance(
            current_bankroll=Decimal("10200")
        )
        # Might not trigger due to small change
        if should_rebalance_2 and trigger_2:
            assert trigger_2.trigger_type != "bankroll"

        # Bet settles (set last rebalance to allow trigger)
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=2)
        should_rebalance_3, trigger_3 = rebalancer.should_rebalance(
            settled_bet_ids=["bet1"]
        )
        assert should_rebalance_3
        assert trigger_3.trigger_type == "settlement"

    def test_drawdown_scenario(self, rebalancer):
        """Test rebalancing during drawdown."""
        # Start with $10k
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        # Set last rebalance to 2 minutes ago
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=2)

        # Lose 10% (drawdown)
        should_rebalance, trigger = rebalancer.should_rebalance(
            current_bankroll=Decimal("9000")
        )

        # Should trigger rebalance due to bankroll change
        assert should_rebalance
        assert trigger.trigger_type == "bankroll"

    def test_rapid_growth_scenario(self, rebalancer):
        """Test rebalancing during rapid bankroll growth."""
        # Start with $10k
        rebalancer.record_rebalance(bankroll=Decimal("10000"))

        # Set last rebalance to 2 minutes ago
        rebalancer._last_rebalance = datetime.now(timezone.utc) - timedelta(minutes=2)

        # Gain 20% quickly
        should_rebalance, trigger = rebalancer.should_rebalance(
            current_bankroll=Decimal("12000")
        )

        # Should trigger rebalance
        assert should_rebalance
        assert trigger.trigger_type == "bankroll"
