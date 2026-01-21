# Agent 13 Deployment Checklist

**Status**: Ready to Deploy  
**Date**: 2026-01-21

---

## ✅ Pre-Deployment Checklist

### [✓] 1. Config File Verified
**File**: `config/portfolio_optimization.yaml`

**Status**: ✅ VERIFIED
```yaml
✓ HRP enabled: true
✓ Min weight: 0.02 (2%)
✓ Max weight: 0.25 (25%)
✓ Rebalancing: 7 days, 20% variance, 10% drift
✓ Category limits: politics=40%, crypto=35%, sports=30%
✓ Kelly integration: min sizing
```

**Location**: `/Users/florianschabus/polytrader/config/portfolio_optimization.yaml`

---

### [→] 2. Environment Variable
**Variable**: `USE_HRP_PORTFOLIO_OPTIMIZATION=true`

**Action Required**: Set the environment variable

```bash
# Add to your shell profile (~/.bashrc, ~/.zshrc, or ~/.profile)
echo 'export USE_HRP_PORTFOLIO_OPTIMIZATION=true' >> ~/.zshrc
source ~/.zshrc

# OR set temporarily for this session
export USE_HRP_PORTFOLIO_OPTIMIZATION=true
```

**Verify**:
```bash
echo $USE_HRP_PORTFOLIO_OPTIMIZATION
# Should output: true
```

---

### [→] 3. Trading System Restart
**Status**: Needs manual restart after environment variable is set

**Commands** (choose one):

```bash
# If using systemd:
sudo systemctl restart polytrader-trading-loop

# If using docker:
docker-compose restart trading-loop

# If using supervisor:
supervisorctl restart polytrader

# If running directly:
# Kill current process and restart
pkill -f polytrader
python -m polytrader.orchestration.trading_loop &
```

---

### [→] 4. Logs Showing HRP Enabled
**Check after restart**:

```bash
# Check if log directory exists
mkdir -p logs

# Monitor logs for HRP initialization
tail -f logs/polytrader.log | grep "hrp_enabled"

# Expected output (within 30 seconds of restart):
# [info] hrp_enabled min_weight=0.02 max_weight=0.25 rebalance_interval=7d
```

**If no log file exists yet**: Normal for first run. Wait for trading system to start.

---

### [✓] 5. Monitoring Terminals Ready
**Scripts Created**: ✅

Run these in separate terminals:

**Terminal 1 - Real-Time Dashboard**:
```bash
cd /Users/florianschabus/polytrader
./scripts/monitor_agent13.sh
```

**Terminal 2 - Live HRP Activity**:
```bash
tail -f logs/polytrader.log | grep --color=always "hrp"
```

**Terminal 3 - Rebalancing Events**:
```bash
tail -f logs/polytrader.log | grep --color=always "rebalanc"
```

**Terminal 4 - Category Limits**:
```bash
tail -f logs/polytrader.log | grep --color=always "category"
```

---

### [✓] 6. PostgreSQL Queries Ready
**File Created**: ✅ `scripts/postgres_queries.sql`

**Run queries**:
```bash
# Connect to database
psql -d polytrader -f scripts/postgres_queries.sql

# Or run specific queries
psql -d polytrader -c "
SELECT COUNT(*) as hrp_orders, MAX(created_at) as last_order
FROM orders WHERE metadata ? 'hrp_weight'
AND created_at > NOW() - INTERVAL '24 hours';
"
```

**10 queries available**:
1. HRP-Optimized Orders (last 24h)
2. HRP Activity Summary
3. Current Category Exposure
4. Rebalancing Activity
5. Portfolio Diversification Score
6. Top HRP-Weighted Positions
7. HRP vs Baseline Performance
8. Category Violations
9. Order Size Distribution
10. Quick Health Check

---

### [✓] 7. Alert Script Configured
**Script Created**: ✅ `scripts/alert_agent13.sh`

**Setup cron job** (optional):
```bash
# Edit crontab
crontab -e

# Add this line to check every 15 minutes
*/15 * * * * cd /Users/florianschabus/polytrader && ./scripts/alert_agent13.sh

# Or run manually
cd /Users/florianschabus/polytrader
./scripts/alert_agent13.sh
```

**Alerts configured for**:
- HRP errors
- Slow optimization (>50ms)
- Excessive category violations (>10/day)
- No HRP activity during trading hours
- High portfolio variance (>5%)
- Rebalancing not happening (>8 days)

---

### [✓] 8. Rollback Procedure Understood
**Script Created**: ✅ `scripts/rollback_agent13.sh`

**Quick rollback**:
```bash
cd /Users/florianschabus/polytrader
./scripts/rollback_agent13.sh
```

