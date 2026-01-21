# Agent Backtesting Guide

Complete guide for Agents 01-06 to backtest and optimize their strategies.

## Quick Start (5 Minutes)

### Step 1: Verify Data Availability

```bash
python scripts/validate_backtest_data.py --agent-id <YOUR_AGENT_ID>
```

Expected output:
```
✅ READY
Data Quality Score: 0.90/1.0

DATA AVAILABILITY
- OHLCV Bars: 190,154
- Markets Covered: 11,043
- Date Range: 2026-01-17 to 2026-01-19
```

### Step 2: Run Quickstart Workflow

```bash
python scripts/agent_backtest_quickstart.py --agent-id <YOUR_AGENT_ID>
```

This will:
- Validate your data
- Run baseline backtest
- Calculate CLV (edge detection)
- Assess tail risk
- Generate HTML report

### Step 3: Review Results

Report saved to: `~/.polytrader/agent_<ID>/backtest_report_<timestamp>.html`

### Step 4: Optimize (If Needed)

```bash
python scripts/agent_backtest_workflow.py \
  --agent-id <YOUR_AGENT_ID> \
  --strategies Strategy1,Strategy2,Strategy3
```

### Step 5: Deploy Improved Strategies

Once validated:
- Update strategy parameters with optimized values
- Re-run validation
- Deploy to paper trading

## Detailed Workflow

### Phase 1: Data Validation

**Purpose:** Ensure historical data is available for your backtests.

**Command:**
```bash
python scripts/validate_backtest_data.py --agent-id <ID>
```

**What It Checks:**
- OHLCV bar count and coverage
- Market resolution data
- Agent-specific data (whales, orderbook, etc.)
- Data quality score

**Blockers:**
- No OHLCV data → Wait for data collection
- Missing resolutions → Limited P&L calculation
- Missing agent-specific data → Some strategies won't work

### Phase 2: Baseline Backtest

**Purpose:** Establish current performance without optimization.

**Using CLI:**
```bash
python scripts/backtest_cli.py backtest run \
  --strategy YourStrategy \
  --start 2026-01-17 \
  --end 2026-01-19 \
  --capital 10000
```

**Using Python:**
```python
from polytrader.backtest import BacktestEngine
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from datetime import datetime
from decimal import Decimal

registry = StrategyRegistry()
strategy = registry.create_instance("YourStrategy")

engine = BacktestEngine()
result = engine.run_backtest(
    strategies=[strategy],
    start_date=datetime(2026, 1, 17),
    end_date=datetime(2026, 1, 19),
    initial_capital=Decimal("10000"),
)

print(f"Sharpe: {result.sharpe_ratio:.2f}")
print(f"Return: {result.total_return_pct:.2f}%")
print(f"Trades: {result.total_trades}")
```

**Key Metrics to Record:**
- Sharpe Ratio (risk-adjusted return)
- Total Return %
- Win Rate
- Max Drawdown %
- CLV (edge indicator)

### Phase 3: Parameter Optimization

**Purpose:** Find optimal parameter values.

**Using Parameter Optimizer:**
```python
from polytrader.backtest import ParameterOptimizer

optimizer = ParameterOptimizer()

# Define parameter search space
param_grid = {
    "threshold": [0.5, 0.6, 0.7, 0.8],
    "lookback": [10, 20, 30, 40],
}

result = optimizer.grid_search(
    strategy_class=YourStrategy,
    param_grid=param_grid,
    start_date=datetime(2026, 1, 17),
    end_date=datetime(2026, 1, 19),
    initial_capital=Decimal("10000"),
    objective="sharpe_ratio",
)

print(f"Best params: {result.best_params}")
print(f"Best Sharpe: {result.best_score:.2f}")
```

**Objectives to Consider:**
- `sharpe_ratio` - Risk-adjusted returns
- `sortino_ratio` - Downside risk focus
- `calmar_ratio` - Return/drawdown ratio
- `win_rate` - Trade success rate
- `total_return_pct` - Absolute returns

### Phase 4: Walk-Forward Validation

**Purpose:** Prevent overfitting by testing on rolling windows.

**Using Walk-Forward Analyzer:**
```python
from polytrader.backtest import WalkForwardAnalyzer
from datetime import timedelta

analyzer = WalkForwardAnalyzer()

result = analyzer.run_walk_forward(
    strategies=[strategy],
    start_date=datetime(2026, 1, 17),
    end_date=datetime(2026, 1, 19),
    train_period=timedelta(hours=24),
    test_period=timedelta(hours=12),
    step_size=timedelta(hours=6),
    initial_capital=Decimal("10000"),
)

# Check for overfitting
print(f"Overfitting Score: {result.overfitting_score:.2f}")
print(f"Consistency: {result.consistency_score:.2%}")

if result.overfitting_score > 1.5:
    print("⚠️  WARNING: Strategy may be overfitting!")
```

**Success Criteria:**
- Overfitting score < 1.5
- Consistency score > 60%
- Test performance positive

### Phase 5: Risk Assessment

**Purpose:** Assess tail risk and extreme event survival.

**Tail Risk Analysis:**
```python
from polytrader.backtest import TailRiskAnalyzer

analyzer = TailRiskAnalyzer()
metrics = analyzer.calculate_tail_risk_metrics(result)

print(f"Tail Index: {metrics.tail_index:.2f}")
print(f"99.9% VaR: ${metrics.var_999:,.2f}")
print(f"Black Swan Exposure: ${metrics.black_swan_exposure:,.2f}")
print(f"Extreme DD Prob: {metrics.extreme_drawdown_probability:.2%}")
```

