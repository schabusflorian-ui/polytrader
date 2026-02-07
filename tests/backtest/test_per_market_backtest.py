"""
Tests for per-market backtesting.

Tests that the engine, data provider, and campaign runner correctly
handle individual market backtests instead of chunk-level aggregates.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from polytrader.backtest.affinity_matrix import AffinityMatrix
from polytrader.backtest.campaign_runner import (
    CampaignConfig,
    CampaignRunner,
    StageResult,
)
from polytrader.backtest.data_provider import DataProvider
from polytrader.backtest.engine import BacktestConfig, BacktestEngine
from polytrader.backtest.results import BacktestResult
from polytrader.core.models import OHLCVBar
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
) -> BacktestResult:
    return BacktestResult(
        initial_capital=Decimal("10000"),
        final_equity=Decimal("10000") + total_pnl,
        total_return=total_pnl,
        total_return_pct=float(total_pnl / Decimal("100")),
        total_trades=total_trades,
        winning_trades=max(1, total_trades // 2),
        losing_trades=max(0, total_trades - total_trades // 2),
        win_rate=0.5 if total_trades > 0 else 0.0,
        total_pnl=total_pnl,
        realized_pnl=total_pnl,
        unrealized_pnl=Decimal("0"),
        total_fees=Decimal("10"),
        total_gas_fees=Decimal("1"),
        sharpe_ratio=sharpe,
        sortino_ratio=sharpe * 1.2,
        max_drawdown=Decimal("500"),
        max_drawdown_pct=5.0,
        profit_factor=1.5 if total_pnl > 0 else 0.5,
        average_win=Decimal("50"),
        average_loss=Decimal("25"),
        start_date=datetime(2025, 1, 1),
        end_date=datetime(2025, 12, 31),
    )


def _make_runner() -> CampaignRunner:
    """Create a CampaignRunner without a real database."""
    runner = CampaignRunner.__new__(CampaignRunner)
    runner.config = CampaignConfig()
    runner.database = MagicMock()
    # Bypass AffinityMatrix.__init__ which calls get_database()
    matrix = AffinityMatrix.__new__(AffinityMatrix)
    matrix.database = None
    matrix._entries = {}
    runner.affinity_matrix = matrix
    runner._market_categories = {}
    runner._market_regimes = {}
    from polytrader.backtest.regime_detector import RegimeDetector
    runner._regime_detector = RegimeDetector()
    return runner


# ---------------------------------------------------------------------------
# CampaignConfig per-market fields
# ---------------------------------------------------------------------------

class TestPerMarketConfig:
    """Tests for per-market config fields."""

    def test_default_per_market_enabled(self):
        config = CampaignConfig()
        assert config.stage_2_per_market is True

    def test_default_per_market_min_trades(self):
        config = CampaignConfig()
        assert config.stage_2_per_market_min_trades == 1

    def test_disable_per_market(self):
        config = CampaignConfig(stage_2_per_market=False)
        assert config.stage_2_per_market is False

    def test_custom_per_market_min_trades(self):
        config = CampaignConfig(stage_2_per_market_min_trades=3)
        assert config.stage_2_per_market_min_trades == 3


# ---------------------------------------------------------------------------
# DataProvider prefetch skip check
# ---------------------------------------------------------------------------

class TestPrefetchSkipCheck:
    """Tests that prefetch_market_data() skips when data is already loaded."""

    def test_skip_when_already_prefetched(self):
        """If all markets are already in the cache, skip the prefetch."""
        dp = DataProvider.__new__(DataProvider)
        dp._prefetched = True
        dp._prefetch_start = datetime(2025, 1, 1)
        dp._prefetch_end = datetime(2025, 12, 31)
        dp._prefetch_markets = {"m1": _make_market("m1"), "m2": _make_market("m2")}
        dp._prefetch_ohlcv = {}
        dp._prefetch_orderbook = {}
        dp._prefetch_outcomes = {}
        dp.database = MagicMock()

        # Should not call database — it returns early
        dp.prefetch_market_data(
            market_ids=["m1", "m2"],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 12, 31),
        )
        # Verify no session was opened (the actual DB path opens a session)
        dp.database.session.assert_not_called()

    def test_no_skip_when_missing_market(self):
        """If a requested market is NOT in the cache, do not skip."""
        dp = DataProvider.__new__(DataProvider)
        dp._prefetched = True
        dp._prefetch_start = datetime(2025, 1, 1)
        dp._prefetch_end = datetime(2025, 12, 31)
        dp._prefetch_markets = {"m1": _make_market("m1")}
        dp._prefetch_ohlcv = {}
        dp._prefetch_orderbook = {}
        dp._prefetch_outcomes = {}
        dp.database = MagicMock()
        dp.enable_caching = True

        # m2 is not in cache, so prefetch should proceed
        # It will try to open a DB session
        try:
            dp.prefetch_market_data(
                market_ids=["m1", "m2"],
                start_date=datetime(2025, 1, 1),
                end_date=datetime(2025, 12, 31),
            )
        except Exception:
            pass  # Expected — mock DB doesn't support queries
        dp.database.session.assert_called()

    def test_no_skip_when_date_range_differs(self):
        """If the date range differs, do not skip even if all markets match."""
        dp = DataProvider.__new__(DataProvider)
        dp._prefetched = True
        dp._prefetch_start = datetime(2025, 1, 1)
        dp._prefetch_end = datetime(2025, 6, 30)  # Different end date
        dp._prefetch_markets = {"m1": _make_market("m1")}
        dp._prefetch_ohlcv = {}
        dp._prefetch_orderbook = {}
        dp._prefetch_outcomes = {}
        dp.database = MagicMock()
        dp.enable_caching = True

        try:
            dp.prefetch_market_data(
                market_ids=["m1"],
                start_date=datetime(2025, 1, 1),
                end_date=datetime(2025, 12, 31),  # Wider range
            )
        except Exception:
            pass
        dp.database.session.assert_called()

    def test_no_skip_when_not_prefetched(self):
        """If nothing has been prefetched yet, do not skip."""
        dp = DataProvider.__new__(DataProvider)
        dp._prefetched = False
        dp._prefetch_start = None
        dp._prefetch_end = None
        dp._prefetch_markets = {}
        dp._prefetch_ohlcv = {}
        dp._prefetch_orderbook = {}
        dp._prefetch_outcomes = {}
        dp.database = MagicMock()
        dp.enable_caching = True

        try:
            dp.prefetch_market_data(
                market_ids=["m1"],
                start_date=datetime(2025, 1, 1),
                end_date=datetime(2025, 12, 31),
            )
        except Exception:
            pass
        dp.database.session.assert_called()

    def test_skip_with_empty_market_ids(self):
        """Empty market_ids returns early regardless."""
        dp = DataProvider.__new__(DataProvider)
        dp._prefetched = False
        dp.database = MagicMock()

        dp.prefetch_market_data(
            market_ids=[],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 12, 31),
        )
        dp.database.session.assert_not_called()


# ---------------------------------------------------------------------------
# BacktestEngine.run_backtest_per_market()
# ---------------------------------------------------------------------------

class TestRunBacktestPerMarket:
    """Tests for BacktestEngine.run_backtest_per_market()."""

    def test_returns_empty_dict_for_no_markets(self):
        """Empty market list should return empty dict."""
        engine = BacktestEngine.__new__(BacktestEngine)
        engine.config = BacktestConfig()
        engine.data_provider = MagicMock()

        results = engine.run_backtest_per_market(
            strategies=[],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 12, 31),
            initial_capital=Decimal("10000"),
            markets=[],
        )
        assert results == {}

    def test_calls_run_backtest_per_market(self):
        """Should call run_backtest() once per market."""
        engine = BacktestEngine.__new__(BacktestEngine)
        engine.config = BacktestConfig()
        engine.data_provider = MagicMock()

        markets = [_make_market("m1"), _make_market("m2"), _make_market("m3")]

        # Mock run_backtest to return a result per market
        call_count = 0
        def mock_run_backtest(strategies, start_date, end_date, initial_capital, markets_override=None):
            nonlocal call_count
            call_count += 1
            mid = markets_override[0].id if markets_override else "unknown"
            return _make_backtest_result(sharpe=call_count * 0.5)

        engine.run_backtest = mock_run_backtest

        results = engine.run_backtest_per_market(
            strategies=[MagicMock()],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 12, 31),
            initial_capital=Decimal("10000"),
            markets=markets,
        )

        assert len(results) == 3
        assert "m1" in results
        assert "m2" in results
        assert "m3" in results
        assert call_count == 3

    def test_handles_individual_market_failure(self):
        """If one market fails, others should still succeed."""
        engine = BacktestEngine.__new__(BacktestEngine)
        engine.config = BacktestConfig()
        engine.data_provider = MagicMock()

        markets = [_make_market("m1"), _make_market("m2"), _make_market("m3")]

        def mock_run_backtest(strategies, start_date, end_date, initial_capital, markets_override=None):
            mid = markets_override[0].id if markets_override else "unknown"
            if mid == "m2":
                raise RuntimeError("Market m2 failed")
            return _make_backtest_result()

        engine.run_backtest = mock_run_backtest

        results = engine.run_backtest_per_market(
            strategies=[MagicMock()],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 12, 31),
            initial_capital=Decimal("10000"),
            markets=markets,
        )

        assert len(results) == 2
        assert "m1" in results
        assert "m2" not in results  # Failed
        assert "m3" in results

    def test_prefetches_once_for_all_markets(self):
        """Data should be prefetched once for all markets, not per-market."""
        engine = BacktestEngine.__new__(BacktestEngine)
        engine.config = BacktestConfig()
        engine.data_provider = MagicMock()

        # Make run_backtest a no-op returning empty results
        engine.run_backtest = MagicMock(return_value=_make_backtest_result())

        markets = [_make_market("m1"), _make_market("m2")]
        engine.run_backtest_per_market(
            strategies=[MagicMock()],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 12, 31),
            initial_capital=Decimal("10000"),
            markets=markets,
        )

        # prefetch called once with ALL market IDs
        engine.data_provider.prefetch_market_data.assert_called_once()
        call_args = engine.data_provider.prefetch_market_data.call_args
        # Extract market_ids from kwargs or positional args
        if "market_ids" in call_args.kwargs:
            actual_ids = call_args.kwargs["market_ids"]
        else:
            actual_ids = call_args[0][0]
        assert set(actual_ids) == {"m1", "m2"}

    def test_per_market_results_independent(self):
        """Each market's result should be independent (different Sharpes)."""
        engine = BacktestEngine.__new__(BacktestEngine)
        engine.config = BacktestConfig()
        engine.data_provider = MagicMock()

        sharpe_map = {"m1": 1.5, "m2": -0.3, "m3": 0.8}

        def mock_run_backtest(strategies, start_date, end_date, initial_capital, markets_override=None):
            mid = markets_override[0].id
            return _make_backtest_result(sharpe=sharpe_map[mid])

        engine.run_backtest = mock_run_backtest

        markets = [_make_market(mid) for mid in sharpe_map]
        results = engine.run_backtest_per_market(
            strategies=[MagicMock()],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 12, 31),
            initial_capital=Decimal("10000"),
            markets=markets,
        )

        assert results["m1"].sharpe_ratio == 1.5
        assert results["m2"].sharpe_ratio == -0.3
        assert results["m3"].sharpe_ratio == 0.8