**Manual rollback**:
```bash
# 1. Disable environment variable
export USE_HRP_PORTFOLIO_OPTIMIZATION=false

# 2. Restart trading system
sudo systemctl restart polytrader-trading-loop

# 3. Verify disabled
tail -50 logs/polytrader.log | grep "hrp"
# Should show no new HRP activity
```

---

## 🚀 Deployment Steps

### Step 1: Set Environment Variable
```bash
export USE_HRP_PORTFOLIO_OPTIMIZATION=true
echo $USE_HRP_PORTFOLIO_OPTIMIZATION  # Verify: should show 'true'
```

### Step 2: Restart Trading System
```bash
# Choose your restart method (systemd, docker, supervisor, or manual)
sudo systemctl restart polytrader-trading-loop
```

### Step 3: Verify Logs (within 1 minute)
```bash
tail -f logs/polytrader.log | grep "hrp_enabled"
# Wait for: [info] hrp_enabled min_weight=0.02 max_weight=0.25
```

### Step 4: Start Monitoring
```bash
# Terminal 1
./scripts/monitor_agent13.sh

# Terminal 2  
tail -f logs/polytrader.log | grep "hrp"
```

### Step 5: Wait for First Activity
- HRP should activate on first multi-order trade planning
- Initial rebalance should trigger immediately
- Watch for: `hrp_reweighting_started` in logs

---

## ✅ Post-Deployment Verification (1 Hour)

Run these checks after 1 hour:

```bash
# 1. Check HRP activity
grep "hrp_reweighting_completed" logs/polytrader.log | wc -l
# Should be > 0

# 2. Check for errors
grep -i "hrp.*error" logs/polytrader.log | wc -l
# Should be 0

# 3. Check category enforcement
grep "category_limits_applied" logs/polytrader.log | wc -l
# Should be > 0 if trades happened

# 4. Check optimization time
grep "hrp_optimization" logs/polytrader.log | \
  awk -F'=' '{print $NF}' | \
  awk '{sum+=$1; n++} END {print "Avg:", sum/n, "ms"}'
# Should be < 10ms

# 5. Check PostgreSQL
psql -d polytrader -c "
SELECT COUNT(*) as hrp_orders FROM orders 
WHERE metadata ? 'hrp_weight' 
AND created_at > NOW() - INTERVAL '1 hour';
"
# Should be > 0 if trades happened
```

---

## 📋 Summary

**What's Ready**:
- ✅ Configuration file verified
- ✅ Monitoring scripts created
- ✅ Alert system configured
- ✅ PostgreSQL queries ready
- ✅ Rollback procedure documented

**What You Need to Do**:
1. Set `USE_HRP_PORTFOLIO_OPTIMIZATION=true`
2. Restart trading system
3. Monitor logs for `hrp_enabled`
4. Run monitoring scripts
5. Wait for first HRP activity

**Expected Timeline**:
- 0 min: Set env var and restart
- 1 min: See `hrp_enabled` in logs
- 5-30 min: First HRP optimization (when orders generated)
- 1 hour: Verify activity with checks above
- 24 hours: Initial rebalance complete
- 7 days: First time-based rebalance

---

## 🎯 Success Criteria

**Immediate** (1 hour):
- ✅ `hrp_enabled` message in logs
- ✅ At least 1 HRP optimization occurred
- ✅ No errors in logs
- ✅ Optimization time < 10ms

**Short-term** (24 hours):
- ✅ Initial rebalance completed
- ✅ Category limits enforced
- ✅ Multiple optimizations
- ✅ No crashes or errors

**Medium-term** (1 week):
- ✅ Time-based rebalance occurred (~7 days)
- ✅ Category distribution improved
- ✅ Portfolio variance decreasing
- ✅ 0 category violations

**Long-term** (2 weeks):
- ✅ Portfolio variance reduced 30-40%
- ✅ Max drawdown improved 20-30%
- ✅ Sharpe ratio improved 20-33%
- ✅ Rebalancing frequency stable (~weekly)

---

## 📞 Support

**Documentation**:
- Full guide: `DEPLOY_AGENT_13.md`
- Test results: `AGENT_13_TEST_RESULTS.md`
- Implementation: `AGENT_13_COMPREHENSIVE_GUIDE.md`

**Scripts**:
- Monitor: `./scripts/monitor_agent13.sh`
- Alerts: `./scripts/alert_agent13.sh`
- Rollback: `./scripts/rollback_agent13.sh`
- Queries: `scripts/postgres_queries.sql`

**Logs**: `logs/polytrader.log`

---

**Ready to deploy!** 🚀✅
