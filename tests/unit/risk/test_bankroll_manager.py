"""
Unit tests for Bankroll Manager.

Tests bankroll growth tracking, Kelly number calculation, and rebalancing triggers.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.risk.polymarket.kelly.bankroll_manager import (
    BankrollManager,
    BankrollMetrics,
)
from polytrader.risk.polymarket.kelly.config import KellyConfig


@pytest.fixture
def kelly_config():
    """Standard Kelly configuration for testing."""
    config = KellyConfig(
        base_fraction=0.35,
        max_bet_fraction=0.15,
        max_total_exposure=0.20,
        min_edge_threshold=0.01,
        transaction_cost_rate=0.02,
    )
    return config


@pytest.fixture
def bankroll_manager(kelly_config):
    """Bankroll manager instance."""
    return BankrollManager(config=kelly_config)


# =============================================================================
# Test: Equity Updates
# =============================================================================


class TestEquityUpdates:
    """Test equity tracking functionality."""

    def test_initial_equity_update(self, bankroll_manager):
        """First equity update should set initial and peak equity."""
        initial_equity = Decimal("10000")

        bankroll_manager.update_equity(initial_equity)

        assert bankroll_manager._initial_equity == initial_equity
        assert bankroll_manager._peak_equity == initial_equity
        assert len(bankroll_manager._equity_history) == 1

    def test_equity_update_increases_peak(self, bankroll_manager):
        """Higher equity should update peak equity."""
        bankroll_manager.update_equity(Decimal("10000"))
        bankroll_manager.update_equity(Decimal("12000"))  # New peak

        assert bankroll_manager._peak_equity == Decimal("12000")

    def test_equity_update_does_not_decrease_peak(self, bankroll_manager):
        """Lower equity should not decrease peak equity."""
        bankroll_manager.update_equity(Decimal("10000"))
        bankroll_manager.update_equity(Decimal("12000"))  # Peak
        bankroll_manager.update_equity(Decimal("11000"))  # Drawdown

        # Peak should remain at 12000
        assert bankroll_manager._peak_equity == Decimal("12000")

    def test_equity_history_limited_to_1000(self, bankroll_manager):
        """Equity history should be limited to last 1000 updates."""
        # Add 1100 updates
        for i in range(1100):
            bankroll_manager.update_equity(Decimal("10000"))

        # Should keep only last 1000
        assert len(bankroll_manager._equity_history) == 1000


# =============================================================================
# Test: Kelly Number Calculation
# =============================================================================


class TestKellyNumberCalculation:
    """Test Kelly number tracking."""

    def test_kelly_number_equals_total_fraction(self, bankroll_manager):
        """Kelly number should equal total Kelly fraction."""
        total_fraction = 0.25
        current_equity = Decimal("10000")

        kelly_number = bankroll_manager.calculate_kelly_number(
            total_kelly_fraction=total_fraction,
            current_equity=current_equity,
        )

        assert kelly_number == total_fraction

    def test_kelly_number_history_tracked(self, bankroll_manager):
        """Kelly number history should be tracked."""
        bankroll_manager.calculate_kelly_number(0.20, Decimal("10000"))
        bankroll_manager.calculate_kelly_number(0.25, Decimal("10500"))
        bankroll_manager.calculate_kelly_number(0.30, Decimal("11000"))

        assert len(bankroll_manager._kelly_number_history) == 3

    def test_kelly_number_history_limited_to_1000(self, bankroll_manager):
        """Kelly number history should be limited to 1000 entries."""
        for i in range(1100):
            bankroll_manager.calculate_kelly_number(0.20, Decimal("10000"))

        assert len(bankroll_manager._kelly_number_history) == 1000


# =============================================================================
# Test: Bankroll Metrics Calculation
# =============================================================================


class TestBankrollMetricsCalculation:
    """Test comprehensive bankroll metrics."""

    def test_initial_metrics(self, bankroll_manager):
        """Initial metrics should be calculated correctly."""
        current_equity = Decimal("10000")
        total_kelly_fraction = 0.20

        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=current_equity,
            total_kelly_fraction=total_kelly_fraction,
        )

        assert metrics.current_equity == current_equity
        assert metrics.peak_equity == current_equity
        assert metrics.kelly_number == total_kelly_fraction
        assert metrics.bankroll_stage == "small"

    def test_metrics_with_growth(self, bankroll_manager):
        """Metrics should reflect bankroll growth."""
        # Initial equity
        bankroll_manager.update_equity(Decimal("10000"))

        # Add delay to simulate time passage
        import time
        time.sleep(0.01)

        # Grow to 12000
        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("12000"),
            total_kelly_fraction=0.20,
        )

        assert metrics.current_equity == Decimal("12000")
        assert metrics.peak_equity == Decimal("12000")
        assert metrics.actual_growth_rate > 0  # Positive growth

    def test_metrics_with_loss(self, bankroll_manager):
        """Metrics should reflect bankroll loss."""
        # Initial equity
        bankroll_manager.update_equity(Decimal("10000"))

        # Add delay
        import time
        time.sleep(0.01)

        # Drop to 9000
        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("9000"),
            total_kelly_fraction=0.20,
        )

        assert metrics.current_equity == Decimal("9000")
        assert metrics.peak_equity == Decimal("10000")  # Peak doesn't decrease
        assert metrics.actual_growth_rate < 0  # Negative growth


# =============================================================================
# Test: Bankroll Stage Detection
# =============================================================================


class TestBankrollStageDetection:
    """Test bankroll stage classification."""

    def test_small_bankroll_stage(self, bankroll_manager):
        """Bankroll below 1.5x initial should be 'small'."""
        bankroll_manager.update_equity(Decimal("10000"))  # Initial

        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("12000"),  # 1.2x initial
            total_kelly_fraction=0.20,
        )

        assert metrics.bankroll_stage == "small"

    def test_medium_bankroll_stage(self, bankroll_manager):
        """Bankroll between 1.5x and 5x initial should be 'medium'."""
        bankroll_manager.update_equity(Decimal("10000"))  # Initial

        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("30000"),  # 3x initial
            total_kelly_fraction=0.20,
        )

        assert metrics.bankroll_stage == "medium"

    def test_large_bankroll_stage(self, bankroll_manager):
        """Bankroll above 5x initial should be 'large'."""
        bankroll_manager.update_equity(Decimal("10000"))  # Initial

        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("60000"),  # 6x initial
            total_kelly_fraction=0.20,
        )

        assert metrics.bankroll_stage == "large"

    def test_stage_transitions(self, bankroll_manager):
        """Test bankroll transitions through stages."""
        bankroll_manager.update_equity(Decimal("10000"))  # Initial

        # Small stage
        metrics1 = bankroll_manager.calculate_bankroll_metrics(
            Decimal("12000"), 0.20
        )
        assert metrics1.bankroll_stage == "small"

        # Medium stage
        metrics2 = bankroll_manager.calculate_bankroll_metrics(
            Decimal("30000"), 0.20
        )
        assert metrics2.bankroll_stage == "medium"

        # Large stage
        metrics3 = bankroll_manager.calculate_bankroll_metrics(
            Decimal("60000"), 0.20
        )
        assert metrics3.bankroll_stage == "large"


# =============================================================================
# Test: Stage Adjustments
# =============================================================================


class TestStageAdjustments:
    """Test Kelly adjustment factors for different bankroll stages."""

    def test_small_stage_adjustment(self, bankroll_manager):
        """Small bankroll should have aggressive adjustment (1.1)."""
        adjustment = bankroll_manager.get_stage_adjustment("small")
        assert adjustment == 1.1

    def test_medium_stage_adjustment(self, bankroll_manager):
        """Medium bankroll should have neutral adjustment (1.0)."""
        adjustment = bankroll_manager.get_stage_adjustment("medium")
        assert adjustment == 1.0

    def test_large_stage_adjustment(self, bankroll_manager):
        """Large bankroll should have conservative adjustment (0.9)."""
        adjustment = bankroll_manager.get_stage_adjustment("large")
        assert adjustment == 0.9

    def test_unknown_stage_adjustment(self, bankroll_manager):
        """Unknown stage should default to 1.0."""
        adjustment = bankroll_manager.get_stage_adjustment("unknown")
        assert adjustment == 1.0


# =============================================================================
# Test: Rebalancing Triggers
# =============================================================================


class TestRebalancingTriggers:
    """Test rebalancing trigger logic."""

    def test_no_rebalance_if_kelly_unchanged(self, bankroll_manager):
        """Should not rebalance if Kelly number unchanged."""
        should_rebalance = bankroll_manager.should_rebalance(
            current_kelly_number=0.20,
            previous_kelly_number=0.20,
            threshold=0.05,
        )

        assert not should_rebalance

    def test_no_rebalance_if_small_drift(self, bankroll_manager):
        """Should not rebalance if Kelly number drift is small."""
        should_rebalance = bankroll_manager.should_rebalance(
            current_kelly_number=0.21,  # 5% drift
            previous_kelly_number=0.20,
            threshold=0.05,
        )

        assert not should_rebalance

    def test_rebalance_if_large_drift(self, bankroll_manager):
        """Should rebalance if Kelly number drift exceeds threshold."""
        should_rebalance = bankroll_manager.should_rebalance(
            current_kelly_number=0.25,  # 25% drift
            previous_kelly_number=0.20,
            threshold=0.05,
        )

        assert should_rebalance

    def test_rebalance_if_drift_down(self, bankroll_manager):
        """Should rebalance if Kelly number drifts downward."""
        should_rebalance = bankroll_manager.should_rebalance(
            current_kelly_number=0.15,  # 25% drift down
            previous_kelly_number=0.20,
            threshold=0.05,
        )

        assert should_rebalance

    def test_no_rebalance_if_previous_zero(self, bankroll_manager):
        """Should not rebalance if previous Kelly number is zero."""
        should_rebalance = bankroll_manager.should_rebalance(
            current_kelly_number=0.20,
            previous_kelly_number=0.0,
            threshold=0.05,
        )

        assert not should_rebalance

    def test_custom_threshold(self, bankroll_manager):
        """Should respect custom rebalancing threshold."""
        # 10% drift with 15% threshold = no rebalance
        should_not_rebalance = bankroll_manager.should_rebalance(
            current_kelly_number=0.22,
            previous_kelly_number=0.20,
            threshold=0.15,
        )
        assert not should_not_rebalance

        # 10% drift with 5% threshold = rebalance
        should_rebalance = bankroll_manager.should_rebalance(
            current_kelly_number=0.22,
            previous_kelly_number=0.20,
            threshold=0.05,
        )
        assert should_rebalance


# =============================================================================
# Test: Growth Rate Calculation
# =============================================================================


class TestGrowthRateCalculation:
    """Test growth rate calculations."""

    def test_zero_growth_rate_initially(self, bankroll_manager):
        """Growth rate should be zero with single data point."""
        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("10000"),
            total_kelly_fraction=0.20,
        )

        assert metrics.actual_growth_rate == 0.0

    def test_positive_growth_rate(self, bankroll_manager):
        """Growth rate should be positive for increasing equity."""
        bankroll_manager.update_equity(Decimal("10000"))

        import time
        time.sleep(0.01)

        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("11000"),  # 10% gain
            total_kelly_fraction=0.20,
        )

        # Should have positive growth
        assert metrics.actual_growth_rate > 0

    def test_negative_growth_rate(self, bankroll_manager):
        """Growth rate should be negative for decreasing equity."""
        bankroll_manager.update_equity(Decimal("10000"))

        import time
        time.sleep(0.01)

        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("9000"),  # 10% loss
            total_kelly_fraction=0.20,
        )

        # Should have negative growth
        assert metrics.actual_growth_rate < 0


# =============================================================================
# Test: Growth Efficiency
# =============================================================================


class TestGrowthEfficiency:
    """Test growth efficiency calculation."""

    def test_growth_efficiency_calculation(self, bankroll_manager):
        """Growth efficiency should be actual / optimal."""
        bankroll_manager.update_equity(Decimal("10000"))

        import time
        time.sleep(0.01)

        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("11000"),  # 10% gain
            total_kelly_fraction=0.20,
        )

        # Kelly optimal growth estimate = kelly_number * 0.1 = 0.20 * 0.1 = 0.02
        # Growth efficiency should be <= 1.0
        assert 0.0 <= metrics.growth_efficiency <= 1.0

    def test_zero_growth_efficiency_no_optimal(self, bankroll_manager):
        """Growth efficiency should be zero if no optimal growth."""
        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("10000"),
            total_kelly_fraction=0.0,  # No Kelly allocation
        )

        assert metrics.growth_efficiency == 0.0


# =============================================================================
# Test: Edge Cases
# =============================================================================


class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_zero_initial_equity(self, bankroll_manager):
        """Should handle zero initial equity gracefully."""
        bankroll_manager.update_equity(Decimal("0"))

        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("0"),
            total_kelly_fraction=0.0,
        )

        # Should not crash
        assert metrics.current_equity == Decimal("0")
        assert metrics.actual_growth_rate == 0.0

    def test_very_small_equity(self, bankroll_manager):
        """Should handle very small equity values."""
        bankroll_manager.update_equity(Decimal("0.01"))

        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("0.02"),
            total_kelly_fraction=0.10,
        )

        # Should not crash
        assert metrics.current_equity == Decimal("0.02")

    def test_large_kelly_number(self, bankroll_manager):
        """Should handle large Kelly numbers (>1.0)."""
        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("10000"),
            total_kelly_fraction=1.5,  # Over-leveraged
        )

        assert metrics.kelly_number == 1.5

    def test_negative_kelly_number(self, bankroll_manager):
        """Should handle negative Kelly numbers (short positions)."""
        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("10000"),
            total_kelly_fraction=-0.20,
        )

        assert metrics.kelly_number == -0.20


# =============================================================================
# Test: BankrollMetrics Dataclass
# =============================================================================


class TestBankrollMetricsDataclass:
    """Test BankrollMetrics dataclass."""

    def test_bankroll_metrics_creation(self):
        """BankrollMetrics should be created with all fields."""
        metrics = BankrollMetrics(
            current_equity=Decimal("10000"),
            peak_equity=Decimal("12000"),
            kelly_number=0.25,
            kelly_optimal_growth=0.025,
            actual_growth_rate=0.020,
            growth_efficiency=0.80,
            bankroll_stage="medium",
        )

        assert metrics.current_equity == Decimal("10000")
        assert metrics.peak_equity == Decimal("12000")
        assert metrics.kelly_number == 0.25
        assert metrics.kelly_optimal_growth == 0.025
        assert metrics.actual_growth_rate == 0.020
        assert metrics.growth_efficiency == 0.80
        assert metrics.bankroll_stage == "medium"


# =============================================================================
# Test: Integration Scenarios
# =============================================================================


class TestIntegrationScenarios:
    """Test realistic bankroll management scenarios."""

    def test_growth_scenario(self, bankroll_manager):
        """Test bankroll growing from small to large stage."""
        # Start with $10k
        bankroll_manager.update_equity(Decimal("10000"))

        # Grow through stages
        stages_seen = []

        for equity in [12000, 20000, 30000, 50000, 70000]:
            metrics = bankroll_manager.calculate_bankroll_metrics(
                current_equity=Decimal(str(equity)),
                total_kelly_fraction=0.20,
            )
            stages_seen.append(metrics.bankroll_stage)

        # Should have seen at least 2 different stages
        assert len(set(stages_seen)) >= 2

    def test_drawdown_scenario(self, bankroll_manager):
        """Test bankroll with drawdown."""
        # Start with $10k
        bankroll_manager.update_equity(Decimal("10000"))

        # Grow to $20k
        bankroll_manager.update_equity(Decimal("20000"))

        # Drawdown to $15k
        metrics = bankroll_manager.calculate_bankroll_metrics(
            current_equity=Decimal("15000"),
            total_kelly_fraction=0.15,
        )

        # Peak should still be $20k
        assert metrics.peak_equity == Decimal("20000")
        # Current should be $15k
        assert metrics.current_equity == Decimal("15000")

    def test_rebalancing_scenario(self, bankroll_manager):
        """Test rebalancing triggers during equity changes."""
        bankroll_manager.update_equity(Decimal("10000"))

        previous_kelly = 0.20

        # Small changes should not trigger rebalance
        assert not bankroll_manager.should_rebalance(0.21, previous_kelly, 0.05)

        # Large changes should trigger rebalance
        assert bankroll_manager.should_rebalance(0.30, previous_kelly, 0.05)