# ---------------------------------------------------------------------------
# CampaignRunner._run_stage_2 with per-market mode
# ---------------------------------------------------------------------------

class TestStage2PerMarket:
    """Tests for _run_stage_2 with per-market backtesting."""

    def test_per_market_individual_filtering(self):
        """Each market should be individually evaluated for pass/fail."""
        runner = _make_runner()
        runner.config.stage_2_per_market = True
        runner.config.stage_2_min_sharpe = 0.0
        runner.config.stage_2_per_market_min_trades = 1
        runner.config.stage_2_chunk_size = 10

        # Mock _backtest_chunk_per_market to return different results
        per_market_results = {
            "m1": _make_backtest_result(sharpe=1.0, total_trades=5),
            "m2": _make_backtest_result(sharpe=-0.5, total_trades=3),  # Fails: negative Sharpe
            "m3": _make_backtest_result(sharpe=0.5, total_trades=2),
        }
        runner._backtest_chunk_per_market = MagicMock(return_value=per_market_results)

        result = runner._run_stage_2("test_strategy", ["m1", "m2", "m3"])

        assert result.markets_tested == 3
        assert result.markets_passed == 2
        assert "m1" in result.passed_market_ids
        assert "m2" not in result.passed_market_ids  # Sharpe < 0
        assert "m3" in result.passed_market_ids

    def test_per_market_min_trades_filter(self):
        """Markets with fewer trades than min should fail."""
        runner = _make_runner()
        runner.config.stage_2_per_market = True
        runner.config.stage_2_min_sharpe = -1.0  # Very lenient
        runner.config.stage_2_per_market_min_trades = 3
        runner.config.stage_2_chunk_size = 10

        per_market_results = {
            "m1": _make_backtest_result(sharpe=1.0, total_trades=5),
            "m2": _make_backtest_result(sharpe=1.0, total_trades=2),  # Fails: < 3 trades
            "m3": _make_backtest_result(sharpe=1.0, total_trades=0),  # Fails: 0 trades
        }
        runner._backtest_chunk_per_market = MagicMock(return_value=per_market_results)

        result = runner._run_stage_2("test_strategy", ["m1", "m2", "m3"])

        assert result.markets_passed == 1
        assert result.passed_market_ids == ["m1"]

    def test_per_market_results_stored_individually(self):
        """Each market should have its own BacktestResult in market_results."""
        runner = _make_runner()
        runner.config.stage_2_per_market = True
        runner.config.stage_2_min_sharpe = -10.0
        runner.config.stage_2_per_market_min_trades = 0
        runner.config.stage_2_chunk_size = 10

        r1 = _make_backtest_result(sharpe=1.5)
        r2 = _make_backtest_result(sharpe=0.3)
        per_market_results = {"m1": r1, "m2": r2}
        runner._backtest_chunk_per_market = MagicMock(return_value=per_market_results)

        result = runner._run_stage_2("test_strategy", ["m1", "m2"])

        # Results are distinct objects
        assert result.market_results["m1"] is r1
        assert result.market_results["m2"] is r2
        assert result.market_results["m1"] is not result.market_results["m2"]

    def test_per_market_sharpe_aggregation(self):
        """Best and avg Sharpe should reflect per-market values."""
        runner = _make_runner()
        runner.config.stage_2_per_market = True
        runner.config.stage_2_min_sharpe = -10.0
        runner.config.stage_2_per_market_min_trades = 0
        runner.config.stage_2_chunk_size = 10

        per_market_results = {
            "m1": _make_backtest_result(sharpe=2.0),
            "m2": _make_backtest_result(sharpe=1.0),
            "m3": _make_backtest_result(sharpe=0.0),
        }
        runner._backtest_chunk_per_market = MagicMock(return_value=per_market_results)

        result = runner._run_stage_2("test_strategy", ["m1", "m2", "m3"])

        assert result.best_sharpe == 2.0
        assert result.avg_sharpe == pytest.approx(1.0, abs=0.01)

    def test_legacy_chunk_mode_when_per_market_disabled(self):
        """When per_market=False, should use _backtest_market_chunk."""
        runner = _make_runner()
        runner.config.stage_2_per_market = False
        runner.config.stage_2_min_sharpe = -10.0
        runner.config.stage_2_min_trades = 1
        runner.config.stage_2_chunk_size = 10

        chunk_result = _make_backtest_result(sharpe=0.5, total_trades=10)
        runner._backtest_market_chunk = MagicMock(return_value=chunk_result)
        runner._backtest_chunk_per_market = MagicMock()

        result = runner._run_stage_2("test_strategy", ["m1", "m2"])

        runner._backtest_market_chunk.assert_called_once()
        runner._backtest_chunk_per_market.assert_not_called()
        # Both markets share the same result (legacy behavior)
        assert result.market_results["m1"] is result.market_results["m2"]

    def test_cap_passed_markets_sorted_by_sharpe(self):
        """When passing more markets than stage_3_max_markets, keep best Sharpes."""
        runner = _make_runner()
        runner.config.stage_2_per_market = True
        runner.config.stage_2_min_sharpe = -10.0
        runner.config.stage_2_per_market_min_trades = 0
        runner.config.stage_2_chunk_size = 100
        runner.config.stage_3_max_markets = 2  # Only keep top 2

        per_market_results = {
            "m1": _make_backtest_result(sharpe=0.5),
            "m2": _make_backtest_result(sharpe=2.0),
            "m3": _make_backtest_result(sharpe=1.5),
            "m4": _make_backtest_result(sharpe=0.1),
        }
        runner._backtest_chunk_per_market = MagicMock(return_value=per_market_results)

        result = runner._run_stage_2("test_strategy", ["m1", "m2", "m3", "m4"])

        assert len(result.passed_market_ids) == 2
        # Best Sharpes: m2 (2.0) and m3 (1.5)
        assert result.passed_market_ids[0] == "m2"
        assert result.passed_market_ids[1] == "m3"

    def test_multi_chunk_per_market(self):
        """Per-market results should accumulate across chunks."""
        runner = _make_runner()
        runner.config.stage_2_per_market = True
        runner.config.stage_2_min_sharpe = 0.0
        runner.config.stage_2_per_market_min_trades = 1
        runner.config.stage_2_chunk_size = 2  # 2 markets per chunk

        call_count = 0
        def mock_per_market(strategy_name, market_ids, timeframe):
            nonlocal call_count
            call_count += 1
            return {
                mid: _make_backtest_result(sharpe=1.0, total_trades=5)
                for mid in market_ids
            }

        runner._backtest_chunk_per_market = mock_per_market

        result = runner._run_stage_2("test_strategy", ["m1", "m2", "m3", "m4", "m5"])

        # 5 markets ÷ 2 chunk_size = 3 chunks
        assert call_count == 3
        assert result.markets_tested == 5
        assert result.markets_passed == 5

    def test_chunk_failure_doesnt_stop_other_chunks(self):
        """If one chunk fails, remaining chunks should still be processed."""
        runner = _make_runner()
        runner.config.stage_2_per_market = True
        runner.config.stage_2_min_sharpe = 0.0
        runner.config.stage_2_per_market_min_trades = 1
        runner.config.stage_2_chunk_size = 2

        call_count = 0
        def mock_per_market(strategy_name, market_ids, timeframe):
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                raise RuntimeError("Chunk 2 failed")
            return {
                mid: _make_backtest_result(sharpe=1.0, total_trades=5)
                for mid in market_ids
            }

        runner._backtest_chunk_per_market = mock_per_market

        result = runner._run_stage_2("test_strategy", ["m1", "m2", "m3", "m4"])

        # Chunk 1 (m1, m2): OK, Chunk 2 (m3, m4): FAILED
        assert result.markets_passed == 2
        assert "m1" in result.passed_market_ids
        assert "m2" in result.passed_market_ids


