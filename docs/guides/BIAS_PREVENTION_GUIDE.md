# Bias Prevention Guide for Backtesting

## Overview

This guide explains the common biases in strategy backtesting and how our system prevents them. Following these guidelines is **critical** for developing strategies that will perform well in live trading.

## Critical Biases and Prevention

### 1. Survivorship Bias ⚠️ CRITICAL

**What it is:**
Testing strategies only on markets that are currently "open" or "successful", excluding markets that closed early, failed, or resolved unfavorably.

**Impact:**
- Inflates performance metrics by 10-30%
- Strategies appear better than they'll perform in live trading
- Most common and dangerous bias in backtesting

**How we prevent it:**

```python
# ✅ CORRECT: Include ALL markets (open, closed, resolved)
markets = data_provider.load_markets(
    start_date=start_date,
    end_date=end_date,
    status_filter=None,  # No filter = all statuses
)

# ❌ WRONG: Only open markets (survivorship bias)
markets = data_provider.load_markets(
    start_date=start_date,
    end_date=end_date,
    status_filter="open",  # Introduces bias!
)
```

**Validation:**
Our `BiasDetector` automatically checks for survivorship bias:
```python
bias_result = bias_detector.detect_all_biases(
    backtest_result=result,
    markets_included={"open": 50, "closed": 30, "resolved": 20},
)
# Warns if > 80% are "open" status
```

---

### 2. Look-Ahead Bias ⚠️ CRITICAL

**What it is:**
Using information that wouldn't have been available at the time of the trade decision.

**Examples:**
- Using closing prices to make entry decisions
- Using resolution outcomes to filter markets
- Using future volatility to size positions

**How we prevent it:**

```python
# ✅ CORRECT: Strict time boundaries
market_state = data_provider.get_market_state_at_timestamp(
    market_id=market.id,
    timestamp=current_time,  # Only data up to this point
)

# All data is filtered by timestamp <= current_time
ohlcv_bars = data_provider.load_ohlcv_bars(
    market_id=market.id,
    outcome_id=outcome.id,
    start_date=start_date,
    end_date=end_date,
    max_timestamp=current_time,  # No future data!
)
```

**Built-in protections:**
- `DataProvider` enforces `max_timestamp` on all queries
- Resolution data only available after `resolution_date`
- Market state snapshots respect temporal boundaries

---

### 3. Overfitting ⚠️ CRITICAL

**What it is:**
Optimizing strategy parameters on historical data such that it performs well on that specific data but poorly on new data.

**Signs of overfitting:**
- Train Sharpe ratio > 2.0, Test Sharpe ratio < 1.0
- Performance degrades > 30% from train to test
- Strategy only profitable in specific time periods

**How we prevent it:**

**Walk-Forward Analysis (Mandatory):**
```python
# Agent competition requires walk-forward validation
config = AgentBacktestConfig(
    start_date=datetime(2024, 1, 1),
    end_date=datetime(2024, 12, 31),
    require_walk_forward=True,  # Mandatory
    walk_forward_train_days=90,  # 3-month train
    walk_forward_test_days=30,   # 1-month test
    max_overfitting_score=1.5,   # Reject if train/test ratio > 1.5
)
```

**Overfitting Score:**
```
overfitting_score = max(
    train_return / test_return,
    train_sharpe / test_sharpe
)

# < 1.0 = Test better than train (unlikely, check for errors)
# 1.0-1.5 = Acceptable (some degradation is normal)
# 1.5-2.0 = Warning (significant overfitting)
# > 2.0 = Critical (strategy will likely fail in live trading)
```

**Penalties:**
- Agents with overfitting_score > 1.5 receive warnings
- Scores are penalized in competition ranking
- Agents with overfitting_score > 2.0 may be disqualified

---

### 4. Data Snooping / Parameter Optimization Bias

**What it is:**
Testing many parameter combinations and selecting the best one without accounting for multiple hypothesis testing.

**Example:**
```python
# ❌ WRONG: Testing 100 parameter combinations
for ma_period in range(5, 105):
    result = backtest(strategy, ma_period=ma_period)
    if result.sharpe > best_sharpe:
        best_params = {"ma_period": ma_period}

# Problem: 5% of random strategies will have Sharpe > 1.0 by chance
# With 100 tests, you'll find "good" parameters that don't generalize
```

**How we prevent it:**

**1. Holdout Period (Never Used for Optimization):**
```python
# Split data into 3 periods:
# - Training: 60% (optimize parameters)
# - Testing: 20% (validate parameters)
# - Holdout: 20% (final validation, NEVER touch during development)

train_end = start_date + timedelta(days=180)
test_end = train_end + timedelta(days=60)
holdout_end = end_date

# Optimize on train, validate on test
best_params = optimizer.optimize(train_start, train_end)

# Final check on holdout
holdout_result = backtest(strategy, holdout_start, holdout_end)
if holdout_result.sharpe < test_result.sharpe * 0.7:
    logger.warning("Strategy does not generalize to holdout period")
```

