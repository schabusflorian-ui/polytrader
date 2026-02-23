"""
End-to-end integration tests for the full campaign pipeline.

Tests the data flow:
  UniverseScreener → CampaignRunner (Stage 2 per-market)
    → AffinityMatrix → AutonomousLearner

All database and engine interactions are mocked, but the integration
logic (stage orchestration, affinity updates, learning actions) runs
for real.  This validates that the components wire together correctly.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional
from unittest.mock import MagicMock, patch

import pytest

from polytrader.backtest.affinity_matrix import (
    AffinityEntry,
    AffinityMatrix,
    AffinityQuery,
)
from polytrader.backtest.campaign_runner import (
    CampaignConfig,
    CampaignReport,
    CampaignRunner,
    StageResult,
)
from polytrader.backtest.results import BacktestResult
from polytrader.backtest.universe_screener import (
    ScreeningConfig,
    ScreeningTier,
    UniverseScreeningReport,
    MarketScreeningResult,
)
from polytrader.agents.autonomous_learner import (
    AutonomousLearner,
    LearnerConfig,
    LearningAction,
)
from polytrader.core.models_polymarket import Market
from polytrader.core.types import Timeframe


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_market(market_id: str, category: str = "crypto") -> Market:
    return Market(
        id=market_id,
        slug=f"slug-{market_id}",
        question=f"Q-{market_id}?",
        description="",
        category=category,
        status="open",
        market_type="binary",
    )


def _make_backtest_result(
    sharpe: float = 1.0,
    total_trades: int = 10,
    total_pnl: Decimal = Decimal("100"),
    win_rate: float = 0.55,
    profit_factor: float = 1.5,
    max_drawdown_pct: float = 5.0,
) -> BacktestResult:
    return BacktestResult(
        initial_capital=Decimal("10000"),
        final_equity=Decimal("10000") + total_pnl,
        total_return=total_pnl,
        total_return_pct=float(total_pnl / Decimal("100")),
        total_trades=total_trades,
        winning_trades=max(1, int(total_trades * win_rate)),
        losing_trades=max(0, total_trades - int(total_trades * win_rate)),
        win_rate=win_rate,
        total_pnl=total_pnl,
        realized_pnl=total_pnl,
        unrealized_pnl=Decimal("0"),
        total_fees=Decimal("10"),
        total_gas_fees=Decimal("1"),
        sharpe_ratio=sharpe,
        sortino_ratio=sharpe * 1.2,
        max_drawdown=Decimal("500"),
        max_drawdown_pct=max_drawdown_pct,
        profit_factor=profit_factor,
        average_win=Decimal("50"),
        average_loss=Decimal("25"),
        start_date=datetime(2025, 1, 1),
        end_date=datetime(2025, 12, 31),
    )


def _make_screening_report(
    strategy_markets: dict[str, list[tuple[str, str]]],
) -> UniverseScreeningReport:
    """Create a screening report.

    Args:
        strategy_markets: strategy_name → list of (market_id, category).
    """
    report = UniverseScreeningReport()
    all_market_ids = set()

    for strategy_name, market_list in strategy_markets.items():
        assignments = []
        for market_id, category in market_list:
            assignments.append((market_id, 0.9))  # score
            if market_id not in all_market_ids:
                report.results[market_id] = MarketScreeningResult(
                    market_id=market_id,
                    category=category,
                    status="open",
                    tier=ScreeningTier.TIER_1,
                    daily_bar_count=50,
                    avg_daily_volume=1000.0,
                    activity_score=0.8,
                )
                all_market_ids.add(market_id)
        report.strategy_assignments[strategy_name] = assignments

    report.total_markets = len(all_market_ids)
    report.tier_1_count = len(all_market_ids)
    return report


def _make_runner(
    config: Optional[CampaignConfig] = None,
) -> CampaignRunner:
    """Create a CampaignRunner with mocked database."""
    runner = CampaignRunner.__new__(CampaignRunner)
    runner.config = config or CampaignConfig(
        run_stage_1=False,
        run_stage_2=True,
        run_stage_3=False,
        run_stage_4=False,
        stage_2_per_market=True,
        stage_2_min_sharpe=-0.5,
        stage_2_per_market_min_trades=1,
        stage_2_chunk_size=100,
        update_affinity_matrix=True,
        save_affinity_after_each_stage=True,
    )
    runner.database = MagicMock()

    # Real affinity matrix (in-memory only)
    matrix = AffinityMatrix.__new__(AffinityMatrix)
    matrix.database = None
    matrix._entries = {}
    matrix._loaded = True
    matrix.decay_halflife_days = 30.0
    runner.affinity_matrix = matrix

    runner._market_categories = {}
    runner._market_regimes = {}
    from polytrader.backtest.regime_detector import RegimeDetector
    runner._regime_detector = RegimeDetector()

    return runner


def _make_learner(
    affinity_matrix: AffinityMatrix,
    config: Optional[LearnerConfig] = None,
) -> AutonomousLearner:
    """Create an AutonomousLearner with a pre-populated affinity matrix."""
    learner = AutonomousLearner.__new__(AutonomousLearner)
    learner.database = MagicMock()
    learner.config = config or LearnerConfig(
        decay_check_interval_hours=0,
        min_trades_for_exclusion=10,
        min_confidence_for_exclusion=0.0,
        cooldown_after_change_hours=0,
    )
    learner.affinity_matrix = affinity_matrix
    learner._parameter_versions = {}
    learner._action_log = []
    learner._last_decay_check = None
    learner._changes_today = 0
    learner._last_change_time = None
    learner._market_exclusions = {}
    return learner


# ---------------------------------------------------------------------------
# Full pipeline: screening → stage 2 (per-market) → affinity → learner
# ---------------------------------------------------------------------------

class TestFullPipelineIntegration:
    """End-to-end tests for the full campaign pipeline."""

    def test_stage_2_per_market_populates_affinity_matrix(self):
        """
        Stage 2 per-market results should flow into the affinity matrix
        with correct (strategy, category, regime) keys and no double-counting.
        """
        runner = _make_runner()

        # Simulate screening output: momentum strategy with 4 markets
        screening = _make_screening_report({
            "momentum": [
                ("m1", "crypto"),
                ("m2", "crypto"),
                ("m3", "politics"),
                ("m4", "politics"),
            ],
        })

        # Pre-seed categories and regimes (normally done in _backtest_chunk_per_market)
        runner._market_categories = {
            "m1": "crypto", "m2": "crypto",
            "m3": "politics", "m4": "politics",
        }
        runner._market_regimes = {
            "m1": "trending_up", "m2": "trending_up",
            "m3": "high_volatility", "m4": "high_volatility",
        }

        # Mock per-market backtest to return individual results
        per_market_results = {
            "m1": _make_backtest_result(sharpe=1.5, total_trades=20, total_pnl=Decimal("200")),
            "m2": _make_backtest_result(sharpe=0.8, total_trades=15, total_pnl=Decimal("100")),
            "m3": _make_backtest_result(sharpe=-0.3, total_trades=12, total_pnl=Decimal("-50")),
            "m4": _make_backtest_result(sharpe=0.2, total_trades=8, total_pnl=Decimal("30")),
        }
        runner._backtest_chunk_per_market = MagicMock(return_value=per_market_results)

        # Resolve markets from screening
        market_ids = screening.get_markets_for_strategy("momentum")
        assert set(market_ids) == {"m1", "m2", "m3", "m4"}

        # Run stage 2
        stage_result = runner._run_stage_2("momentum", market_ids)

        # Update affinity matrix (normally called by run_campaign)
        # Disable save_to_database since we have no real DB
        runner.affinity_matrix.save_to_database = MagicMock()
        runner._update_affinity_from_stage("momentum", stage_result, is_recent=False)

        # Verify affinity matrix entries
        entries = runner.affinity_matrix._entries

        # Should have 2 entries: (momentum, crypto, trending_up) and (momentum, politics, high_volatility)
        assert ("momentum", "crypto", "trending_up") in entries
        assert ("momentum", "politics", "high_volatility") in entries

        crypto_entry = entries[("momentum", "crypto", "trending_up")]
        politics_entry = entries[("momentum", "politics", "high_volatility")]

        # Crypto: 2 markets, total trades = 20 + 15 = 35
        assert crypto_entry.total_trades == 35
        # Average Sharpe of m1(1.5) and m2(0.8) = 1.15
        assert abs(crypto_entry.sharpe_ratio - 1.15) < 0.01

        # Politics: 2 markets, total trades = 12 + 8 = 20
        assert politics_entry.total_trades == 20
        # Average Sharpe of m3(-0.3) and m4(0.2) = -0.05
        assert abs(politics_entry.sharpe_ratio - (-0.05)) < 0.01

    def test_stage_2_per_market_pass_fail_filtering(self):
        """
        With per-market mode, each market is individually evaluated.
        Profitable markets pass, losers fail — not all-or-nothing per chunk.
        """
        runner = _make_runner()
        runner.config.stage_2_min_sharpe = 0.0

        per_market_results = {
            "m1": _make_backtest_result(sharpe=1.0, total_trades=10),   # PASS
            "m2": _make_backtest_result(sharpe=-0.5, total_trades=10),  # FAIL
            "m3": _make_backtest_result(sharpe=0.5, total_trades=10),   # PASS
            "m4": _make_backtest_result(sharpe=-1.0, total_trades=10),  # FAIL
            "m5": _make_backtest_result(sharpe=2.0, total_trades=10),   # PASS
        }
        runner._backtest_chunk_per_market = MagicMock(return_value=per_market_results)

        result = runner._run_stage_2("strategy_a", ["m1", "m2", "m3", "m4", "m5"])

        assert result.markets_tested == 5
        assert result.markets_passed == 3
        assert set(result.passed_market_ids) == {"m1", "m3", "m5"}
        # Failed markets are still in market_results (for affinity updates)
        assert "m2" in result.market_results
        assert "m4" in result.market_results

    def test_multi_strategy_campaign_flow(self):
        """
        Multiple strategies each get their own screening markets,
        stage 2 results, and affinity matrix entries.
        """
        runner = _make_runner()
        runner.config.strategy_names = ["momentum", "value"]
        runner.config.run_stage_1 = False
        runner.config.stage_2_min_sharpe = -10.0  # Pass everything

        # Pre-seed categories
        runner._market_categories = {
            "m1": "crypto", "m2": "politics",
            "m3": "crypto", "m4": "sports",
        }
        runner._market_regimes = {
            "m1": "all", "m2": "all", "m3": "all", "m4": "all",
        }

        # Mock screening report
        screening = _make_screening_report({
            "momentum": [("m1", "crypto"), ("m2", "politics")],
            "value": [("m3", "crypto"), ("m4", "sports")],
        })

        # Track which strategy each call is for
        call_log = []
        def mock_per_market(strategy_name, market_ids, timeframe):
            call_log.append(strategy_name)
            return {
                mid: _make_backtest_result(
                    sharpe=1.0 if strategy_name == "momentum" else 0.5,
                    total_trades=10,
                )
                for mid in market_ids
            }

        runner._backtest_chunk_per_market = mock_per_market

        # Mock load_from_database and save_to_database since no real DB
        runner.affinity_matrix.load_from_database = MagicMock(return_value=0)
        runner.affinity_matrix.save_to_database = MagicMock()

        # Instead of run_campaign which calls _run_stage_1, manually run stages
        for strategy_name in ["momentum", "value"]:
            market_ids = screening.get_markets_for_strategy(strategy_name)
            stage_2 = runner._run_stage_2(strategy_name, market_ids)
            runner._update_affinity_from_stage(strategy_name, stage_2, is_recent=False)

        entries = runner.affinity_matrix._entries

        # Both strategies should have affinity entries
        assert ("momentum", "crypto", "all") in entries
        assert ("momentum", "politics", "all") in entries
        assert ("value", "crypto", "all") in entries
        assert ("value", "sports", "all") in entries

        # Momentum called once, value called once
        assert call_log == ["momentum", "value"]

    def test_affinity_to_learner_market_filter(self):
        """
        AutonomousLearner should recommend excluding categories with
        negative Sharpe from the affinity matrix.
        """
        runner = _make_runner()
        runner.config.stage_2_min_sharpe = -10.0

        # Seed categories and regimes
        runner._market_categories = {
            "m1": "crypto", "m2": "politics",
            "m3": "meme_coins", "m4": "meme_coins",
        }
        runner._market_regimes = {
            "m1": "all", "m2": "all", "m3": "all", "m4": "all",
        }

        # Per-market results: crypto good, politics okay, meme_coins terrible
        per_market_results = {
            "m1": _make_backtest_result(sharpe=1.5, total_trades=50, win_rate=0.6),
            "m2": _make_backtest_result(sharpe=0.3, total_trades=30, win_rate=0.52),
            "m3": _make_backtest_result(sharpe=-1.0, total_trades=40, win_rate=0.3),
            "m4": _make_backtest_result(sharpe=-0.8, total_trades=35, win_rate=0.35),
        }
        runner._backtest_chunk_per_market = MagicMock(return_value=per_market_results)

        # Run stage 2 and update affinity
        stage_result = runner._run_stage_2("momentum", ["m1", "m2", "m3", "m4"])
        runner.affinity_matrix.save_to_database = MagicMock()
        runner._update_affinity_from_stage("momentum", stage_result)

        # Verify affinity matrix has negative Sharpe for meme_coins
        meme_entry = runner.affinity_matrix._entries.get(("momentum", "meme_coins", "all"))
        assert meme_entry is not None
        assert meme_entry.sharpe_ratio < 0
        assert meme_entry.total_trades == 75  # 40 + 35

        # Now create a learner and check if it recommends excluding meme_coins
        learner = _make_learner(
            runner.affinity_matrix,
            config=LearnerConfig(
                exclude_negative_sharpe_categories=True,
                min_trades_for_exclusion=10,
                min_confidence_for_exclusion=0.0,
                cooldown_after_change_hours=0,
            ),
        )
        # Bypass load_from_database (we already have data in memory)
        learner.affinity_matrix._loaded = True
        learner.affinity_matrix.load_from_database = MagicMock(return_value=0)

        actions = learner.run_learning_cycle()

        # Should have at least one market_filter action for meme_coins
        filter_actions = [a for a in actions if a.action_type == "market_filter"]
        excluded_categories = {
            a.details.get("category") for a in filter_actions
        }
        assert "meme_coins" in excluded_categories

    def test_affinity_to_learner_edge_decay(self):
        """
        When the affinity matrix shows edge decay for a strategy,
        the AutonomousLearner should recommend re-optimization.
        """
        # Manually populate affinity matrix with a decaying entry
        matrix = AffinityMatrix.__new__(AffinityMatrix)
        matrix.database = None
        matrix._entries = {}
        matrix._loaded = True
        matrix.decay_halflife_days = 30.0

        # Create an entry that looks like it's decaying
        entry = AffinityEntry(
            strategy_name="momentum",
            category="crypto",
            regime="trending_up",
            sharpe_ratio=0.8,
            win_rate=0.55,
            avg_pnl=5.0,
            total_trades=200,
            profit_factor=1.3,
            max_drawdown_pct=8.0,
            sample_size=10,
            confidence_score=0.85,
            baseline_sharpe=1.5,
            recent_sharpe=0.3,
            edge_decay_rate=0.8,  # 80% decay: (1.5 - 0.3) / 1.5
        )
        matrix._entries[("momentum", "crypto", "trending_up")] = entry

        learner = _make_learner(
            matrix,
            config=LearnerConfig(
                decay_threshold=0.3,
                min_samples_for_decay=3,
                cooldown_after_change_hours=0,
            ),
        )
        learner.affinity_matrix.load_from_database = MagicMock(return_value=0)

        actions = learner.run_learning_cycle()

        reopt_actions = [a for a in actions if a.action_type == "reoptimize"]
        assert len(reopt_actions) >= 1
        assert reopt_actions[0].strategy_name == "momentum"
        assert "decay" in reopt_actions[0].reason.lower()
        assert reopt_actions[0].details["category"] == "crypto"

    def test_affinity_to_learner_strategy_retirement(self):
        """
        A strategy with negative Sharpe across all categories and
        enough data should be recommended for retirement.
        """
        matrix = AffinityMatrix.__new__(AffinityMatrix)
        matrix.database = None
        matrix._entries = {}
        matrix._loaded = True
        matrix.decay_halflife_days = 30.0

        # Negative Sharpe in all categories with enough trades
        for category in ["crypto", "politics", "sports"]:
            entry = AffinityEntry(
                strategy_name="bad_strategy",
                category=category,
                regime="all",
                sharpe_ratio=-1.0,
                win_rate=0.35,
                avg_pnl=-10.0,
                total_trades=50,
                profit_factor=0.5,
                max_drawdown_pct=20.0,
                sample_size=5,
                confidence_score=0.7,
            )
            matrix._entries[("bad_strategy", category, "all")] = entry

        learner = _make_learner(matrix)
        learner.affinity_matrix.load_from_database = MagicMock(return_value=0)

        actions = learner.run_learning_cycle()

        retire_actions = [a for a in actions if a.action_type == "retire"]
        assert len(retire_actions) >= 1
        assert retire_actions[0].strategy_name == "bad_strategy"
        assert retire_actions[0].details["all_decaying"] is False  # Not decaying, just bad

    def test_learner_respects_rate_limits_on_parameter_updates(self):
        """
        The AutonomousLearner rate-limits apply_parameter_update() calls.
        After hitting the daily cap, further updates are rejected.

        Note: _check_edge_decay() calls _can_take_action() but doesn't
        increment the counter — only apply_parameter_update() does.
        This test validates the parameter update path specifically.
        """
        matrix = AffinityMatrix.__new__(AffinityMatrix)
        matrix.database = None
        matrix._entries = {}
        matrix._loaded = True
        matrix.decay_halflife_days = 30.0

        learner = _make_learner(
            matrix,
            config=LearnerConfig(
                max_parameter_changes_per_day=2,
                cooldown_after_change_hours=0,
                min_improvement_sharpe=0.0,
            ),
        )

        # First two updates should succeed
        a1 = learner.apply_parameter_update(
            strategy_name="s1", new_parameters={"v": 1},
            test_sharpe=1.0, test_win_rate=0.5, test_trades=50,
            overfitting_score=0.5,
        )
        a2 = learner.apply_parameter_update(
            strategy_name="s2", new_parameters={"v": 1},
            test_sharpe=1.0, test_win_rate=0.5, test_trades=50,
            overfitting_score=0.5,
        )
        # Third should be throttled
        a3 = learner.apply_parameter_update(
            strategy_name="s3", new_parameters={"v": 1},
            test_sharpe=1.0, test_win_rate=0.5, test_trades=50,
            overfitting_score=0.5,
        )

        assert a1 is not None
        assert a2 is not None
        assert a3 is None  # Rejected: daily limit hit


# ---------------------------------------------------------------------------
# Stage flow: markets survive / are eliminated across stages
# ---------------------------------------------------------------------------

class TestStageFunnelFlow:
    """Tests that the stage funnel properly eliminates markets."""

    def test_zero_trade_markets_filtered_out(self):
        """Markets with 0 trades should not pass stage 2."""
        runner = _make_runner()
        runner.config.stage_2_per_market_min_trades = 1

        per_market_results = {
            "m1": _make_backtest_result(sharpe=1.0, total_trades=5),   # PASS
            "m2": _make_backtest_result(sharpe=0.5, total_trades=0),   # FAIL: 0 trades
            "m3": _make_backtest_result(sharpe=2.0, total_trades=3),   # PASS
        }
        runner._backtest_chunk_per_market = MagicMock(return_value=per_market_results)

        result = runner._run_stage_2("test", ["m1", "m2", "m3"])

        assert "m1" in result.passed_market_ids
        assert "m2" not in result.passed_market_ids
        assert "m3" in result.passed_market_ids

    def test_total_trades_aggregation_correct(self):
        """Total trades in stage result should sum per-market trades, not inflate."""
        runner = _make_runner()
        runner.config.stage_2_min_sharpe = -10.0

        per_market_results = {
            "m1": _make_backtest_result(total_trades=10),
            "m2": _make_backtest_result(total_trades=7),
            "m3": _make_backtest_result(total_trades=3),
        }
        runner._backtest_chunk_per_market = MagicMock(return_value=per_market_results)

        result = runner._run_stage_2("test", ["m1", "m2", "m3"])

        # Should be 10 + 7 + 3 = 20, NOT 20 * 3 = 60 (the old bug)
        assert result.total_trades == 20

    def test_empty_per_market_results_handled(self):
        """If per-market backtest returns empty dict, stage continues gracefully."""
        runner = _make_runner()

        runner._backtest_chunk_per_market = MagicMock(return_value={})

        result = runner._run_stage_2("test", ["m1", "m2"])

        assert result.markets_tested == 2
        assert result.markets_passed == 0
        assert result.total_trades == 0

    def test_stage_2_results_feed_into_stage_3_market_list(self):
        """
        Markets passing stage 2 become the input for stage 3.
        This tests the data flow contract between stages.
        """
        runner = _make_runner()
        runner.config.stage_2_min_sharpe = 0.0

        per_market_results = {
            "m1": _make_backtest_result(sharpe=1.0),    # PASS
            "m2": _make_backtest_result(sharpe=-0.5),   # FAIL
            "m3": _make_backtest_result(sharpe=0.5),    # PASS
        }
        runner._backtest_chunk_per_market = MagicMock(return_value=per_market_results)

        stage_2_result = runner._run_stage_2("test", ["m1", "m2", "m3"])

        # These are the market IDs that would feed into stage 3
        stage_3_input = stage_2_result.passed_market_ids
        assert set(stage_3_input) == {"m1", "m3"}
        assert "m2" not in stage_3_input


# ---------------------------------------------------------------------------
# AffinityMatrix query integration
# ---------------------------------------------------------------------------

class TestAffinityQueryIntegration:
    """Tests that affinity matrix queries work with campaign-populated data."""

    def _populate_matrix(self) -> AffinityMatrix:
        """Build an affinity matrix as it would be after a campaign run."""
        matrix = AffinityMatrix.__new__(AffinityMatrix)
        matrix.database = None
        matrix._entries = {}
        matrix._loaded = True
        matrix.decay_halflife_days = 30.0

        # Momentum: good in crypto, bad in politics
        matrix.update_from_backtest(
            strategy_name="momentum",
            category="crypto",
            regime="all",
            sharpe_ratio=1.5,
            win_rate=0.6,
            avg_pnl=10.0,
            total_trades=100,
            profit_factor=2.0,
        )
        matrix.update_from_backtest(
            strategy_name="momentum",
            category="politics",
            regime="all",
            sharpe_ratio=-0.5,
            win_rate=0.4,
            avg_pnl=-5.0,
            total_trades=80,
            profit_factor=0.6,
        )

        # Value: mediocre everywhere
        matrix.update_from_backtest(
            strategy_name="value",
            category="crypto",
            regime="all",
            sharpe_ratio=0.3,
            win_rate=0.52,
            avg_pnl=2.0,
            total_trades=50,
            profit_factor=1.1,
        )
        matrix.update_from_backtest(
            strategy_name="value",
            category="politics",
            regime="all",
            sharpe_ratio=0.2,
            win_rate=0.51,
            avg_pnl=1.0,
            total_trades=60,
            profit_factor=1.05,
        )

        return matrix

    def test_best_categories_for_momentum(self):
        matrix = self._populate_matrix()

        best = matrix.get_best_categories_for_strategy(
            "momentum", min_trades=10, min_confidence=0.0
        )
        assert len(best) >= 1
        # Crypto should be best for momentum
        assert best[0][0] == "crypto"
        assert best[0][1] > 0

    def test_worst_categories_for_momentum(self):
        matrix = self._populate_matrix()

        worst = matrix.get_worst_categories_for_strategy(
            "momentum", min_trades=10
        )
        # Politics has negative Sharpe
        categories = [cat for cat, _ in worst]
        assert "politics" in categories

    def test_strategy_summary(self):
        matrix = self._populate_matrix()

        summary = matrix.get_strategy_summary("momentum")
        assert summary["total_categories"] == 2
        assert summary["total_trades"] == 180  # 100 + 80
        assert summary["best_category"] == "crypto"

    def test_query_with_sharpe_filter(self):
        matrix = self._populate_matrix()

        entries = matrix.query(
            AffinityQuery(min_sharpe=1.0, min_trades=10)
        )
        # Only momentum/crypto has Sharpe >= 1.0
        assert len(entries) == 1
        assert entries[0].strategy_name == "momentum"
        assert entries[0].category == "crypto"

    def test_query_all_entries(self):
        matrix = self._populate_matrix()

        entries = matrix.query(AffinityQuery())
        assert len(entries) == 4  # 2 strategies × 2 categories


# ---------------------------------------------------------------------------
# Learner parameter versioning
# ---------------------------------------------------------------------------

class TestLearnerParameterVersioning:
    """Tests that the AutonomousLearner correctly versions parameters."""

    def test_apply_parameter_update_accepted(self):
        """A valid parameter update should be accepted and versioned."""
        matrix = AffinityMatrix.__new__(AffinityMatrix)
        matrix.database = None
        matrix._entries = {}
        matrix._loaded = True
        matrix.decay_halflife_days = 30.0

        learner = _make_learner(matrix)

        action = learner.apply_parameter_update(
            strategy_name="momentum",
            new_parameters={"lookback_period": 20, "threshold": 0.5},
            test_sharpe=1.5,
            test_win_rate=0.6,
            test_trades=100,
            overfitting_score=0.8,
        )

        assert action is not None
        assert action.action_type == "parameter_update"
        assert action.strategy_name == "momentum"

        # Verify versioning
        history = learner.get_parameter_history("momentum")
        assert len(history) == 1
        assert history[0].version == 1
        assert history[0].is_active is True
        assert history[0].parameters["lookback_period"] == 20

    def test_reject_overfitting_parameters(self):
        """Parameters with high overfitting score should be rejected."""
        matrix = AffinityMatrix.__new__(AffinityMatrix)
        matrix.database = None
        matrix._entries = {}
        matrix._loaded = True
        matrix.decay_halflife_days = 30.0

        learner = _make_learner(
            matrix,
            config=LearnerConfig(max_overfitting_score=1.5),
        )

        action = learner.apply_parameter_update(
            strategy_name="momentum",
            new_parameters={"lookback_period": 5},
            test_sharpe=2.0,
            test_win_rate=0.7,
            test_trades=50,
            overfitting_score=2.5,  # Too high
        )

        assert action is None

    def test_parameter_version_progression(self):
        """Each accepted update should increment the version number."""
        matrix = AffinityMatrix.__new__(AffinityMatrix)
        matrix.database = None
        matrix._entries = {}
        matrix._loaded = True
        matrix.decay_halflife_days = 30.0

        learner = _make_learner(
            matrix,
            config=LearnerConfig(
                min_improvement_sharpe=0.0,
                cooldown_after_change_hours=0,
            ),
        )

        # First update
        learner.apply_parameter_update(
            strategy_name="momentum",
            new_parameters={"v": 1},
            test_sharpe=1.0, test_win_rate=0.5, test_trades=50,
            overfitting_score=0.5,
        )

        # Second update (better Sharpe)
        learner.apply_parameter_update(
            strategy_name="momentum",
            new_parameters={"v": 2},
            test_sharpe=1.5, test_win_rate=0.55, test_trades=60,
            overfitting_score=0.6,
        )

        history = learner.get_parameter_history("momentum")
        assert len(history) == 2
        assert history[0].version == 1
        assert history[0].is_active is False  # Deactivated
        assert history[1].version == 2
        assert history[1].is_active is True  # Now active

    def test_market_filter_generation(self):
        """Learner should generate market filters from affinity data."""
        matrix = AffinityMatrix.__new__(AffinityMatrix)
        matrix.database = None
        matrix._entries = {}
        matrix._loaded = True
        matrix.decay_halflife_days = 30.0

        # Good in crypto, bad in politics
        matrix.update_from_backtest(
            strategy_name="momentum", category="crypto", regime="all",
            sharpe_ratio=1.5, win_rate=0.6, avg_pnl=10.0, total_trades=100,
        )
        matrix.update_from_backtest(
            strategy_name="momentum", category="politics", regime="all",
            sharpe_ratio=-0.5, win_rate=0.4, avg_pnl=-5.0, total_trades=100,
        )

        learner = _make_learner(matrix)

        # After a learning cycle, check the filter
        learner.affinity_matrix.load_from_database = MagicMock(return_value=0)
        learner.run_learning_cycle()

        filter_config = learner.get_market_filter_for_strategy("momentum")
        assert "crypto" in filter_config["preferred_categories"]
        assert "politics" in filter_config["excluded_categories"]
