"""
Tests for the campaign runner component.

Tests the funnel orchestration logic, stage configuration,
and report generation without requiring a live database.
"""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from unittest.mock import MagicMock

from polytrader.backtest.affinity_matrix import AffinityMatrix
from polytrader.backtest.campaign_runner import (
    CampaignConfig,
    CampaignReport,
    CampaignRunner,
    StageResult,
)
from polytrader.backtest.data_provider import DataProvider
from polytrader.backtest.universe_screener import (
    ScreeningConfig,
    ScreeningTier,
    UniverseScreeningReport,
    MarketScreeningResult,
)
from polytrader.backtest.results import BacktestResult
from polytrader.core.models_polymarket import Market


class TestCampaignConfig:
    """Tests for CampaignConfig."""

    def test_default_config(self):
        config = CampaignConfig()
        assert config.run_stage_1 is True
        assert config.run_stage_2 is True
        assert config.run_stage_3 is True
        assert config.run_stage_4 is True
        assert config.stage_2_chunk_size == 200
        assert config.max_workers == 4

    def test_disable_stages(self):
        config = CampaignConfig(
            run_stage_1=True,
            run_stage_2=True,
            run_stage_3=False,
            run_stage_4=False,
        )
        assert config.run_stage_3 is False
        assert config.run_stage_4 is False

    def test_custom_date_range(self):
        start = datetime(2024, 6, 1)
        end = datetime(2025, 6, 1)
        config = CampaignConfig(start_date=start, end_date=end)
        assert config.start_date == start
        assert config.end_date == end

    def test_strategy_filter(self):
        config = CampaignConfig(
            strategy_names=["momentum", "value", "arb"]
        )
        assert len(config.strategy_names) == 3


class TestStageResult:
    """Tests for StageResult dataclass."""

    def test_basic_stage_result(self):
        result = StageResult(
            stage=2,
            strategy_name="momentum",
            markets_tested=1000,
            markets_passed=200,
            best_sharpe=1.5,
            avg_sharpe=0.6,
            total_trades=5000,
        )
        assert result.stage == 2
        assert result.markets_passed == 200
        assert result.best_sharpe == 1.5

    def test_stage_result_with_passed_ids(self):
        result = StageResult(
            stage=2,
            strategy_name="arb",
            markets_tested=500,
            markets_passed=100,
            passed_market_ids=["m1", "m2", "m3"],
        )
        assert len(result.passed_market_ids) == 3


class TestCampaignReport:
    """Tests for CampaignReport."""

    def test_surviving_markets(self):
        report = CampaignReport()
        report.stage_results["momentum"] = {
            2: StageResult(
                stage=2,
                strategy_name="momentum",
                markets_tested=1000,
                markets_passed=200,
                passed_market_ids=["m1", "m2", "m3", "m4"],
            ),
            3: StageResult(
                stage=3,
                strategy_name="momentum",
                markets_tested=200,
                markets_passed=50,
                passed_market_ids=["m1", "m2"],
            ),
        }
        survivors = report.get_surviving_markets("momentum")
        assert survivors == ["m1", "m2"]

    def test_surviving_markets_no_strategy(self):
        report = CampaignReport()
        survivors = report.get_surviving_markets("nonexistent")
        assert survivors == []

    def test_summary_generation(self):
        report = CampaignReport()
        report.stage_results["momentum"] = {
            2: StageResult(
                stage=2,
                strategy_name="momentum",
                markets_tested=1000,
                markets_passed=200,
                best_sharpe=1.5,
                avg_sharpe=0.6,
            ),
        }
        report.stage_results["value"] = {
            2: StageResult(
                stage=2,
                strategy_name="value",
                markets_tested=800,
                markets_passed=150,
                best_sharpe=1.2,
                avg_sharpe=0.4,
            ),
        }
        summary = report.summary()
        assert summary["total_strategies"] == 2
        assert "stage_2" in summary["stages"]
        assert summary["stages"]["stage_2"]["total_markets_tested"] == 1800
        assert summary["stages"]["stage_2"]["total_markets_passed"] == 350


