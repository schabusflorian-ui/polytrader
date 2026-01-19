"""
Backtest framework to validate correlation-aware position sizing impact.

Compares baseline Kelly sizing vs correlation-adjusted Kelly sizing to measure:
- Max drawdown reduction
- Sharpe ratio impact
- Win rate consistency
- Position sizing variance
- P&L impact of adjustments
"""

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional
import argparse
import json

import numpy as np
import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.backtest.engine import BacktestEngine
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager

logger = get_logger(__name__)


class CorrelationBacktestComparison:
    """Compare baseline vs correlation-adjusted Kelly sizing."""
    
    def __init__(
        self,
        start_date: datetime,
        end_date: datetime,
        initial_bankroll: Decimal = Decimal("10000"),
    ):
        self.start_date = start_date
        self.end_date = end_date
        self.initial_bankroll = initial_bankroll
        self.database = get_database()
        
        # Results storage
        self.baseline_results = None
        self.correlation_results = None
    
    async def run_comparison(self) -> dict:
        """Run both backtests and compare results."""
        
        logger.info(
            "starting_correlation_backtest_comparison",
            start_date=self.start_date.isoformat(),
            end_date=self.end_date.isoformat(),
            initial_bankroll=str(self.initial_bankroll),
        )
        
        # Run baseline (no correlation adjustment)
        logger.info("running_baseline_backtest")
        self.baseline_results = await self._run_backtest(
            use_correlation=False,
            name="Baseline Kelly"
        )
        
        # Run with correlation adjustment
        logger.info("running_correlation_adjusted_backtest")
        self.correlation_results = await self._run_backtest(
            use_correlation=True,
            name="Correlation-Adjusted Kelly"
        )
        
        # Compare results
        comparison = self._compare_results()
        
        # Generate report
        report = self._generate_report(comparison)
        
        logger.info(
            "backtest_comparison_complete",
            baseline_sharpe=comparison['baseline_sharpe'],
            correlation_sharpe=comparison['correlation_sharpe'],
            drawdown_reduction_pct=comparison['drawdown_reduction_pct'],
        )
        
        return report
    
    async def _run_backtest(
        self,
        use_correlation: bool,
        name: str
    ) -> dict:
        """Run single backtest with specified configuration."""
        
        # Configure Kelly engine
        config = KellyConfig()
        config.use_price_based_correlation = use_correlation
        
        risk_manager = PolymarketRiskManager(database=self.database)
        kelly_engine = KellyBetSizingEngine(
            config=config,
            risk_manager=risk_manager,
            database=self.database if use_correlation else None,
        )
        
        # Create backtest engine
        backtest = BacktestEngine(
            start_date=self.start_date,
            end_date=self.end_date,
            initial_capital=self.initial_bankroll,
            database=self.database,
        )
        
        # Configure backtest to use Kelly engine
        backtest.bet_sizing_engine = kelly_engine
        
        # Run backtest
        results = await backtest.run()
        
        # Calculate metrics
        metrics = self._calculate_metrics(results, name)
        
        return metrics
    
    def _calculate_metrics(self, backtest_results, name: str) -> dict:
        """Calculate performance metrics from backtest results."""
        
        trades = backtest_results.get('trades', [])
        equity_curve = backtest_results.get('equity_curve', [])
        
        if not trades or not equity_curve:
            logger.warning("no_trades_or_equity_curve", name=name)
            return self._empty_metrics(name)
        
        # Convert to numpy arrays for calculations
        equity = np.array([e['equity'] for e in equity_curve])
        timestamps = [e['timestamp'] for e in equity_curve]
        
        # Calculate returns
        returns = np.diff(equity) / equity[:-1]
        
        # Performance metrics
        total_return = (equity[-1] - equity[0]) / equity[0]
        
        # Sharpe ratio (assuming daily data)
        sharpe = np.mean(returns) / np.std(returns) * np.sqrt(252) if len(returns) > 0 else 0
        
        # Max drawdown
        cummax = np.maximum.accumulate(equity)
        drawdowns = (equity - cummax) / cummax
        max_drawdown = np.min(drawdowns)
        
        # Win rate
        winning_trades = sum(1 for t in trades if t.get('pnl', 0) > 0)
        win_rate = winning_trades / len(trades) if trades else 0
        
        # Average position size and variance
        position_sizes = [t.get('position_size', 0) for t in trades]
        avg_position_size = np.mean(position_sizes) if position_sizes else 0
        position_size_std = np.std(position_sizes) if position_sizes else 0
        
        # Correlation adjustment tracking
        adjusted_trades = sum(1 for t in trades if t.get('correlation_adjusted', False))
        
        return {
            'name': name,
            'total_return': float(total_return),
            'sharpe_ratio': float(sharpe),
            'max_drawdown': float(max_drawdown),
            'win_rate': float(win_rate),
            'num_trades': len(trades),
            'avg_position_size': float(avg_position_size),
            'position_size_std': float(position_size_std),
            'adjusted_trades': adjusted_trades,
            'final_equity': float(equity[-1]),
            'equity_curve': list(equity),
            'timestamps': timestamps,
            'trades': trades,
        }
    
    def _empty_metrics(self, name: str) -> dict:
        """Return empty metrics structure."""
        return {
            'name': name,
            'total_return': 0.0,
            'sharpe_ratio': 0.0,
            'max_drawdown': 0.0,
            'win_rate': 0.0,
            'num_trades': 0,
            'avg_position_size': 0.0,
            'position_size_std': 0.0,
            'adjusted_trades': 0,
            'final_equity': float(self.initial_bankroll),
            'equity_curve': [],
            'timestamps': [],
            'trades': [],
        }
    
    def _compare_results(self) -> dict:
        """Compare baseline vs correlation-adjusted results."""
        
        baseline = self.baseline_results
        correlation = self.correlation_results
        
        # Calculate improvements
        drawdown_reduction = (
            (baseline['max_drawdown'] - correlation['max_drawdown']) 
            / abs(baseline['max_drawdown'])
            if baseline['max_drawdown'] != 0 else 0
        )
        
        sharpe_improvement = (
            correlation['sharpe_ratio'] - baseline['sharpe_ratio']
        )
        
        return_difference = (
            correlation['total_return'] - baseline['total_return']
        )
        
        # Position sizing impact
        position_size_change = (
            (correlation['avg_position_size'] - baseline['avg_position_size'])
            / baseline['avg_position_size']
            if baseline['avg_position_size'] != 0 else 0
        )
        
        return {
            # Baseline metrics
            'baseline_sharpe': baseline['sharpe_ratio'],
            'baseline_return': baseline['total_return'],
            'baseline_max_drawdown': baseline['max_drawdown'],
            'baseline_win_rate': baseline['win_rate'],
            
            # Correlation-adjusted metrics
            'correlation_sharpe': correlation['sharpe_ratio'],
            'correlation_return': correlation['total_return'],
            'correlation_max_drawdown': correlation['max_drawdown'],
            'correlation_win_rate': correlation['win_rate'],
            
            # Improvements
            'drawdown_reduction_pct': drawdown_reduction * 100,
            'sharpe_improvement': sharpe_improvement,
            'return_difference': return_difference,
            'position_size_change_pct': position_size_change * 100,
            
            # Adjustment statistics
            'trades_adjusted': correlation['adjusted_trades'],
            'adjustment_rate': (
                correlation['adjusted_trades'] / correlation['num_trades']
                if correlation['num_trades'] > 0 else 0
            ),
        }
    
    def _generate_report(self, comparison: dict) -> dict:
        """Generate comprehensive comparison report."""
        
        report = {
            'backtest_period': {
                'start_date': self.start_date.isoformat(),
                'end_date': self.end_date.isoformat(),
                'duration_days': (self.end_date - self.start_date).days,
            },
            'initial_bankroll': str(self.initial_bankroll),
            'comparison': comparison,
            'baseline_details': self.baseline_results,
            'correlation_details': self.correlation_results,
            'verdict': self._generate_verdict(comparison),
        }
        
        return report
    
    def _generate_verdict(self, comparison: dict) -> dict:
        """Generate verdict on correlation adjustment effectiveness."""
        
        verdict = {
            'recommendation': '',
            'key_findings': [],
            'concerns': [],
            'pass_fail': {},
        }
        
        # Check success criteria
        drawdown_reduced = comparison['drawdown_reduction_pct'] >= 20
        sharpe_maintained = comparison['sharpe_improvement'] >= -0.1  # Allow small decrease
        return_maintained = comparison['return_difference'] >= -0.05  # Allow 5% decrease
        
        verdict['pass_fail'] = {
            'drawdown_reduction_20pct': drawdown_reduced,
            'sharpe_maintained': sharpe_maintained,
            'return_maintained': return_maintained,
        }
        
        # Key findings
        if drawdown_reduced:
            verdict['key_findings'].append(
                f"✅ Max drawdown reduced by {comparison['drawdown_reduction_pct']:.1f}% "
                f"(exceeds 20% target)"
            )
        else:
            verdict['concerns'].append(
                f"❌ Max drawdown only reduced by {comparison['drawdown_reduction_pct']:.1f}% "
                f"(below 20% target)"
            )
        
        if comparison['sharpe_improvement'] > 0:
            verdict['key_findings'].append(
                f"✅ Sharpe ratio improved by {comparison['sharpe_improvement']:.2f}"
            )
        elif sharpe_maintained:
            verdict['key_findings'].append(
                f"✅ Sharpe ratio maintained (change: {comparison['sharpe_improvement']:.2f})"
            )
        else:
            verdict['concerns'].append(
                f"⚠️ Sharpe ratio decreased by {abs(comparison['sharpe_improvement']):.2f}"
            )
        
        if comparison['adjustment_rate'] >= 0.3:
            verdict['key_findings'].append(
                f"✅ {comparison['adjustment_rate']*100:.0f}% of trades adjusted "
                f"(correlation system actively working)"
            )
        elif comparison['adjustment_rate'] >= 0.1:
            verdict['key_findings'].append(
                f"⚠️ Only {comparison['adjustment_rate']*100:.0f}% of trades adjusted "
                f"(correlation may not be high enough)"
            )
        else:
            verdict['concerns'].append(
                f"❌ Only {comparison['adjustment_rate']*100:.0f}% of trades adjusted "
                f"(system barely activating)"
            )
        
        # Overall recommendation
        passing = sum(verdict['pass_fail'].values())
        if passing == 3:
            verdict['recommendation'] = (
                "STRONG APPROVE: Correlation-aware sizing shows significant improvement. "
                "Recommend deploying to production with full bankroll allocation."
            )
        elif passing == 2:
            verdict['recommendation'] = (
                "APPROVE WITH CAUTION: Correlation-aware sizing shows improvement in most metrics. "
                "Recommend deploying to production with 50% bankroll allocation initially."
            )
        else:
            verdict['recommendation'] = (
                "DO NOT APPROVE: Correlation-aware sizing does not meet success criteria. "
                "Recommend tuning parameters or investigating data quality issues."
            )
        
        return verdict


