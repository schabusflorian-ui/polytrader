"""
Tests for the strategy-market affinity matrix.

Tests incremental updates, decay tracking, confidence scoring,
and query filtering without requiring a live database.
"""

from datetime import datetime, timedelta

import pytest

from polytrader.backtest.affinity_matrix import (
    AffinityEntry,
    AffinityMatrix,
    AffinityQuery,
)


class TestAffinityEntry:
    """Tests for the AffinityEntry dataclass."""

    def test_is_profitable(self):
        entry = AffinityEntry(
            strategy_name="s1",
            category="politics",
            regime="calm",
            sharpe_ratio=0.5,
            total_trades=50,
        )
        assert entry.is_profitable is True

    def test_not_profitable_negative_sharpe(self):
        entry = AffinityEntry(
            strategy_name="s1",
            category="politics",
            regime="calm",
            sharpe_ratio=-0.3,
            total_trades=50,
        )
        assert entry.is_profitable is False

    def test_not_profitable_insufficient_trades(self):
        entry = AffinityEntry(
            strategy_name="s1",
            category="politics",
            regime="calm",
            sharpe_ratio=1.0,
            total_trades=5,
        )
        assert entry.is_profitable is False

    def test_is_statistically_significant(self):
        entry = AffinityEntry(
            strategy_name="s1",
            category="politics",
            regime="calm",
            sample_size=5,
            total_trades=100,
        )
        assert entry.is_statistically_significant is True

    def test_not_significant_few_samples(self):
        entry = AffinityEntry(
            strategy_name="s1",
            category="politics",
            regime="calm",
            sample_size=2,
            total_trades=100,
        )
        assert entry.is_statistically_significant is False

    def test_is_decaying(self):
        entry = AffinityEntry(
            strategy_name="s1",
            category="politics",
            regime="calm",
            edge_decay_rate=0.5,
            sample_size=5,
            total_trades=100,
        )
        assert entry.is_decaying is True

    def test_not_decaying_below_threshold(self):
        entry = AffinityEntry(
            strategy_name="s1",
            category="politics",
            regime="calm",
            edge_decay_rate=0.1,
            sample_size=5,
            total_trades=100,
        )
        assert entry.is_decaying is False


class TestAffinityMatrixInMemory:
    """Tests for AffinityMatrix without database."""

    def setup_method(self):
        """Create an in-memory affinity matrix."""
        self.matrix = AffinityMatrix.__new__(AffinityMatrix)
        self.matrix.database = None
        self.matrix.decay_halflife_days = 30.0
        self.matrix._entries = {}
        self.matrix._loaded = True

    def test_first_update(self):
        """First update creates a new entry."""
        entry = self.matrix.update_from_backtest(
            strategy_name="momentum",
            category="politics",
            regime="calm",
            sharpe_ratio=0.8,
            win_rate=0.55,
            avg_pnl=10.0,
            total_trades=50,
        )
        assert entry.strategy_name == "momentum"
        assert entry.sharpe_ratio == 0.8
        assert entry.sample_size == 1

    def test_incremental_update_ema(self):
        """Subsequent updates use EMA smoothing."""
        # First observation
        self.matrix.update_from_backtest(
            strategy_name="momentum",
            category="politics",
            regime="calm",
            sharpe_ratio=1.0,
            win_rate=0.6,
            avg_pnl=20.0,
            total_trades=50,
        )

        # Second observation with lower Sharpe
        entry = self.matrix.update_from_backtest(
            strategy_name="momentum",
            category="politics",
            regime="calm",
            sharpe_ratio=0.4,
            win_rate=0.45,
            avg_pnl=5.0,
            total_trades=30,
        )

        # EMA should blend: not 0.4, not 1.0, somewhere in between
        assert 0.4 < entry.sharpe_ratio < 1.0
        assert entry.sample_size == 2
        assert entry.total_trades == 80  # 50 + 30

    def test_confidence_increases_with_samples(self):
        """Confidence score increases as we add more samples."""
        confidence_scores = []
        for i in range(10):
            entry = self.matrix.update_from_backtest(
                strategy_name="arb",
                category="crypto",
                regime="volatile",
                sharpe_ratio=0.5,
                win_rate=0.55,
                avg_pnl=5.0,
                total_trades=20,
            )
            confidence_scores.append(entry.confidence_score)

        # Confidence should be higher with more samples
        assert confidence_scores[-1] > confidence_scores[0]

    def test_edge_decay_tracking(self):
        """Decay rate computed when baseline and recent diverge."""
        # Baseline period (not recent)
        self.matrix.update_from_backtest(
            strategy_name="value",
            category="politics",
            regime="calm",
            sharpe_ratio=1.0,
            win_rate=0.6,
            avg_pnl=20.0,
            total_trades=100,
            is_recent=False,
        )

        # Recent period with decay
        entry = self.matrix.update_from_backtest(
            strategy_name="value",
            category="politics",
            regime="calm",
            sharpe_ratio=0.3,
            win_rate=0.48,
            avg_pnl=5.0,
            total_trades=50,
            is_recent=True,
        )

        # Baseline was 1.0 (initial), recent was 0.3
        # Decay rate should be positive
        assert entry.edge_decay_rate > 0

    def test_max_drawdown_tracks_worst(self):
        """Max drawdown should be the worst across all windows."""
        self.matrix.update_from_backtest(
            strategy_name="s1",
            category="c1",
            regime="r1",
            sharpe_ratio=0.5,
            win_rate=0.55,
            avg_pnl=10.0,
            total_trades=50,
            max_drawdown_pct=10.0,
        )
        entry = self.matrix.update_from_backtest(
            strategy_name="s1",
            category="c1",
            regime="r1",
            sharpe_ratio=0.5,
            win_rate=0.55,
            avg_pnl=10.0,
            total_trades=50,
            max_drawdown_pct=25.0,
        )
        assert entry.max_drawdown_pct == 25.0


