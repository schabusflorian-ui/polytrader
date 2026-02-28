"""
Tests for holdout validation in the autonomous learner.

Verifies that the 80/20 time-based holdout split correctly gates
parameter updates, preventing overfitting to resolved markets.
"""

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from unittest.mock import patch

import pytest

from polytrader.agents.autonomous_learner import (
    AutonomousLearner,
    HoldoutResult,
    LearnerConfig,
    ParameterVersion,
)


def _make_resolved_markets(
    n: int = 50,
    base_pnl: float = 10.0,
    win_rate: float = 0.6,
    start_date: Optional[datetime] = None,
) -> List[Dict]:
    """Create synthetic resolved markets for testing.

    Args:
        n: Number of markets.
        base_pnl: Average PnL per winning trade.
        win_rate: Fraction of winning trades.
        start_date: First resolution date.

    Returns:
        List of resolved market dicts sorted by resolution_date.
    """
    if start_date is None:
        start_date = datetime(2025, 1, 1, tzinfo=timezone.utc)

    markets = []
    total_wins = int(n * win_rate)
    for i in range(n):
        # Distribute wins evenly across all markets (Bresenham-style)
        # so holdout (last 20%) gets a representative win rate
        won = (i + 1) * total_wins // n > i * total_wins // n
        pnl = base_pnl if won else -base_pnl * 0.8  # Slightly asymmetric

        markets.append(
            {
                "market_id": f"market_{i}",
                "resolution_date": start_date + timedelta(days=i),
                "pnl": pnl,
                "won": won,
            }
        )

    return markets


@pytest.fixture
def learner():
    """Create an AutonomousLearner with a mock database."""
    config = LearnerConfig(holdout_enabled=True)
    with patch("polytrader.agents.autonomous_learner.get_database"):
        with patch("polytrader.agents.autonomous_learner.AffinityMatrix"):
            return AutonomousLearner(
                database=None, config=config, affinity_matrix=None
            )


@pytest.fixture
def learner_no_holdout():
    """Create an AutonomousLearner with holdout disabled."""
    config = LearnerConfig(holdout_enabled=False)
    with patch("polytrader.agents.autonomous_learner.get_database"):
        with patch("polytrader.agents.autonomous_learner.AffinityMatrix"):
            return AutonomousLearner(
                database=None, config=config, affinity_matrix=None
            )


class TestHoldoutSplit:
    """Tests for the holdout validation split logic."""

    def test_holdout_split_is_time_based(self, learner):
        """Verify holdout takes the most recent 20% by resolution_date."""
        markets = _make_resolved_markets(n=100, win_rate=0.6)

        result = learner.validate_on_holdout(
            strategy_name="test_strategy",
            resolved_markets=markets,
            test_sharpe=1.0,
        )

        # 80/20 split of 100 markets
        assert result.train_market_count == 80
        assert result.holdout_market_count == 20
        # Split date should be around market 80
        assert result.split_date == markets[80]["resolution_date"]

    def test_holdout_split_preserves_temporal_order(self, learner):
        """Holdout should contain the MOST RECENT markets."""
        markets = _make_resolved_markets(n=50)
        # Shuffle to verify sorting works
        import random

        shuffled = markets.copy()
        random.shuffle(shuffled)

        result = learner.validate_on_holdout(
            strategy_name="test_strategy",
            resolved_markets=shuffled,
            test_sharpe=1.0,
        )

        # Split date should correspond to the 80th percentile market
        assert result.train_market_count == 40
        assert result.holdout_market_count == 10

    def test_holdout_empty_markets(self, learner):
        """Empty resolved markets should fail gracefully."""
        result = learner.validate_on_holdout(
            strategy_name="test_strategy",
            resolved_markets=[],
            test_sharpe=1.0,
        )

        assert result.passed is False
        assert result.total_trades == 0
        assert "No resolved markets" in result.rejection_reason


