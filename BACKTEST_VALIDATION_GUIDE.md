## Backtest Validation Guide

## Professional Whale Factor Backtest Validation

This guide provides instructions for validating the whale factor integration through backtesting.

## 🎯 Objective

Compare trading performance **with** and **without** professional whale factors to validate the expected +50-87% Sharpe improvement.

## 📊 Backtest Scenarios

### Scenario 1: Baseline (No Whale Factors)
```python
# Traditional factor-only approach
planner = TradePlanner(
    enable_factor_analysis=False,  # Disable whale factors
    use_new_framework=True
)
```

### Scenario 2: With Whale Factors (Full System)
```python
# Professional whale factor approach
planner = TradePlanner(
    enable_factor_analysis=True,  # Enable whale factors
    use_new_framework=True
)
```

## 🧪 Backtest Configuration

### Time Period
- **Minimum**: 90 days (3 months)
- **Recommended**: 180 days (6 months)
- **Ideal**: 365 days (1 year)

### Market Universe
- **Min Volume**: $1,000/24h
- **Min Liquidity**: $5,000
- **Categories**: All (Politics, Crypto, Sports)
- **Status**: OPEN markets only

### Performance Metrics

#### Primary Metrics
1. **Sharpe Ratio** - Risk-adjusted returns
2. **Win Rate** - % of profitable trades
3. **Max Drawdown** - Worst peak-to-trough decline
4. **Information Ratio** - Alpha generation per unit of risk

#### Secondary Metrics
5. **Total Return** - Absolute performance
6. **Average Trade P&L** - Per-trade profitability
7. **Trade Count** - Number of opportunities
8. **Turnover** - Portfolio churn rate

## 📝 Backtest Script Template

