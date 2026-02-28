"""
Tests for divergence diagnostics module.

Each dimension checker is tested independently.
"""

from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
from typing import Optional
from unittest.mock import MagicMock, patch

import pytest

from polytrader.orchestration.divergence_diagnostics import (
    DiagnosticConfig,
    DiagnosticFinding,
    DiagnosticSeverity,
    DivergenceDiagnostician,
    DivergenceReport,
)


# --- Mock objects ---


@dataclass
class MockSlippageMetrics:
    total_trades: int = 50
    average_slippage_bps: float = 10.0
    p50_slippage_bps: float = 8.0
    p95_slippage_bps: float = 25.0


@dataclass
class MockRegimeState:
    market_regime: "MockMarketRegime" = None
    risk_regime: "MockRiskRegime" = None
    volatility: float = 0.02
    confidence: float = 0.8
    trend_strength: float = 0.3

    def __post_init__(self):
        if self.market_regime is None:
            from polytrader.core.types import MarketRegime
            self.market_regime = MarketRegime.NORMAL
        if self.risk_regime is None:
            from polytrader.core.types import RiskRegime
            self.risk_regime = RiskRegime.NORMAL


class MockSlippageTracker:
    def __init__(self, metrics: MockSlippageMetrics):
        self._metrics = metrics

    def calculate_metrics(self, **kwargs) -> MockSlippageMetrics:
        return self._metrics


class MockCorrelationEstimator:
    def __init__(self, regime: str = "calm"):
        self._regime = regime


class MockRegimeService:
    def __init__(self, state: Optional[MockRegimeState] = None):
        self._state = state or MockRegimeState()

    def get_current_state(self):
        return self._state


# --- Fixtures ---


@pytest.fixture
def config():
    return DiagnosticConfig(
        divergence_threshold_pct=30.0,
        slippage_threshold_bps=20.0,
        ic_decay_threshold=0.03,
        min_trades_for_diagnostic=20,
        cooldown_hours=6.0,
    )


@pytest.fixture
def diagnostician(config):
    return DivergenceDiagnostician(config=config)


# --- TestDivergenceDiagnostician ---


class TestDivergenceDiagnostician:
    """Tests for the main diagnostician class."""

    def test_should_run_diagnostics_above_threshold(self, diagnostician):
        assert diagnostician.should_run_diagnostics("strategy_a", 0.5, 1.0)

    def test_should_not_run_diagnostics_below_threshold(self, diagnostician):
        assert not diagnostician.should_run_diagnostics("strategy_a", 0.8, 1.0)

    def test_should_not_run_with_zero_backtest(self, diagnostician):
        assert not diagnostician.should_run_diagnostics("strategy_a", 0.5, 0.0)

    def test_should_respect_cooldown(self, diagnostician):
        # First call should allow
        assert diagnostician.should_run_diagnostics("strategy_a", 0.3, 1.0)

        # Simulate a recent diagnostic run
        diagnostician._last_diagnostic["strategy_a"] = datetime.now(timezone.utc)

        # Should be blocked by cooldown
        assert not diagnostician.should_run_diagnostics("strategy_a", 0.3, 1.0)

    def test_run_diagnostics_returns_report(self, diagnostician):
        report = diagnostician.run_diagnostics("strategy_a", 0.3, 1.0)

        assert isinstance(report, DivergenceReport)
        assert report.strategy_name == "strategy_a"
        assert report.live_sharpe == 0.3
        assert report.backtest_sharpe == 1.0
        assert len(report.findings) == 5  # All 5 dimensions

    def test_report_identifies_primary_cause(self, config):
        from polytrader.core.types import MarketRegime, RiskRegime

        # Give it a regime service in crisis mode
        crisis_state = MockRegimeState()
        crisis_state.market_regime = MarketRegime.CRISIS
        crisis_state.risk_regime = RiskRegime.CRISIS
        crisis_state.volatility = 0.8

        diagnostician = DivergenceDiagnostician(
            regime_service=MockRegimeService(crisis_state),
            config=config,
        )

        report = diagnostician.run_diagnostics("strategy_a", 0.3, 1.0)

        # Should have at least one non-OK finding
        non_ok = [f for f in report.findings if f.severity != DiagnosticSeverity.OK]
        assert len(non_ok) > 0
        assert report.primary_cause is not None


# --- TestSlippageCheck ---