**2. Multiple Testing Correction:**
```python
# If testing N parameter combinations, adjust significance threshold
bonferroni_threshold = 0.05 / N

# Or use False Discovery Rate (FDR) correction
from scipy.stats import false_discovery_control
adjusted_pvalues = false_discovery_control(pvalues)
```

**3. Out-of-Sample Validation:**
```python
bias_result = bias_detector.validate_out_of_sample(
    train_result=train_result,
    test_result=test_result,
    holdout_result=holdout_result,
)

# Warns if test/train ratio < 0.5 or holdout/train ratio < 0.5
```

---

### 5. Sample Size Bias

**What it is:**
Drawing conclusions from insufficient data, leading to high variance and false positives.

**Minimum Requirements:**
- **Trades:** ≥ 50 trades (preferably ≥ 100)
- **Duration:** ≥ 90 days (preferably ≥ 180 days)
- **Market Conditions:** Multiple regimes (bull, bear, sideways)

**How we prevent it:**

```python
bias_detector = BiasDetector(
    min_trades=50,
    min_days=90,
    min_confidence_level=0.95,
)

bias_result = bias_detector.detect_all_biases(backtest_result)

# Automatically checks:
# - Total trades >= min_trades
# - Duration >= min_days
# - Calculates confidence intervals for Sharpe ratio
# - Warns if standard error is too high
```

**Confidence Intervals:**
```python
# Sharpe ratio standard error (simplified)
sharpe_std_error = 1.0 / sqrt(num_trades)

# For 50 trades: std_error = 0.14
# For 100 trades: std_error = 0.10
# For 200 trades: std_error = 0.07

# If std_error > 0.3, results are unreliable
```

---

### 6. Regime Bias

**What it is:**
Strategy only works in specific market conditions (e.g., bull markets) but fails in others.

**How we prevent it:**

**Regime Analysis:**
```python
from polytrader.backtest.regime import RegimeAnalyzer

regime_analyzer = RegimeAnalyzer()
regime_result = regime_analyzer.analyze_regimes(
    backtest_result=result,
    regime_timeline=regime_timeline,
)

# Check performance across regimes
for regime, perf in regime_result.regime_performance.items():
    print(f"{regime}: Sharpe={perf.sharpe_ratio}, Win Rate={perf.win_rate}")
```

**Requirements:**
- Strategy should be profitable in ≥ 50% of regimes
- Sharpe ratio shouldn't vary by > 2x across regimes
- Should work in both high and low volatility periods

**Regime-Adjusted Metrics:**
```python
# Penalize strategies that only work in one regime
regime_consistency = positive_regimes / total_regimes

if regime_consistency < 0.5:
    logger.warning("Strategy only profitable in specific regimes")
    # Apply penalty to competition score
```

---

### 7. Selection Bias in Market Filters

**What it is:**
Filtering markets based on criteria that implicitly use future information or cherry-pick winners.

**Examples:**
- ❌ Filter out markets that "resolved unfavorably"
- ❌ Filter out markets with "low win rate"
- ❌ Only trade markets in categories that performed well historically
- ✅ Filter by liquidity (known in advance)
- ✅ Filter by time to close (known in advance)
- ✅ Filter by category preference (if consistent)

**How we prevent it:**

**Filter Tracking:**
```python
from polytrader.backtest.filter_tracking import MarketFilterTracker

filter_tracker = MarketFilterTracker()

# Record filter decisions
for market in all_markets:
    if market.liquidity < min_liquidity:
        filter_tracker.record_filter(
            market=market,
            strategy_name="my_strategy",
            reason="low_liquidity",
            metadata={"liquidity": market.liquidity},
        )

# Validate filters are ex-ante
is_valid = filter_tracker.validate_filters_ex_ante("my_strategy")

# Analyze filter bias
analysis = filter_tracker.analyze_filter_bias("my_strategy")
# Warns if > 50% of markets are filtered
```

**Allowed Filters (Ex-Ante):**
- Category (if consistent preference)
- Market type (binary, categorical, etc.)
- Liquidity (current, not future)
- Volume (current, not future)
- Time to close
- Market start/end dates

**Disallowed Filters (Look-Ahead):**
- Historical performance
- Resolution outcome
- Win rate on similar markets
- Drawdown on similar markets
- "Markets that worked well"

---

## Using the Bias Detection System

### Basic Usage

```python
from polytrader.backtest.bias_detection import BiasDetector

# Initialize detector with your requirements
bias_detector = BiasDetector(
    min_trades=50,
    min_days=90,
    max_overfitting_score=1.5,
    min_confidence_level=0.95,
)

# Run all bias checks
bias_result = bias_detector.detect_all_biases(
    backtest_result=backtest_result,
    walk_forward_result=walk_forward_result,
    markets_included={"open": 30, "closed": 50, "resolved": 20},
)

# Check if valid
if not bias_result.is_valid():
    print("CRITICAL BIASES DETECTED:")
    for warning in bias_result.warnings:
        print(f"  - {warning}")
    
    # Don't deploy this strategy!
    return

# Check individual biases
if bias_result.has_survivorship_bias:
    print("Survivorship bias detected")

if bias_result.has_overfitting:
    print(f"Overfitting score: {bias_result.metrics['overfitting_score']}")

if bias_result.has_insufficient_sample:
    print(f"Only {bias_result.metrics['trade_count']} trades")
```

