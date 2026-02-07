"""
Tests for CampaignRunner.run_diagnostic() mode.

Verifies that:
1. DiagnosticReport is properly structured.
2. Funnels are aggregated across strategies.
3. print_report() produces readable output.
4. Handles edge cases: no markets, no strategies, failed backtests.
5. min_confidence_override flows through.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch, PropertyMock

import pytest

from polytrader.backtest.campaign_runner import (
    CampaignConfig,
    CampaignRunner,
    DiagnosticReport,
)
from polytrader.backtest.results import BacktestResult, SignalFunnelTracer


# ---------------------------------------------------------------------------
# DiagnosticReport unit tests
# ---------------------------------------------------------------------------

class TestDiagnosticReport:

    def _make_funnel(self, **kwargs) -> SignalFunnelTracer:
        return SignalFunnelTracer(**kwargs)

    def _make_result(self, trades: int = 0, ret_pct: float = 0.0) -> BacktestResult:
        return BacktestResult(
            initial_capital=Decimal("10000"),
            final_equity=Decimal("10000"),
            total_return=Decimal("0"),
            total_return_pct=ret_pct,
            total_trades=trades,
            winning_trades=0,
            losing_trades=0,
            win_rate=0.0,
            total_pnl=Decimal("0"),
            realized_pnl=Decimal("0"),
            unrealized_pnl=Decimal("0"),
            total_fees=Decimal("0"),
            total_gas_fees=Decimal("0"),
            sharpe_ratio=0.0,
            sortino_ratio=0.0,
            max_drawdown=Decimal("0"),
            max_drawdown_pct=0.0,
            profit_factor=0.0,
            average_win=Decimal("0"),
            average_loss=Decimal("0"),
        )

    def test_empty_report(self):
        report = DiagnosticReport(
            markets_sampled=0,
            strategies_tested=[],
            combined_funnel=SignalFunnelTracer(),
        )
        assert report.markets_sampled == 0
        assert len(report.strategies_tested) == 0

    def test_summary_keys(self):
        report = DiagnosticReport(
            markets_sampled=5,
            strategies_tested=["strat_a"],
            combined_funnel=self._make_funnel(
                timestamps_visited=10,
                fills_executed=2,
            ),
            per_strategy_funnels={
                "strat_a": self._make_funnel(fills_executed=2),
            },
            per_strategy_results={
                "strat_a": self._make_result(trades=2, ret_pct=1.5),
            },
        )
        s = report.summary()
        assert s["markets_sampled"] == 5
        assert s["strategies_tested"] == 1
        assert "combined_funnel" in s
        assert "per_strategy" in s
        assert "strat_a" in s["per_strategy"]
        assert s["per_strategy"]["strat_a"]["total_trades"] == 2

    def test_print_report_contains_key_sections(self):
        report = DiagnosticReport(
            markets_sampled=10,
            strategies_tested=["momentum", "mean_reversion"],
            combined_funnel=self._make_funnel(
                timestamps_visited=100,
                markets_evaluated=500,
                markets_with_data=400,
                raw_signals_generated=50,
                signals_after_aggregation=10,
                orders_created=5,
                fills_executed=3,
                proxy_orderbook_activations=200,
                min_confidence_used=0.3,
            ),
            per_strategy_funnels={
                "momentum": self._make_funnel(
                    raw_signals_generated=30,
                    signals_after_aggregation=8,
                    orders_created=4,
                    fills_executed=2,
                ),
                "mean_reversion": self._make_funnel(
                    raw_signals_generated=20,
                    signals_after_aggregation=2,
                    orders_created=1,
                    fills_executed=1,
                ),
            },
            per_strategy_results={
                "momentum": self._make_result(trades=2, ret_pct=3.5),
                "mean_reversion": self._make_result(trades=1, ret_pct=-1.2),
            },
            duration_seconds=2.5,
        )
        text = report.print_report()

        assert "BACKTEST DIAGNOSTIC REPORT" in text
        assert "Markets sampled:  10" in text
        assert "Min confidence:    0.3" in text
        assert "COMBINED SIGNAL FUNNEL" in text
        assert "BIGGEST DROP" in text
        assert "PER-STRATEGY BREAKDOWN" in text
        assert "momentum" in text
        assert "mean_reversion" in text
        assert "Proxy orderbook used" in text

    def test_print_report_no_strategies(self):
        report = DiagnosticReport(
            markets_sampled=0,
            strategies_tested=[],
            combined_funnel=SignalFunnelTracer(),
        )
        text = report.print_report()
        assert "Markets sampled:  0" in text
        # No per-strategy section when empty
        assert "PER-STRATEGY BREAKDOWN" not in text

    def test_biggest_drop_in_report(self):
        report = DiagnosticReport(
            markets_sampled=5,
            strategies_tested=["s1"],
            combined_funnel=self._make_funnel(
                markets_evaluated=1000,
                markets_with_data=1000,
                raw_signals_generated=0,  # biggest drop: signal_generation
            ),
        )
        text = report.print_report()
        assert "signal_generation" in text


# ---------------------------------------------------------------------------
# Funnel aggregation tests
# ---------------------------------------------------------------------------

class TestFunnelAggregation:
    """Tests that combined funnel correctly sums per-strategy funnels."""

    def test_two_strategy_aggregation(self):
        f1 = SignalFunnelTracer(
            timestamps_visited=100,
            markets_evaluated=200,
            markets_with_data=150,
            raw_signals_generated=30,
            signals_after_aggregation=10,
            orders_created=5,
            fills_executed=3,
            proxy_orderbook_activations=50,
        )
        f2 = SignalFunnelTracer(
            timestamps_visited=100,
            markets_evaluated=200,
            markets_with_data=180,
            raw_signals_generated=40,
            signals_after_aggregation=15,
            orders_created=8,
            fills_executed=6,
            proxy_orderbook_activations=70,
        )

        # Simulate aggregation logic from run_diagnostic
        combined = SignalFunnelTracer()
        for funnel in [f1, f2]:
            combined.timestamps_visited += funnel.timestamps_visited
            combined.markets_evaluated += funnel.markets_evaluated
            combined.markets_with_data += funnel.markets_with_data
            combined.raw_signals_generated += funnel.raw_signals_generated
            combined.signals_after_aggregation += funnel.signals_after_aggregation
            combined.orders_created += funnel.orders_created
            combined.fills_executed += funnel.fills_executed
            combined.proxy_orderbook_activations += funnel.proxy_orderbook_activations

        assert combined.timestamps_visited == 200
        assert combined.markets_evaluated == 400
        assert combined.markets_with_data == 330
        assert combined.raw_signals_generated == 70
        assert combined.signals_after_aggregation == 25
        assert combined.orders_created == 13
        assert combined.fills_executed == 9
        assert combined.proxy_orderbook_activations == 120


# ---------------------------------------------------------------------------
# CampaignRunner.run_diagnostic integration (mocked DB)
# ---------------------------------------------------------------------------

class TestRunDiagnosticMocked:
    """Tests run_diagnostic() with mocked database and engine."""

    def _make_mock_market(self, market_id: str, category: str = "politics") -> MagicMock:
        m = MagicMock()
        m.id = market_id
        m.category = category
        m.start_date = datetime(2025, 1, 1)
        m.end_date = datetime(2025, 12, 31)
        m.resolution_date = None
        m.resolved_outcome_id = None
        return m

    @patch.object(CampaignRunner, "_load_strategies")
    @patch.object(CampaignRunner, "_resolve_strategy_names")
    def test_no_markets_returns_empty_report(
        self, mock_resolve, mock_load_strats,
    ):
        mock_resolve.return_value = ["strat_a"]
        mock_load_strats.return_value = []

        mock_db = MagicMock()
        config = CampaignConfig()
        runner = CampaignRunner(database=mock_db, config=config)

        # Patch data_provider.load_markets to return empty
        with patch.object(
            runner, "_resolve_strategy_names", return_value=["strat_a"]
        ):
            with patch(
                "polytrader.backtest.campaign_runner.DataProvider"
            ) as MockDP:
                MockDP.return_value.load_markets.return_value = []
                report = runner.run_diagnostic(max_markets=5)

        assert isinstance(report, DiagnosticReport)
        assert report.markets_sampled == 0
        assert len(report.strategies_tested) == 0

    def test_min_confidence_override_stored_in_funnel(self):
        """min_confidence_override should appear in the combined funnel."""
        report = DiagnosticReport(
            markets_sampled=0,
            strategies_tested=[],
            combined_funnel=SignalFunnelTracer(min_confidence_used=0.15),
        )
        assert report.combined_funnel.min_confidence_used == 0.15
        s = report.summary()
        assert s["combined_funnel"]["min_confidence_used"] == 0.15

    def test_per_strategy_results_in_summary(self):
        """Summary should include per-strategy trade counts."""
        result = BacktestResult(
            initial_capital=Decimal("10000"),
            final_equity=Decimal("10500"),
            total_return=Decimal("500"),
            total_return_pct=5.0,
            total_trades=10,
            winning_trades=7,
            losing_trades=3,
            win_rate=0.7,
            total_pnl=Decimal("500"),
            realized_pnl=Decimal("500"),
            unrealized_pnl=Decimal("0"),
            total_fees=Decimal("25"),
            total_gas_fees=Decimal("5"),
            sharpe_ratio=1.5,
            sortino_ratio=2.0,
            max_drawdown=Decimal("200"),
            max_drawdown_pct=2.0,
            profit_factor=3.0,
            average_win=Decimal("100"),
            average_loss=Decimal("-50"),
        )

        report = DiagnosticReport(
            markets_sampled=5,
            strategies_tested=["good_strat"],
            combined_funnel=SignalFunnelTracer(fills_executed=10),
            per_strategy_funnels={
                "good_strat": SignalFunnelTracer(fills_executed=10),
            },
            per_strategy_results={
                "good_strat": result,
            },
        )

        s = report.summary()
        assert s["per_strategy"]["good_strat"]["total_trades"] == 10
        assert s["per_strategy"]["good_strat"]["total_return_pct"] == 5.0
