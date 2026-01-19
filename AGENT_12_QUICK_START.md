# Agent 12: Quick Start Guide

## What is IC Analysis?

**Information Coefficient (IC)** measures how well a strategy predicts future returns. It's the correlation between signal strength and realized profit.

- **IC > 0.10**: Strong predictive power ✅
- **IC 0.05-0.10**: Weak but tradeable edge ⚠️
- **IC < 0.05**: Marginal/no edge ❌

## 5-Minute Setup

### 1. Import Components

```python
from polytrader.analytics import (
    ICCalculator,
    RollingICTracker,
    DynamicStrategySelector,
    StrategyWeightAllocator,
)
```

### 2. Initialize

```python
# IC calculator
ic_calc = ICCalculator(
    min_samples=50,
    strong_ic_threshold=0.10,
    weak_ic_threshold=0.05,
)

# Strategy selector
selector = DynamicStrategySelector(
    ic_calculator=ic_calc,
    min_ic=0.05,
    min_sharpe=0.5,
)

# Weight allocator
allocator = StrategyWeightAllocator(
    min_allocation=0.05,  # 5% min
    max_allocation=0.50,  # 50% max
)
```

### 3. Calculate IC

```python
# After collecting signals and outcomes
ic_analysis = ic_calc.calculate_ic(
    strategy_name="value_hunter",
    signals=signals,
    outcomes=outcomes,
    lookback_days=90,
)

print(f"IC: {ic_analysis.ic:.3f}")
print(f"Status: {ic_analysis.status}")
print(f"Win Rate: {ic_analysis.win_rate:.1%}")
```

### 4. Update Strategy Selection

```python
# Daily update
statuses = selector.update_all_strategies(
    signals_by_strategy=signals_by_strat,
    outcomes_by_strategy=outcomes_by_strat,
)

# Get active strategies
active = selector.get_active_strategies()
print(f"Active: {active}")
```

### 5. Allocate Capital

```python
# Calculate weights
weights = allocator.calculate_weights(statuses)

print("Capital Allocation:")
for strategy, weight in weights.items():
    print(f"  {strategy}: {weight:.1%}")
```

## Common Use Cases

### Use Case 1: Backtest Analysis

```python
from polytrader.analytics import BacktestICAnalyzer

# After running backtest
analyzer = BacktestICAnalyzer(ic_calc)
ic_results = analyzer.analyze_backtest_results(backtest_results)

# Print report
print(analyzer.generate_ic_report(ic_results))

# Get recommendations
recommended = analyzer.get_recommended_strategies(ic_results)
```

### Use Case 2: Live Trading with IC

```python
# In trading loop
if should_update_daily():
    # Update statuses
    statuses = selector.update_all_strategies(...)
    
    # Get active strategies and weights
    active = selector.get_active_strategies()
    weights = allocator.calculate_weights(statuses)

# Generate signals only from active strategies
for strategy_name in active:
    signals = strategy.analyze(...)
    
    # Scale by weight
    for signal in signals:
        base_size = kelly.calculate_position_size(signal)
        adjusted_size = base_size * weights[strategy_name]
        execute(signal, adjusted_size)
```

### Use Case 3: Monitor Regime Changes

```python
from polytrader.analytics import RollingICTracker

tracker = RollingICTracker(ic_calc, windows=[30, 90, 180])

rolling_ic = tracker.calculate_rolling_ic(
    strategy_name="momentum",
    signals=signals,
    outcomes=outcomes,
)

# Check for regime change
changed, reason = tracker.detect_regime_change(rolling_ic)
if changed:
    print(f"⚠️ {reason}")
    # Take action: reduce size, pause strategy, etc.
```

## Integration with Existing Systems

### With Kelly Engine (Agent 10)

```python
# 1. Calculate Kelly position size
kelly_result = kelly_engine.calculate_position_size(
    signal=signal,
    bankroll=bankroll,
)

# 2. Get strategy weight from IC analysis
strategy_weight = weights.get(signal.source, 0.0)

# 3. Combine both
final_size = kelly_result.position_size * strategy_weight

# Now you have:
# - Kelly: Optimal size based on edge
# - IC weight: Allocation based on predictive power
```

### With Trade Planner

```python
# In TradePlanner.should_trade()
def should_trade(self, signal: Signal, ...) -> bool:
    # Existing checks...
    
    # NEW: Check if strategy is active
    if not self.strategy_selector.is_strategy_active(signal.source):
        logger.info("strategy_not_active", strategy=signal.source)
        return False
    
    return True
```

## Interpreting Results

### IC Status Meanings

| Status | Meaning | Action |
|--------|---------|--------|
| STRONG | IC > 0.10, significant | ✅ Trade confidently |
| WEAK | IC 0.05-0.10, significant | ⚠️ Trade with reduced size |
| NEGATIVE | IC < 0, significant | ❌ Disable strategy (predicting wrong!) |
| NOT_SIGNIFICANT | p-value > 0.05 | ⚠️ Not enough evidence |
| INSUFFICIENT_DATA | < 50 samples | ⏳ Wait for more data |

### Real-World Benchmarks

- **Quant hedge funds**: IC ~ 0.03-0.08
- **Strong retail strategies**: IC ~ 0.05-0.12
- **Overfit (suspicious)**: IC > 0.15

### Example Output

```
================================================================================
STRATEGY STATUS REPORT
================================================================================

ACTIVE STRATEGIES (3):

  ✓ value_hunter
    IC: 0.082 | Sharpe: 1.24 | Win Rate: 58.5% | Trades: 127

  ✓ momentum_follow
    IC: 0.065 | Sharpe: 0.98 | Win Rate: 54.2% | Trades: 89

  ✓ arbitrage_seeker
    IC: 0.112 | Sharpe: 1.67 | Win Rate: 62.1% | Trades: 156

DISABLED STRATEGIES (1):

  ❌ news_sentiment
    IC: 0.023 | Sharpe: 0.31 | Win Rate: 49.8%
    - IC too low: 0.023 < 0.050
    - Sharpe too low: 0.31 < 0.50
```

## Next Steps

1. **Add to backtest**: Validate IC on historical data
2. **Monitor daily**: Update IC every 24 hours
3. **Review disabled strategies**: Fix or remove
4. **Track regime changes**: Adjust when IC shifts

## Files

- `src/polytrader/analytics/` - All components
- `tests/unit/analytics/test_ic_calculator.py` - Tests
- `examples/agent12_ic_analysis_integration.py` - Full example
- `AGENT_12_COMPLETE.md` - Complete documentation

## Questions?

See `AGENT_12_COMPLETE.md` for full documentation and examples.