async def main():
    """Run correlation backtest comparison."""
    
    parser = argparse.ArgumentParser(
        description='Backtest correlation-aware position sizing impact'
    )
    parser.add_argument(
        '--start-date',
        type=str,
        default='2023-01-01',
        help='Start date (YYYY-MM-DD)'
    )
    parser.add_argument(
        '--end-date',
        type=str,
        default='2024-01-01',
        help='End date (YYYY-MM-DD)'
    )
    parser.add_argument(
        '--bankroll',
        type=float,
        default=10000.0,
        help='Initial bankroll'
    )
    parser.add_argument(
        '--output',
        type=str,
        default='backtest_results.json',
        help='Output file for results'
    )
    
    args = parser.parse_args()
    
    # Parse dates
    start_date = datetime.fromisoformat(args.start_date)
    end_date = datetime.fromisoformat(args.end_date)
    bankroll = Decimal(str(args.bankroll))
    
    # Run comparison
    comparison = CorrelationBacktestComparison(
        start_date=start_date,
        end_date=end_date,
        initial_bankroll=bankroll,
    )
    
    report = await comparison.run_comparison()
    
    # Save results
    with open(args.output, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    
    logger.info(f"Results saved to {args.output}")
    
    # Print summary
    print("\n" + "="*80)
    print("CORRELATION BACKTEST COMPARISON SUMMARY")
    print("="*80)
    
    comp = report['comparison']
    print(f"\nPerformance Metrics:")
    print(f"  Baseline Sharpe:        {comp['baseline_sharpe']:.2f}")
    print(f"  Correlation Sharpe:     {comp['correlation_sharpe']:.2f}")
    print(f"  Improvement:            {comp['sharpe_improvement']:+.2f}")
    
    print(f"\nRisk Metrics:")
    print(f"  Baseline Max Drawdown:  {comp['baseline_max_drawdown']:.2%}")
    print(f"  Correlation Drawdown:   {comp['correlation_max_drawdown']:.2%}")
    print(f"  Reduction:              {comp['drawdown_reduction_pct']:.1f}%")
    
    print(f"\nPosition Sizing:")
    print(f"  Trades Adjusted:        {comp['trades_adjusted']}")
    print(f"  Adjustment Rate:        {comp['adjustment_rate']:.1%}")
    print(f"  Size Change:            {comp['position_size_change_pct']:+.1f}%")
    
    print(f"\nVerdict:")
    verdict = report['verdict']
    for finding in verdict['key_findings']:
        print(f"  {finding}")
    for concern in verdict['concerns']:
        print(f"  {concern}")
    
    print(f"\n{verdict['recommendation']}")
    print("="*80 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
