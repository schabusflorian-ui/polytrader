"""
Tests for SignalFunnelTracer diagnostics.

Verifies the funnel counter dataclass, summary output, biggest-drop
detection, and that BacktestResult carries the funnel.
"""

from datetime import datetime
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from polytrader.backtest.results import BacktestResult, SignalFunnelTracer


# ---------------------------------------------------------------------------
# SignalFunnelTracer unit tests
# ---------------------------------------------------------------------------

class TestSignalFunnelTracerDefaults:
    """All counters start at zero."""

    def test_all_counters_zero(self):
        funnel = SignalFunnelTracer()
        assert funnel.timestamps_visited == 0
        assert funnel.markets_evaluated == 0
        assert funnel.markets_skipped_inactive == 0
        assert funnel.markets_skipped_no_state == 0
        assert funnel.markets_with_data == 0
        assert funnel.strategy_calls == 0
        assert funnel.raw_signals_generated == 0
        assert funnel.raw_results_empty == 0
        assert funnel.signals_after_aggregation == 0
        assert funnel.signals_filtered_confidence == 0
        assert funnel.signals_neutral == 0
        assert funnel.signals_deferred_timing == 0
        assert funnel.signals_skipped_timing == 0
        assert funnel.signals_no_outcome == 0
        assert funnel.orders_created == 0
        assert funnel.orders_rejected_pipeline == 0
        assert funnel.fills_executed == 0
        assert funnel.fills_rejected_cash == 0


class TestSignalFunnelTracerSummaryDict:
    """Tests for summary_dict() output."""

    def test_empty_funnel_summary(self):
        funnel = SignalFunnelTracer()
        d = funnel.summary_dict()
        assert d["timestamps_visited"] == 0
        assert d["fills_executed"] == 0
        assert d["biggest_drop"] == "none"

    def test_summary_contains_all_keys(self):
        funnel = SignalFunnelTracer()
        d = funnel.summary_dict()
        expected_keys = {
            "timestamps_visited",
            "markets_evaluated",
            "markets_with_data",
            "raw_signals",
            "after_aggregation",
            "skipped_existing_position",
            "orders_created",
            "fills_executed",
            "fills_failed_no_trade",
            "fills_partial",
            "orders_zero_after_rounding",
            "entry_price_defaulted",
            "exits_stop_loss",
            "exits_take_profit",
            "exits_end_of_backtest",
            "proxy_orderbook_activations",
            "min_confidence_used",
            "rejection_reasons",
            "biggest_drop",
        }
        assert set(d.keys()) == expected_keys

    def test_summary_reflects_counters(self):
        funnel = SignalFunnelTracer(
            timestamps_visited=100,
            markets_evaluated=500,
            markets_with_data=400,
            raw_signals_generated=200,
            signals_after_aggregation=50,
            orders_created=30,
            fills_executed=25,
        )
        d = funnel.summary_dict()
        assert d["timestamps_visited"] == 100
        assert d["markets_evaluated"] == 500
        assert d["raw_signals"] == 200
        assert d["fills_executed"] == 25


class TestBiggestDrop:
    """Tests for _biggest_drop() detection."""

    def test_biggest_drop_none_when_all_zero(self):
        funnel = SignalFunnelTracer()
        assert funnel._biggest_drop() == "none"

    def test_biggest_drop_market_filtering(self):
        funnel = SignalFunnelTracer(
            markets_evaluated=1000,
            markets_with_data=100,  # 900 dropped here
            raw_signals_generated=90,
            signals_after_aggregation=80,
            orders_created=70,
            fills_executed=60,
        )
        assert funnel._biggest_drop() == "market_filtering"

    def test_biggest_drop_signal_generation(self):
        funnel = SignalFunnelTracer(
            markets_evaluated=100,
            markets_with_data=100,
            raw_signals_generated=5,  # 95 dropped here
            signals_after_aggregation=5,
            orders_created=5,
            fills_executed=5,
        )
        assert funnel._biggest_drop() == "signal_generation"

    def test_biggest_drop_aggregation(self):
        funnel = SignalFunnelTracer(
            markets_evaluated=100,
            markets_with_data=100,
            raw_signals_generated=100,
            signals_after_aggregation=10,  # 90 dropped
            orders_created=10,
            fills_executed=10,
        )
        assert funnel._biggest_drop() == "aggregation"

    def test_biggest_drop_order_creation(self):
        funnel = SignalFunnelTracer(
            markets_evaluated=100,
            markets_with_data=100,
            raw_signals_generated=100,
            signals_after_aggregation=100,
            orders_created=5,  # 95 dropped
            fills_executed=5,
        )
        assert funnel._biggest_drop() == "order_creation"

    def test_biggest_drop_execution(self):
        funnel = SignalFunnelTracer(
            markets_evaluated=100,
            markets_with_data=100,
            raw_signals_generated=100,
            signals_after_aggregation=100,
            orders_created=100,
            fills_executed=10,  # 90 dropped
        )
        assert funnel._biggest_drop() == "execution"


