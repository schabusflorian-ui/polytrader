# Quick Start: Run & Monitor Trading System

**Issue**: System needs `networkx` dependency installed first.

---

## 1. Install Missing Dependency

```bash
cd /Users/florianschabus/polytrader
.venv/bin/pip install networkx
```

---

## 2. Start Trading System

```bash
cd /Users/florianschabus/polytrader

# Option A: Run in foreground (see logs immediately)
.venv/bin/python -m polytrader.orchestration.trading_loop

# Option B: Run in background
nohup .venv/bin/python -m polytrader.orchestration.trading_loop > /tmp/polytrader.log 2>&1 &

# Get process ID
echo $! > /tmp/polytrader.pid
```

---

## 3. Monitor Logs for Integration Signals

### Watch for IC Filtering:
```bash
tail -f /tmp/polytrader.log | grep "strategy_filtered_by_ic\|strategy_passed_ic_filter"
```

**Expected Output**:
```
strategy_filtered_by_ic: strategy=mean_reversion ic=0.03 threshold=0.05
strategy_passed_ic_filter: strategy=orderflow_strategy ic=0.12
```

### Watch for Orderbook Enhancement:
```bash
tail -f /tmp/polytrader.log | grep "signal_enhanced_with_orderbook"
```

**Expected Output**:
```
signal_enhanced_with_orderbook: market_id=xxx original_confidence=0.7 new_confidence=0.75 orderbook_strength=0.3
```

### Watch for Factor Enrichment:
```bash
tail -f /tmp/polytrader.log | grep "context_enriched_with_factors"
```

**Expected Output**:
```
context_enriched_with_factors: market_id=xxx factor_count=17 has_smart_money=true
```

### Watch All Integration Activity:
```bash
tail -f /tmp/polytrader.log | grep -E "ic_|orderbook|factor|integration"
```

---

## 4. Check System Performance

### Loop Iteration Time:
```bash
tail -f /tmp/polytrader.log | grep "trade_planning_timing\|trading_loop_iteration_completed"
```

**Target**: < 200ms per iteration

### Error Monitoring:
```bash
tail -f /tmp/polytrader.log | grep -i "error\|exception\|failed" | grep -v "no_error"
```

---

## 5. Stop System (When Done)

```bash
# If running in foreground: Ctrl+C

# If running in background:
kill $(cat /tmp/polytrader.pid)

# Or find and kill:
pkill -f "polytrader.orchestration.trading_loop"
```

---

## 6. Analyze Results

### Count IC Filtering Events:
```bash
grep "strategy_filtered_by_ic" /tmp/polytrader.log | wc -l
```

### Count Orderbook Enhancements:
```bash
grep "signal_enhanced_with_orderbook" /tmp/polytrader.log | wc -l
```

### Count Factor Enrichments:
```bash
grep "context_enriched_with_factors" /tmp/polytrader.log | wc -l
```

### Average Loop Time:
```bash
grep "trade_planning_timing" /tmp/polytrader.log | tail -20
```

---

## Troubleshooting

### System Won't Start:
```bash
# Check for errors in log
tail -100 /tmp/polytrader.log

# Check for missing dependencies
.venv/bin/python -c "import networkx; print('OK')"
```

### No Integration Signals:
- Wait 2-3 minutes for first signal generation cycle
- Check if markets are being discovered
- Verify database has historical data for IC calculation

### High Memory/CPU:
- Check number of active markets
- Verify factor caching is working
- Review Phase 2 factor settings

---

## Success Indicators

After 5-10 minutes, you should see:

- ✅ **IC Filtering**: 1-5 strategies filtered per selection cycle
- ✅ **Orderbook Enhancement**: Signals adjusted by 5-20%
- ✅ **Factor Enrichment**: 17+ factors per market
- ✅ **Loop Time**: < 200ms per iteration
- ✅ **No Errors**: Clean logs (except warnings)

---

## Next Steps After Successful Run

1. ✅ **Backtest Comparison** - Compare performance with/without IC filtering
2. ✅ **Performance Optimization** - Implement Phase 1 from performance plan if needed
3. ✅ **Production Deployment** - Gradual rollout (10% → 50% → 100%)

---

## Quick Reference

**Start**: `.venv/bin/python -m polytrader.orchestration.trading_loop`  
**Monitor**: `tail -f /tmp/polytrader.log | grep -E "ic_|orderbook|factor"`  
**Stop**: `pkill -f trading_loop`  

**Documentation**: 
- `docs/EXECUTIVE_SUMMARY.md`
- `docs/INTEGRATION_TEST_RESULTS.md`
- `docs/PERFORMANCE_OPTIMIZATION_PLAN.md`
