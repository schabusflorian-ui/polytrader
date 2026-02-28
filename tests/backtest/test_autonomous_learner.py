"""
Tests for the autonomous learner component.

Tests the feedback loop: edge decay detection, market filtering,
parameter versioning, and rate limiting.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

import pytest

from polytrader.agents.autonomous_learner import (
    AutonomousLearner,
    LearnerConfig,
    LearningAction,
    ParameterVersion,
)
from polytrader.backtest.affinity_matrix import (
    AffinityEntry,
    AffinityMatrix,
)


def _make_in_memory_matrix() -> AffinityMatrix:
    """Create an in-memory affinity matrix for testing."""
    matrix = AffinityMatrix.__new__(AffinityMatrix)
    matrix.database = None
    matrix.decay_halflife_days = 30.0
    matrix._entries = {}
    matrix._loaded = True
    return matrix


def _make_learner(
    matrix: AffinityMatrix, config: Optional[LearnerConfig] = None
) -> AutonomousLearner:
    """Create an autonomous learner for testing."""
    learner = AutonomousLearner.__new__(AutonomousLearner)
    learner.database = None
    learner.config = config or LearnerConfig()
    learner.affinity_matrix = matrix
    learner._parameter_versions = {}
    learner._action_log = []
    learner._last_decay_check = None
    learner._changes_today = 0
    learner._last_change_time = None
    learner._market_exclusions = {}
    return learner


class TestEdgeDecayDetection:
    """Tests for edge decay monitoring."""

    def test_detects_decaying_strategy(self):
        matrix = _make_in_memory_matrix()
        # Add an entry with significant decay
        matrix._entries[("momentum", "crypto", "volatile")] = AffinityEntry(
            strategy_name="momentum",
            category="crypto",
            regime="volatile",
            sharpe_ratio=0.3,
            baseline_sharpe=1.0,
            recent_sharpe=0.3,
            edge_decay_rate=0.7,
            sample_size=5,
            total_trades=100,
            confidence_score=0.8,
        )

        learner = _make_learner(matrix)
        actions = learner._check_edge_decay()

        assert len(actions) == 1
        assert actions[0].action_type == "reoptimize"
        assert actions[0].strategy_name == "momentum"
        assert "Edge decay" in actions[0].reason

    def test_ignores_stable_strategy(self):
        matrix = _make_in_memory_matrix()
        matrix._entries[("value", "politics", "calm")] = AffinityEntry(
            strategy_name="value",
            category="politics",
            regime="calm",
            sharpe_ratio=0.8,
            edge_decay_rate=0.1,
            sample_size=5,
            total_trades=100,
        )

        learner = _make_learner(matrix)
        actions = learner._check_edge_decay()
        assert len(actions) == 0

    def test_ignores_insufficient_data(self):
        matrix = _make_in_memory_matrix()
        matrix._entries[("new_strat", "crypto", "calm")] = AffinityEntry(
            strategy_name="new_strat",
            category="crypto",
            regime="calm",
            edge_decay_rate=0.8,
            sample_size=1,  # Too few samples
            total_trades=10,  # Too few trades
        )

        learner = _make_learner(matrix)
        actions = learner._check_edge_decay()
        assert len(actions) == 0


class TestMarketFiltering:
    """Tests for performance-based market filtering."""

    def test_excludes_negative_sharpe_category(self):
        matrix = _make_in_memory_matrix()
        matrix._entries[("momentum", "sports", "calm")] = AffinityEntry(
            strategy_name="momentum",
            category="sports",
            regime="calm",
            sharpe_ratio=-0.8,
            total_trades=100,
            sample_size=5,
            confidence_score=0.7,
        )

        learner = _make_learner(matrix)
        actions = learner._update_market_filters()

        assert len(actions) == 1
        assert actions[0].action_type == "market_filter"
        assert "sports" in actions[0].reason
        assert "momentum" in learner._market_exclusions
        assert "sports" in learner._market_exclusions["momentum"]

    def test_respects_max_exclusions(self):
        matrix = _make_in_memory_matrix()
        config = LearnerConfig(max_categories_excluded=2)

        # Add 5 negative categories
        for i, cat in enumerate(["a", "b", "c", "d", "e"]):
            matrix._entries[("s1", cat, "calm")] = AffinityEntry(
                strategy_name="s1",
                category=cat,
                regime="calm",
                sharpe_ratio=-0.5 - i * 0.1,
                total_trades=100,
                sample_size=5,
                confidence_score=0.7,
            )

        learner = _make_learner(matrix, config)
        actions = learner._update_market_filters()

        # Should only exclude up to 2 categories
        assert len(learner._market_exclusions.get("s1", set())) <= 2

    def test_get_market_filter(self):
        matrix = _make_in_memory_matrix()
        matrix._entries[("s1", "politics", "calm")] = AffinityEntry(
            strategy_name="s1",
            category="politics",
            regime="calm",
            sharpe_ratio=1.0,
            total_trades=100,
            sample_size=5,
            confidence_score=0.7,
        )

        learner = _make_learner(matrix)
        learner._market_exclusions["s1"] = {"sports", "entertainment"}

        filter_config = learner.get_market_filter_for_strategy("s1")
        assert "sports" in filter_config["excluded_categories"]
        assert "entertainment" in filter_config["excluded_categories"]
        assert "politics" in filter_config["preferred_categories"]


class TestParameterVersioning:
    """Tests for parameter update and versioning."""

    def test_apply_first_version(self):
        matrix = _make_in_memory_matrix()
        learner = _make_learner(matrix)

        action = learner.apply_parameter_update(
            strategy_name="momentum",
            new_parameters={"lookback": 20, "threshold": 0.05},
            test_sharpe=0.8,
            test_win_rate=0.55,
            test_trades=100,
            overfitting_score=1.0,
        )

        assert action is not None
        assert action.action_type == "parameter_update"

        versions = learner.get_parameter_history("momentum")
        assert len(versions) == 1
        assert versions[0].version == 1
        assert versions[0].is_active is True

    def test_reject_overfitting_parameters(self):
        matrix = _make_in_memory_matrix()
        learner = _make_learner(matrix)

        action = learner.apply_parameter_update(
            strategy_name="momentum",
            new_parameters={"lookback": 20},
            test_sharpe=0.8,
            test_win_rate=0.55,
            test_trades=100,
            overfitting_score=2.0,  # Above threshold
        )

        assert action is None
        assert len(learner.get_parameter_history("momentum")) == 0

    def test_reject_insufficient_improvement(self):
        matrix = _make_in_memory_matrix()
        learner = _make_learner(matrix)

        # Apply first version
        learner.apply_parameter_update(
            strategy_name="momentum",
            new_parameters={"lookback": 20},
            test_sharpe=0.8,
            test_win_rate=0.55,
            test_trades=100,
            overfitting_score=1.0,
        )

        # Reset cooldown for testing
        learner._last_change_time = datetime.now(timezone.utc) - timedelta(hours=24)
        learner._changes_today = 0

        # Try to apply marginally better version
        action = learner.apply_parameter_update(
            strategy_name="momentum",
            new_parameters={"lookback": 21},
            test_sharpe=0.85,  # Only 0.05 improvement, below 0.1 threshold
            test_win_rate=0.56,
            test_trades=100,
            overfitting_score=1.0,
        )

        assert action is None

    def test_version_supersedes_previous(self):
        matrix = _make_in_memory_matrix()
        learner = _make_learner(matrix)

        # Apply v1
        learner.apply_parameter_update(
            strategy_name="s1",
            new_parameters={"a": 1},
            test_sharpe=0.5,
            test_win_rate=0.52,
            test_trades=80,
            overfitting_score=0.8,
        )

        # Reset cooldown
        learner._last_change_time = datetime.now(timezone.utc) - timedelta(hours=24)
        learner._changes_today = 0

        # Apply v2 with significant improvement
        learner.apply_parameter_update(
            strategy_name="s1",
            new_parameters={"a": 2},
            test_sharpe=1.0,
            test_win_rate=0.60,
            test_trades=100,
            overfitting_score=0.9,
        )

        versions = learner.get_parameter_history("s1")
        assert len(versions) == 2
        assert versions[0].is_active is False  # v1 deactivated
        assert versions[1].is_active is True  # v2 active


class TestRateLimiting:
    """Tests for action rate limiting."""

    def test_daily_limit(self):
        matrix = _make_in_memory_matrix()
        config = LearnerConfig(
            max_parameter_changes_per_day=2,
            cooldown_after_change_hours=0.0,  # No cooldown for this test
        )
        learner = _make_learner(matrix, config)

        # First change: OK
        action1 = learner.apply_parameter_update(
            strategy_name="s1",
            new_parameters={"a": 1},
            test_sharpe=0.5,
            test_win_rate=0.52,
            test_trades=80,
            overfitting_score=0.8,
        )
        assert action1 is not None

        # Second change: OK
        learner._last_change_time = datetime.now(timezone.utc) - timedelta(hours=1)
        action2 = learner.apply_parameter_update(
            strategy_name="s2",
            new_parameters={"b": 2},
            test_sharpe=0.6,
            test_win_rate=0.53,
            test_trades=90,
            overfitting_score=0.7,
        )
        assert action2 is not None

        # Third change: blocked by daily limit
        learner._last_change_time = datetime.now(timezone.utc) - timedelta(hours=1)
        action3 = learner.apply_parameter_update(
            strategy_name="s3",
            new_parameters={"c": 3},
            test_sharpe=0.7,
            test_win_rate=0.54,
            test_trades=100,
            overfitting_score=0.6,
        )
        assert action3 is None

    def test_cooldown_period(self):
        matrix = _make_in_memory_matrix()
        config = LearnerConfig(
            max_parameter_changes_per_day=10,
            cooldown_after_change_hours=12.0,
        )
        learner = _make_learner(matrix, config)

        # First change: OK
        learner.apply_parameter_update(
            strategy_name="s1",
            new_parameters={"a": 1},
            test_sharpe=0.5,
            test_win_rate=0.52,
            test_trades=80,
            overfitting_score=0.8,
        )

        # Immediately after: blocked by cooldown
        action = learner.apply_parameter_update(
            strategy_name="s2",
            new_parameters={"b": 2},
            test_sharpe=0.6,
            test_win_rate=0.53,
            test_trades=90,
            overfitting_score=0.7,
        )
        assert action is None


class TestStrategyRetirement:
    """Tests for strategy retirement detection."""

    def test_recommends_retirement_all_negative(self):
        matrix = _make_in_memory_matrix()
        for cat in ["politics", "crypto", "sports"]:
            matrix._entries[("bad_strat", cat, "calm")] = AffinityEntry(
                strategy_name="bad_strat",
                category=cat,
                regime="calm",
                sharpe_ratio=-0.8,
                total_trades=50,
                sample_size=5,
                confidence_score=0.7,
            )

        learner = _make_learner(matrix)
        actions = learner._check_strategy_retirement()

        assert len(actions) == 1
        assert actions[0].action_type == "retire"
        assert actions[0].strategy_name == "bad_strat"

    def test_no_retirement_for_mixed_performance(self):
        matrix = _make_in_memory_matrix()
        matrix._entries[("mixed", "politics", "calm")] = AffinityEntry(
            strategy_name="mixed",
            category="politics",
            regime="calm",
            sharpe_ratio=0.5,
            total_trades=80,
            sample_size=5,
        )
        matrix._entries[("mixed", "crypto", "calm")] = AffinityEntry(
            strategy_name="mixed",
            category="crypto",
            regime="calm",
            sharpe_ratio=-0.3,
            total_trades=60,
            sample_size=5,
        )

        learner = _make_learner(matrix)
        actions = learner._check_strategy_retirement()
        assert len(actions) == 0


class TestActionLog:
    """Tests for the action log."""

    def test_log_filtering(self):
        matrix = _make_in_memory_matrix()
        learner = _make_learner(matrix)

        learner._action_log = [
            LearningAction(
                action_type="reoptimize",
                strategy_name="s1",
                timestamp=datetime(2025, 1, 1),
            ),
            LearningAction(
                action_type="market_filter",
                strategy_name="s2",
                timestamp=datetime(2025, 1, 15),
            ),
            LearningAction(
                action_type="reoptimize",
                strategy_name="s1",
                timestamp=datetime(2025, 2, 1),
            ),
        ]

        # Filter by strategy
        s1_actions = learner.get_action_log(strategy_name="s1")
        assert len(s1_actions) == 2

        # Filter by type
        reopt = learner.get_action_log(action_type="reoptimize")
        assert len(reopt) == 2

        # Filter by date
        recent = learner.get_action_log(since=datetime(2025, 1, 10))
        assert len(recent) == 2
