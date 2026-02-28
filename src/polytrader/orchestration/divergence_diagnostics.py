"""
Divergence diagnostics for live vs. backtest performance.

When live Sharpe diverges from backtest by >30%, this module runs
structured diagnostics across five dimensions to identify root causes:

1. Slippage — is execution worse than modeled?
2. Factor IC decay — have predictive factors lost power?
3. Correlation shift — has the correlation regime shifted?
4. Market regime change — has the market regime changed?
5. Strategy overfit — was the strategy overfit to historical data?

Each dimension checker is independent and can be tested separately.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class DiagnosticSeverity(str, Enum):
    """Severity of a diagnostic finding."""

    OK = "ok"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass
class DiagnosticFinding:
    """A single diagnostic finding."""

    dimension: str
    """Which dimension was checked."""

    severity: DiagnosticSeverity
    """Finding severity."""

    description: str
    """Human-readable description."""

    metric_name: str
    """Name of the metric checked."""

    expected_value: Optional[float] = None
    actual_value: Optional[float] = None
    deviation_pct: Optional[float] = None
    details: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class DivergenceReport:
    """Complete divergence diagnostic report."""

    strategy_name: str
    agent_name: Optional[str] = None
    live_sharpe: float = 0.0
    backtest_sharpe: float = 0.0
    divergence_pct: float = 0.0
    findings: list[DiagnosticFinding] = field(default_factory=list)
    primary_cause: Optional[str] = None
    recommendations: list[str] = field(default_factory=list)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def has_critical_findings(self) -> bool:
        return any(f.severity == DiagnosticSeverity.CRITICAL for f in self.findings)

    @property
    def finding_summary(self) -> dict[str, str]:
        return {f.dimension: f.severity.value for f in self.findings}


@dataclass
class DiagnosticConfig:
    """Configuration for divergence diagnostics."""

    divergence_threshold_pct: float = 30.0
    slippage_threshold_bps: float = 20.0
    ic_decay_threshold: float = 0.03
    correlation_shift_threshold: float = 0.3
    min_trades_for_diagnostic: int = 20
    lookback_days: int = 30
    cooldown_hours: float = 6.0


class DivergenceDiagnostician:
    """
    Diagnoses why live performance diverges from backtest expectations.

    All service dependencies are optional — the diagnostician
    skips checks for unavailable services.
    """

    def __init__(
        self,
        database=None,
        slippage_tracker=None,
        regime_service=None,
        correlation_estimator=None,
        config: Optional[DiagnosticConfig] = None,
    ):
        self.database = database
        self.slippage_tracker = slippage_tracker
        self.regime_service = regime_service
        self.correlation_estimator = correlation_estimator
        self.config = config or DiagnosticConfig()
        self._last_diagnostic: dict[str, datetime] = {}

    def should_run_diagnostics(
        self,
        strategy_name: str,
        live_sharpe: float,
        backtest_sharpe: float,
    ) -> bool:
        """Check if diagnostics should run for a strategy."""
        if backtest_sharpe == 0:
            return False

        divergence_pct = abs(backtest_sharpe - live_sharpe) / abs(backtest_sharpe) * 100

        if divergence_pct < self.config.divergence_threshold_pct:
            return False

        last_run = self._last_diagnostic.get(strategy_name)
        if last_run:
            cooldown = timedelta(hours=self.config.cooldown_hours)
            if datetime.now(timezone.utc) - last_run < cooldown:
                return False

        return True

    def run_diagnostics(
        self,
        strategy_name: str,
        live_sharpe: float,
        backtest_sharpe: float,
        agent_name: Optional[str] = None,
    ) -> DivergenceReport:
        """Run full divergence diagnostics across all five dimensions."""
        divergence_pct = (
            abs(backtest_sharpe - live_sharpe) / abs(backtest_sharpe) * 100
            if backtest_sharpe != 0
            else 0.0
        )

        report = DivergenceReport(
            strategy_name=strategy_name,
            agent_name=agent_name,
            live_sharpe=live_sharpe,
            backtest_sharpe=backtest_sharpe,
            divergence_pct=divergence_pct,
        )

        logger.info(
            "divergence_diagnostic_started",
            strategy=strategy_name,
            live_sharpe=round(live_sharpe, 3),
            backtest_sharpe=round(backtest_sharpe, 3),
            divergence_pct=round(divergence_pct, 1),
        )

        report.findings.append(self.check_slippage(strategy_name))
        report.findings.append(self.check_ic_decay(strategy_name))
        report.findings.append(self.check_correlation_shift(strategy_name))
        report.findings.append(self.check_regime_change(strategy_name))
        report.findings.append(
            self.check_overfit(strategy_name, live_sharpe, backtest_sharpe, agent_name)
        )

        # Determine primary cause
        critical = [f for f in report.findings if f.severity == DiagnosticSeverity.CRITICAL]
        warnings = [f for f in report.findings if f.severity == DiagnosticSeverity.WARNING]

        if critical:
            report.primary_cause = max(
                critical, key=lambda f: abs(f.deviation_pct or 0)
            ).dimension
        elif warnings:
            report.primary_cause = max(
                warnings, key=lambda f: abs(f.deviation_pct or 0)
            ).dimension

        report.recommendations = self._generate_recommendations(report)
        self._last_diagnostic[strategy_name] = datetime.now(timezone.utc)

        logger.info(
            "divergence_diagnostic_completed",
            strategy=strategy_name,
            primary_cause=report.primary_cause,
            critical_count=len(critical),
            warning_count=len(warnings),
            recommendations=report.recommendations,
        )

        return report

    def check_slippage(self, strategy_name: str) -> DiagnosticFinding:
        """Check if slippage is higher than modeled."""
        if self.slippage_tracker is None:
            return DiagnosticFinding(
                dimension="slippage",
                severity=DiagnosticSeverity.OK,
                description="Slippage tracker not available, skipping check.",
                metric_name="avg_slippage_bps",
            )

        try:
            metrics = self.slippage_tracker.calculate_metrics(
                since=datetime.now(timezone.utc) - timedelta(days=self.config.lookback_days)
            )

            if metrics.total_trades < self.config.min_trades_for_diagnostic:
                return DiagnosticFinding(
                    dimension="slippage",
                    severity=DiagnosticSeverity.OK,
                    description=f"Insufficient trades ({metrics.total_trades}) for slippage analysis.",
                    metric_name="avg_slippage_bps",
                    actual_value=metrics.average_slippage_bps,
                )

            deviation_pct = (
                (metrics.average_slippage_bps - self.config.slippage_threshold_bps)
                / self.config.slippage_threshold_bps
                * 100
                if self.config.slippage_threshold_bps > 0
                else 0.0
            )

            if metrics.average_slippage_bps > self.config.slippage_threshold_bps * 2:
                severity = DiagnosticSeverity.CRITICAL
            elif metrics.average_slippage_bps > self.config.slippage_threshold_bps:
                severity = DiagnosticSeverity.WARNING
            else:
                severity = DiagnosticSeverity.OK

            return DiagnosticFinding(
                dimension="slippage",
                severity=severity,
                description=(
                    f"Avg slippage {metrics.average_slippage_bps:.1f} bps "
                    f"(threshold: {self.config.slippage_threshold_bps:.1f} bps). "
                    f"P95: {metrics.p95_slippage_bps:.1f} bps over {metrics.total_trades} trades."
                ),
                metric_name="avg_slippage_bps",
                expected_value=self.config.slippage_threshold_bps,
                actual_value=metrics.average_slippage_bps,
                deviation_pct=deviation_pct,
                details={
                    "p50_bps": metrics.p50_slippage_bps,
                    "p95_bps": metrics.p95_slippage_bps,
                    "total_trades": metrics.total_trades,
                },
            )

        except Exception as e:
            logger.error("slippage_check_failed", error=str(e), strategy=strategy_name)
            return DiagnosticFinding(
                dimension="slippage",
                severity=DiagnosticSeverity.OK,
                description=f"Slippage check failed: {e}",
                metric_name="avg_slippage_bps",
            )

    def check_ic_decay(self, strategy_name: str) -> DiagnosticFinding:
        """Check if factor IC has decayed."""
        if self.database is None:
            return DiagnosticFinding(
                dimension="ic_decay",
                severity=DiagnosticSeverity.OK,
                description="Database not available, skipping IC decay check.",
                metric_name="ic",
            )

        try:
            from sqlalchemy import text

            with self.database.session() as session:
                result = session.execute(
                    text("""
                        SELECT ic, ic_pvalue, num_signals, analysis_timestamp, status
                        FROM strategy_ic_metrics
                        WHERE strategy_name = :strategy_name
                        ORDER BY analysis_timestamp DESC
                        LIMIT 5
                    """),
                    {"strategy_name": strategy_name},
                )
                rows = result.fetchall()

            if not rows:
                return DiagnosticFinding(
                    dimension="ic_decay",
                    severity=DiagnosticSeverity.OK,
                    description="No IC metrics available for this strategy.",
                    metric_name="ic",
                )

            latest_ic = float(rows[0][0]) if rows[0][0] is not None else 0.0
            latest_status = rows[0][4] or "UNKNOWN"

            # Calculate IC trend
            ic_values = [float(r[0]) for r in rows if r[0] is not None]
            ic_trend = ic_values[0] - ic_values[-1] if len(ic_values) >= 2 else 0.0

            if latest_ic < self.config.ic_decay_threshold:
                severity = DiagnosticSeverity.CRITICAL
            elif latest_status in ("WEAK", "NEGATIVE"):
                severity = DiagnosticSeverity.WARNING
            else:
                severity = DiagnosticSeverity.OK

            return DiagnosticFinding(
                dimension="ic_decay",
                severity=severity,
                description=(
                    f"IC = {latest_ic:.4f} (status: {latest_status}). "
                    f"Trend over last {len(ic_values)} readings: "
                    f"{'declining' if ic_trend < 0 else 'stable/improving'} "
                    f"(delta: {ic_trend:+.4f})."
                ),
                metric_name="ic",
                expected_value=0.10,
                actual_value=latest_ic,
                deviation_pct=((latest_ic - 0.10) / 0.10 * 100) if 0.10 > 0 else 0.0,
                details={
                    "ic_values": ic_values,
                    "ic_trend": ic_trend,
                    "latest_status": latest_status,
                    "latest_p_value": float(rows[0][1]) if rows[0][1] is not None else None,
                    "num_signals": rows[0][2],
                },
            )

        except Exception as e:
            logger.error("ic_decay_check_failed", error=str(e), strategy=strategy_name)
            return DiagnosticFinding(
                dimension="ic_decay",
                severity=DiagnosticSeverity.OK,
                description=f"IC decay check failed: {e}",
                metric_name="ic",
            )

    def check_correlation_shift(self, strategy_name: str) -> DiagnosticFinding:
        """Check if the correlation regime has shifted."""
        if self.correlation_estimator is None:
            return DiagnosticFinding(
                dimension="correlation_shift",
                severity=DiagnosticSeverity.OK,
                description="Correlation estimator not available, skipping check.",
                metric_name="correlation_regime",
            )

        try:
            current_regime = getattr(self.correlation_estimator, "_regime", "calm")

            if current_regime == "crisis":
                severity = DiagnosticSeverity.CRITICAL
            elif current_regime == "volatile":
                severity = DiagnosticSeverity.WARNING
            else:
                severity = DiagnosticSeverity.OK

            return DiagnosticFinding(
                dimension="correlation_shift",
                severity=severity,
                description=(
                    f"Correlation regime: {current_regime}. "
                    + (
                        "Correlations elevated - portfolio diversification reduced."
                        if current_regime != "calm"
                        else "Correlations normal."
                    )
                ),
                metric_name="correlation_regime",
                deviation_pct=(
                    100.0 if current_regime == "crisis"
                    else 50.0 if current_regime == "volatile"
                    else 0.0
                ),
                details={"regime": current_regime},
            )

        except Exception as e:
            logger.error("correlation_check_failed", error=str(e), strategy=strategy_name)
            return DiagnosticFinding(
                dimension="correlation_shift",
                severity=DiagnosticSeverity.OK,
                description=f"Correlation check failed: {e}",
                metric_name="correlation_regime",
            )

    def check_regime_change(self, strategy_name: str) -> DiagnosticFinding:
        """Check if the market regime has changed significantly."""
        if self.regime_service is None:
            return DiagnosticFinding(
                dimension="regime_change",
                severity=DiagnosticSeverity.OK,
                description="Regime service not available, skipping check.",
                metric_name="market_regime",
            )

        try:
            current_state = self.regime_service.get_current_state()

            if current_state is None:
                return DiagnosticFinding(
                    dimension="regime_change",
                    severity=DiagnosticSeverity.OK,
                    description="No regime state available.",
                    metric_name="market_regime",
                )

            regime = current_state.market_regime
            risk_regime = current_state.risk_regime

            from polytrader.core.types import MarketRegime, RiskRegime

            crisis_regimes = {MarketRegime.CRISIS, MarketRegime.STRESS}
            volatile_regimes = {
                MarketRegime.VOLATILE,
                MarketRegime.HIGH_VOLATILITY,
                MarketRegime.TRENDING_VOLATILE,
            }

            if regime in crisis_regimes:
                severity = DiagnosticSeverity.CRITICAL
            elif regime in volatile_regimes:
                severity = DiagnosticSeverity.WARNING
            else:
                severity = DiagnosticSeverity.OK

            return DiagnosticFinding(
                dimension="regime_change",
                severity=severity,
                description=(
                    f"Market regime: {regime.value}, Risk regime: {risk_regime.value}. "
                    f"Volatility: {current_state.volatility:.3f}, "
                    f"Confidence: {current_state.confidence:.2f}."
                ),
                metric_name="market_regime",
                deviation_pct=(
                    100.0 if regime in crisis_regimes
                    else 50.0 if regime in volatile_regimes
                    else 0.0
                ),
                details={
                    "market_regime": regime.value,
                    "risk_regime": risk_regime.value,
                    "volatility": current_state.volatility,
                    "confidence": current_state.confidence,
                    "trend_strength": current_state.trend_strength,
                },
            )

        except Exception as e:
            logger.error("regime_check_failed", error=str(e), strategy=strategy_name)
            return DiagnosticFinding(
                dimension="regime_change",
                severity=DiagnosticSeverity.OK,
                description=f"Regime check failed: {e}",
                metric_name="market_regime",
            )

    def check_overfit(
        self,
        strategy_name: str,
        live_sharpe: float,
        backtest_sharpe: float,
        agent_name: Optional[str] = None,
    ) -> DiagnosticFinding:
        """Check if strategy is likely overfit to historical data."""
        sharpe_gap = backtest_sharpe - live_sharpe
        sharpe_gap_pct = (sharpe_gap / abs(backtest_sharpe) * 100) if backtest_sharpe != 0 else 0.0

        details: dict[str, Any] = {
            "sharpe_gap": sharpe_gap,
            "sharpe_gap_pct": sharpe_gap_pct,
        }

        # Try to get overfitting score from backtest results
        overfitting_score = None
        if self.database:
            try:
                from sqlalchemy import text

                with self.database.session() as session:
                    result = session.execute(
                        text("""
                            SELECT overfitting_score, train_sharpe, test_sharpe,
                                   total_trades, sharpe_ci_lower, sharpe_ci_upper
                            FROM backtest_results
                            WHERE strategy_name = :strategy_name
                            ORDER BY created_at DESC
                            LIMIT 1
                        """),
                        {"strategy_name": strategy_name},
                    )
                    row = result.fetchone()

                if row:
                    overfitting_score = float(row[0]) if row[0] is not None else None
                    details["backtest_overfitting_score"] = overfitting_score
                    details["backtest_train_sharpe"] = float(row[1]) if row[1] is not None else None
                    details["backtest_test_sharpe"] = float(row[2]) if row[2] is not None else None
                    details["backtest_total_trades"] = row[3]

                    ci_lower = float(row[4]) if row[4] is not None else None
                    ci_upper = float(row[5]) if row[5] is not None else None
                    if ci_lower is not None:
                        details["sharpe_ci_lower"] = ci_lower
                        details["sharpe_ci_upper"] = ci_upper
                        details["live_within_ci"] = ci_lower <= live_sharpe <= (ci_upper or float("inf"))

            except Exception as e:
                logger.error("overfit_check_db_failed", error=str(e))

        # Determine severity based on multiple overfit signals
        overfit_signals = 0

        if sharpe_gap_pct > 50:
            overfit_signals += 2
        elif sharpe_gap_pct > 30:
            overfit_signals += 1

        if overfitting_score is not None and overfitting_score > 1.5:
            overfit_signals += 2
        elif overfitting_score is not None and overfitting_score > 1.0:
            overfit_signals += 1

        if details.get("live_within_ci") is False:
            overfit_signals += 1

        if overfit_signals >= 3:
            severity = DiagnosticSeverity.CRITICAL
        elif overfit_signals >= 1:
            severity = DiagnosticSeverity.WARNING
        else:
            severity = DiagnosticSeverity.OK

        return DiagnosticFinding(
            dimension="overfit",
            severity=severity,
            description=(
                f"Sharpe gap: backtest {backtest_sharpe:.2f} vs live {live_sharpe:.2f} "
                f"(gap: {sharpe_gap_pct:.1f}%). "
                f"Overfitting score: {overfitting_score if overfitting_score is not None else 'N/A'}."
            ),
            metric_name="sharpe_gap_pct",
            expected_value=backtest_sharpe,
            actual_value=live_sharpe,
            deviation_pct=sharpe_gap_pct,
            details=details,
        )

    def get_backtest_sharpe(
        self,
        strategy_name: str,
        agent_name: Optional[str] = None,
    ) -> Optional[float]:
        """Retrieve baseline backtest Sharpe from database."""
        if self.database is None:
            return None

        try:
            from sqlalchemy import text

            with self.database.session() as session:
                result = session.execute(
                    text("""
                        SELECT sharpe_ratio
                        FROM backtest_results
                        WHERE strategy_name = :strategy_name
                        ORDER BY created_at DESC
                        LIMIT 1
                    """),
                    {"strategy_name": strategy_name},
                )
                row = result.fetchone()
                if row and row[0] is not None:
                    return float(row[0])

        except Exception as e:
            logger.warning("backtest_sharpe_query_failed", error=str(e))

        # Fallback to deployment state
        if agent_name:
            try:
                from polytrader.agents.state_manager import get_state_manager

                state_manager = get_state_manager()
                deployment_state = state_manager.load_deployment_state(agent_name)
                if deployment_state:
                    backtest_sharpe = deployment_state.get("backtest_sharpe_ratio")
                    if backtest_sharpe is not None:
                        return float(backtest_sharpe)
            except Exception as e:
                logger.warning("deployment_state_sharpe_query_failed", error=str(e))

        return None

    def _generate_recommendations(self, report: DivergenceReport) -> list[str]:
        """Generate actionable recommendations from findings."""
        recommendations = []

        for finding in report.findings:
            if finding.severity == DiagnosticSeverity.OK:
                continue

            if finding.dimension == "slippage":
                recommendations.append(
                    "Consider reducing position sizes or adjusting order routing "
                    "to reduce slippage impact."
                )
            elif finding.dimension == "ic_decay":
                recommendations.append(
                    "Factor IC has degraded. Consider re-running factor discovery "
                    "or re-optimizing strategy parameters with recent data."
                )
            elif finding.dimension == "correlation_shift":
                recommendations.append(
                    "Correlation regime has shifted. Portfolio diversification benefit "
                    "may be reduced. Consider position size reduction."
                )
            elif finding.dimension == "regime_change":
                recommendations.append(
                    "Market regime has changed. Strategy may be regime-specific. "
                    "Consider enabling regime-adaptive position sizing."
                )
            elif finding.dimension == "overfit":
                recommendations.append(
                    "Strategy shows signs of overfitting. Consider running holdout "
                    "validation, increasing minimum trade count, or simplifying parameters."
                )

        return recommendations
