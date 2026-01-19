# Agent 01 (Value Hunter) Deployment Guide

**Status:** ✅ Ready for Deployment  
**Date:** January 18, 2026  
**Version:** 1.0

---

## 🎯 Overview

This guide walks you through deploying Agent 01 (Value Hunter) strategies from data validation through paper trading to collect learnings for continuous improvement.

**Deployment Strategy:**
1. ✅ Validate data readiness
2. ✅ Start signal monitoring  
3. ✅ Deploy paper trading
4. ✅ Collect & analyze learnings
5. ✅ Optimize parameters
6. ✅ Repeat cycle

---

## 📋 Prerequisites

### ✅ Completed
- [x] Strategies implemented and tested
- [x] Circular import issues resolved
- [x] Phase 1-5 testing complete (17/17 tests passed)
- [x] Database connection working
- [x] Data collection running

### ⚠️  Required Before Deployment
- [ ] Minimum 50+ OHLCV bars per market
- [ ] At least 10 markets with sufficient data
- [ ] Data collection active (< 30 minutes old)

---

## 🚀 Deployment Steps

### Step 1: Check Data Readiness

Before deploying, validate that you have sufficient data:

```bash
python3 scripts/check_data_readiness.py --min-bars 50 --min-markets 10
```

**What to look for:**
- ✅ "READY FOR DEPLOYMENT" status
- ✅ 3+ checks passed
- ✅ Collection active (bars created in last hour)

**If not ready:**
```bash
# Check if collection is running
bash check_collection_status.sh

# If not running, start it
python3 scripts/run_continuous_collection.py \
  --trades 50000 \
  --interval 5m \
  --sleep 300 \
  > continuous_collection.log 2>&1 &

# Wait 4-8 hours, then re-check readiness
```

---

### Step 2: Start Signal Monitoring

Once data is ready, start continuous signal monitoring:

```bash
# Start in background
python3 scripts/monitor_signals_continuous.py \
  --interval 300 \
  --min-bars 30 \
  > signal_monitor.log 2>&1 &

# Save the process ID
echo $! > signal_monitor.pid
```

**Configuration:**
- `--interval 300`: Check every 5 minutes
- `--min-bars 30`: Only analyze markets with 30+ bars
- Output: `signals_detected.jsonl`

**Monitor progress:**
```bash
# Check log
tail -f signal_monitor.log

# Check signals
tail -f signals_detected.jsonl

# Count signals generated
wc -l signals_detected.jsonl
```

**What to expect:**
- First scan should complete in < 60 seconds
- Signals may be rare initially (5-10% of markets)
- Each scan logs: markets analyzed, signals generated
- Signals saved to `signals_detected.jsonl` with full context

---

### Step 3: Start Paper Trading

Once signals are being generated, deploy paper trading:

```bash
# Start in background
python3 scripts/paper_trading_simulator.py \
  --capital 10000 \
  --interval 300 \
  --position-size 0.02 \
  --max-positions 10 \
  > paper_trading.log 2>&1 &

# Save the process ID
echo $! > paper_trading.pid
```

**Configuration:**
- `--capital 10000`: Start with $10,000 virtual capital
- `--position-size 0.02`: Risk 2% per trade
- `--max-positions 10`: Maximum 10 concurrent positions
- `--interval 300`: Check/trade every 5 minutes
- Output: `paper_trades.jsonl`

**Monitor progress:**
```bash
# Check log
tail -f paper_trading.log

# Check trades
tail -f paper_trades.jsonl

# Count trades executed
wc -l paper_trades.jsonl
```

**What to expect:**
- Trades opened when signals meet criteria
- Simple exit logic: +10% take profit, -5% stop loss
- Each trade logged with entry/exit prices and PnL
- Capital and performance tracked continuously

---

### Step 4: Analyze Learnings

After collecting data (recommended: 24+ hours), analyze learnings:

```bash
# Generate analysis report
python3 scripts/analyze_learnings.py \
  --signals signals_detected.jsonl \
  --trades paper_trades.jsonl
```

**Report includes:**
- Signal generation rate and patterns
- Win rate and profit metrics
- Strategy performance comparison
- Parameter optimization recommendations
- Actionable insights

**Key metrics to watch:**
1. **Signal Rate**: 5-15% is healthy (too low = too conservative, too high = too aggressive)
2. **Win Rate**: 50%+ is good for prediction markets
3. **Profit Factor**: >1.5 is strong
4. **Strategy Comparison**: Which strategy generates better signals?

---

### Step 5: Optimize Parameters

Based on learnings, tune strategy parameters:

**Current default parameters:**
```python
ValueBasedMarketSelection(
    margin_of_safety=0.2,      # 20% margin of safety
    min_edge_threshold=0.05,   # 5% minimum edge
    min_confidence=0.70,       # 70% confidence threshold
)

ClearWinDetection(
    max_margin=0.15,           # 15% max margin
    min_probability=0.75,      # 75% min probability
)
```

**If signal rate too low (<5%):**
- Reduce `margin_of_safety` to 0.15
- Reduce `min_edge_threshold` to 0.03
- Reduce `min_confidence` to 0.65

**If win rate too low (<45%):**
- Increase `margin_of_safety` to 0.25
- Increase `min_confidence` to 0.75
- Review losing trades for patterns

**How to update:**
1. Edit strategy parameters in monitoring/trading scripts
2. Stop existing processes
3. Restart with new parameters
4. Compare performance after 24h