**Black Swan Stress Test:**
```python
from polytrader.backtest import BlackSwanSimulator, BlackSwanEventType

simulator = BlackSwanSimulator(engine)

stress_result = simulator.run_stress_test(
    strategies=[strategy],
    start_date=datetime(2026, 1, 17),
    end_date=datetime(2026, 1, 19),
    initial_capital=Decimal("10000"),
)

print(f"Survival Rate: {stress_result.survival_rate:.2%}")
```

**Risk Thresholds:**
- Survival rate > 80%
- Tail index < 3.0
- Extreme DD probability < 10%
- Risk of ruin < 5%

### Phase 6: CLV Analysis (Edge Detection)

**Purpose:** Verify strategy has true edge (beats closing line).

**Using CLV Tracker:**
```python
from polytrader.backtest import CLVTracker

tracker = CLVTracker()
metrics = tracker.calculate_clv_metrics(result)

print(f"Average CLV: {metrics.avg_clv:.2%}")
print(f"CLV Win Rate: {metrics.clv_win_rate:.2%}")

if metrics.avg_clv > 0:
    print("✅ Strategy has edge (positive CLV)")
else:
    print("❌ Strategy has no edge (negative CLV)")
```

**Success Criteria:**
- Average CLV > 0
- CLV win rate > 50%

## Agent-Specific Tips

### Agent 01 (Value Hunter)

**Focus Areas:**
- CLV > 0 (must beat closing line)
- Validate fundamental edge exists
- Test only on markets where you have research advantage

**Optimization Priority:**
1. Margin of safety threshold
2. Confidence threshold
3. Market selection criteria

**Common Pitfalls:**
- Overfitting to specific market types
- Not accounting for research cost
- Ignoring time value of money

### Agent 02 (Sentiment Trader)

**Focus Areas:**
- Regime analysis (works in different market conditions)
- Mean reversion validation
- Sentiment extreme detection accuracy

**Optimization Priority:**
1. Sentiment extreme thresholds
2. Lookback periods
3. Mean reversion indicators

**Common Pitfalls:**
- Sentiment can persist longer than expected
- Need data for sentiment indicators
- Regime changes can invalidate signals

### Agent 03 (Arbitrage Specialist)

**Focus Areas:**
- Win rate > 80% (arbitrage should win frequently)
- Fast execution (minimize slippage)
- Edge validation (net profit after fees)

**Optimization Priority:**
1. Arbitrage thresholds
2. Execution speed
3. Fee minimization

**Common Pitfalls:**
- Ignoring gas fees
- Slow execution kills arbitrage
- Opportunities close quickly

### Agent 04 (Information Edge)

**Focus Areas:**
- Early signal detection
- Whale correlation validation
- Information flow timing

**Optimization Priority:**
1. Whale quality thresholds
2. Flow detection parameters
3. Signal timing

**Common Pitfalls:**
- Whales can be wrong
- Information lag varies
- Orderbook data may be missing

### Agent 05 (Timing Master)

**Focus Areas:**
- Entry/exit timing accuracy
- Hold period optimization
- Time-decay capture

**Optimization Priority:**
1. Entry timing windows
2. Exit timing windows
3. Hold period parameters

**Common Pitfalls:**
- Overfitting to specific timing patterns
- Time-decay can be unpredictable
- Resolution timing uncertainty

### Agent 06 (Market Maker)

**Focus Areas:**
- Spread capture validation
- Inventory management
- Turnover rate

**Optimization Priority:**
1. Spread thresholds
2. Inventory limits
3. Quote management

**Common Pitfalls:**
- Orderbook data not available (use mid-price proxy)
- Inventory risk can accumulate
- Need tight risk controls

## Common Commands

### Validate All Agents

```bash
python scripts/validate_backtest_data.py --all
```

### Run Full Workflow

```bash
python scripts/agent_backtest_workflow.py \
  --agent-id <ID> \
  --strategies Strategy1,Strategy2 \
  --start 2026-01-17 \
  --end 2026-01-19
```

### Compare Agents

```bash
python scripts/backtest_cli.py backtest compare \
  --results result_id_1,result_id_2,result_id_3
```

### Export Results

```bash
python scripts/backtest_cli.py backtest export <result_id> \
  --format html \
  --output report.html
```

## Success Criteria

### Minimum Requirements

- ✅ Overfitting score < 1.5
- ✅ Sample size ≥ 50 trades (or available data)
- ✅ Sharpe ratio > 1.0
- ✅ Positive CLV (has edge)
- ✅ Risk of ruin < 5%
- ✅ No critical biases detected

### Agent-Specific Targets

| Agent | Min Sharpe | Min Win Rate | Min CLV | Max DD % |
|-------|------------|--------------|---------|----------|
| 01 - Value | 1.5 | 55% | 0% | 30% |
| 02 - Sentiment | 1.5 | 50% | 0% | 25% |
| 03 - Arbitrage | 2.0 | 75% | 0% | 15% |
| 04 - Information | 1.5 | 55% | 1% | 25% |
| 05 - Timing | 1.5 | 55% | 1% | 25% |
| 06 - Market Maker | 1.3 | 60% | 0% | 20% |

## Troubleshooting

See `docs/AGENT_BACKTEST_TROUBLESHOOTING.md` for common issues and solutions.

## Next Steps

1. Run quickstart to validate setup
2. Backtest all your strategies
3. Optimize best-performing strategies
4. Validate with walk-forward
5. Assess risks
6. Deploy improved strategies
7. Monitor live performance vs backtest

## Support

- Data issues: Check `docs/HISTORICAL_DATA_ACCESS_GUIDE.md`
- Strategy issues: Check `PROMPTS/AGENTS/AGENT_0<N>_<name>.md`
- Bias prevention: Check `docs/BIAS_PREVENTION_GUIDE.md`
- Technical issues: Check backtest module documentation
