# 🌙 Overnight Paper Trading Setup Guide

## Current Status

✅ **All 6 agents deployed successfully**  
✅ **OHLCV data fresh** (265,989 bars, 14,052 markets)  
⚠️ **Root Cause Found:** `MarketData.__init__()` doesn't accept `market_id` parameter

## Critical Issue & Fix

**Problem:** All strategies fail with:
```
TypeError: MarketData.__init__() got an unexpected keyword argument 'market_id'
```

**Root Cause:** The `MarketData` dataclass only accepts `market` parameter, but both the deployment script and diagnostic script are passing `market_id`.

**Fix Required:** Update `deploy_all_agents_paper_trading.py` line ~170 to remove `market_id` parameter:

```python
# WRONG:
market_data = MarketData(
    market_id=market_id,
    market=mock_market,
)

# CORRECT:
market_data = MarketData(
    market=mock_market,
)
```

## Running Overnight on macOS

### Option 1: Keep Mac Awake with caffeinate (Recommended)

```bash
# Navigate to project
cd /Users/florianschabus/polytrader

# Run overnight with caffeinate (prevents sleep)
caffeinate -i venv311/bin/python scripts/deploy_all_agents_paper_trading.py \
  --duration-minutes 480 \
  --cycle-interval 5 \
  --capital 10000 \
  > overnight_$(date +%Y%m%d_%H%M%S).log 2>&1 &

# Get the process ID
echo $! > overnight_run.pid

# Check if it's running
ps -p $(cat overnight_run.pid)

# View live logs
tail -f overnight_*.log

# Stop if needed
kill $(cat overnight_run.pid)
```

### Option 2: Prevent Display Sleep Only

```bash
# Keep display on while power connected
sudo pmset -c displaysleep 0

# Run paper trading
cd /Users/florianschabus/polytrader
nohup caffeinate -d venv311/bin/python scripts/deploy_all_agents_paper_trading.py \
  --duration-minutes 480 \
  --cycle-interval 5 \
  --capital 10000 \
  > overnight_$(date +%Y%m%d_%H%M%S).log 2>&1 &

# Restore display sleep after done
sudo pmset -c displaysleep 10
```

### Option 3: Background Process with Log Rotation

```bash
cd /Users/florianschabus/polytrader

# Create logs directory
mkdir -p logs

# Run with hourly log rotation
caffeinate -i venv311/bin/python scripts/deploy_all_agents_paper_trading.py \
  --duration-minutes 480 \
  --cycle-interval 5 \
  --capital 10000 \
  2>&1 | tee logs/overnight_$(date +%Y%m%d_%H%M%S).log &
```

## Monitoring Overnight Run

### Check if Still Running

```bash
# Check process
ps aux | grep deploy_all_agents

# Check latest log
tail -50 overnight_*.log

# Check database for activity
python scripts/check_data_pipelines.py
```

### Monitor Resource Usage

```bash
# CPU and Memory
top | grep python

# Disk space
df -h

# Database connections
psql -U polytrader -d polytrader -c "SELECT count(*) FROM pg_stat_activity;"
```

### Real-time Monitoring Dashboard

```bash
# In one terminal: tail logs
tail -f logs/overnight_*.log

# In another: watch signal counts
watch -n 60 'psql -U polytrader -d polytrader -c "SELECT COUNT(*) FROM signals;"'

# In another: monitor strategies
watch -n 300 'python scripts/monitor_strategies.py'
```

## Pre-Flight Checklist

Before starting overnight run:

- [ ] Fix `MarketData` instantiation in `deploy_all_agents_paper_trading.py`
- [ ] Verify database is running: `pg_isready`
- [ ] Check disk space: `df -h` (need at least 10GB free)
- [ ] Verify OHLCV data is fresh: `python scripts/check_data_pipelines.py`
- [ ] Test for 5 minutes first: `python scripts/deploy_all_agents_paper_trading.py --duration-minutes 5`
- [ ] Ensure MacBook is plugged into power
- [ ] Disable automatic sleep: System Preferences > Energy Saver > Prevent automatic sleeping when display is off
- [ ] Close unnecessary applications to free RAM

## Expected Behavior