class TestAffinityMatrixQuery:
    """Tests for affinity matrix querying."""

    def setup_method(self):
        """Create a matrix with sample data."""
        self.matrix = AffinityMatrix.__new__(AffinityMatrix)
        self.matrix.database = None
        self.matrix.decay_halflife_days = 30.0
        self.matrix._entries = {}
        self.matrix._loaded = True

        # Populate sample data
        self._add_entry("momentum", "politics", "calm", sharpe=1.2, trades=100)
        self._add_entry("momentum", "crypto", "volatile", sharpe=0.3, trades=80)
        self._add_entry("momentum", "sports", "calm", sharpe=-0.5, trades=60)
        self._add_entry("value", "politics", "calm", sharpe=0.8, trades=120)
        self._add_entry("value", "crypto", "calm", sharpe=0.1, trades=40)
        self._add_entry("arb", "politics", "calm", sharpe=2.0, trades=200, decay=0.5)

    def _add_entry(self, strategy, category, regime, sharpe, trades, decay=0.0):
        key = (strategy, category, regime)
        self.matrix._entries[key] = AffinityEntry(
            strategy_name=strategy,
            category=category,
            regime=regime,
            sharpe_ratio=sharpe,
            total_trades=trades,
            sample_size=5,
            confidence_score=0.7,
            edge_decay_rate=decay,
        )

    def test_query_by_strategy(self):
        results = self.matrix.query(AffinityQuery(strategy_name="momentum"))
        assert len(results) == 3
        # Sorted by Sharpe desc
        assert results[0].category == "politics"

    def test_query_by_category(self):
        results = self.matrix.query(AffinityQuery(category="politics"))
        assert len(results) == 3

    def test_query_min_sharpe_filter(self):
        results = self.matrix.query(
            AffinityQuery(strategy_name="momentum", min_sharpe=0.0)
        )
        assert len(results) == 2  # Excludes sports (-0.5)

    def test_query_min_trades_filter(self):
        results = self.matrix.query(
            AffinityQuery(strategy_name="value", min_trades=100)
        )
        assert len(results) == 1
        assert results[0].category == "politics"

    def test_query_exclude_decaying(self):
        results = self.matrix.query(
            AffinityQuery(category="politics", exclude_decaying=True)
        )
        # arb has decay=0.5 but sample_size=5, total_trades=200 → significant + decaying
        assert all(not r.is_decaying for r in results)

    def test_best_categories_for_strategy(self):
        best = self.matrix.get_best_categories_for_strategy("momentum", min_trades=10)
        assert len(best) >= 1
        assert best[0][0] == "politics"  # Highest Sharpe
        assert best[0][1] == 1.2

    def test_worst_categories_for_strategy(self):
        worst = self.matrix.get_worst_categories_for_strategy("momentum", min_trades=10)
        assert len(worst) == 1
        assert worst[0][0] == "sports"
        assert worst[0][1] == -0.5

    def test_get_decaying_strategies(self):
        decaying = self.matrix.get_decaying_strategies(decay_threshold=0.3)
        assert len(decaying) == 1
        assert decaying[0].strategy_name == "arb"

    def test_strategy_summary(self):
        summary = self.matrix.get_strategy_summary("momentum")
        assert summary["total_categories"] == 3
        assert summary["total_trades"] == 240
        assert summary["best_category"] == "politics"

    def test_empty_query(self):
        results = self.matrix.query(AffinityQuery(strategy_name="nonexistent"))
        assert results == []
