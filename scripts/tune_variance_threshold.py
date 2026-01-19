"""
Tune portfolio variance threshold using grid search.

Tests different variance thresholds to find optimal balance between:
- Risk reduction (lower drawdown)
- Return generation (not too conservative)
- Trade frequency (not filtering too many opportunities)
"""

import asyncio
from datetime import datetime
from decimal import Decimal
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


class VarianceThresholdTuner:
    """Tune max_portfolio_variance threshold using grid search."""
    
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
        self.results_by_threshold = {}
    
    async def run_grid_search(
        self,
        thresholds: list[float] = None,
    ) -> dict:
        """Run grid search across variance thresholds."""
        
        if thresholds is None:
            # Default: Test Kelly fractions from 15% to 35%
            # Variance = Kelly^2, so test 0.0225 to 0.1225
            kelly_fractions = [0.15, 0.20, 0.25, 0.30, 0.35]
            thresholds = [k**2 for k in kelly_fractions]
        
        logger.info(
            "starting_variance_threshold_tuning",
            num_thresholds=len(thresholds),
            thresholds=thresholds,
        )
        
        # Run backtest for each threshold
        for threshold in thresholds:
            logger.info(f"testing_threshold_{threshold:.4f}")
            
            result = await self._run_backtest_with_threshold(threshold)
            self.results_by_threshold[threshold] = result
            
            logger.info(
                f"threshold_{threshold:.4f}_complete",
                sharpe=result['sharpe_ratio'],
                max_drawdown=result['max_drawdown'],
            )
        
        # Analyze results
        analysis = self._analyze_results()
        
        # Generate recommendation
        recommendation = self._recommend_threshold(analysis)
        
        report = {
            'tuning_date': datetime.utcnow().isoformat(),
            'backtest_period': {
                'start_date': self.start_date.isoformat(),
                'end_date': self.end_date.isoformat(),
            },
            'thresholds_tested': thresholds,
            'results_by_threshold': self.results_by_threshold,
            'analysis': analysis,
            'recommendation': recommendation,
        }
        
        return report
    
    async def _run_backtest_with_threshold(self, threshold: float) -> dict:
        """Run backtest with specific variance threshold."""
        
        # Configure Kelly engine
        config = KellyConfig()
        config.max_portfolio_variance = threshold
        config.use_price_based_correlation = True
        
        risk_manager = PolymarketRiskManager(database=self.database)
        kelly_engine = KellyBetSizingEngine(
            config=config,
            risk_manager=risk_manager,
            database=self.database,
        )
        
        # Create backtest engine
        backtest = BacktestEngine(
            start_date=self.start_date,
            end_date=self.end_date,
            initial_capital=self.initial_bankroll,
            database=self.database,
        )
        
        backtest.bet_sizing_engine = kelly_engine
        
        # Run backtest
        results = await backtest.run()
        
        # Calculate metrics
        metrics = self._calculate_metrics(results, threshold)
        
        return metrics
    
    def _calculate_metrics(self, backtest_results, threshold: float) -> dict:
        """Calculate performance metrics."""
        
        trades = backtest_results.get('trades', [])
        equity_curve = backtest_results.get('equity_curve', [])
        
        if not trades or not equity_curve:
            return {
                'threshold': threshold,
                'kelly_fraction': np.sqrt(threshold),
                'total_return': 0.0,
                'sharpe_ratio': 0.0,
                'max_drawdown': 0.0,
                'num_trades': 0,
                'trades_adjusted': 0,
            }
        
        # Convert to arrays
        equity = np.array([e['equity'] for e in equity_curve])
        returns = np.diff(equity) / equity[:-1]
        
        # Metrics
        total_return = (equity[-1] - equity[0]) / equity[0]
        sharpe = np.mean(returns) / np.std(returns) * np.sqrt(252) if len(returns) > 0 else 0
        
        cummax = np.maximum.accumulate(equity)
        drawdowns = (equity - cummax) / cummax
        max_drawdown = np.min(drawdowns)
        
        trades_adjusted = sum(1 for t in trades if t.get('correlation_adjusted', False))
        
        return {
            'threshold': threshold,
            'kelly_fraction': np.sqrt(threshold),
            'total_return': float(total_return),
            'sharpe_ratio': float(sharpe),
            'max_drawdown': float(max_drawdown),
            'num_trades': len(trades),
            'trades_adjusted': trades_adjusted,
            'adjustment_rate': trades_adjusted / len(trades) if trades else 0,
        }
    
    def _analyze_results(self) -> dict:
        """Analyze results across all thresholds."""
        
        # Convert to DataFrame for analysis
        df = pd.DataFrame(self.results_by_threshold.values())
        
        if df.empty:
            return {}
        
        # Find optimal points
        best_sharpe_idx = df['sharpe_ratio'].idxmax()
        lowest_drawdown_idx = df['max_drawdown'].idxmax()  # Max because negative
        best_return_idx = df['total_return'].idxmax()
        
        # Calculate risk-adjusted return (Sharpe * Return)
        df['risk_adj_return'] = df['sharpe_ratio'] * df['total_return']
        best_risk_adj_idx = df['risk_adj_return'].idxmax()
        
        analysis = {
            'best_sharpe': {
                'threshold': float(df.loc[best_sharpe_idx, 'threshold']),
                'kelly_fraction': float(df.loc[best_sharpe_idx, 'kelly_fraction']),
                'sharpe_ratio': float(df.loc[best_sharpe_idx, 'sharpe_ratio']),
                'max_drawdown': float(df.loc[best_sharpe_idx, 'max_drawdown']),
            },
            'lowest_drawdown': {
                'threshold': float(df.loc[lowest_drawdown_idx, 'threshold']),
                'kelly_fraction': float(df.loc[lowest_drawdown_idx, 'kelly_fraction']),
                'max_drawdown': float(df.loc[lowest_drawdown_idx, 'max_drawdown']),
                'sharpe_ratio': float(df.loc[lowest_drawdown_idx, 'sharpe_ratio']),
            },
            'best_return': {
                'threshold': float(df.loc[best_return_idx, 'threshold']),
                'kelly_fraction': float(df.loc[best_return_idx, 'kelly_fraction']),
                'total_return': float(df.loc[best_return_idx, 'total_return']),
                'max_drawdown': float(df.loc[best_return_idx, 'max_drawdown']),
            },
            'best_risk_adjusted': {
                'threshold': float(df.loc[best_risk_adj_idx, 'threshold']),
                'kelly_fraction': float(df.loc[best_risk_adj_idx, 'kelly_fraction']),
                'risk_adj_return': float(df.loc[best_risk_adj_idx, 'risk_adj_return']),
                'sharpe_ratio': float(df.loc[best_risk_adj_idx, 'sharpe_ratio']),
                'total_return': float(df.loc[best_risk_adj_idx, 'total_return']),
            },
        }
        
        return analysis
    
    def _recommend_threshold(self, analysis: dict) -> dict:
        """Generate threshold recommendation."""
        
        if not analysis:
            return {'error': 'No valid analysis data'}
        
        # Default to best risk-adjusted return
        recommended = analysis['best_risk_adjusted']
        
        recommendation = {
            'recommended_threshold': recommended['threshold'],
            'recommended_kelly_fraction': recommended['kelly_fraction'],
            'rationale': [],
            'alternatives': [],
        }
        
        # Rationale
        recommendation['rationale'].append(
            f"Threshold {recommended['threshold']:.4f} (Kelly {recommended['kelly_fraction']:.2f}) "
            f"provides best risk-adjusted returns"
        )
        
        recommendation['rationale'].append(
            f"Expected Sharpe ratio: {recommended['sharpe_ratio']:.2f}"
        )
        
        recommendation['rationale'].append(
            f"Expected max drawdown: {recommended.get('max_drawdown', 0):.2%}"
        )
        
        # Alternatives
        if analysis['lowest_drawdown']['threshold'] != recommended['threshold']:
            recommendation['alternatives'].append({
                'name': 'Most Conservative',
                'threshold': analysis['lowest_drawdown']['threshold'],
                'kelly_fraction': analysis['lowest_drawdown']['kelly_fraction'],
                'reason': 'Minimizes drawdown at cost of some returns',
            })
        
        if analysis['best_sharpe']['threshold'] != recommended['threshold']:
            recommendation['alternatives'].append({
                'name': 'Best Sharpe',
                'threshold': analysis['best_sharpe']['threshold'],
                'kelly_fraction': analysis['best_sharpe']['kelly_fraction'],
                'reason': 'Maximizes risk-adjusted returns',
            })
        
        if analysis['best_return']['threshold'] != recommended['threshold']:
            recommendation['alternatives'].append({
                'name': 'Most Aggressive',
                'threshold': analysis['best_return']['threshold'],
                'kelly_fraction': analysis['best_return']['kelly_fraction'],
                'reason': 'Maximizes absolute returns but higher risk',
            })
        
        return recommendation


