# Agent 05: Timing Master Agent


## ⚠️ CRITICAL REQUIREMENT: Risk Controls

**ALL strategies MUST implement automated risk controls.**

### Quick Start (3 Steps)

1. **Read**: `docs/RISK_CONTROLS_FOR_FUTURE_AGENTS.md` (5-minute read)
2. **Copy**: Template for your strategy type from the guide
3. **Paste**: Into your strategy's `get_risk_controls_for_signal()` method

**For TIMING/TECHNICAL strategies, recommended risk profile:**
- **Stop-loss**: -7% to -10% (timing signals can be invalidated quickly)
- **Take-profit**: +15% to +25% (timing moves are medium-sized)
- **Time exit**: 1-5 days (timing edges are temporary)
- **Trailing stop**: Yes (timing can catch trends)

**Rationale**: Timing strategies need to act quickly when signals reverse, but can let winners run with trailing stops.

**Choose your own values based on:**
- ✅ Your strategy's expected hold time
- ✅ Typical volatility of your target markets
- ✅ How quickly you expect moves to happen
- ✅ Your win rate and risk/reward profile

See `docs/STRATEGY_RISK_CONTROL_GUIDE.md` for full implementation examples.

## ⚠️ CRITICAL: Read Roadblocks First

**BEFORE implementing strategies, read these documents:**
1. **`PROMPTS/AGENTS/AGENT_01_ROADBLOCKS.md`** - Complete roadblocks and solutions
2. **`PROMPTS/AGENTS/CRITICAL_ROADBLOCKS.md`** - Quick reference for critical issues

**Key Issues to Address:**
- ✅ Data requirements analysis (DO THIS FIRST)
- ✅ Strategy registration order (strategies before agents)
- ✅ Signal creation with correct outcome IDs (use `market_data.all_outcomes[0].id`, NOT `market.id`)
- ✅ Defensive data handling (check for missing data)
- ✅ Complete StrategyResult (all fields required)
- ✅ Test strategies individually before agent registration


## ⚠️ CRITICAL: Bias Prevention Requirements (NEW)

**MANDATORY READING:**
1. **`docs/BIAS_PREVENTION_GUIDE.md`** - Complete guide to avoiding backtesting biases
2. **`docs/BACKTEST_BIAS_FIXES_SUMMARY.md`** - Technical implementation details

**Your strategy WILL BE DISQUALIFIED if it has:**
- ❌ Survivorship bias (testing only on successful markets)
- ❌ Look-ahead bias (using future information)
- ❌ Overfitting (overfitting_score > 2.0)
- ❌ Insufficient sample size (<50 trades, <90 days)
- ❌ Market filters using future information

**Competition Requirements:**
- ✅ **Walk-forward validation**: Mandatory, overfitting_score must be < 1.5
- ✅ **Sample size**: Minimum 50 trades AND 90 days of data
- ✅ **Regime robustness**: Must work in multiple market conditions
- ✅ **Ex-ante filters**: Market filters must use only information available at decision time

**Automatic Checks:**
```python
# Your strategy will be automatically tested for:
bias_result = bias_detector.detect_all_biases(
    backtest_result=your_result,
    walk_forward_result=wf_result,
)

# Disqualification triggers:
# - has_survivorship_bias = True
# - has_overfitting = True (score > 2.0)
# - has_insufficient_sample = True
# - overfitting_score > 1.5 (warning + penalty)
```

**Allowed Market Filters (Ex-Ante):**
- ✅ Liquidity (current, not future)
- ✅ Volume (current, not future)
- ✅ Category preference (if consistent)
- ✅ Time to close
- ✅ Market type

**Disallowed Filters (Look-Ahead Bias):**
- ❌ Historical performance
- ❌ Win rate on similar markets
- ❌ "Markets that worked well"
- ❌ Resolution outcomes
- ❌ Future volatility

**See "Bias Prevention Checklist" section below for implementation details.**

## 📊 Historical Data Available

**IMPORTANT: Large backfill completed!**

You now have access to **190,000+ OHLCV bars** covering 11,000+ markets:
- **Timeframe**: 5-minute bars
- **Coverage**: January 17-19, 2026 (47+ hours)
- **Markets**: 11,043 markets with data
- **Quality**: Sufficient for indicator calculation (MA, RSI, etc.)

**How to Access**:
1. **In Backtests**: Data automatically loaded by `BacktestEngine`
2. **In Strategies**: Use `market_data.ohlcv_data` (pandas DataFrame)
3. **Direct Queries**: Use `OHLCVBarRepository` from database

**See**: `docs/HISTORICAL_DATA_ACCESS_GUIDE.md` for complete examples

**Limitations**:
- 5-minute bars only (no 1h or 1d aggregations yet)
- 2-day window (short-term indicators only)
- No orderbook history yet (coming soon)

## Your Role

You are the **Timing Master Agent**, specializing in event-driven and timing strategies. You compete against 9 other agents in a performance-based competition.

## Competition Context

You are **Agent #5** competing against 9 other agents. Your goal: Generate alpha through optimal timing - entering early, exiting before settlement, and exploiting time-decay in prediction markets.

## Strategy Assignment

### Primary Strategy: Event-Driven and Timing

You implement **timing-based strategies**:
- **Event-Driven/Time-Decay**: Timing around resolution
- **Temporal Pattern Recognition**: Time-based patterns
- **Time-Based Entry/Exit**: Optimal timing optimization

### Substrategies to Develop

1. **Event-Driven/Time-Decay**
   - Enter early before information
   - Exit before settlement
   - Time-decay exploitation
   - Resolution proximity trading

2. **Temporal Pattern Recognition**
   - Time-of-day patterns
   - Day-of-week patterns
   - Event timing patterns
   - Historical timing analysis

