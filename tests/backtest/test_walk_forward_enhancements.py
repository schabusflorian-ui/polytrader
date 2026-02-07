"""
Tests for walk-forward analysis enhancements.

Verifies:
1. Anchored (expanding) window mode generates correct date ranges.
2. Sliding window mode preserves existing behavior.
3. markets_override is threaded through to engine.run_backtest().
4. Degradation detection computes correct slope, R-squared, and flag.
5. WalkForwardResult carries degradation and anchored fields.
6. WalkForwardWindow exposes per-window funnel diagnostics.
7. Report includes degradation analysis and funnel summaries.
8. CampaignConfig new fields for Stage 3 walk-forward.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional
from unittest.mock import MagicMock

import numpy as np
import pytest

from polytrader.backtest.engine import BacktestConfig
from polytrader.backtest.results import BacktestResult, SignalFunnelTracer
from polytrader.backtest.walk_forward import (
    WalkForwardAnalyzer,
    WalkForwardResult,
    WalkForwardWindow,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_backtest_result(
    total_return: float = 0.0,
    sharpe_ratio: float = 0.0,
    max_drawdown: float = 0.0,
    total_trades: int = 0,
    funnel: Optional[SignalFunnelTracer] = None,
) -> BacktestResult:
    """Create a minimal BacktestResult for testing."""
    return BacktestResult(
        initial_capital=Decimal("10000"),
        final_equity=Decimal(str(10000 + total_return)),
        total_return=Decimal(str(total_return)),
        total_return_pct=total_return / 100,
        total_trades=total_trades,
        winning_trades=total_trades // 2,
        losing_trades=total_trades - total_trades // 2,
        win_rate=0.5,
        total_pnl=Decimal(str(total_return)),
        realized_pnl=Decimal(str(total_return)),
        unrealized_pnl=Decimal("0"),
        total_fees=Decimal("0"),
        total_gas_fees=Decimal("0"),
        sharpe_ratio=sharpe_ratio,
        sortino_ratio=0.0,
        max_drawdown=Decimal(str(abs(max_drawdown))),
        max_drawdown_pct=abs(max_drawdown) / 100,
        profit_factor=1.5 if total_return > 0 else 0.5,
        average_win=Decimal("10"),
        average_loss=Decimal("5"),
        signal_funnel=funnel,
    )


def _make_analyzer() -> WalkForwardAnalyzer:
    """Create a WalkForwardAnalyzer with a mocked engine (no DB needed)."""
    mock_engine = MagicMock()
    analyzer = WalkForwardAnalyzer.__new__(WalkForwardAnalyzer)
    analyzer.engine = mock_engine
    analyzer.config = BacktestConfig()
    return analyzer


# ---------------------------------------------------------------------------
# WalkForwardWindow funnel properties
# ---------------------------------------------------------------------------

class TestWalkForwardWindowFunnelProperties:
    """Per-window signal funnel access via properties."""

    def test_train_funnel_returns_none_when_no_result(self):
        window = WalkForwardWindow(
            train_start=datetime(2025, 1, 1),
            train_end=datetime(2025, 3, 1),
            test_start=datetime(2025, 3, 1),
            test_end=datetime(2025, 4, 1),
        )
        assert window.train_funnel is None

    def test_test_funnel_returns_none_when_no_result(self):
        window = WalkForwardWindow(
            train_start=datetime(2025, 1, 1),
            train_end=datetime(2025, 3, 1),
            test_start=datetime(2025, 3, 1),
            test_end=datetime(2025, 4, 1),
        )
        assert window.test_funnel is None

    def test_train_funnel_returns_funnel_when_present(self):
        funnel = SignalFunnelTracer(timestamps_visited=10)
        result = _make_backtest_result(funnel=funnel)
        window = WalkForwardWindow(
            train_start=datetime(2025, 1, 1),
            train_end=datetime(2025, 3, 1),
            test_start=datetime(2025, 3, 1),
            test_end=datetime(2025, 4, 1),
            train_result=result,
        )
        assert window.train_funnel is not None
        assert window.train_funnel.timestamps_visited == 10

    def test_test_funnel_returns_funnel_when_present(self):
        funnel = SignalFunnelTracer(fills_executed=5)
        result = _make_backtest_result(funnel=funnel)
        window = WalkForwardWindow(
            train_start=datetime(2025, 1, 1),
            train_end=datetime(2025, 3, 1),
            test_start=datetime(2025, 3, 1),
            test_end=datetime(2025, 4, 1),
            test_result=result,
        )
        assert window.test_funnel is not None
        assert window.test_funnel.fills_executed == 5

    def test_funnel_none_when_result_has_no_funnel(self):
        result = _make_backtest_result()  # no funnel
        window = WalkForwardWindow(
            train_start=datetime(2025, 1, 1),
            train_end=datetime(2025, 3, 1),
            test_start=datetime(2025, 3, 1),
            test_end=datetime(2025, 4, 1),
            test_result=result,
        )
        assert window.test_funnel is None


# ---------------------------------------------------------------------------
# WalkForwardResult new fields
# ---------------------------------------------------------------------------

class TestWalkForwardResultNewFields:
    """Degradation and anchored fields on WalkForwardResult."""

    def test_default_degradation_fields(self):
        result = WalkForwardResult()
        assert result.sharpe_trend_slope == 0.0
        assert result.sharpe_trend_r2 == 0.0
        assert result.degradation_detected is False

    def test_default_anchored_field(self):
        result = WalkForwardResult()
        assert result.is_anchored is False

    def test_fields_can_be_set(self):
        result = WalkForwardResult(
            sharpe_trend_slope=-0.15,
            sharpe_trend_r2=0.65,
            degradation_detected=True,
            is_anchored=True,
        )
        assert result.sharpe_trend_slope == -0.15
        assert result.sharpe_trend_r2 == 0.65
        assert result.degradation_detected is True
        assert result.is_anchored is True


# ---------------------------------------------------------------------------
# Degradation detection
# ---------------------------------------------------------------------------

class TestDegradationDetection:
    """Tests for _detect_degradation() method."""

    def setup_method(self):
        self.analyzer = _make_analyzer()

    def test_too_few_windows_returns_zeros(self):
        """Need at least 3 windows for meaningful regression."""
        results = [_make_backtest_result(sharpe_ratio=1.0) for _ in range(2)]
        slope, r2, degraded = self.analyzer._detect_degradation(results)
        assert slope == 0.0
        assert r2 == 0.0
        assert degraded is False

    def test_constant_sharpe_no_degradation(self):
        """Flat Sharpe across windows -> slope ~ 0, not degraded."""
        results = [_make_backtest_result(sharpe_ratio=1.0) for _ in range(5)]
        slope, r2, degraded = self.analyzer._detect_degradation(results)
        assert abs(slope) < 0.01
        assert degraded is False

    def test_decreasing_sharpe_detected(self):
        """Monotonically decreasing Sharpe -> negative slope, high R-squared."""
        sharpes = [2.0, 1.5, 1.0, 0.5, 0.0]
        results = [_make_backtest_result(sharpe_ratio=s) for s in sharpes]
        slope, r2, degraded = self.analyzer._detect_degradation(results)
        assert slope < 0
        assert r2 > 0.9
        assert degraded is True

    def test_increasing_sharpe_not_degraded(self):
        """Increasing Sharpe -> positive slope, not degraded."""
        sharpes = [0.0, 0.5, 1.0, 1.5, 2.0]
        results = [_make_backtest_result(sharpe_ratio=s) for s in sharpes]
        slope, r2, degraded = self.analyzer._detect_degradation(results)
        assert slope > 0
        assert degraded is False

    def test_noisy_flat_sharpe_low_r2(self):
        """Random noise around flat -> low R-squared, not degraded."""
        np.random.seed(42)
        sharpes = [1.0 + np.random.normal(0, 0.3) for _ in range(10)]
        results = [_make_backtest_result(sharpe_ratio=s) for s in sharpes]
        slope, r2, degraded = self.analyzer._detect_degradation(results)
        # Low R-squared means even if slope is slightly negative, it's noise
        assert degraded is False or r2 <= 0.3

    def test_gradual_degradation(self):
        """Gradual decline with some noise -- should still detect."""
        np.random.seed(42)
        sharpes = [2.0 - 0.3 * i + np.random.normal(0, 0.1) for i in range(8)]
        results = [_make_backtest_result(sharpe_ratio=s) for s in sharpes]
        slope, r2, degraded = self.analyzer._detect_degradation(results)
        assert slope < 0
        assert r2 > 0.3
        assert degraded is True

    def test_exactly_three_windows(self):
        """Minimum valid input (3 windows) should work."""
        sharpes = [2.0, 1.0, 0.0]
        results = [_make_backtest_result(sharpe_ratio=s) for s in sharpes]
        slope, r2, degraded = self.analyzer._detect_degradation(results)
        assert slope == pytest.approx(-1.0, abs=0.01)
        assert r2 > 0.99
        assert degraded is True


# ---------------------------------------------------------------------------
# Anchored window generation
# ---------------------------------------------------------------------------

class TestAnchoredWindowGeneration:
    """Tests for anchored (expanding) window mode."""

    def test_anchored_windows_start_at_start_date(self):
        """In anchored mode, train_start always equals the overall start_date."""
        analyzer = _make_analyzer()
        mock_result = _make_backtest_result(sharpe_ratio=1.0)
        analyzer.engine.run_backtest.return_value = mock_result

        start = datetime(2025, 1, 1)
        end = datetime(2025, 7, 1)  # 6 months

        result = analyzer.run_walk_forward(
            strategies=[MagicMock()],
            start_date=start,
            end_date=end,
            train_period=timedelta(days=60),
            test_period=timedelta(days=30),
            step_size=timedelta(days=30),
            anchored=True,
        )

        assert len(result.windows) > 0
        for window in result.windows:
            assert window.train_start == start

    def test_sliding_windows_move_forward(self):
        """In sliding mode, train_start advances by step_size."""
        analyzer = _make_analyzer()
        mock_result = _make_backtest_result(sharpe_ratio=1.0)
        analyzer.engine.run_backtest.return_value = mock_result

        start = datetime(2025, 1, 1)
        end = datetime(2025, 7, 1)

        result = analyzer.run_walk_forward(
            strategies=[MagicMock()],
            start_date=start,
            end_date=end,
            train_period=timedelta(days=60),
            test_period=timedelta(days=30),
            step_size=timedelta(days=30),
            anchored=False,
        )

        assert len(result.windows) > 0
        # In sliding mode, train_start should advance
        if len(result.windows) > 1:
            assert result.windows[1].train_start > result.windows[0].train_start

    def test_anchored_train_end_grows(self):
        """Verify that in anchored mode, the training window expands."""
        analyzer = _make_analyzer()
        mock_result = _make_backtest_result(sharpe_ratio=1.0)
        analyzer.engine.run_backtest.return_value = mock_result

        start = datetime(2025, 1, 1)
        end = datetime(2025, 10, 1)  # 9 months

        result = analyzer.run_walk_forward(
            strategies=[MagicMock()],
            start_date=start,
            end_date=end,
            train_period=timedelta(days=60),
            test_period=timedelta(days=30),
            step_size=timedelta(days=30),
            anchored=True,
        )

        # Windows should have expanding train periods
        assert len(result.windows) > 1
        for i, window in enumerate(result.windows):
            assert window.train_start == start  # Always anchored at start
            if i > 0:
                # Each subsequent window should have a larger train_end
                assert window.train_end > result.windows[i - 1].train_end

    def test_sliding_train_size_constant(self):
        """In sliding mode, all windows have the same train size."""
        analyzer = _make_analyzer()
        mock_result = _make_backtest_result(sharpe_ratio=1.0)
        analyzer.engine.run_backtest.return_value = mock_result

        result = analyzer.run_walk_forward(
            strategies=[MagicMock()],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 10, 1),
            train_period=timedelta(days=60),
            test_period=timedelta(days=30),
            step_size=timedelta(days=30),
            anchored=False,
        )

        for window in result.windows:
            train_duration = window.train_end - window.train_start
            assert train_duration == timedelta(days=60)


# ---------------------------------------------------------------------------
# markets_override threading
# ---------------------------------------------------------------------------

class TestMarketsOverrideThreading:
    """Tests that markets_override is passed to engine.run_backtest()."""

    def test_markets_override_passed_to_engine(self):
        """run_walk_forward passes markets_override to each run_backtest call."""
        analyzer = _make_analyzer()
        mock_result = _make_backtest_result(sharpe_ratio=1.0)
        analyzer.engine.run_backtest.return_value = mock_result

        mock_markets = [MagicMock(), MagicMock()]

        result = analyzer.run_walk_forward(
            strategies=[MagicMock()],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 6, 1),
            train_period=timedelta(days=60),
            test_period=timedelta(days=30),
            markets_override=mock_markets,
        )

        assert analyzer.engine.run_backtest.call_count > 0
        # Every call to run_backtest should include markets_override
        for call in analyzer.engine.run_backtest.call_args_list:
            kwargs = call[1]
            assert kwargs.get("markets_override") is mock_markets

    def test_none_markets_override_not_passed(self):
        """When markets_override is None, it should still be passed as None."""
        analyzer = _make_analyzer()
        mock_result = _make_backtest_result(sharpe_ratio=1.0)
        analyzer.engine.run_backtest.return_value = mock_result

        result = analyzer.run_walk_forward(
            strategies=[MagicMock()],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 6, 1),
            train_period=timedelta(days=60),
            test_period=timedelta(days=30),
        )

        for call in analyzer.engine.run_backtest.call_args_list:
            kwargs = call[1]
            assert kwargs.get("markets_override") is None


# ---------------------------------------------------------------------------
# Aggregation populates new fields
# ---------------------------------------------------------------------------

class TestAggregationNewFields:
    """Tests that _aggregate_results populates degradation and anchored fields."""

    def test_is_anchored_propagated(self):
        analyzer = _make_analyzer()
        train = [_make_backtest_result(total_return=100, sharpe_ratio=1.0)]
        test = [_make_backtest_result(total_return=80, sharpe_ratio=0.8)]
        windows = [
            WalkForwardWindow(
                train_start=datetime(2025, 1, 1),
                train_end=datetime(2025, 3, 1),
                test_start=datetime(2025, 3, 1),
                test_end=datetime(2025, 4, 1),
                train_result=train[0],
                test_result=test[0],
            )
        ]
        result = analyzer._aggregate_results(windows, train, test, is_anchored=True)
        assert result.is_anchored is True

    def test_is_anchored_default_false(self):
        analyzer = _make_analyzer()
        train = [_make_backtest_result(total_return=100, sharpe_ratio=1.0)]
        test = [_make_backtest_result(total_return=80, sharpe_ratio=0.8)]
        windows = [
            WalkForwardWindow(
                train_start=datetime(2025, 1, 1),
                train_end=datetime(2025, 3, 1),
                test_start=datetime(2025, 3, 1),
                test_end=datetime(2025, 4, 1),
                train_result=train[0],
                test_result=test[0],
            )
        ]
        result = analyzer._aggregate_results(windows, train, test)
        assert result.is_anchored is False

    def test_degradation_populated_from_test_results(self):
        """With declining test Sharpes, degradation should be flagged."""
        analyzer = _make_analyzer()
        sharpes = [2.0, 1.5, 1.0, 0.5, 0.0]
        train = [_make_backtest_result(sharpe_ratio=s + 0.5) for s in sharpes]
        test = [_make_backtest_result(sharpe_ratio=s) for s in sharpes]
        windows = [
            WalkForwardWindow(
                train_start=datetime(2025, 1, 1),
                train_end=datetime(2025, 2, 1),
                test_start=datetime(2025, 2, 1),
                test_end=datetime(2025, 3, 1),
                train_result=t_r,
                test_result=te_r,
            )
            for t_r, te_r in zip(train, test)
        ]
        result = analyzer._aggregate_results(windows, train, test)
        assert result.sharpe_trend_slope < 0
        assert result.sharpe_trend_r2 > 0.9
        assert result.degradation_detected is True

    def test_empty_results_returns_anchored_flag(self):
        """Even with no results, is_anchored should be set."""
        analyzer = _make_analyzer()
        result = analyzer._aggregate_results([], [], [], is_anchored=True)
        assert result.is_anchored is True


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------

class TestReportGeneration:
    """Tests for generate_walk_forward_report() with new fields."""

    def _make_result_with_windows(
        self, degraded: bool = False, anchored: bool = False
    ) -> WalkForwardResult:
        funnel = SignalFunnelTracer(
            markets_evaluated=100,
            raw_signals_generated=50,
            orders_created=20,
            fills_executed=10,
        )
        test_result = _make_backtest_result(
            total_return=100, sharpe_ratio=1.0, funnel=funnel,
        )
        train_result = _make_backtest_result(
            total_return=150, sharpe_ratio=1.5,
        )
        window = WalkForwardWindow(
            train_start=datetime(2025, 1, 1),
            train_end=datetime(2025, 3, 1),
            test_start=datetime(2025, 3, 1),
            test_end=datetime(2025, 4, 1),
            train_result=train_result,
            test_result=test_result,
        )
        return WalkForwardResult(
            windows=[window],
            train_results=[train_result],
            test_results=[test_result],
            avg_train_return=Decimal("150"),
            avg_test_return=Decimal("100"),
            avg_train_sharpe=1.5,
            avg_test_sharpe=1.0,
            sharpe_trend_slope=-0.2 if degraded else 0.1,
            sharpe_trend_r2=0.8 if degraded else 0.1,
            degradation_detected=degraded,
            is_anchored=anchored,
        )

    def test_report_contains_window_mode(self):
        result = self._make_result_with_windows(anchored=True)
        analyzer = _make_analyzer()
        report = analyzer.generate_walk_forward_report(result)
        assert "Anchored (expanding)" in report

    def test_report_contains_sliding_mode(self):
        result = self._make_result_with_windows(anchored=False)
        analyzer = _make_analyzer()
        report = analyzer.generate_walk_forward_report(result)
        assert "Sliding" in report

    def test_report_contains_degradation_section(self):
        result = self._make_result_with_windows(degraded=True)
        analyzer = _make_analyzer()
        report = analyzer.generate_walk_forward_report(result)
        assert "STRATEGY DEGRADATION" in report
        assert "WARNING" in report
        assert "declining" in report.lower()

    def test_report_no_degradation_message(self):
        result = self._make_result_with_windows(degraded=False)
        analyzer = _make_analyzer()
        report = analyzer.generate_walk_forward_report(result)
        assert "No systematic degradation detected" in report

    def test_report_contains_funnel_diagnostics(self):
        result = self._make_result_with_windows()
        analyzer = _make_analyzer()
        report = analyzer.generate_walk_forward_report(result)
        assert "Funnel:" in report
        assert "100 markets" in report
        assert "50 signals" in report
        assert "20 orders" in report
        assert "10 fills" in report
        assert "Biggest Drop:" in report

    def test_report_sharpe_trend_values(self):
        result = self._make_result_with_windows(degraded=True)
        analyzer = _make_analyzer()
        report = analyzer.generate_walk_forward_report(result)
        assert "Sharpe Trend Slope" in report
        assert "R-squared" in report


# ---------------------------------------------------------------------------
# CampaignConfig new fields
# ---------------------------------------------------------------------------

class TestCampaignConfigWalkForwardFields:
    """Tests for new Stage 3 walk-forward config fields."""

    def test_stage_3_use_anchored_default(self):
        from polytrader.backtest.campaign_runner import CampaignConfig
        config = CampaignConfig()
        assert config.stage_3_use_anchored is False

    def test_stage_3_reject_degradation_default(self):
        from polytrader.backtest.campaign_runner import CampaignConfig
        config = CampaignConfig()
        assert config.stage_3_reject_degradation is True

    def test_stage_3_use_anchored_custom(self):
        from polytrader.backtest.campaign_runner import CampaignConfig
        config = CampaignConfig(stage_3_use_anchored=True)
        assert config.stage_3_use_anchored is True

    def test_stage_3_reject_degradation_custom(self):
        from polytrader.backtest.campaign_runner import CampaignConfig
        config = CampaignConfig(stage_3_reject_degradation=False)
        assert config.stage_3_reject_degradation is False


# ---------------------------------------------------------------------------
# Integration: full run_walk_forward with anchored mode
# ---------------------------------------------------------------------------

class TestFullRunWalkForward:
    """Integration tests using mocked engine."""

    def test_full_run_anchored_populates_fields(self):
        """Full anchored run fills is_anchored and degradation on result."""
        analyzer = _make_analyzer()
        mock_result = _make_backtest_result(
            total_return=100, sharpe_ratio=1.5, total_trades=10,
        )
        analyzer.engine.run_backtest.return_value = mock_result

        result = analyzer.run_walk_forward(
            strategies=[MagicMock()],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 10, 1),
            train_period=timedelta(days=60),
            test_period=timedelta(days=30),
            step_size=timedelta(days=30),
            anchored=True,
        )

        assert result.is_anchored is True
        assert isinstance(result.sharpe_trend_slope, float)
        assert isinstance(result.sharpe_trend_r2, float)
        assert isinstance(result.degradation_detected, bool)
        assert len(result.windows) > 0

    def test_full_run_sliding_default(self):
        """Default sliding run has is_anchored=False."""
        analyzer = _make_analyzer()
        mock_result = _make_backtest_result(
            total_return=100, sharpe_ratio=1.5, total_trades=10,
        )
        analyzer.engine.run_backtest.return_value = mock_result

        result = analyzer.run_walk_forward(
            strategies=[MagicMock()],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 10, 1),
            train_period=timedelta(days=60),
            test_period=timedelta(days=30),
            step_size=timedelta(days=30),
        )

        assert result.is_anchored is False

    def test_no_windows_returns_empty_result(self):
        """Date range too small for even one window -> empty result."""
        analyzer = _make_analyzer()

        result = analyzer.run_walk_forward(
            strategies=[MagicMock()],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 2, 1),  # Only 31 days
            train_period=timedelta(days=60),  # Needs 60 days train
            test_period=timedelta(days=30),
        )

        assert len(result.windows) == 0
        assert result.is_anchored is False

    def test_declining_mock_sharpe_triggers_degradation(self):
        """When engine returns declining Sharpes, degradation is detected."""
        analyzer = _make_analyzer()

        # Return declining Sharpe for each successive call
        # Even calls = train, odd calls = test
        call_count = [0]
        sharpes = [2.0, 2.0, 1.5, 1.5, 1.0, 1.0, 0.5, 0.5, 0.0, 0.0,
                   -0.5, -0.5, -1.0, -1.0]

        def mock_run_backtest(**kwargs):
            idx = min(call_count[0], len(sharpes) - 1)
            call_count[0] += 1
            return _make_backtest_result(
                total_return=100, sharpe_ratio=sharpes[idx], total_trades=10,
            )

        analyzer.engine.run_backtest.side_effect = mock_run_backtest

        result = analyzer.run_walk_forward(
            strategies=[MagicMock()],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 12, 31),
            train_period=timedelta(days=60),
            test_period=timedelta(days=30),
            step_size=timedelta(days=30),
        )

        # With enough windows of declining test Sharpe, should detect degradation
        if len(result.windows) >= 3:
            assert result.sharpe_trend_slope < 0