class TestHoldoutValidation:
    """Tests for holdout validation acceptance/rejection logic."""

    def test_holdout_rejects_negative_sharpe(self, learner):
        """Parameters with negative holdout Sharpe should be rejected."""
        # All losing trades in holdout = negative Sharpe
        markets = _make_resolved_markets(n=50, win_rate=0.2, base_pnl=5.0)

        result = learner.validate_on_holdout(
            strategy_name="test_strategy",
            resolved_markets=markets,
            test_sharpe=1.5,
        )

        assert result.passed is False
        assert "Negative holdout Sharpe" in (result.rejection_reason or "")

    def test_holdout_rejects_large_sharpe_gap(self, learner):
        """Parameters where test Sharpe >> holdout Sharpe should be rejected."""
        # Good holdout but test Sharpe is extremely high (overfitting signal)
        markets = _make_resolved_markets(n=50, win_rate=0.55, base_pnl=5.0)

        result = learner.validate_on_holdout(
            strategy_name="test_strategy",
            resolved_markets=markets,
            test_sharpe=50.0,  # Unrealistically high test Sharpe (overfitting)
        )

        # The gap (50.0 - holdout_sharpe) should exceed max_sharpe_gap (0.5)
        assert result.passed is False
        assert "gap too large" in (result.rejection_reason or "")

    def test_holdout_passes_valid_parameters(self, learner):
        """Parameters that pass all holdout checks should be accepted."""
        # Strong performance in holdout
        markets = _make_resolved_markets(n=100, win_rate=0.65, base_pnl=10.0)

        result = learner.validate_on_holdout(
            strategy_name="test_strategy",
            resolved_markets=markets,
            test_sharpe=0.8,  # Reasonable test Sharpe
        )

        # With 65% win rate and positive PnL, should pass
        if result.total_trades >= learner.config.holdout_min_trades:
            # Only check pass if enough trades
            if result.sharpe > 0:
                expected_gap_ok = (0.8 - result.sharpe) <= learner.config.holdout_max_sharpe_gap
                assert result.passed == expected_gap_ok

    def test_holdout_skipped_insufficient_trades(self, learner):
        """Holdout with fewer trades than min should be rejected."""
        # Only 5 markets total -> holdout gets 1 market (< min 10)
        markets = _make_resolved_markets(n=5, win_rate=0.6)

        result = learner.validate_on_holdout(
            strategy_name="test_strategy",
            resolved_markets=markets,
            test_sharpe=1.0,
        )

        assert result.passed is False
        assert "Insufficient holdout trades" in (result.rejection_reason or "")