# ---------------------------------------------------------------------------
# Affinity update with per-market results (no double-counting)
# ---------------------------------------------------------------------------

class TestAffinityWithPerMarketResults:
    """Tests that per-market results fix the double-counting bug."""

    def test_no_double_counting_total_trades(self):
        """Each market's trades should be counted once, not chunk_size times."""
        runner = _make_runner()
        runner._market_categories = {"m1": "crypto", "m2": "crypto"}
        runner._market_regimes = {"m1": "all", "m2": "all"}

        # Per-market: each market has its own result with 10 trades
        r1 = _make_backtest_result(total_trades=10, total_pnl=Decimal("100"))
        r2 = _make_backtest_result(total_trades=15, total_pnl=Decimal("200"))

        stage = StageResult(
            stage=2,
            strategy_name="momentum",
            markets_tested=2,
            markets_passed=2,
            market_results={"m1": r1, "m2": r2},
        )

        runner._update_affinity_from_stage("momentum", stage)

        entry = runner.affinity_matrix._entries.get(("momentum", "crypto", "all"))
        assert entry is not None
        # Total trades should be 10 + 15 = 25, NOT 10*2 or 15*2
        assert entry.total_trades == 25

    def test_different_categories_separate_entries(self):
        """Markets with different categories produce separate affinity entries."""
        runner = _make_runner()
        runner._market_categories = {"m1": "crypto", "m2": "politics"}
        runner._market_regimes = {"m1": "all", "m2": "all"}

        r1 = _make_backtest_result(sharpe=1.0, total_trades=10)
        r2 = _make_backtest_result(sharpe=2.0, total_trades=20)

        stage = StageResult(
            stage=2,
            strategy_name="momentum",
            markets_tested=2,
            markets_passed=2,
            market_results={"m1": r1, "m2": r2},
        )

        runner._update_affinity_from_stage("momentum", stage)

        entries = runner.affinity_matrix._entries
        assert ("momentum", "crypto", "all") in entries
        assert ("momentum", "politics", "all") in entries
        # Each entry reflects its own market, not the other's
        assert entries[("momentum", "crypto", "all")].total_trades == 10
        assert entries[("momentum", "politics", "all")].total_trades == 20