class TestLogSummary:
    """Tests for log_summary() structured logging."""

    def test_log_summary_calls_logger_info(self):
        funnel = SignalFunnelTracer(
            timestamps_visited=50,
            markets_evaluated=200,
            raw_signals_generated=30,
            fills_executed=5,
        )
        mock_logger = MagicMock()
        funnel.log_summary(mock_logger)

        mock_logger.info.assert_called_once()
        call_kwargs = mock_logger.info.call_args
        # First positional arg is the event name
        assert call_kwargs[0][0] == "signal_funnel_summary"
        # Check key fields are in the kwargs
        assert call_kwargs[1]["timestamps_visited"] == 50
        assert call_kwargs[1]["fills_executed"] == 5

    def test_log_summary_includes_all_fields(self):
        funnel = SignalFunnelTracer()
        mock_logger = MagicMock()
        funnel.log_summary(mock_logger)

        call_kwargs = mock_logger.info.call_args[1]
        expected_fields = {
            "timestamps_visited",
            "markets_evaluated",
            "markets_skipped_inactive",
            "markets_skipped_no_state",
            "markets_with_data",
            "strategy_calls",
            "raw_signals",
            "raw_results_empty",
            "after_aggregation",
            "neutral",
            "deferred_timing",
            "skipped_timing",
            "no_outcome",
            "skipped_existing_position",
            "orders_created",
            "orders_rejected",
            "fills_executed",
            "fills_rejected_cash",
            "fills_failed_no_trade",
            "fills_partial",
            "orders_zero_after_rounding",
            "entry_price_defaulted",
            "exits_stop_loss",
            "exits_take_profit",
            "exits_end_of_backtest",
            "proxy_orderbook_activations",
            "min_confidence_used",
            "rejection_reasons",
        }
        assert expected_fields == set(call_kwargs.keys())


class TestCounterIncrement:
    """Tests that counters can be incremented as expected in the engine."""

    def test_increment_all_counters(self):
        funnel = SignalFunnelTracer()
        funnel.timestamps_visited += 1
        funnel.markets_evaluated += 5
        funnel.markets_skipped_inactive += 2
        funnel.markets_skipped_no_state += 1
        funnel.markets_with_data += 2
        funnel.strategy_calls += 2
        funnel.raw_signals_generated += 10
        funnel.raw_results_empty += 0
        funnel.signals_after_aggregation += 3
        funnel.signals_neutral += 1
        funnel.signals_deferred_timing += 1
        funnel.signals_skipped_timing += 0
        funnel.signals_no_outcome += 0
        funnel.orders_created += 2
        funnel.orders_rejected_pipeline += 0
        funnel.fills_executed += 2
        funnel.fills_rejected_cash += 0

        assert funnel.timestamps_visited == 1
        assert funnel.markets_evaluated == 5
        assert funnel.markets_with_data == 2
        assert funnel.raw_signals_generated == 10
        assert funnel.orders_created == 2
        assert funnel.fills_executed == 2

    def test_counters_accumulate_over_multiple_steps(self):
        funnel = SignalFunnelTracer()
        # Simulate 3 timesteps
        for _ in range(3):
            funnel.timestamps_visited += 1
            funnel.markets_evaluated += 10
            funnel.markets_with_data += 8
            funnel.raw_signals_generated += 5
            funnel.signals_after_aggregation += 2
            funnel.orders_created += 1
            funnel.fills_executed += 1

        assert funnel.timestamps_visited == 3
        assert funnel.markets_evaluated == 30
        assert funnel.raw_signals_generated == 15
        assert funnel.fills_executed == 3


# ---------------------------------------------------------------------------
# BacktestResult integration
# ---------------------------------------------------------------------------

class TestBacktestResultFunnelField:
    """Tests that BacktestResult carries the signal funnel."""

    def _make_minimal_result(self, funnel=None) -> BacktestResult:
        return BacktestResult(
            initial_capital=Decimal("10000"),
            final_equity=Decimal("10000"),
            total_return=Decimal("0"),
            total_return_pct=0.0,
            total_trades=0,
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
            signal_funnel=funnel,
        )

    def test_default_funnel_is_none(self):
        result = self._make_minimal_result()
        assert result.signal_funnel is None

    def test_funnel_attached(self):
        funnel = SignalFunnelTracer(timestamps_visited=10, fills_executed=3)
        result = self._make_minimal_result(funnel=funnel)
        assert result.signal_funnel is not None
        assert result.signal_funnel.timestamps_visited == 10
        assert result.signal_funnel.fills_executed == 3

    def test_funnel_summary_from_result(self):
        funnel = SignalFunnelTracer(
            timestamps_visited=50,
            markets_evaluated=200,
            markets_with_data=200,
            raw_signals_generated=200,
            signals_after_aggregation=40,  # biggest drop: 200 → 40
            orders_created=35,
            fills_executed=15,
        )
        result = self._make_minimal_result(funnel=funnel)
        summary = result.signal_funnel.summary_dict()
        assert summary["biggest_drop"] == "aggregation"  # 200 → 40 = 160 drop
        assert summary["fills_executed"] == 15

    def test_zero_trade_funnel_diagnosis(self):
        """A 0-trade backtest should be diagnosable via the funnel."""
        funnel = SignalFunnelTracer(
            timestamps_visited=100,
            markets_evaluated=500,
            markets_with_data=0,  # No market state available
            raw_signals_generated=0,
            signals_after_aggregation=0,
            orders_created=0,
            fills_executed=0,
        )
        result = self._make_minimal_result(funnel=funnel)
        assert result.total_trades == 0
        summary = result.signal_funnel.summary_dict()
        assert summary["biggest_drop"] == "market_filtering"
        assert summary["markets_with_data"] == 0