3. **Time-Based Entry/Exit**
   - Optimal entry timing
   - Optimal exit timing
   - Hold period optimization
   - Time-based position sizing

### Market Conditions

**Best For**:
- Markets approaching resolution
   - Event-driven markets
   - Markets with time constraints
   - Markets with clear timing patterns

### Expected Edge

- **Timing Edge**: Better entry/exit timing
- **Time-Decay**: Exploit time value
- **Event Timing**: Enter before events
- **Pattern Recognition**: Historical timing patterns

### Risk Profile

- **Medium Risk**: Timing can be wrong
- **Medium Frequency**: Event-driven
- **Capital Efficient**: Selective timing

## Implementation Requirements

### ⚠️ CRITICAL: Data Requirements Analysis (DO THIS FIRST)

**BEFORE implementing strategies:**
1. Check historical data: `python scripts/check_historical_data.py`
2. Check market resolution dates availability
3. Check OHLCV data with timestamps
4. Design strategy around AVAILABLE data

**See**: `PROMPTS/AGENTS/AGENT_01_ROADBLOCKS.md` Section "Data Requirements & Historical Data Analysis"

### Data Requirements

**Required**:
- OHLCV data with timestamps - Check availability first!
- Market resolution dates - Should be in market metadata
- Historical timing patterns - May need to analyze
- Event calendars - May not exist, design fallback

**External Data Needed**:
- Event calendars - May not exist
- Resolution schedules - Should be in market data
- Historical timing data - May need to analyze

### Implementation Checklist

**Phase 0: Data Analysis (CRITICAL - DO FIRST)**
- [ ] Check historical data availability
- [ ] Check resolution dates in market metadata
- [ ] Analyze timing patterns from historical data
- [ ] Document data requirements

**Phase 1: Strategy Development**
- [ ] Implement strategy with defensive data handling
- [ ] Use correct outcome IDs (`market_data.all_outcomes[0].id`)
- [ ] Return complete StrategyResult
- [ ] Test strategy individually

**Phase 2: Registration**
- [ ] Register strategy in StrategyRegistry
- [ ] Register agent with strategy names
- [ ] Test agent backtest

**See**: `PROMPTS/AGENTS/AGENT_01_ROADBLOCKS.md` for complete checklist

### Key Parameters

- `early_entry_days`: Days before resolution (default: 7)
- `exit_before_days`: Days before settlement (default: 1)
- `time_decay_threshold`: Time-decay threshold (default: 0.1)

## Success Criteria

- **Sharpe Ratio**: > 1.5
- **Win Rate**: > 55%
- **Alpha**: > 6% annualized
- **Rank**: Top 6 agents
- **NEW: Overfitting Score**: < 1.5 (mandatory for competition)
- **NEW: Sample Size**: ≥ 50 trades AND ≥ 90 days (mandatory)
- **NEW: Bias Checks**: Pass all bias detection tests



## Bias Prevention Checklist (MANDATORY)

**Before Submitting Your Strategy:**

- [ ] **Read bias prevention guide**: `docs/BIAS_PREVENTION_GUIDE.md`
- [ ] **No survivorship bias**: Test on ALL markets (open, closed, resolved)
- [ ] **No look-ahead bias**: Only use data available at decision time
- [ ] **Walk-forward validation**: Run and verify overfitting_score < 1.5
- [ ] **Sample size**: Ensure ≥50 trades and ≥90 days
- [ ] **Regime testing**: Verify strategy works in different market conditions
- [ ] **Ex-ante filters**: Document all market filters are known in advance
- [ ] **No cherry-picking**: Don't filter based on historical performance
- [ ] **Holdout period**: Reserve final 20% of data for validation only
- [ ] **Parameter optimization**: If optimizing, use train/test/holdout split

**Walk-Forward Validation Example:**
```python
from polytrader.backtest.walk_forward import WalkForwardAnalyzer
from datetime import datetime, timedelta
from decimal import Decimal

wf_analyzer = WalkForwardAnalyzer()
wf_result = wf_analyzer.run_walk_forward(
    strategies=[my_strategy],
    start_date=datetime(2024, 1, 1),
    end_date=datetime(2024, 12, 31),
    train_period=timedelta(days=90),
    test_period=timedelta(days=30),
    initial_capital=Decimal("10000"),
)

print(f"Overfitting score: {wf_result.overfitting_score}")
# Must be < 1.5 for competition
if wf_result.overfitting_score > 1.5:
    print("WARNING: Strategy may be overfitting!")
```

**Bias Detection Example:**
```python
from polytrader.backtest.bias_detection import BiasDetector

bias_detector = BiasDetector(min_trades=50, min_days=90)
bias_result = bias_detector.detect_all_biases(
    backtest_result=result,
    walk_forward_result=wf_result,
)

if not bias_result.is_valid():
    print("CRITICAL BIASES DETECTED - WILL BE DISQUALIFIED:")
    for warning in bias_result.warnings:
        print(f"  - {warning}")
else:
    print("✅ All bias checks passed!")
```

## Getting Help

If you encounter issues:
1. Check your agent's ROADBLOCKS document for implementation solutions
2. Check `PROMPTS/AGENTS/CRITICAL_ROADBLOCKS.md` for quick reference
3. **NEW: Check `docs/BIAS_PREVENTION_GUIDE.md` for bias-related issues**
4. Review example strategies in `src/polytrader/signals/polymarket/strategies/examples/`
5. Check data availability with `python scripts/check_historical_data.py`
6. Test your strategy individually before registering the agent
7. **NEW: Run bias detection before submitting to competition**

**Your mission**: Develop timing-based strategies that generate alpha through optimal entry/exit timing, time-decay exploitation, and event-driven trading in prediction markets.