---

### Step 6: Monitor & Iterate

Continuous improvement cycle:

```bash
# Daily: Check status
python3 scripts/check_data_readiness.py

# Daily: Analyze learnings
python3 scripts/analyze_learnings.py

# Weekly: Review and optimize parameters
# Monthly: Full performance review
```

---

## 📊 Process Management

### Check Running Processes

```bash
# Check if monitoring is running
ps aux | grep monitor_signals_continuous

# Check if paper trading is running  
ps aux | grep paper_trading_simulator

# Check if collection is running
ps aux | grep run_continuous_collection
```

### Stop Processes

```bash
# Stop signal monitoring
kill $(cat signal_monitor.pid)

# Stop paper trading
kill $(cat paper_trading.pid)

# Stop data collection
ps aux | grep run_continuous_collection | grep -v grep | awk '{print $2}' | xargs kill
```

### Restart Processes

```bash
# Restart everything
./restart_all_processes.sh
```

---

## 📁 Output Files

| File | Description | Usage |
|------|-------------|-------|
| `signals_detected.jsonl` | All signals generated | Analyze signal patterns |
| `paper_trades.jsonl` | All paper trades | Track performance |
| `signal_monitor.log` | Monitoring logs | Debug monitoring |
| `paper_trading.log` | Trading logs | Debug trading |
| `continuous_collection.log` | Collection logs | Monitor data flow |

---

## 🔍 Troubleshooting

### No Signals Generated

**Symptoms:** `signals_detected.jsonl` is empty or has very few entries

**Solutions:**
1. Check if strategies are too conservative:
   ```bash
   python3 scripts/analyze_learnings.py
   ```
2. Lower thresholds (see Step 5)
3. Verify markets have sufficient data:
   ```bash
   python3 scripts/check_data_readiness.py
   ```

### No Trades Executed

**Symptoms:** `paper_trades.jsonl` is empty

**Solutions:**
1. Verify signals are being generated
2. Check capital and position limits
3. Review market conditions (may not meet entry criteria)

### Data Collection Stopped

**Symptoms:** Latest bar > 30 minutes old

**Solutions:**
```bash
# Restart collection
python3 scripts/run_continuous_collection.py \
  --trades 50000 --interval 5m --sleep 300 \
  > continuous_collection.log 2>&1 &
```

### Database Connection Issues

**Symptoms:** "connection refused" or "role does not exist"

**Solutions:**
1. Verify PostgreSQL is running:
   ```bash
   psql -h localhost -U polytrader -d polytrader -c "SELECT 1;"
   ```
2. Check connection string in `config/database.yaml`
3. Verify database exists and user has permissions

---

## 📈 Success Criteria

After 48 hours of deployment, you should see:

✅ **Data Collection:**
- 200+ OHLCV bars per market (minimum)
- Continuous data flow (< 15 min gaps)

✅ **Signal Monitoring:**
- 50+ signals generated total
- 5-15% signal rate
- Signals across multiple markets and strategies

✅ **Paper Trading:**
- 10+ trades executed
- Win rate calculated
- Strategy performance measurable

✅ **Learnings:**
- Clear insights from analysis
- Parameter optimization recommendations
- Performance trends visible

---

## 🎯 Next Steps After Deployment

Once you've collected learnings from paper trading:

### 1. **Implement Optimizations**
- Tune parameters based on learnings
- Disable underperforming strategies
- Focus on high-performing market categories

### 2. **Extend Temporal Depth**
- Continue collecting data for 1-2 weeks
- Build more robust historical patterns
- Improve probability calibration

### 3. **Deploy to Live Trading** (when ready)
- Start with small capital
- Monitor closely for first week
- Scale gradually as confidence builds

### 4. **Build Agent 02**
- Use Agent 01 as template
- Implement different strategy type
- Start agent competition

---

## 🛠️ Quick Reference Commands

### Start Everything
```bash
# 1. Check readiness
python3 scripts/check_data_readiness.py

# 2. Start monitoring (if ready)
python3 scripts/monitor_signals_continuous.py --interval 300 > signal_monitor.log 2>&1 &

# 3. Start paper trading (after signals generated)
python3 scripts/paper_trading_simulator.py --capital 10000 > paper_trading.log 2>&1 &
```

### Check Status
```bash
# Data status
python3 scripts/check_data_readiness.py

# Signals count
wc -l signals_detected.jsonl

# Trades count
wc -l paper_trades.jsonl

# Analyze everything
python3 scripts/analyze_learnings.py
```

### Stop Everything
```bash
# Stop all processes
pkill -f monitor_signals_continuous
pkill -f paper_trading_simulator
```

---

## 📞 Support & Resources

- **Documentation:** `VALUE_HUNTER_COMPLETE_REPORT.md`
- **Testing Results:** See Phase 1-5 test scripts
- **Strategy Code:** `src/polytrader/signals/polymarket/strategies/`
- **Prompt:** `PROMPTS/AGENTS/AGENT_01_value_hunter.md`

---

**Deployment Checklist:**
- [ ] Data readiness check passed
- [ ] Signal monitoring started
- [ ] Paper trading started
- [ ] Monitoring set up (daily checks)
- [ ] First analysis report generated
- [ ] Parameter optimization plan created

---

**Status:** Ready to deploy! 🚀

**Last Updated:** January 18, 2026
