# Kelly Paper Trading - ENABLED (Half Kelly)

**Date**: 2026-01-21  
**Mode**: Paper Trading  
**Kelly Configuration**: Half Kelly (0.5 base fraction)  
**Status**: 🟢 READY TO START

---

## Configuration Applied

### Kelly Parameters

```bash
USE_KELLY_BET_SIZING=true
KELLY_BASE_FRACTION=0.5              # Half Kelly (50% of full Kelly)
KELLY_MAX_BET_FRACTION=0.10          # Max 10% per bet
KELLY_MAX_TOTAL_EXPOSURE=0.30        # Max 30% total exposure
KELLY_MIN_EDGE_THRESHOLD=0.02        # Min 2% edge required
KELLY_TRANSACTION_COST_RATE=0.02     # 2% transaction costs
KELLY_MAX_LIQUIDITY_UTILIZATION=0.10 # Use max 10% of orderbook
```

### What This Means

**Half Kelly (0.5)**:
- Uses 50% of the Kelly-recommended position size
- More conservative than full Kelly
- Reduces variance while maintaining good growth
- Industry standard for professional traders

**Position Sizing Example**:
- Full Kelly recommends: 20% of bankroll
- Half Kelly uses: 10% of bankroll
- Max bet cap: 10% (enforced separately)
- **Actual position**: min(10%, 10%) = **10% of bankroll**

**Risk Limits**:
- Maximum single bet: 10% of bankroll
- Maximum total exposure: 30% of bankroll
- Only bet when edge > 2% (after fees)

---

## How to Start

### Option 1: Quick Start (Recommended)

```bash
# Start paper trading with Kelly enabled
./scripts/start_kelly_paper_trading.sh
```

This will:
1. Set all Kelly environment variables
2. Check database for markets
3. Start the trading loop
4. Log everything to `logs/kelly_paper_trading_TIMESTAMP.log`

### Option 2: Manual Start

```bash
# Set environment variables
export USE_KELLY_BET_SIZING=true
export KELLY_BASE_FRACTION=0.5
export KELLY_MAX_BET_FRACTION=0.10
export KELLY_MAX_TOTAL_EXPOSURE=0.30
export PAPER_TRADING=true

# Start trading loop
python -m polytrader.orchestration.trading_loop
```

---

## How to Monitor

### Real-Time Dashboard

```bash
# Start the monitoring dashboard (in another terminal)
python scripts/monitor_kelly_paper_trading.py
```

This displays:
- Open positions count
- Total exposure
- Unrealized P&L
- Position details
- Refreshes every 10 seconds

### Watch Logs

```bash
# Watch all Kelly activity
tail -f logs/kelly_paper_trading_*.log | grep "kelly_"

# Watch for errors
tail -f logs/kelly_paper_trading_*.log | grep -i "error"

# Watch position sizes
tail -f logs/kelly_paper_trading_*.log | grep "recommended_size"

# Watch Kelly fractions
tail -f logs/kelly_paper_trading_*.log | grep "kelly_fraction"
```

### Key Metrics to Watch

```bash
# CLV (Closing Line Value) - should be positive
grep "clv" logs/kelly_paper_trading_*.log

# Edge calculations
grep "edge_after_fees" logs/kelly_paper_trading_*.log

# Kelly fractions used
grep "kelly_fraction" logs/kelly_paper_trading_*.log

# Warnings (position caps, constraints, etc.)
grep "warning" logs/kelly_paper_trading_*.log
```

---

## What to Expect

### Normal Behavior

**Kelly Fractions**:
- Typical range: 0.05 - 0.15 (5% - 15% of bankroll)
- With half Kelly: multiply by 0.5
- Actual positions: 2.5% - 7.5% of bankroll (typical)

**Edge Calculations**:
- Edge before fees: 0.02 - 0.15 (2% - 15%)
- Edge after fees: Must be positive to bet
- If edge after fees ≤ 0: Kelly returns size = 0

**Position Sizes**:
- Small positions: $10 - $100 (depends on bankroll)
- Medium positions: $100 - $500
- Large positions: $500 - $1000 (rare, requires strong edge)

### Warning Signs

**🟡 Acceptable Warnings**:
- `position_capped_by_max_bet` - Position reduced to max 10%
- `position_below_minimum` - Position too small, skipped
- `fees_eliminate_edge` - Edge too small after fees, skipped

**🔴 Concerning Warnings**:
- `kelly_engine_calculation_failed` - Error in Kelly calculation
- `excessive_total_exposure` - Total exposure > 30%
- `portfolio_variance_exceeded` - Too much correlation risk

**🚨 Critical Errors**:
- `kelly_engine_initialization_failed` - Kelly won't start
- Repeated calculation errors
- Database connection errors

---

## Performance Expectations

### First 24 Hours

**Goals**:
- System stability: 100% uptime
- Zero critical errors
- Kelly calculations running
- Signals generated (if markets available)

**Metrics**:
- Signals generated: 10-50 (depends on market activity)
- Orders created: 2-10 (depends on edge threshold)
- Kelly fractions: Should be reasonable (0.02-0.15)
- Execution time: < 5 seconds per signal

### First Week

**Goals**:
- Positive CLV (> 0%)
- Consistent Kelly usage
- No strategy failures
- Smooth operation

**Metrics**:
- Total trades: 20-100
- Win rate: 50-70% (expected range)
- CLV: +1% to +5% (good)
- Max drawdown: < 15%

### First Month

**Goals**:
- Profitable performance
- Stable Kelly fractions
- Learning loop working (correlations updating)
- Ready for live trading

**Metrics**:
- Total trades: 100-500
- Cumulative P&L: Positive
- Sharpe ratio: > 1.0
- CLV: Consistently positive

