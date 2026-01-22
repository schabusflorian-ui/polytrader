# Agent 10 Live Market Testing Guide

## Quick Start

### 1. Enable Features

```bash
export USE_KELLY_BET_SIZING=true
export USE_ENHANCED_EDGE_ESTIMATION=true
export EDGE_USE_CONSERVATIVE=true
export LOG_LEVEL=INFO
```

### 2. Run Integration Tests

```bash
python scripts/test_agent10_live_markets.py
```

This will:
- ✅ Test Kelly engine initialization
- ✅ Test TradePlanner integration
- ✅ Test ResolutionMonitor integration
- ✅ Verify all components are connected

### 3. Start Live Trading

```bash
python scripts/run_trader.py
```

### 4. Monitor Activity (Separate Terminal)

```bash
# Option 1: Use monitoring script
chmod +x scripts/monitor_agent10_live.sh
./scripts/monitor_agent10_live.sh

# Option 2: Manual monitoring
tail -f logs/polytrader.log | grep -E "edge|kelly|outcome"
```

## What to Monitor

### 1. Edge Estimates Being Calculated

**Look for:**
```
enhanced_edge_estimate strategy=... raw_edge=... adjusted_edge=... confidence=...
```

**Expected:** Should see these when signals are generated and Kelly engine calculates position sizes.

**If missing:** Check that `USE_ENHANCED_EDGE_ESTIMATION=true` and Kelly engine is enabled.

### 2. Volatility Calculations

**Look for:**
```
calculate_volatility market_id=... volatility=...
```

**Expected:** Should see volatility values (not 0.0) when edge estimates are calculated.

**If missing:** Check that `VolatilityCalculator` is initialized and OHLCV data is available.

### 3. Bot Activity Detection

**Look for:**
```
detect_bot_activity market_id=... bot_activity=...
```

**Expected:** Should see bot activity scores (0.0-1.0) when edge estimates are calculated.

**If missing:** Check that `BotActivityDetector` is initialized and orderbook data is available.

### 4. Kelly Adjustments for Low Confidence

**Look for:**
```
kelly_reduced_for_edge_uncertainty strategy=... original_kelly=... adjusted_kelly=... confidence=...
```

**Expected:** Should see this when edge confidence < 0.7.

**If missing:** Check that `use_conservative_edge=True` in KellyConfig.

### 5. Outcome Recording

**Look for:**
```
edge_outcome_recorded strategy=... estimated_edge=... realized_pnl=... position_size=...
```

**Expected:** Should see this when markets resolve and positions are settled.

**If missing:** Check that ResolutionMonitor has Kelly engine and outcome tracker is initialized.

## Verification Checklist

### Before Starting
- [ ] Kelly engine enabled (`USE_KELLY_BET_SIZING=true`)
- [ ] Edge estimation enabled (`USE_ENHANCED_EDGE_ESTIMATION=true`)
- [ ] Database has OHLCV data (for volatility)
- [ ] Data collection running (for live markets)
- [ ] Log file exists (`logs/polytrader.log`)

### During Testing
- [ ] Edge estimates being calculated
- [ ] Volatility values are non-zero
- [ ] Bot activity scores are calculated
- [ ] Kelly adjustments occur for low confidence
- [ ] Outcome recording happens on resolution

### After Testing
- [ ] Review edge estimate accuracy
- [ ] Check Kelly adjustment frequency
- [ ] Verify outcome recording worked
- [ ] Analyze adaptive learning impact

## Troubleshooting

### No Edge Estimates

**Problem:** `enhanced_edge_estimate` not appearing in logs.

**Solutions:**
1. Check Kelly engine is enabled: `echo $USE_KELLY_BET_SIZING`
2. Check edge estimation enabled: `echo $USE_ENHANCED_EDGE_ESTIMATION`
3. Verify KellyConfig has `use_enhanced_edge=True`
4. Check for errors: `grep -i error logs/polytrader.log | tail -20`

### Volatility is 0.0

**Problem:** Volatility calculations return 0.0.

**Solutions:**
1. Check OHLCV data exists: `psql -d polytrader -c "SELECT COUNT(*) FROM ohlcv_bars;"`
2. Verify VolatilityCalculator is initialized
3. Check lookback period (default 30 days)
4. Ensure market has sufficient price history

### Bot Activity is 0.0

**Problem:** Bot activity detection returns 0.0.

**Solutions:**
1. Check orderbook data exists (if available)
2. Verify BotActivityDetector is initialized
3. Check orderbook snapshots: `psql -d polytrader -c "SELECT COUNT(*) FROM orderbook_snapshots;"`
4. Note: Bot activity may be 0.0 if no orderbook data (uses proxy)

### No Outcome Recording

**Problem:** `edge_outcome_recorded` not appearing when markets resolve.

**Solutions:**
1. Check ResolutionMonitor has Kelly engine
2. Verify outcome tracker is initialized
3. Check that edge_estimate is stored in ActiveBet
4. Look for errors: `grep -i "outcome_recording_failed" logs/polytrader.log`

### No Kelly Adjustments

**Problem:** `kelly_reduced_for_edge_uncertainty` not appearing.

**Solutions:**
1. Check `use_conservative_edge=True` in KellyConfig
2. Verify edge confidence scores are being calculated
3. Edge confidence must be < 0.7 to trigger adjustment
4. Check edge estimates are being calculated first

## Expected Behavior

### Normal Operation

1. **Signal Generated** → TradePlanner creates order
2. **Kelly Engine Called** → Calculates position size
3. **Edge Estimate Calculated** → Uses volatility + bot activity
4. **Kelly Adjusted** → If confidence < 0.7
5. **Position Created** → Edge estimate stored in ActiveBet
6. **Market Resolves** → ResolutionMonitor settles position
7. **Outcome Recorded** → Edge estimate retrieved and recorded
8. **Adaptive Learning** → Edge calculator learns from outcome

### Log Flow Example

```
[INFO] signal_generated strategy=ValueHunter market_id=...
[INFO] kelly_engine_enabled base_fraction=0.5
[DEBUG] enhanced_edge_estimate strategy=ValueHunter raw_edge=0.05 adjusted_edge=0.03 confidence=0.65
[INFO] kelly_reduced_for_edge_uncertainty strategy=ValueHunter original_kelly=0.08 adjusted_kelly=0.06 confidence=0.65
[INFO] position_created market_id=... edge_estimate_stored=true
...
[INFO] market_resolved market_id=... resolved_outcome_id=...
[INFO] edge_outcome_recorded strategy=ValueHunter estimated_edge=0.03 realized_pnl=50.00
```

## Performance Metrics

### Track Over Time

1. **Edge Estimate Accuracy**
   - Compare estimated_edge vs realized_edge
   - Should improve over time with adaptive learning

2. **Kelly Adjustment Frequency**
   - How often are adjustments triggered?
   - What's the average confidence score?

3. **Outcome Recording Rate**
   - Are all resolved markets recording outcomes?
   - Check for missing recordings

4. **Volatility Calculation Success**
   - Are volatility values reasonable?
   - Any markets with 0.0 volatility?

## Next Steps After Testing

1. **Analyze Results**
   - Review edge estimate accuracy
   - Check Kelly adjustment impact
   - Validate outcome recording

2. **Tune Parameters**
   - Adjust `min_edge_confidence` if needed
   - Tune `use_conservative_edge` threshold
   - Optimize volatility lookback period

3. **Scale Up**
   - Increase position sizes gradually
   - Monitor performance metrics
   - Enable additional features

---

**Ready to test?** Run: `python scripts/test_agent10_live_markets.py`
