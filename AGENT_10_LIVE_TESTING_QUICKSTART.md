# Agent 10 Live Testing - Quick Start

## ✅ All Integration Tests Pass

The system is ready for live market testing!

## Quick Start (3 Steps)

### Step 1: Run Integration Tests

```bash
python3 scripts/test_agent10_live_markets.py
```

**Expected Output:**
```
✅ All integration tests passed!
```

### Step 2: Start Live Trading

```bash
# Option A: Use convenience script
./scripts/start_agent10_live_trading.sh

# Option B: Manual start
export USE_KELLY_BET_SIZING=true
export USE_ENHANCED_EDGE_ESTIMATION=true
export EDGE_USE_CONSERVATIVE=true
python3 scripts/run_trader.py
```

### Step 3: Monitor Activity

**In a separate terminal:**

```bash
# Option A: Use monitoring script
./scripts/monitor_agent10_live.sh

# Option B: Manual monitoring
tail -f logs/polytrader.log | grep -E "edge|kelly|outcome"
```

## What You Should See

### 1. Edge Estimates (Every Signal)
```
enhanced_edge_estimate strategy=... raw_edge=0.05 adjusted_edge=0.03 confidence=0.65
```

### 2. Volatility Calculations (Non-Zero)
```
calculate_volatility market_id=... volatility=0.15
```

### 3. Bot Activity Detection
```
detect_bot_activity market_id=... bot_activity=0.3
```

### 4. Kelly Adjustments (When Confidence < 0.7)
```
kelly_reduced_for_edge_uncertainty strategy=... original_kelly=0.08 adjusted_kelly=0.06
```

### 5. Outcome Recording (When Markets Resolve)
```
edge_outcome_recorded strategy=... estimated_edge=0.03 realized_pnl=50.00
```

## Verification Commands

### Check Edge Estimates
```bash
grep "enhanced_edge_estimate" logs/polytrader.log | tail -10
```

### Check Kelly Adjustments
```bash
grep "kelly_reduced_for_edge_uncertainty" logs/polytrader.log | tail -10
```

### Check Outcome Recording
```bash
grep "edge_outcome_recorded" logs/polytrader.log | tail -10
```

### Check Volatility (Should Not Be 0.0)
```bash
grep "volatility" logs/polytrader.log | grep -v "volatility_factor" | tail -10
```

### Check Bot Activity (Should Not Be 0.0)
```bash
grep "bot_activity" logs/polytrader.log | tail -10
```

## Troubleshooting

### No Edge Estimates Appearing

1. **Check Kelly engine is enabled:**
   ```bash
   grep "kelly_engine_enabled" logs/polytrader.log
   ```

2. **Check for errors:**
   ```bash
   grep -i "error\|failed" logs/polytrader.log | tail -20
   ```

3. **Verify environment variables:**
   ```bash
   echo $USE_KELLY_BET_SIZING
   echo $USE_ENHANCED_EDGE_ESTIMATION
   ```

### Volatility is 0.0

1. **Check OHLCV data:**
   ```bash
   psql -d polytrader -c "SELECT COUNT(*) FROM ohlcv_bars;"
   ```

2. **Check market has history:**
   ```bash
   psql -d polytrader -c "SELECT market_id, COUNT(*) FROM ohlcv_bars GROUP BY market_id ORDER BY COUNT(*) DESC LIMIT 10;"
   ```

### No Outcome Recording

1. **Check ResolutionMonitor has Kelly engine:**
   ```bash
   grep "resolution_monitor_initialized_with_kelly" logs/polytrader.log
   ```

2. **Check for resolution processing:**
   ```bash
   grep "market_resolved\|position_settled" logs/polytrader.log | tail -10
   ```

## Expected Timeline

- **0-5 minutes**: System starts, Kelly engine initializes
- **5-15 minutes**: First signals generated, edge estimates calculated
- **15-30 minutes**: First Kelly adjustments (if confidence < 0.7)
- **When markets resolve**: Outcome recording happens

## Success Criteria

✅ **System is working if you see:**
- Edge estimates being calculated (not 0.0)
- Volatility values are non-zero
- Bot activity scores calculated
- Kelly adjustments for low confidence edges
- Outcome recording when markets resolve

## Next Steps After Testing

1. **Review Edge Estimate Accuracy**
   - Compare estimated vs realized edge
   - Check if estimates improve over time

2. **Analyze Kelly Adjustments**
   - How often are adjustments triggered?
   - What's the average confidence score?

3. **Validate Outcome Recording**
   - Are all resolved markets recording outcomes?
   - Check adaptive learning is working

4. **Tune Parameters** (if needed)
   - Adjust `min_edge_confidence` threshold
   - Tune `use_conservative_edge` behavior
   - Optimize volatility lookback period

---

**Ready?** Run: `./scripts/start_agent10_live_trading.sh`
