"""
Tests for the campaign runner component.

Tests the funnel orchestration logic, stage configuration,
and report generation without requiring a live database.
"""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from polytrader.backtest.campaign_runner import (
    CampaignConfig,
    CampaignReport,
    CampaignRunner,
    StageResult,
)
from polytrader.backtest.universe_screener import (
    ScreeningConfig,
    ScreeningTier,
    UniverseScreeningReport,
    MarketScreeningResult,
)
from polytrader.backtest.results import BacktestResult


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