class TestCampaignRunnerHelpers:
    """Tests for CampaignRunner helper methods (no database)."""

    def test_get_initial_markets_from_screening(self):
        """Markets should come from screening report when available."""
        runner = CampaignRunner.__new__(CampaignRunner)
        runner.config = CampaignConfig()

        screening = UniverseScreeningReport()
        screening.strategy_assignments = {
            "momentum": [("m1", 0.9), ("m2", 0.7)],
        }
        markets = runner._get_initial_markets("momentum", screening)
        assert markets == ["m1", "m2"]

    def test_get_initial_markets_no_strategy(self):
        """Unknown strategy returns empty list."""
        runner = CampaignRunner.__new__(CampaignRunner)
        runner.config = CampaignConfig()

        screening = UniverseScreeningReport()
        screening.strategy_assignments = {}
        markets = runner._get_initial_markets("unknown", screening)
        assert markets == []

    def test_resolve_strategy_names_from_config(self):
        """Config strategy names take priority."""
        runner = CampaignRunner.__new__(CampaignRunner)
        runner.config = CampaignConfig(
            strategy_names=["s1", "s2"]
        )
        names = runner._resolve_strategy_names(None)
        assert names == ["s1", "s2"]

    def test_resolve_strategy_names_from_screening(self):
        """Falls back to screening report strategies."""
        runner = CampaignRunner.__new__(CampaignRunner)
        runner.config = CampaignConfig(strategy_names=None)

        screening = UniverseScreeningReport()
        screening.strategy_assignments = {
            "momentum": [],
            "value": [],
        }
        names = runner._resolve_strategy_names(screening)
        assert set(names) == {"momentum", "value"}


