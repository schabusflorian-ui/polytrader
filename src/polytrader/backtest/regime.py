"""
Regime analysis for backtesting.

Segments and analyzes strategy performance across different market conditions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Optional

from polytrader.backtest.results import BacktestResult, TradeRecord
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.market_conditions import MarketConditions, MarketRegime

logger = get_logger(__name__)


@dataclass
class RegimePerformance:
    """Performance metrics for a specific market regime."""

    regime: MarketRegime
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_pnl: Decimal
    average_pnl: Decimal
    sharpe_ratio: float
    max_drawdown: Decimal
    profit_factor: float


@dataclass
class RegimeAnalysisResult:
    """Results from regime analysis."""

    regime_performance: dict[MarketRegime, RegimePerformance] = field(default_factory=dict)
    best_regime: Optional[MarketRegime] = None
    worst_regime: Optional[MarketRegime] = None
    regime_stability: dict[MarketRegime, float] = field(default_factory=dict)
    """Consistency of performance within each regime."""


class RegimeAnalyzer:
    """Analyzes strategy performance across different market regimes."""

    def __init__(self) -> None:
        """Initialize regime analyzer."""
        pass

    def analyze_regimes(
        self,
        backtest_result: BacktestResult,
        regime_timeline: list[tuple[datetime, MarketConditions]],
    ) -> RegimeAnalysisResult:
        """Analyze strategy performance by market regime.

        Args:
            backtest_result: Backtest result to analyze.
            regime_timeline: List of (timestamp, market_conditions) tuples.

        Returns:
            RegimeAnalysisResult with performance by regime.
        """
        logger.info(
            "regime_analysis_started",
            total_trades=backtest_result.total_trades,
            regime_periods=len(regime_timeline),
        )

        # Segment trades by regime
        trades_by_regime: dict[MarketRegime, list[TradeRecord]] = {
            regime: [] for regime in MarketRegime
        }

        for trade in backtest_result.trades:
            regime = self._get_regime_at_time(trade.entry_time, regime_timeline)
            if regime:
                trades_by_regime[regime].append(trade)

        # Calculate performance per regime
        regime_performance = {}
        for regime, trades in trades_by_regime.items():
            if trades:
                perf = self._calculate_regime_performance(regime, trades)
                regime_performance[regime] = perf

        # Find best and worst regimes
        best_regime = None
        worst_regime = None
        best_return = Decimal("-inf")
        worst_return = Decimal("inf")

        for regime, perf in regime_performance.items():
            if perf.total_pnl > best_return:
                best_return = perf.total_pnl
                best_regime = regime
            if perf.total_pnl < worst_return:
                worst_return = perf.total_pnl
                worst_regime = regime

        # Calculate regime stability (consistency of performance)
        regime_stability = {}
        for regime, perf in regime_performance.items():
            if perf.total_trades > 0:
                # Stability = 1 - (std of P&L / mean of P&L)
                pnls = [float(t.pnl) for t in trades_by_regime[regime] if t.exit_time]
                if pnls:
                    import numpy as np

                    mean_pnl = np.mean(pnls)
                    std_pnl = np.std(pnls)
                    if mean_pnl != 0:
                        stability = 1.0 - abs(std_pnl / mean_pnl)
                        stability = max(0.0, min(1.0, stability))  # Clamp to [0, 1]
                    else:
                        stability = 0.0
                    regime_stability[regime] = stability
                else:
                    regime_stability[regime] = 0.0

        logger.info(
            "regime_analysis_completed",
            regimes_analyzed=len(regime_performance),
            best_regime=best_regime.value if best_regime else None,
            worst_regime=worst_regime.value if worst_regime else None,
        )

        return RegimeAnalysisResult(
            regime_performance=regime_performance,
            best_regime=best_regime,
            worst_regime=worst_regime,
            regime_stability=regime_stability,
        )

    def _get_regime_at_time(
        self,
        timestamp: datetime,
        regime_timeline: list[tuple[datetime, MarketConditions]],
    ) -> Optional[MarketRegime]:
        """Get market regime at a specific timestamp.

        Args:
            timestamp: Timestamp to check.
            regime_timeline: List of (timestamp, market_conditions) tuples.

        Returns:
            MarketRegime at timestamp, or None if not found.
        """
        # Find the most recent regime before or at timestamp
        current_regime = None
        for reg_timestamp, conditions in regime_timeline:
            if reg_timestamp <= timestamp:
                current_regime = conditions.market_regime
            else:
                break

        return current_regime

    def _calculate_regime_performance(
        self, regime: MarketRegime, trades: list[TradeRecord]
    ) -> RegimePerformance:
        """Calculate performance metrics for a regime.

        Args:
            regime: Market regime.
            trades: Trades executed in this regime.

        Returns:
            RegimePerformance with metrics.
        """
        winning_trades = [t for t in trades if t.is_winning]
        losing_trades = [t for t in trades if not t.is_winning]

        total_trades = len(trades)
        win_rate = (
            len(winning_trades) / total_trades if total_trades > 0 else 0.0
        )

        total_pnl = sum(t.pnl for t in trades)
        average_pnl = (
            total_pnl / Decimal(str(total_trades)) if total_trades > 0 else Decimal("0")
        )

        # Calculate profit factor
        total_profits = sum(t.pnl for t in winning_trades) if winning_trades else Decimal("0")
        total_losses = abs(
            sum(t.pnl for t in losing_trades) if losing_trades else Decimal("0")
        )
        profit_factor = (
            float(total_profits / total_losses) if total_losses > 0 else 0.0
        )

        # Calculate Sharpe ratio (simplified - would need equity curve segment)
        sharpe_ratio = 0.0  # Placeholder - would calculate from equity curve segment

        # Calculate max drawdown (simplified)
        if trades:
            pnls = [float(t.pnl) for t in trades if t.exit_time]
            if pnls:
                import numpy as np

                cumulative = np.cumsum(pnls)
                running_max = np.maximum.accumulate(cumulative)
                drawdowns = running_max - cumulative
                max_drawdown = Decimal(str(float(np.max(drawdowns)) if len(drawdowns) > 0 else 0.0))
            else:
                max_drawdown = Decimal("0")
        else:
            max_drawdown = Decimal("0")

        return RegimePerformance(
            regime=regime,
            total_trades=total_trades,
            winning_trades=len(winning_trades),
            losing_trades=len(losing_trades),
            win_rate=win_rate,
            total_pnl=total_pnl,
            average_pnl=average_pnl,
            sharpe_ratio=sharpe_ratio,
            max_drawdown=max_drawdown,
            profit_factor=profit_factor,
        )

    def generate_regime_report(self, result: RegimeAnalysisResult) -> str:
        """Generate text report for regime analysis.

        Args:
            result: RegimeAnalysisResult to report on.

        Returns:
            Formatted text report.
        """
        report_lines = []
        report_lines.append("=" * 80)
        report_lines.append("REGIME ANALYSIS REPORT")
        report_lines.append("=" * 80)
        report_lines.append("")

        # Summary
        report_lines.append("SUMMARY")
        report_lines.append("-" * 80)
        if result.best_regime:
            report_lines.append(f"Best Regime: {result.best_regime.value}")
        if result.worst_regime:
            report_lines.append(f"Worst Regime: {result.worst_regime.value}")
        report_lines.append("")

        # Performance by regime
        report_lines.append("PERFORMANCE BY REGIME")
        report_lines.append("-" * 80)
        for regime, perf in result.regime_performance.items():
            report_lines.append(f"{regime.value.upper()}:")
            report_lines.append(f"  Total Trades: {perf.total_trades}")
            report_lines.append(f"  Win Rate: {perf.win_rate:.2%}")
            report_lines.append(f"  Total P&L: ${perf.total_pnl:,.2f}")
            report_lines.append(f"  Average P&L: ${perf.average_pnl:,.2f}")
            report_lines.append(f"  Profit Factor: {perf.profit_factor:.2f}")
            report_lines.append(f"  Max Drawdown: ${perf.max_drawdown:,.2f}")
            if regime in result.regime_stability:
                report_lines.append(f"  Stability: {result.regime_stability[regime]:.2%}")
            report_lines.append("")

        report_lines.append("=" * 80)

        return "\n".join(report_lines)