### Agent Competition Integration

The agent competition system automatically runs bias detection:

```python
from polytrader.agents.backtest_runner import AgentBacktestRunner, AgentBacktestConfig

config = AgentBacktestConfig(
    start_date=datetime(2024, 1, 1),
    end_date=datetime(2024, 12, 31),
    initial_capital=Decimal("10000"),
    require_walk_forward=True,  # Automatic overfitting detection
    max_overfitting_score=1.5,  # Disqualify if exceeded
)

runner = AgentBacktestRunner(agent_registry, competition=competition)
result = runner.run_all_agents(config)

# Check for disqualified agents
for ranking in result.leaderboard.rankings:
    if ranking.is_disqualified:
        print(f"{ranking.agent_name} disqualified: {ranking.disqualification_reason}")
    
    if ranking.overfitting_score > 1.5:
        print(f"{ranking.agent_name} overfitting score: {ranking.overfitting_score}")
```

---

## Best Practices

### 1. Always Use Walk-Forward Analysis

```python
# Don't just run a single backtest
result = backtest(strategy, start_date, end_date)  # ❌

# Use walk-forward analysis
wf_analyzer = WalkForwardAnalyzer()
wf_result = wf_analyzer.run_walk_forward(
    strategies=[strategy],
    start_date=start_date,
    end_date=end_date,
    train_period=timedelta(days=90),
    test_period=timedelta(days=30),
)  # ✅
```

### 2. Reserve a Holdout Period

```python
# Never optimize or look at this data during development
HOLDOUT_START = datetime(2024, 10, 1)
HOLDOUT_END = datetime(2024, 12, 31)

# Only use for final validation before deployment
```

### 3. Document Your Filters

```python
class MyStrategy(BaseStrategy):
    """
    Market Selection Criteria (Ex-Ante):
    - Liquidity > $10,000 (known at decision time)
    - Category: Politics, Sports (consistent preference)
    - Time to close: 7-30 days (known at decision time)
    
    Rationale:
    - High liquidity ensures we can enter/exit without slippage
    - Politics/Sports have more predictable patterns
    - 7-30 days provides enough time for edge to materialize
    """
```

### 4. Test Across Multiple Time Periods

```python
# Test on different years
for year in [2022, 2023, 2024]:
    result = backtest(strategy, f"{year}-01-01", f"{year}-12-31")
    print(f"{year}: Sharpe={result.sharpe_ratio}")

# If performance varies widely (e.g., 2.0, 0.5, 1.8), strategy may not be robust
```

### 5. Use Regime Analysis

```python
# Ensure strategy works in different market conditions
regime_result = regime_analyzer.analyze_regimes(result, regime_timeline)

# Check performance in each regime
for regime in [MarketRegime.TRENDING, MarketRegime.MEAN_REVERTING, MarketRegime.VOLATILE]:
    perf = regime_result.regime_performance.get(regime)
    if perf and perf.sharpe_ratio < 0:
        logger.warning(f"Strategy fails in {regime} regime")
```

---

## Common Pitfalls

### ❌ "My strategy has 95% win rate and 5.0 Sharpe!"

**Red flags:**
- Probably look-ahead bias or overfitting
- Real strategies rarely exceed 2.0 Sharpe
- 95% win rate suggests cherry-picking trades

**Check:**
- Run walk-forward analysis
- Verify no future data is used
- Check sample size (< 30 trades?)

### ❌ "I tested 500 parameter combinations and found the best one"

**Problem:**
- Multiple hypothesis testing
- 5% of random strategies will look good by chance
- With 500 tests, you'll find 25 "good" strategies by pure luck

**Solution:**
- Use holdout period for final validation
- Apply Bonferroni correction
- Prefer simple strategies with few parameters

### ❌ "My strategy works great on 2024 data"

**Problem:**
- Single time period may not be representative
- 2024 might have unique market conditions

**Solution:**
- Test on multiple years
- Use walk-forward analysis
- Check regime robustness

---

## Summary Checklist

Before deploying a strategy, verify:

- [ ] Tested on ALL markets (not just open/successful ones)
- [ ] No look-ahead bias (only data available at decision time)
- [ ] Walk-forward analysis shows overfitting_score < 1.5
- [ ] Minimum 50 trades and 90 days of data
- [ ] Works across multiple market regimes
- [ ] Market filters are ex-ante (known in advance)
- [ ] Tested on holdout period (never used during development)
- [ ] Performance is consistent across multiple time periods
- [ ] Sharpe ratio < 3.0 (higher values are suspicious)
- [ ] Win rate < 80% (higher values suggest cherry-picking)

---

## References

- **Advances in Financial Machine Learning** by Marcos López de Prado
- **Evidence-Based Technical Analysis** by David Aronson
- **Quantitative Trading** by Ernest Chan

---

## Getting Help

If you're unsure whether your strategy has bias issues:

1. Run the full bias detection suite
2. Review warnings carefully
3. Check the agent competition leaderboard for disqualifications
4. Compare your metrics to other agents
5. Ask: "Could I have known this information at decision time?"