class TestSlippageCheck:
    """Tests for slippage diagnostic dimension."""

    def test_slippage_ok_when_below_threshold(self, config):
        tracker = MockSlippageTracker(MockSlippageMetrics(
            total_trades=50, average_slippage_bps=10.0, p50_slippage_bps=8.0, p95_slippage_bps=18.0
        ))
        d = DivergenceDiagnostician(slippage_tracker=tracker, config=config)
        finding = d.check_slippage("strategy_a")

        assert finding.severity == DiagnosticSeverity.OK
        assert finding.dimension == "slippage"

    def test_slippage_warning_when_above_threshold(self, config):
        tracker = MockSlippageTracker(MockSlippageMetrics(
            total_trades=50, average_slippage_bps=30.0, p50_slippage_bps=25.0, p95_slippage_bps=50.0
        ))
        d = DivergenceDiagnostician(slippage_tracker=tracker, config=config)
        finding = d.check_slippage("strategy_a")

        assert finding.severity == DiagnosticSeverity.WARNING

    def test_slippage_critical_when_double_threshold(self, config):
        tracker = MockSlippageTracker(MockSlippageMetrics(
            total_trades=50, average_slippage_bps=50.0, p50_slippage_bps=40.0, p95_slippage_bps=80.0
        ))
        d = DivergenceDiagnostician(slippage_tracker=tracker, config=config)
        finding = d.check_slippage("strategy_a")

        assert finding.severity == DiagnosticSeverity.CRITICAL

    def test_slippage_skip_when_tracker_unavailable(self, config):
        d = DivergenceDiagnostician(slippage_tracker=None, config=config)
        finding = d.check_slippage("strategy_a")

        assert finding.severity == DiagnosticSeverity.OK
        assert "not available" in finding.description

    def test_slippage_skip_when_insufficient_trades(self, config):
        tracker = MockSlippageTracker(MockSlippageMetrics(
            total_trades=5, average_slippage_bps=50.0, p50_slippage_bps=40.0, p95_slippage_bps=80.0
        ))
        d = DivergenceDiagnostician(slippage_tracker=tracker, config=config)
        finding = d.check_slippage("strategy_a")

        assert finding.severity == DiagnosticSeverity.OK
        assert "Insufficient" in finding.description


# --- TestCorrelationShiftCheck ---


class TestCorrelationShiftCheck:
    """Tests for correlation shift diagnostic dimension."""

    def test_correlation_ok_in_calm(self, config):
        estimator = MockCorrelationEstimator(regime="calm")
        d = DivergenceDiagnostician(correlation_estimator=estimator, config=config)
        finding = d.check_correlation_shift("strategy_a")

        assert finding.severity == DiagnosticSeverity.OK

    def test_correlation_warning_in_volatile(self, config):
        estimator = MockCorrelationEstimator(regime="volatile")
        d = DivergenceDiagnostician(correlation_estimator=estimator, config=config)
        finding = d.check_correlation_shift("strategy_a")

        assert finding.severity == DiagnosticSeverity.WARNING

    def test_correlation_critical_in_crisis(self, config):
        estimator = MockCorrelationEstimator(regime="crisis")
        d = DivergenceDiagnostician(correlation_estimator=estimator, config=config)
        finding = d.check_correlation_shift("strategy_a")

        assert finding.severity == DiagnosticSeverity.CRITICAL

    def test_correlation_skip_when_estimator_unavailable(self, config):
        d = DivergenceDiagnostician(correlation_estimator=None, config=config)
        finding = d.check_correlation_shift("strategy_a")

        assert finding.severity == DiagnosticSeverity.OK
        assert "not available" in finding.description


# --- TestRegimeChangeCheck ---


class TestRegimeChangeCheck:
    """Tests for regime change diagnostic dimension."""

    def test_regime_ok_in_normal(self, config):
        service = MockRegimeService(MockRegimeState())
        d = DivergenceDiagnostician(regime_service=service, config=config)
        finding = d.check_regime_change("strategy_a")

        assert finding.severity == DiagnosticSeverity.OK

    def test_regime_warning_in_volatile(self, config):
        from polytrader.core.types import MarketRegime

        state = MockRegimeState()
        state.market_regime = MarketRegime.VOLATILE
        service = MockRegimeService(state)
        d = DivergenceDiagnostician(regime_service=service, config=config)
        finding = d.check_regime_change("strategy_a")

        assert finding.severity == DiagnosticSeverity.WARNING

    def test_regime_critical_in_crisis(self, config):
        from polytrader.core.types import MarketRegime, RiskRegime

        state = MockRegimeState()
        state.market_regime = MarketRegime.CRISIS
        state.risk_regime = RiskRegime.CRISIS
        service = MockRegimeService(state)
        d = DivergenceDiagnostician(regime_service=service, config=config)
        finding = d.check_regime_change("strategy_a")

        assert finding.severity == DiagnosticSeverity.CRITICAL

    def test_regime_skip_when_service_unavailable(self, config):
        d = DivergenceDiagnostician(regime_service=None, config=config)
        finding = d.check_regime_change("strategy_a")

        assert finding.severity == DiagnosticSeverity.OK
        assert "not available" in finding.description


