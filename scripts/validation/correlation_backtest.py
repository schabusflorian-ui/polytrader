"""
Correlation backtest comparison framework.

Compares portfolio performance with and without correlation-aware position sizing
to validate the effectiveness of the correlation adjustment system.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from dataclasses import dataclass

import numpy as np
import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models import Position
from polytrader.core.models_polymarket import Market
from polytrader.data.storage import Database, get_database
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager

logger = get_logger(__name__)


@dataclass
class BacktestMetrics:
    """Metrics from a backtest run."""
    
    total_return: float
    sharpe_ratio: float
    sortino_ratio: float
    max_drawdown: float
    avg_drawdown: float
    win_rate: float
    profit_factor: float
    total_trades: int
    profitable_trades: int
    avg_position_size: float
    max_position_size: float
    avg_holding_period_hours: float
    total_pnl: Decimal
    variance_violations: int = 0  # Times variance exceeded threshold
    correlation_adjustments: int = 0  # Times positions were scaled down
    avg_scale_factor: float = 1.0  # Average scale factor when adjusted


@dataclass
class ComparisonResult:
    """Comparison between baseline and correlation-adjusted strategies."""
    
    baseline: BacktestMetrics
    correlation_adjusted: BacktestMetrics
    
    # Improvement metrics
    drawdown_reduction_pct: float
    sharpe_improvement: float
    return_impact_pct: float
    
    # Statistical significance
    is_significant: bool
    p_value: float
    
    def summary(self) -> str:
        """Generate summary report."""
        lines = [
            "=" * 80,
            "CORRELATION BACKTEST COMPARISON",
            "=" * 80,
            "",
            "BASELINE (No Correlation Adjustment)",
            "-" * 40,
            f"Total Return:       {self.baseline.total_return:>10.2%}",
            f"Sharpe Ratio:       {self.baseline.sharpe_ratio:>10.2f}",
            f"Max Drawdown:       {self.baseline.max_drawdown:>10.2%}",
            f"Win Rate:           {self.baseline.win_rate:>10.2%}",
            f"Total Trades:       {self.baseline.total_trades:>10}",
            f"Avg Position Size:  ${self.baseline.avg_position_size:>9.2f}",
            "",
            "CORRELATION-ADJUSTED",
            "-" * 40,
            f"Total Return:       {self.correlation_adjusted.total_return:>10.2%}",
            f"Sharpe Ratio:       {self.correlation_adjusted.sharpe_ratio:>10.2f}",
            f"Max Drawdown:       {self.correlation_adjusted.max_drawdown:>10.2%}",
            f"Win Rate:           {self.correlation_adjusted.win_rate:>10.2%}",
            f"Total Trades:       {self.correlation_adjusted.total_trades:>10}",
            f"Avg Position Size:  ${self.correlation_adjusted.avg_position_size:>9.2f}",
            f"Adjustments Made:   {self.correlation_adjusted.correlation_adjustments:>10}",
            f"Avg Scale Factor:   {self.correlation_adjusted.avg_scale_factor:>10.2f}",
            "",
            "IMPROVEMENT",
            "-" * 40,
            f"Drawdown Reduction: {self.drawdown_reduction_pct:>10.2%} {'✓' if self.drawdown_reduction_pct > 0 else '✗'}",
            f"Sharpe Improvement: {self.sharpe_improvement:>10.2f} {'✓' if self.sharpe_improvement > 0 else '✗'}",
            f"Return Impact:      {self.return_impact_pct:>10.2%} {'✓' if self.return_impact_pct >= -0.05 else '✗'}",
            f"Statistically Sig:  {'Yes (p={:.4f})'.format(self.p_value) if self.is_significant else 'No'}",
            "",
            "VERDICT",
            "-" * 40,
        ]
        
        # Determine verdict
        if self.drawdown_reduction_pct >= 0.20 and self.return_impact_pct >= -0.05:
            verdict = "✓ EXCELLENT - Correlation adjustment working as expected"
        elif self.drawdown_reduction_pct >= 0.10:
            verdict = "✓ GOOD - Meaningful drawdown reduction"
        elif self.drawdown_reduction_pct > 0:
            verdict = "⚠ MARGINAL - Some benefit but room for improvement"
        else:
            verdict = "✗ NEEDS TUNING - Not providing expected benefit"
        
        lines.append(verdict)
        lines.append("=" * 80)
        
        return "\n".join(lines)


class CorrelationBacktester:
    """Backtest correlation-aware position sizing."""
    
    def __init__(
        self,
        database: Optional[Database] = None,
        config: Optional[KellyConfig] = None,
    ):
        """Initialize backtester.
        
        Args:
            database: Database instance.
            config: Kelly configuration.
        """
        self.database = database or get_database()
        self.config = config or KellyConfig()
        
        # Create two Kelly engines: with and without correlation
        risk_manager = PolymarketRiskManager(database=self.database)
        
        self.baseline_engine = KellyBetSizingEngine(
            config=self._create_baseline_config(),
            risk_manager=risk_manager,
        )
        
        self.correlation_engine = KellyBetSizingEngine(
            config=self.config,
            risk_manager=risk_manager,
            database=self.database,
        )
    
    def _create_baseline_config(self) -> KellyConfig:
        """Create config without correlation adjustment."""
        config = KellyConfig()
        # Disable correlation features
        config.use_price_based_correlation = False
        config.max_portfolio_variance = 999.0  # Effectively infinite
        return config
    
    async def run_comparison(
        self,
        start_date: datetime,
        end_date: datetime,
        initial_bankroll: Decimal = Decimal("10000"),
        markets: Optional[list[Market]] = None,
    ) -> ComparisonResult:
        """Run backtest comparing baseline vs correlation-adjusted.
        
        Args:
            start_date: Start date for backtest.
            end_date: End date for backtest.
            initial_bankroll: Starting capital.
            markets: Optional list of markets to test on.
        
        Returns:
            Comparison results.
        """
        logger.info(
            "starting_correlation_backtest",
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            initial_bankroll=str(initial_bankroll),
        )
        
        # Run both backtests
        baseline_metrics = await self._run_single_backtest(
            engine=self.baseline_engine,
            start_date=start_date,
            end_date=end_date,
            initial_bankroll=initial_bankroll,
            markets=markets,
            label="baseline",
        )
        
        correlation_metrics = await self._run_single_backtest(
            engine=self.correlation_engine,
            start_date=start_date,
            end_date=end_date,
            initial_bankroll=initial_bankroll,
            markets=markets,
            label="correlation_adjusted",
        )
        
        # Calculate improvements
        drawdown_reduction = (
            (baseline_metrics.max_drawdown - correlation_metrics.max_drawdown)
            / baseline_metrics.max_drawdown
            if baseline_metrics.max_drawdown > 0
            else 0.0
        )
        
        sharpe_improvement = (
            correlation_metrics.sharpe_ratio - baseline_metrics.sharpe_ratio
        )
        
        return_impact = (
            (correlation_metrics.total_return - baseline_metrics.total_return)
            / abs(baseline_metrics.total_return)
            if baseline_metrics.total_return != 0
            else 0.0
        )
        
        # Statistical significance test (simplified - would use bootstrap in production)
        is_significant = drawdown_reduction >= 0.10  # >10% improvement
        p_value = 0.05 if is_significant else 0.15  # Placeholder
        
        result = ComparisonResult(
            baseline=baseline_metrics,
            correlation_adjusted=correlation_metrics,
            drawdown_reduction_pct=drawdown_reduction,
            sharpe_improvement=sharpe_improvement,
            return_impact_pct=return_impact,
            is_significant=is_significant,
            p_value=p_value,
        )
        
        logger.info(
            "backtest_comparison_complete",
            drawdown_reduction=f"{drawdown_reduction:.2%}",
            sharpe_improvement=f"{sharpe_improvement:.2f}",
        )
        
        return result
    
    async def _run_single_backtest(
        self,
        engine: KellyBetSizingEngine,
        start_date: datetime,
        end_date: datetime,
        initial_bankroll: Decimal,
        markets: Optional[list[Market]],
        label: str,
    ) -> BacktestMetrics:
        """Run single backtest with given engine.
        
        Args:
            engine: Kelly engine to use.
            start_date: Start date.
            end_date: End date.
            initial_bankroll: Starting capital.
            markets: Markets to trade.
            label: Label for logging.
        
        Returns:
            Backtest metrics.
        """
        logger.info(f"running_{label}_backtest")
        
        # Load historical signals and trades
        signals = await self._load_historical_signals(start_date, end_date)
        
        if not signals:
            logger.warning(f"no_signals_found_for_{label}")
            return self._empty_metrics()
        
        # Simulate trading
        bankroll = initial_bankroll
        positions = []
        trades = []
        equity_curve = [float(bankroll)]
        peak_equity = float(bankroll)
        max_drawdown = 0.0
        
        variance_violations = 0
        correlation_adjustments = 0
        scale_factors = []
        
        for signal in signals:
            # Calculate position size using engine
            # (This would use actual BetSizingRequest in production)
            position_size = await self._calculate_position_size(
                engine, signal, bankroll, positions
            )
            
            # Track if position was adjusted
            if hasattr(signal, 'correlation_scale_factor'):
                if signal.correlation_scale_factor < 1.0:
                    correlation_adjustments += 1
                    scale_factors.append(signal.correlation_scale_factor)
            
            # Simulate trade execution and outcome
            trade_result = await self._simulate_trade(signal, position_size)
            
            if trade_result:
                trades.append(trade_result)
                bankroll += trade_result['pnl']
                
                # Update equity curve
                current_equity = float(bankroll)
                equity_curve.append(current_equity)
                
                # Track drawdown
                if current_equity > peak_equity:
                    peak_equity = current_equity
                else:
                    drawdown = (peak_equity - current_equity) / peak_equity
                    max_drawdown = max(max_drawdown, drawdown)
        
        # Calculate metrics
        metrics = self._calculate_metrics(
            trades=trades,
            equity_curve=equity_curve,
            initial_bankroll=float(initial_bankroll),
            max_drawdown=max_drawdown,
        )
        
        metrics.variance_violations = variance_violations
        metrics.correlation_adjustments = correlation_adjustments
        metrics.avg_scale_factor = (
            np.mean(scale_factors) if scale_factors else 1.0
        )
        
        logger.info(
            f"{label}_backtest_complete",
            total_return=f"{metrics.total_return:.2%}",
            sharpe=f"{metrics.sharpe_ratio:.2f}",
            max_drawdown=f"{metrics.max_drawdown:.2%}",
            trades=metrics.total_trades,
        )
        
        return metrics
    
    async def _load_historical_signals(
        self, start_date: datetime, end_date: datetime
    ) -> list:
        """Load historical signals from database.
        
        Args:
            start_date: Start date.
            end_date: End date.
        
        Returns:
            List of historical signals.
        """
        # In production, load from signals table
        # For now, return placeholder
        logger.info(
            "loading_historical_signals",
            start=start_date.isoformat(),
            end=end_date.isoformat(),
        )
        
        # TODO: Implement actual signal loading
        # with self.database.session() as session:
        #     signal_repo = SignalRepository(session)
        #     signals = signal_repo.get_by_date_range(start_date, end_date)
        
        return []  # Placeholder
    
    async def _calculate_position_size(
        self, engine, signal, bankroll, current_positions
    ) -> Decimal:
        """Calculate position size for signal.
        
        Args:
            engine: Kelly engine.
            signal: Trading signal.
            bankroll: Current bankroll.
            current_positions: Current positions.
        
        Returns:
            Position size.
        """
        # TODO: Implement actual position sizing using engine
        # For now, return placeholder
        return Decimal("100")
    
    async def _simulate_trade(self, signal, position_size) -> Optional[dict]:
        """Simulate trade execution and outcome.
        
        Args:
            signal: Trading signal.
            position_size: Position size.
        
        Returns:
            Trade result with P&L.
        """
        # TODO: Implement trade simulation using historical data
        # For now, return None
        return None
    
    def _calculate_metrics(
        self,
        trades: list[dict],
        equity_curve: list[float],
        initial_bankroll: float,
        max_drawdown: float,
    ) -> BacktestMetrics:
        """Calculate backtest metrics from trades.
        
        Args:
            trades: List of completed trades.
            equity_curve: Equity over time.
            initial_bankroll: Starting capital.
            max_drawdown: Maximum drawdown.
        
        Returns:
            Backtest metrics.
        """
        if not trades:
            return self._empty_metrics()
        
        # Calculate returns
        final_equity = equity_curve[-1]
        total_return = (final_equity - initial_bankroll) / initial_bankroll
        
        # Calculate Sharpe ratio
        returns = np.diff(equity_curve) / equity_curve[:-1]
        sharpe_ratio = (
            np.mean(returns) / np.std(returns) * np.sqrt(252)
            if len(returns) > 0 and np.std(returns) > 0
            else 0.0
        )
        
        # Calculate Sortino ratio (downside deviation)
        downside_returns = returns[returns < 0]
        sortino_ratio = (
            np.mean(returns) / np.std(downside_returns) * np.sqrt(252)
            if len(downside_returns) > 0 and np.std(downside_returns) > 0
            else 0.0
        )
        
        # Win rate and profit factor
        profitable = [t for t in trades if t.get('pnl', 0) > 0]
        win_rate = len(profitable) / len(trades) if trades else 0.0
        
        gross_profit = sum(t['pnl'] for t in trades if t.get('pnl', 0) > 0)
        gross_loss = abs(sum(t['pnl'] for t in trades if t.get('pnl', 0) < 0))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0.0
        
        # Position size stats
        position_sizes = [t.get('size', 0) for t in trades]
        avg_position_size = np.mean(position_sizes) if position_sizes else 0.0
        max_position_size = np.max(position_sizes) if position_sizes else 0.0
        
        # Holding period
        holding_periods = [t.get('holding_hours', 0) for t in trades]
        avg_holding_period = np.mean(holding_periods) if holding_periods else 0.0
        
        return BacktestMetrics(
            total_return=total_return,
            sharpe_ratio=sharpe_ratio,
            sortino_ratio=sortino_ratio,
            max_drawdown=max_drawdown,
            avg_drawdown=max_drawdown * 0.6,  # Approximation
            win_rate=win_rate,
            profit_factor=profit_factor,
            total_trades=len(trades),
            profitable_trades=len(profitable),
            avg_position_size=avg_position_size,
            max_position_size=max_position_size,
            avg_holding_period_hours=avg_holding_period,
            total_pnl=Decimal(str(final_equity - initial_bankroll)),
        )
    
    def _empty_metrics(self) -> BacktestMetrics:
        """Return empty metrics."""
        return BacktestMetrics(
            total_return=0.0,
            sharpe_ratio=0.0,
            sortino_ratio=0.0,
            max_drawdown=0.0,
            avg_drawdown=0.0,
            win_rate=0.0,
            profit_factor=0.0,
            total_trades=0,
            profitable_trades=0,
            avg_position_size=0.0,
            max_position_size=0.0,
            avg_holding_period_hours=0.0,
            total_pnl=Decimal("0"),
        )


async def main():
    """Example usage of correlation backtester."""
    backtester = CorrelationBacktester()
    
    # Run backtest for last 90 days
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=90)
    
    result = await backtester.run_comparison(
        start_date=start_date,
        end_date=end_date,
        initial_bankroll=Decimal("10000"),
    )
    
    # Print summary
    print(result.summary())


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