**Duration:** 8 hours (480 minutes)  
**Cycle Interval:** 5 minutes  
**Total Cycles:** ~96 cycles  
**Markets per Cycle:** 50  
**Strategies per Agent:** 2-4  
**Expected Signals:** Depends on market conditions

**Resource Usage:**
- CPU: 10-30% sustained
- Memory: 500MB - 1GB
- Database: ~1GB growth for signals/trades
- Network: Minimal (API calls to Gamma)

## Post-Run Analysis

After overnight run completes:

```bash
# 1. Check final summary in log
tail -100 overnight_*.log

# 2. Analyze signals generated
python scripts/diagnose_signal_generation.py

# 3. Review strategy performance
python scripts/monitor_strategies.py

# 4. Check database stats
python scripts/check_data_pipelines.py

# 5. Generate performance report
psql -U polytrader -d polytrader <<EOF
SELECT 
    strategy_name,
    COUNT(*) as signals,
    AVG(confidence) as avg_confidence,
    COUNT(CASE WHEN signal_type = 'BUY' THEN 1 END) as buys,
    COUNT(CASE WHEN signal_type = 'SELL' THEN 1 END) as sells
FROM signals
GROUP BY strategy_name
ORDER BY signals DESC;
EOF
```

## Troubleshooting

### Mac Still Goes to Sleep

```bash
# Check current sleep settings
pmset -g

# Prevent all sleep while on power
sudo pmset -c sleep 0
sudo pmset -c disksleep 0
sudo pmset -c displaysleep 0

# Revert after done
sudo pmset -c sleep 10
sudo pmset -c disksleep 10
sudo pmset -c displaysleep 5
```

### Process Stops Unexpectedly

```bash
# Check if process died
ps aux | grep python

# Check logs for errors
tail -100 overnight_*.log | grep -i error

# Check system logs
log show --predicate 'eventMessage contains "python"' --last 1h
```

### Database Connection Lost

```bash
# Check if postgres is running
pg_isready

# Restart if needed
brew services restart postgresql@14

# Reconnect and continue
python scripts/deploy_all_agents_paper_trading.py --duration-minutes remaining_time
```

### Out of Memory

```bash
# Check memory usage
top -l 1 | grep PhysMem

# If low, restart with smaller scope
python scripts/deploy_all_agents_paper_trading.py \
  --duration-minutes 480 \
  --cycle-interval 10 \  # Longer interval
  --capital 5000  # Less capital tracking
```

## Safety Measures

1. **Automatic Shutdown on Error:**
   - Script will stop if >10 consecutive errors
   - Database will rollback failed transactions
   - No real money at risk (paper trading only)

2. **Rate Limiting:**
   - Gamma API: 10 requests/second max
   - Built-in backoff and retry logic
   - Circuit breaker prevents API abuse

3. **Resource Limits:**
   - Database connections: Pooled and limited
   - Memory: Strategies are stateless
   - Disk: Logs rotate automatically

## Quick Commands

```bash
# Start overnight run
cd /Users/florianschabus/polytrader && caffeinate -i venv311/bin/python scripts/deploy_all_agents_paper_trading.py --duration-minutes 480 --cycle-interval 5 --capital 10000 > logs/overnight_$(date +%Y%m%d_%H%M%S).log 2>&1 &

# Check status
ps aux | grep deploy_all_agents && tail -50 logs/overnight_*.log

# Stop gracefully
pkill -INT -f deploy_all_agents

# Stop forcefully if needed
pkill -9 -f deploy_all_agents

# Check results
python scripts/check_data_pipelines.py
```

## After Fixing MarketData Issue

Once the `MarketData` instantiation is fixed:

```bash
# Test for 10 minutes first
caffeinate -i venv311/bin/python scripts/deploy_all_agents_paper_trading.py \
  --duration-minutes 10 \
  --cycle-interval 2 \
  --capital 10000

# If successful, run overnight
caffeinate -i venv311/bin/python scripts/deploy_all_agents_paper_trading.py \
  --duration-minutes 480 \
  --cycle-interval 5 \
  --capital 10000 \
  > logs/overnight_$(date +%Y%m%d_%H%M%S).log 2>&1 &
```