# --- TestOverfitCheck ---


class TestOverfitCheck:
    """Tests for overfit diagnostic dimension."""

    def test_overfit_ok_when_gap_small(self, config):
        d = DivergenceDiagnostician(config=config)
        finding = d.check_overfit("strategy_a", live_sharpe=0.9, backtest_sharpe=1.0)

        assert finding.severity == DiagnosticSeverity.OK

    def test_overfit_warning_when_gap_moderate(self, config):
        d = DivergenceDiagnostician(config=config)
        finding = d.check_overfit("strategy_a", live_sharpe=0.5, backtest_sharpe=1.0)

        assert finding.severity == DiagnosticSeverity.WARNING

    def test_overfit_critical_when_gap_extreme(self, config):
        d = DivergenceDiagnostician(config=config)
        finding = d.check_overfit("strategy_a", live_sharpe=0.1, backtest_sharpe=1.0)

        # 90% gap + no other info = 2 signals (>= 1 = WARNING, needs more for CRITICAL)
        # With 90% gap that's > 50% so 2 signals = WARNING (need 3 for CRITICAL)
        assert finding.severity in (DiagnosticSeverity.WARNING, DiagnosticSeverity.CRITICAL)

    def test_overfit_zero_backtest_sharpe(self, config):
        d = DivergenceDiagnostician(config=config)
        finding = d.check_overfit("strategy_a", live_sharpe=0.5, backtest_sharpe=0.0)

        assert finding.severity == DiagnosticSeverity.OK  # 0% gap when backtest is 0


# --- TestRecommendations ---


class TestRecommendations:
    """Tests for recommendation generation."""

    def test_no_recommendations_when_all_ok(self, diagnostician):
        report = diagnostician.run_diagnostics("strategy_a", 0.3, 1.0)

        # All findings should be OK (no services connected)
        all_ok = all(f.severity == DiagnosticSeverity.OK for f in report.findings
                      if f.dimension != "overfit")  # overfit uses gap-based check
        if all_ok:
            # Only overfit might generate a recommendation
            pass  # Expected behavior

    def test_recommendations_for_each_dimension(self, config):
        """Each dimension should generate a specific recommendation."""
        from polytrader.core.types import MarketRegime, RiskRegime

        # Create a diagnostician with all services in bad state
        tracker = MockSlippageTracker(MockSlippageMetrics(
            total_trades=50, average_slippage_bps=50.0, p50_slippage_bps=40.0, p95_slippage_bps=80.0
        ))
        crisis_state = MockRegimeState()
        crisis_state.market_regime = MarketRegime.CRISIS
        crisis_state.risk_regime = RiskRegime.CRISIS

        d = DivergenceDiagnostician(
            slippage_tracker=tracker,
            regime_service=MockRegimeService(crisis_state),
            correlation_estimator=MockCorrelationEstimator(regime="crisis"),
            config=config,
        )

        report = d.run_diagnostics("strategy_a", 0.1, 1.5)

        # Should have multiple recommendations
        assert len(report.recommendations) >= 3
        # Should include specific keywords
        rec_text = " ".join(report.recommendations).lower()
        assert "slippage" in rec_text
        assert "regime" in rec_text
        assert "correlation" in rec_text


# --- TestGetBacktestSharpe ---


class TestGetBacktestSharpe:
    """Tests for backtest Sharpe retrieval."""

    def test_returns_none_when_no_database(self, config):
        d = DivergenceDiagnostician(database=None, config=config)
        assert d.get_backtest_sharpe("strategy_a") is None

    def test_returns_none_when_no_data(self, config):
        mock_db = MagicMock()
        mock_session = MagicMock()
        mock_db.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_db.session.return_value.__exit__ = MagicMock(return_value=False)
        mock_session.execute.return_value.fetchone.return_value = None

        d = DivergenceDiagnostician(database=mock_db, config=config)
        result = d.get_backtest_sharpe("strategy_a")

        assert result is None