async def main():
    """Run variance threshold tuning."""
    
    parser = argparse.ArgumentParser(
        description='Tune portfolio variance threshold'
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
        default='threshold_tuning_results.json',
        help='Output file for results'
    )
    
    args = parser.parse_args()
    
    # Parse inputs
    start_date = datetime.fromisoformat(args.start_date)
    end_date = datetime.fromisoformat(args.end_date)
    bankroll = Decimal(str(args.bankroll))
    
    # Run tuning
    tuner = VarianceThresholdTuner(
        start_date=start_date,
        end_date=end_date,
        initial_bankroll=bankroll,
    )
    
    report = await tuner.run_grid_search()
    
    # Save results
    with open(args.output, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    
    logger.info(f"Results saved to {args.output}")
    
    # Print summary
    print("\n" + "="*80)
    print("VARIANCE THRESHOLD TUNING RESULTS")
    print("="*80)
    
    print(f"\nThresholds Tested: {len(report['thresholds_tested'])}")
    
    print("\n📊 RESULTS BY THRESHOLD:")
    print("-" * 80)
    print(f"{'Kelly%':<8} {'Threshold':<12} {'Sharpe':<8} {'Return':<8} {'Drawdown':<10} {'Adjusted%':<10}")
    print("-" * 80)
    
    for threshold, result in sorted(report['results_by_threshold'].items()):
        kelly_pct = result['kelly_fraction'] * 100
        adj_rate = result['adjustment_rate'] * 100
        print(
            f"{kelly_pct:<8.0f} "
            f"{threshold:<12.4f} "
            f"{result['sharpe_ratio']:<8.2f} "
            f"{result['total_return']:<8.2%} "
            f"{result['max_drawdown']:<10.2%} "
            f"{adj_rate:<10.0f}"
        )
    
    print("\n🎯 RECOMMENDATION:")
    print("-" * 80)
    rec = report['recommendation']
    print(f"Recommended Threshold: {rec['recommended_threshold']:.4f}")
    print(f"Recommended Kelly Fraction: {rec['recommended_kelly_fraction']:.2%}")
    print(f"\nRationale:")
    for reason in rec['rationale']:
        print(f"  • {reason}")
    
    if rec['alternatives']:
        print(f"\nAlternatives:")
        for alt in rec['alternatives']:
            print(f"\n  {alt['name']}:")
            print(f"    Threshold: {alt['threshold']:.4f} (Kelly {alt['kelly_fraction']:.2%})")
            print(f"    Reason: {alt['reason']}")
    
    print("\n" + "="*80 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