```python
"""
Backtest script to compare performance with/without whale factors.
"""

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List

from polytrader.signals.polymarket.trade_planner import TradePlanner
from polytrader.core.logging import get_logger, setup_logging

logger = get_logger(__name__)


class BacktestResults:
    """Container for backtest results."""
    
    def __init__(self, name: str):
        self.name = name
        self.trades: List[Dict] = []
        self.equity_curve: List[float] = []
        self.drawdowns: List[float] = []
        
    def calculate_metrics(self) -> Dict:
        """Calculate performance metrics."""
        import numpy as np
        
        if not self.trades:
            return {}
        
        # Win rate
        winning_trades = [t for t in self.trades if t['pnl'] > 0]
        win_rate = len(winning_trades) / len(self.trades)
        
        # Total return
        total_pnl = sum(t['pnl'] for t in self.trades)
        
        # Average trade
        avg_trade_pnl = total_pnl / len(self.trades)
        
        # Sharpe ratio (simplified)
        returns = [t['pnl'] / t['capital'] for t in self.trades]
        sharpe = (np.mean(returns) / np.std(returns)) * np.sqrt(252) if returns else 0
        
        # Max drawdown
        max_dd = min(self.drawdowns) if self.drawdowns else 0
        
        return {
            'name': self.name,
            'total_trades': len(self.trades),
            'win_rate': win_rate,
            'total_pnl': total_pnl,
            'avg_trade_pnl': avg_trade_pnl,
            'sharpe_ratio': sharpe,
            'max_drawdown': max_dd,
        }


async def run_backtest(
    enable_whale_factors: bool,
    start_date: datetime,
    end_date: datetime,
    initial_capital: Decimal = Decimal("10000")
) -> BacktestResults:
    """
    Run backtest for specified period.
    
    Args:
        enable_whale_factors: Whether to use whale factors
        start_date: Backtest start date
        end_date: Backtest end date
        initial_capital: Starting capital
        
    Returns:
        BacktestResults with performance data
    """
    name = "WITH_WHALE_FACTORS" if enable_whale_factors else "BASELINE"
    results = BacktestResults(name)
    
    planner = TradePlanner(
        enable_factor_analysis=enable_whale_factors,
        use_new_framework=True
    )
    
    current_date = start_date
    equity = initial_capital
    peak_equity = initial_capital
    
    logger.info(
        "backtest_started",
        name=name,
        start=start_date,
        end=end_date,
        initial_capital=initial_capital
    )
    
    # Simulate daily trading
    while current_date <= end_date:
        try:
            # Plan trades for this day
            orders = planner.plan_trades(
                account_equity=equity,
                max_trades=10,
                min_signal_strength=0.6
            )
            
            # Simulate order execution and P&L
            # (In real backtest, would use historical prices)
            for order in orders:
                # Simplified P&L calculation
                # Real implementation would use actual market outcomes
                simulated_pnl = Decimal("0")  # Replace with actual P&L
                
                results.trades.append({
                    'date': current_date,
                    'market_id': order.market_id,
                    'capital': equity,
                    'pnl': simulated_pnl
                })
                
                equity += simulated_pnl
            
            # Track equity curve and drawdowns
            results.equity_curve.append(float(equity))
            peak_equity = max(peak_equity, equity)
            drawdown = float((equity - peak_equity) / peak_equity)
            results.drawdowns.append(drawdown)
            
        except Exception as e:
            logger.error("backtest_day_failed", date=current_date, error=str(e))
        
        # Move to next day
        current_date += timedelta(days=1)
    
    logger.info("backtest_completed", name=name, final_equity=equity)
    return results


async def compare_backtests():
    """
    Run and compare backtests with/without whale factors.
    """
    setup_logging()
    
    # Backtest period
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=180)  # 6 months
    
    # Run baseline backtest
    logger.info("running_baseline_backtest")
    baseline = await run_backtest(
        enable_whale_factors=False,
        start_date=start_date,
        end_date=end_date
    )
    
    # Run whale factor backtest
    logger.info("running_whale_factor_backtest")
    whale_factors = await run_backtest(
        enable_whale_factors=True,
        start_date=start_date,
        end_date=end_date
    )
    
    # Calculate metrics
    baseline_metrics = baseline.calculate_metrics()
    whale_metrics = whale_factors.calculate_metrics()
    
    # Print comparison
    print("\n" + "=" * 80)
    print("BACKTEST COMPARISON RESULTS")
    print("=" * 80)
    
    print(f"\n{'Metric':<25} {'Baseline':<20} {'With Whale Factors':<20} {'Improvement':<15}")
    print("-" * 80)
    
    for metric in ['total_trades', 'win_rate', 'total_pnl', 'sharpe_ratio', 'max_drawdown']:
        baseline_val = baseline_metrics.get(metric, 0)
        whale_val = whale_metrics.get(metric, 0)
        
        if baseline_val != 0:
            improvement = ((whale_val - baseline_val) / baseline_val) * 100
        else:
            improvement = 0
        
        print(f"{metric:<25} {baseline_val:<20.4f} {whale_val:<20.4f} {improvement:>+13.1f}%")
    
    print("\n" + "=" * 80)
    
    # Validation
    sharpe_improvement = ((whale_metrics['sharpe_ratio'] - baseline_metrics['sharpe_ratio']) 
                          / baseline_metrics['sharpe_ratio'] * 100)
    
    if sharpe_improvement >= 50:
        print("✅ VALIDATION PASSED: Sharpe improvement meets target (+50% minimum)")
    elif sharpe_improvement >= 25:
        print("⚠️  VALIDATION PARTIAL: Sharpe improvement below target but positive")
    else:
        print("❌ VALIDATION FAILED: Sharpe improvement below expectations")
    
    print(f"\nTarget: +50-87% Sharpe improvement")
    print(f"Actual: {sharpe_improvement:+.1f}% Sharpe improvement")
    print("=" * 80 + "\n")
    
    return baseline_metrics, whale_metrics


if __name__ == "__main__":
    try:
        asyncio.run(compare_backtests())
    except KeyboardInterrupt:
        logger.info("backtest_interrupted")
```

## 🔍 Expected Results

### Performance Targets (from Plan)

| Metric | Baseline | With Whale Factors | Target Improvement |
|--------|----------|-------------------|-------------------|
| **Sharpe Ratio** | 0.8 | 1.2-1.5 | **+50-87%** |
| **Win Rate** | 55% | 60-65% | **+9-18%** |
| **Max Drawdown** | -15% | -10% | **+33%** |
| **Information Ratio** | 0.6 | 1.0+ | **+67%** |

### Validation Criteria

✅ **PASS**: Sharpe improvement ≥ 50%  
⚠️  **PARTIAL**: Sharpe improvement 25-50%  
❌ **FAIL**: Sharpe improvement < 25%

## 📈 Interpreting Results

### Strong Performance (Sharpe +60%+)
- **Action**: Deploy to paper trading
- **Interpretation**: Whale factors working as expected
- **Next**: Monitor for 2 weeks, then production