class TestRegimeDetectionIntegration:
    """Tests for regime detection wiring in CampaignRunner."""

    def _make_runner(self) -> CampaignRunner:
        """Create a CampaignRunner without a real database."""
        runner = CampaignRunner.__new__(CampaignRunner)
        runner.config = CampaignConfig()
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

    def _make_market(self, market_id: str, category: str = "crypto") -> Market:
        return Market(
            id=market_id,
            slug=f"slug-{market_id}",
            question=f"Q-{market_id}?",
            description="",
            category=category,
            status="open",
            market_type="binary",
        )

    def test_classify_market_regimes_no_prefetch(self):
        """If data provider is not prefetched, no regimes are classified."""
        runner = self._make_runner()
        dp = DataProvider.__new__(DataProvider)
        dp._prefetched = False
        dp._prefetch_ohlcv = {}

        runner._classify_market_regimes(dp, [self._make_market("m1")])
        assert "m1" not in runner._market_regimes

    def test_classify_market_regimes_insufficient_bars(self):
        """Markets with < 20 bars get regime='all'."""
        runner = self._make_runner()
        dp = DataProvider.__new__(DataProvider)
        dp._prefetched = True
        # Only 5 bars — not enough
        dp._prefetch_ohlcv = {
            "m1": {
                "o1": [
                    MagicMock(
                        timestamp=datetime(2025, 1, 1, i, 0),
                        open=0.5, high=0.6, low=0.4, close=0.5, volume=100.0,
                    )
                    for i in range(5)
                ]
            }
        }

        runner._classify_market_regimes(dp, [self._make_market("m1")])
        assert runner._market_regimes["m1"] == "all"

    def test_classify_market_regimes_with_data(self):
        """Markets with enough OHLCV data get a real regime classification."""
        import numpy as np
        runner = self._make_runner()
        dp = DataProvider.__new__(DataProvider)
        dp._prefetched = True

        # Generate 100 bars with trending data
        np.random.seed(42)
        bars = []
        price = 0.5
        for i in range(100):
            price += 0.005 + np.random.normal(0, 0.001)
            bars.append(
                MagicMock(
                    timestamp=datetime(2025, 1, 1) + timedelta(hours=i),
                    open=price - 0.01,
                    high=price + 0.01,
                    low=price - 0.02,
                    close=price,
                    volume=1000.0,
                )
            )
        dp._prefetch_ohlcv = {"m1": {"o1": bars}}

        runner._classify_market_regimes(dp, [self._make_market("m1")])

        assert "m1" in runner._market_regimes
        assert runner._market_regimes["m1"] != "all"  # Should be classified

    def test_classify_skips_already_classified(self):
        """Markets already in the cache are not re-classified."""
        runner = self._make_runner()
        runner._market_regimes["m1"] = "volatile"

        dp = DataProvider.__new__(DataProvider)
        dp._prefetched = True
        dp._prefetch_ohlcv = {"m1": {"o1": []}}

        runner._classify_market_regimes(dp, [self._make_market("m1")])
        assert runner._market_regimes["m1"] == "volatile"  # Unchanged

    def test_update_affinity_uses_regime(self):
        """Affinity matrix updates use the cached regime, not 'all'."""
        runner = self._make_runner()
        runner._market_categories = {
            "m1": "crypto",
            "m2": "politics",
        }
        runner._market_regimes = {
            "m1": "trending_up",
            "m2": "high_volatility",
        }

        bt_result = BacktestResult(
            initial_capital=Decimal("10000"),
            final_equity=Decimal("11000"),
            total_return=Decimal("1000"),
            total_return_pct=10.0,
            sharpe_ratio=1.2,
            sortino_ratio=1.5,
            max_drawdown=Decimal("500"),
            max_drawdown_pct=5.0,
            total_trades=50,
            winning_trades=30,
            losing_trades=20,
            win_rate=0.6,
            total_pnl=Decimal("1000"),
            realized_pnl=Decimal("1000"),
            unrealized_pnl=Decimal("0"),
            total_fees=Decimal("50"),
            total_gas_fees=Decimal("5"),
            profit_factor=1.5,
            average_win=Decimal("100"),
            average_loss=Decimal("50"),
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 12, 31),
        )

        stage_result = StageResult(
            stage=2,
            strategy_name="momentum",
            markets_tested=2,
            markets_passed=2,
            market_results={"m1": bt_result, "m2": bt_result},
        )

        runner._update_affinity_from_stage("momentum", stage_result)

        # Check that affinity matrix has regime-specific entries
        entries = runner.affinity_matrix._entries
        assert ("momentum", "crypto", "trending_up") in entries
        assert ("momentum", "politics", "high_volatility") in entries
        # The old hardcoded "all" should not be present
        assert ("momentum", "crypto", "all") not in entries
        assert ("momentum", "politics", "all") not in entries

    def test_update_affinity_fallback_no_regime(self):
        """Markets without a cached regime use 'all' as fallback."""
        runner = self._make_runner()
        runner._market_categories = {"m1": "crypto"}
        runner._market_regimes = {}  # No regime cached

        bt_result = BacktestResult(
            initial_capital=Decimal("10000"),
            final_equity=Decimal("11000"),
            total_return=Decimal("1000"),
            total_return_pct=10.0,
            sharpe_ratio=1.0,
            sortino_ratio=1.2,
            max_drawdown=Decimal("500"),
            max_drawdown_pct=5.0,
            total_trades=20,
            winning_trades=11,
            losing_trades=9,
            win_rate=0.55,
            total_pnl=Decimal("1000"),
            realized_pnl=Decimal("1000"),
            unrealized_pnl=Decimal("0"),
            total_fees=Decimal("20"),
            total_gas_fees=Decimal("2"),
            profit_factor=1.2,
            average_win=Decimal("100"),
            average_loss=Decimal("80"),
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 12, 31),
        )

        stage_result = StageResult(
            stage=2,
            strategy_name="value",
            markets_tested=1,
            markets_passed=1,
            market_results={"m1": bt_result},
        )

        runner._update_affinity_from_stage("value", stage_result)

        entries = runner.affinity_matrix._entries
        # Falls back to "all" since no regime was cached
        assert ("value", "crypto", "all") in entries
