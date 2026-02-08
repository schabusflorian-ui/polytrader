"""
Unit tests for agent tournament system.

Tests bundle performance aggregation and scoring logic.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts" / "backtest"))

from agent_tournament import (
    AGENT_BUNDLES,
    StrategyResult,
    aggregate_bundle_performance,
    calculate_composite_score,
)


class TestCompositeScore:
    """Test composite score calculation."""

    def test_perfect_score(self):
        """Test maximum possible score."""
        score = calculate_composite_score(
            sharpe=3.0,  # Max normalized
            returns=100.0,  # Max normalized
            drawdown=0.0,  # No drawdown
            win_rate=100.0,  # Perfect win rate
            trades=50,  # Full trade bonus
        )
        assert score == 1.0

    def test_worst_score(self):
        """Test worst possible score (can be negative)."""
        score = calculate_composite_score(
            sharpe=-2.0,  # Min normalized
            returns=-50.0,  # Min normalized
            drawdown=50.0,  # Max penalty
            win_rate=0.0,  # No wins
            trades=0,  # No trades
        )
        # Worst score can be negative (terrible performance)
        assert score < 0.0
        assert score == pytest.approx(-0.3917, rel=1e-3)

    def test_average_score(self):
        """Test average performance."""
        score = calculate_composite_score(
            sharpe=1.0,
            returns=10.0,
            drawdown=10.0,
            win_rate=60.0,
            trades=30,
        )
        # Should be somewhere in middle
        assert 0.3 < score < 0.7

    def test_sharpe_weight(self):
        """Test that Sharpe has highest weight (40%)."""
        base_score = calculate_composite_score(
            sharpe=1.0,
            returns=10.0,
            drawdown=10.0,
            win_rate=60.0,
            trades=30,
        )

        high_sharpe_score = calculate_composite_score(
            sharpe=2.0,  # Higher Sharpe
            returns=10.0,
            drawdown=10.0,
            win_rate=60.0,
            trades=30,
        )

        # Higher Sharpe should significantly increase score
        assert high_sharpe_score > base_score + 0.1


class TestBundleAggregation:
    """Test bundle performance aggregation."""

    def test_single_strategy_success(self):
        """Test aggregation with one successful strategy."""
        results = [
            StrategyResult(
                strategy_name="strategy_1",
                sharpe_ratio=1.5,
                total_return_pct=10.0,
                max_drawdown_pct=5.0,
                win_rate=65.0,
                total_trades=50,
                profit_factor=1.8,
                sortino_ratio=1.7,
                run_time_seconds=10.0,
                error=None,
            )
        ]

        aggregated = aggregate_bundle_performance(results)

        assert aggregated["sharpe_ratio"] == 1.5
        assert aggregated["total_return_pct"] == 10.0
        assert aggregated["max_drawdown_pct"] == 5.0
        assert aggregated["win_rate"] == 65.0
        assert aggregated["total_trades"] == 50

    def test_multiple_strategies_weighted(self):
        """Test trade-count weighted aggregation."""
        results = [
            StrategyResult(
                strategy_name="strategy_1",
                sharpe_ratio=2.0,
                total_return_pct=20.0,
                max_drawdown_pct=5.0,
                win_rate=70.0,
                total_trades=100,  # High trade count
                profit_factor=2.0,
                sortino_ratio=2.2,
                run_time_seconds=10.0,
                error=None,
            ),
            StrategyResult(
                strategy_name="strategy_2",
                sharpe_ratio=0.5,
                total_return_pct=5.0,
                max_drawdown_pct=10.0,
                win_rate=50.0,
                total_trades=10,  # Low trade count
                profit_factor=1.2,
                sortino_ratio=0.6,
                run_time_seconds=8.0,
                error=None,
            ),
        ]

        aggregated = aggregate_bundle_performance(results)

        # Should be closer to strategy_1 (100 trades) than strategy_2 (10 trades)
        # Weighted sharpe = (2.0*100 + 0.5*10) / 110 = 205/110 = 1.8636
        assert aggregated["sharpe_ratio"] == pytest.approx(1.8636, rel=1e-3)
        assert aggregated["total_trades"] == 110

    def test_worst_drawdown_used(self):
        """Test that worst drawdown is used, not average."""
        results = [
            StrategyResult(
                strategy_name="strategy_1",
                sharpe_ratio=1.5,
                total_return_pct=10.0,
                max_drawdown_pct=5.0,  # Low drawdown
                win_rate=65.0,
                total_trades=50,
                profit_factor=1.8,
                sortino_ratio=1.7,
                run_time_seconds=10.0,
                error=None,
            ),
            StrategyResult(
                strategy_name="strategy_2",
                sharpe_ratio=1.2,
                total_return_pct=8.0,
                max_drawdown_pct=25.0,  # High drawdown (worst)
                win_rate=60.0,
                total_trades=30,
                profit_factor=1.5,
                sortino_ratio=1.3,
                run_time_seconds=8.0,
                error=None,
            ),
        ]

        aggregated = aggregate_bundle_performance(results)

        # Should use worst (highest) drawdown
        assert aggregated["max_drawdown_pct"] == 25.0

    def test_all_strategies_failed(self):
        """Test aggregation when all strategies fail."""
        results = [
            StrategyResult(
                strategy_name="strategy_1",
                sharpe_ratio=0.0,
                total_return_pct=0.0,
                max_drawdown_pct=0.0,
                win_rate=0.0,
                total_trades=0,
                profit_factor=0.0,
                sortino_ratio=0.0,
                run_time_seconds=5.0,
                error="Failed to initialize",
            ),
            StrategyResult(
                strategy_name="strategy_2",
                sharpe_ratio=0.0,
                total_return_pct=0.0,
                max_drawdown_pct=0.0,
                win_rate=0.0,
                total_trades=0,
                profit_factor=0.0,
                sortino_ratio=0.0,
                run_time_seconds=5.0,
                error="API timeout",
            ),
        ]

        aggregated = aggregate_bundle_performance(results)

        # Should return zeros when all fail
        assert aggregated["sharpe_ratio"] == 0.0
        assert aggregated["total_return_pct"] == 0.0
        assert aggregated["total_trades"] == 0

    def test_some_strategies_failed(self):
        """Test aggregation when some strategies fail."""
        results = [
            StrategyResult(
                strategy_name="strategy_1",
                sharpe_ratio=1.5,
                total_return_pct=10.0,
                max_drawdown_pct=5.0,
                win_rate=65.0,
                total_trades=50,
                profit_factor=1.8,
                sortino_ratio=1.7,
                run_time_seconds=10.0,
                error=None,  # Success
            ),
            StrategyResult(
                strategy_name="strategy_2",
                sharpe_ratio=0.0,
                total_return_pct=0.0,
                max_drawdown_pct=0.0,
                win_rate=0.0,
                total_trades=0,
                profit_factor=0.0,
                sortino_ratio=0.0,
                run_time_seconds=5.0,
                error="Failed",  # Failed
            ),
        ]

        aggregated = aggregate_bundle_performance(results)

        # Should only aggregate successful strategy
        assert aggregated["sharpe_ratio"] == 1.5
        assert aggregated["total_trades"] == 50

    def test_zero_trades_excluded(self):
        """Test that strategies with zero trades are excluded."""
        results = [
            StrategyResult(
                strategy_name="strategy_1",
                sharpe_ratio=1.5,
                total_return_pct=10.0,
                max_drawdown_pct=5.0,
                win_rate=65.0,
                total_trades=50,
                profit_factor=1.8,
                sortino_ratio=1.7,
                run_time_seconds=10.0,
                error=None,
            ),
            StrategyResult(
                strategy_name="strategy_2",
                sharpe_ratio=0.0,
                total_return_pct=0.0,
                max_drawdown_pct=0.0,
                win_rate=0.0,
                total_trades=0,  # Zero trades (should be excluded)
                profit_factor=0.0,
                sortino_ratio=0.0,
                run_time_seconds=8.0,
                error=None,  # No error, but no trades
            ),
        ]

        aggregated = aggregate_bundle_performance(results)

        # Should only use strategy_1
        assert aggregated["sharpe_ratio"] == 1.5
        assert aggregated["total_trades"] == 50


class TestAgentBundles:
    """Test agent bundle definitions."""

    def test_all_bundles_defined(self):
        """Test that all expected bundles exist."""
        expected_bundles = ["agent_01", "agent_02", "agent_06", "agent_08", "agent_15"]

        for bundle_name in expected_bundles:
            assert bundle_name in AGENT_BUNDLES

    def test_bundle_structure(self):
        """Test that bundles have correct structure."""
        for bundle_name, (specialization, strategies) in AGENT_BUNDLES.items():
            # Each bundle should have specialization
            assert isinstance(specialization, str)
            assert len(specialization) > 0

            # Each bundle should have at least 1 strategy
            assert isinstance(strategies, list)
            assert len(strategies) > 0

            # All strategies should be strings
            for strategy in strategies:
                assert isinstance(strategy, str)
                assert len(strategy) > 0

    def test_agent_01_bundle(self):
        """Test agent_01 (Value Hunter) bundle."""
        specialization, strategies = AGENT_BUNDLES["agent_01"]

        assert specialization == "value-based"
        assert "value_based_market_selection" in strategies
        assert "clear_win_detection" in strategies
        assert len(strategies) == 5  # Should have 5 value strategies


class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_extremely_high_sharpe(self):
        """Test with unrealistically high Sharpe."""
        score = calculate_composite_score(
            sharpe=10.0,  # Extremely high (will be clipped to 3)
            returns=50.0,
            drawdown=5.0,
            win_rate=70.0,
            trades=40,
        )

        # Should still produce valid score
        assert 0 <= score <= 1

    def test_negative_returns_high_sharpe(self):
        """Test contradiction: negative returns but high Sharpe."""
        score = calculate_composite_score(
            sharpe=2.0,  # High Sharpe
            returns=-10.0,  # Negative returns
            drawdown=5.0,
            win_rate=40.0,
            trades=50,
        )

        # Should still be positive due to high Sharpe weight
        assert score > 0

    def test_many_trades_bonus(self):
        """Test trade count bonus saturates."""
        score_30_trades = calculate_composite_score(
            sharpe=1.0, returns=10.0, drawdown=10.0, win_rate=60.0, trades=30
        )

        score_100_trades = calculate_composite_score(
            sharpe=1.0, returns=10.0, drawdown=10.0, win_rate=60.0, trades=100
        )

        score_1000_trades = calculate_composite_score(
            sharpe=1.0, returns=10.0, drawdown=10.0, win_rate=60.0, trades=1000
        )

        # Bonus should saturate at 50 trades
        assert score_100_trades > score_30_trades
        assert score_1000_trades == score_100_trades  # No additional bonus beyond 50