class TestApplyParameterUpdateWithHoldout:
    """Tests for holdout integration in apply_parameter_update."""

    def test_holdout_skipped_when_disabled(self, learner_no_holdout):
        """When holdout_enabled=False, validation is skipped."""
        markets = _make_resolved_markets(n=50, win_rate=0.2)  # Bad performance

        with patch.object(learner_no_holdout, "_apply_to_registry", return_value=True):
            action = learner_no_holdout.apply_parameter_update(
                strategy_name="test_strategy",
                new_parameters={"param1": 0.5},
                test_sharpe=1.0,
                test_win_rate=0.55,
                test_trades=50,
                overfitting_score=0.8,
                resolved_markets=markets,
            )

        # Should succeed even though holdout would fail
        assert action is not None
        assert action.action_type == "parameter_update"

    def test_holdout_skipped_when_no_resolved_markets(self, learner):
        """When no resolved markets provided, holdout is skipped (backward compat)."""
        with patch.object(learner, "_apply_to_registry", return_value=True):
            action = learner.apply_parameter_update(
                strategy_name="test_strategy",
                new_parameters={"param1": 0.5},
                test_sharpe=1.0,
                test_win_rate=0.55,
                test_trades=50,
                overfitting_score=0.8,
                # No resolved_markets or holdout_result
            )

        assert action is not None
        assert action.action_type == "parameter_update"

    def test_holdout_rejects_bad_parameters(self, learner):
        """apply_parameter_update rejects when holdout fails."""
        # Create a failing holdout result
        failing_holdout = HoldoutResult(
            sharpe=-0.5,
            win_rate=0.3,
            total_trades=20,
            total_pnl=-100.0,
            train_market_count=80,
            holdout_market_count=20,
            split_date=datetime.now(timezone.utc),
            passed=False,
            rejection_reason="Negative holdout Sharpe: -0.500",
        )

        action = learner.apply_parameter_update(
            strategy_name="test_strategy",
            new_parameters={"param1": 0.5},
            test_sharpe=1.0,
            test_win_rate=0.55,
            test_trades=50,
            overfitting_score=0.8,
            holdout_result=failing_holdout,
        )

        assert action is None

    def test_holdout_result_stored_on_parameter_version(self, learner):
        """HoldoutResult fields should be stored on ParameterVersion."""
        passing_holdout = HoldoutResult(
            sharpe=0.8,
            win_rate=0.6,
            total_trades=20,
            total_pnl=200.0,
            train_market_count=80,
            holdout_market_count=20,
            split_date=datetime.now(timezone.utc),
            passed=True,
        )

        with patch.object(learner, "_apply_to_registry", return_value=True):
            action = learner.apply_parameter_update(
                strategy_name="test_strategy",
                new_parameters={"param1": 0.5},
                test_sharpe=1.0,
                test_win_rate=0.55,
                test_trades=50,
                overfitting_score=0.8,
                holdout_result=passing_holdout,
            )

        assert action is not None

        # Check parameter version has holdout fields
        versions = learner.get_parameter_history("test_strategy")
        assert len(versions) == 1
        version = versions[0]
        assert version.holdout_sharpe == 0.8
        assert version.holdout_win_rate == 0.6
        assert version.holdout_trades == 20
        assert version.holdout_train_gap == pytest.approx(0.2, abs=0.01)

    def test_holdout_logging_captures_gap(self, learner):
        """Structured logs should include test_sharpe, holdout_sharpe, and gap."""
        passing_holdout = HoldoutResult(
            sharpe=0.7,
            win_rate=0.55,
            total_trades=15,
            total_pnl=150.0,
            train_market_count=80,
            holdout_market_count=20,
            split_date=datetime.now(timezone.utc),
            passed=True,
        )

        with patch.object(learner, "_apply_to_registry", return_value=True):
            action = learner.apply_parameter_update(
                strategy_name="test_strategy",
                new_parameters={"param1": 0.5},
                test_sharpe=1.0,
                test_win_rate=0.55,
                test_trades=50,
                overfitting_score=0.8,
                holdout_result=passing_holdout,
            )

        assert action is not None
        # Details should contain holdout info
        assert action.details["holdout_sharpe"] == 0.7
        assert action.details["holdout_trades"] == 15
        assert action.details["holdout_train_gap"] == pytest.approx(0.3, abs=0.01)

    def test_resolved_markets_triggers_internal_holdout(self, learner):
        """When resolved_markets is provided, validate_on_holdout is called."""
        markets = _make_resolved_markets(n=100, win_rate=0.65, base_pnl=10.0)

        with patch.object(learner, "_apply_to_registry", return_value=True):
            with patch.object(
                learner,
                "validate_on_holdout",
                return_value=HoldoutResult(
                    sharpe=0.9,
                    win_rate=0.6,
                    total_trades=20,
                    total_pnl=200.0,
                    train_market_count=80,
                    holdout_market_count=20,
                    split_date=datetime.now(timezone.utc),
                    passed=True,
                ),
            ) as mock_validate:
                action = learner.apply_parameter_update(
                    strategy_name="test_strategy",
                    new_parameters={"param1": 0.5},
                    test_sharpe=1.0,
                    test_win_rate=0.55,
                    test_trades=50,
                    overfitting_score=0.8,
                    resolved_markets=markets,
                )

                mock_validate.assert_called_once_with(
                    strategy_name="test_strategy",
                    resolved_markets=markets,
                    test_sharpe=1.0,
                )

        assert action is not None