### Moderate Performance (Sharpe +30-50%)
- **Action**: Review factor weights
- **Interpretation**: Some signal but room for improvement
- **Next**: Analyze which factors are most predictive

### Weak Performance (Sharpe +0-30%)
- **Action**: Deep dive into data quality
- **Interpretation**: May need more whale data or different thresholds
- **Next**: Check whale discovery effectiveness

### Negative Performance (Sharpe worse)
- **Action**: STOP - Something is wrong
- **Interpretation**: Factor implementation issue or overfitting
- **Next**: Review code and data pipeline

## 🔬 Detailed Analysis

### Factor Attribution
```python
# Which factors contributed most to performance?
for market in results:
    factors = market.factors
    pnl = market.pnl
    
    # Correlate factor values with P&L
    correlations = {
        'smart_money': corr(factors.smart_money_factor, pnl),
        'sentiment_div': corr(factors.sentiment_divergence_factor, pnl),
        'crowding': corr(factors.crowding_risk_factor, pnl),
        'tier_perf': corr(factors.tier_performance_factor, pnl),
    }
    
    # Top performers?
    print(sorted(correlations.items(), key=lambda x: abs(x[1]), reverse=True))
```

### Market-Specific Analysis
```python
# Which markets benefit most from whale factors?

# Politics markets
politics_sharpe = calculate_sharpe(results, category='Politics')

# Crypto markets
crypto_sharpe = calculate_sharpe(results, category='Crypto')

# Sports markets
sports_sharpe = calculate_sharpe(results, category='Sports')

# Where is whale intelligence most valuable?
```

## 📝 Reporting Template

```markdown
## Whale Factor Backtest Results

**Date**: YYYY-MM-DD  
**Period**: {start_date} to {end_date} ({days} days)  
**Initial Capital**: ${initial_capital}

### Summary

- **Sharpe Improvement**: +X.X% ✅/⚠️/❌
- **Win Rate Improvement**: +X.X%
- **Drawdown Improvement**: +X.X%

### Detailed Metrics

| Metric | Baseline | With Whale Factors | Change |
|--------|----------|-------------------|--------|
| Total Trades | X | Y | +Z% |
| Win Rate | X% | Y% | +Z pp |
| Total P&L | $X | $Y | +Z% |
| Sharpe Ratio | X.XX | Y.YY | +Z% |
| Max Drawdown | -X% | -Y% | +Z% |
| Avg Trade P&L | $X | $Y | +Z% |

### Factor Attribution

Top 3 Predictive Factors:
1. **{factor_name}**: Correlation = X.XX
2. **{factor_name}**: Correlation = X.XX
3. **{factor_name}**: Correlation = X.XX

### Category Performance

- **Politics**: Sharpe improvement = +X%
- **Crypto**: Sharpe improvement = +X%
- **Sports**: Sharpe improvement = +X%

### Recommendation

Based on these results, we recommend:
- [ ] Deploy to paper trading
- [ ] Adjust factor weights
- [ ] Collect more whale data
- [ ] Review implementation

**Signed**: {your_name}  
**Date**: {date}
```

## 🚀 Next Steps After Validation

### If Validation Passes (Sharpe +50%+)
1. ✅ Deploy to paper trading environment
2. ✅ Monitor for 2 weeks
3. ✅ Compare paper trading to backtest
4. ✅ Roll to production gradually (10% → 50% → 100%)

### If Validation Partial (Sharpe +25-50%)
1. 🔍 Analyze which factors work best
2. 🎛️  Adjust factor weights/thresholds
3. 📊 Collect more whale data
4. 🔄 Re-run backtest

### If Validation Fails (Sharpe < +25%)
1. 🐛 Review code for bugs
2. 📈 Check data quality
3. 🔬 Validate whale discovery
4. 💬 Consult with quant team

## 📚 References

- Original Plan: `/Users/florianschabus/.cursor/plans/professional_whale_factor_integration_90209a42.plan.md`
- Implementation Guide: `WHALE_FACTOR_INTEGRATION_GUIDE.md`
- Test Suite: `tests/integration/test_whale_factor_integration.py`

---

**Status**: Ready for backtest execution  
**Expected Runtime**: 2-4 hours (depending on data volume)  
**Resource Requirements**: Database access, 180+ days of historical data