---

## Troubleshooting

### No Signals Generated

**Symptom**: Kelly engine running but no orders created

**Causes**:
1. No markets in database
2. All markets filtered out (low volume/liquidity)
3. No strategies firing

**Fixes**:
```bash
# Check markets in database
psql polytrader -c "SELECT COUNT(*) FROM markets WHERE status='open'"

# Fetch current markets
python -m polytrader.data.ingestion.backfill --limit 100 --status open

# Check strategy registry
python -c "from polytrader.signals.polymarket.strategies import StrategyRegistry; r = StrategyRegistry(); print(f'{len(r.get_all_strategies())} strategies registered')"
```

### All Kelly Sizes = 0

**Symptom**: Kelly always returns zero position size

**Causes**:
1. Edge after fees ≤ 0 (fees too high or edge too low)
2. Min edge threshold too high
3. Transaction cost rate too high

**Fixes**:
```bash
# Check edge calculations in logs
grep "edge_after_fees" logs/kelly_paper_trading_*.log | tail -20

# Lower min edge threshold
export KELLY_MIN_EDGE_THRESHOLD=0.01  # 1% instead of 2%

# Lower transaction cost rate if unrealistic
export KELLY_TRANSACTION_COST_RATE=0.01  # 1% instead of 2%
```

### Kelly Engine Won't Start

**Symptom**: Error on initialization

**Causes**:
1. Missing dependencies
2. Database connection failed
3. Configuration error

**Fixes**:
```bash
# Test Kelly import
python -c "from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine; print('OK')"

# Check database
psql polytrader -c "SELECT 1"

# Check logs for specific error
grep "kelly_engine_initialization_failed" logs/*.log
```

---

## Safety Features

### Automatic Protection

Kelly engine includes multiple safety layers:

1. **Per-Bet Cap**: No single bet > 10% of bankroll
2. **Total Exposure Cap**: Total positions < 30% of bankroll
3. **Min Edge Threshold**: Only bet when edge > 2%
4. **Liquidity Protection**: Max 10% of orderbook depth
5. **Minimum Bet Size**: Skip tiny positions
6. **Correlation Limits**: Reduce correlated positions
7. **Drawdown Adjustments**: Reduce sizing during drawdowns
8. **Tail Risk Management**: Account for fat tails

### Manual Controls

```bash
# Disable Kelly immediately (emergency)
export USE_KELLY_BET_SIZING=false
# Then restart trading loop

# Reduce Kelly aggressiveness
export KELLY_BASE_FRACTION=0.25  # Quarter Kelly (very conservative)

# Tighten risk limits
export KELLY_MAX_BET_FRACTION=0.05  # Max 5% per bet
export KELLY_MAX_TOTAL_EXPOSURE=0.20  # Max 20% total
```

---

## Success Criteria

### Week 1: System Validation

- [ ] Kelly engine runs 24/7 without crashes
- [ ] Signals generated and processed
- [ ] Orders created with Kelly sizing
- [ ] Metrics collected (Kelly fractions, edge, etc.)
- [ ] No critical errors

### Week 2-4: Performance Validation

- [ ] Positive CLV (> 0%)
- [ ] Kelly fractions reasonable (0.02-0.15 typical)
- [ ] Edge after fees consistently positive
- [ ] Position sizes within limits
- [ ] Total exposure < 30%
- [ ] Max drawdown < 20%

### Month 1: Production Readiness

- [ ] Cumulative P&L positive
- [ ] Sharpe ratio > 1.0
- [ ] CLV improving over time
- [ ] Correlation estimates stable
- [ ] Regime detection accurate
- [ ] Ready for live trading with real money

---

## Next Steps

### After 24 Hours

1. Review logs for any errors
2. Check Kelly fractions used
3. Verify edge calculations
4. Assess position sizes

### After 1 Week

1. Calculate CLV
2. Compare vs fixed sizing baseline
3. Analyze win rate and P&L
4. Tune parameters if needed

### After 1 Month

1. Full performance analysis
2. Backtest comparison
3. Risk assessment
4. Decision: proceed to live trading?

---

## Commands Quick Reference

```bash
# Start paper trading
./scripts/start_kelly_paper_trading.sh

# Monitor real-time
python scripts/monitor_kelly_paper_trading.py

# Watch logs
tail -f logs/kelly_paper_trading_*.log | grep "kelly_"

# Check status
python scripts/test_kelly_paper_trading.py

# Stop trading (Ctrl+C in trading loop terminal)

# Disable Kelly (emergency)
export USE_KELLY_BET_SIZING=false
```

---

## Support

### Documentation
- `KELLY_ENGINE_INTEGRATION_STATUS.md` - Complete integration guide
- `KELLY_INTEGRATION_ACTION_PLAN.md` - Implementation roadmap
- `KELLY_FLOW_DIAGRAM.md` - Visual architecture
- `KELLY_PAPER_TRADING_VALIDATION_REPORT.md` - Test results

### Scripts
- `scripts/start_kelly_paper_trading.sh` - Start paper trading
- `scripts/monitor_kelly_paper_trading.py` - Real-time monitoring
- `scripts/test_kelly_paper_trading.py` - Validation test

### Contact
- Check logs first: `logs/kelly_paper_trading_*.log`
- Review documentation in root directory
- All code is open source in this repo

---

**Paper Trading Enabled**: 2026-01-21  
**Configuration**: Half Kelly (0.5 base fraction)  
**Status**: 🟢 READY TO START  
**Risk**: LOW (paper trading, no real money)

**GO TIME! Start the trading loop and let Kelly do its magic.** 🚀
