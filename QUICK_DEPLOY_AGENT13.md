# Agent 13 Quick Deploy - Status

**Date**: 2026-01-21 19:44  
**Status**: ✅ Environment Configured, Ready for Restart

---

## ✅ What I've Done For You

### 1. ✅ Environment Variable Set
```bash
export USE_HRP_PORTFOLIO_OPTIMIZATION=true
```
- **Status**: ✅ Active in current shell session
- **Persistence**: ✅ Added to ~/.zshrc for future sessions

### 2. ✅ Deployment Script Created
**File**: `START_AGENT13.sh`
- Interactive deployment wizard
- Handles restart automatically
- Monitors for HRP activation
- Opens monitoring dashboard

### 3. ✅ System Status Detected
**Current state**:
- Paper trading simulator: ✅ Running (PID 31226)
- Database connections: ✅ Active (10 connections)
- Log files: ✅ Present

---

## 🚀 What You Need to Do

### Option 1: Automated (Recommended)
**Run the deployment script**:
```bash
cd /Users/florianschabus/polytrader
./START_AGENT13.sh
```

This will:
1. Verify environment variable
2. Help you restart the system
3. Wait for HRP to initialize
4. Start monitoring dashboard automatically

---

### Option 2: Manual

#### Step 1: Restart Paper Trading
```bash
# Find and kill current process
pkill -f paper_trading_simulator

# Restart with HRP enabled
python scripts/paper_trading_simulator.py \
  --capital 10000 \
  --interval 300 \
  --position-size 0.02 \
  --max-positions 10 \
  --min-bars 30 &
```

#### Step 2: Monitor for HRP
```bash
# Watch for HRP initialization
tail -f logs/agent06_paper_trading.log | grep --color=always "hrp"

# Expected within 1 minute:
# [info] hrp_enabled min_weight=0.02 max_weight=0.25
```

#### Step 3: Start Monitoring
```bash
# Terminal 1: Real-time dashboard
./scripts/monitor_agent13.sh

# Terminal 2: HRP activity
tail -f logs/agent06_paper_trading.log | grep "hrp"
```

---

## 📊 Verification Checklist

After restart, verify these:

**Within 1 minute**:
- [ ] See `hrp_enabled` in logs
- [ ] No error messages

**Within 30 minutes**:
- [ ] First HRP optimization occurred
- [ ] Category limits being checked

**Within 1 hour**:
- [ ] Multiple HRP optimizations
- [ ] Portfolio variance calculated
- [ ] No errors

---

## 🔍 Quick Verification Commands

```bash
# 1. Check if HRP is active
tail -100 logs/agent06_paper_trading.log | grep "hrp_enabled"

# 2. Count HRP optimizations
grep "hrp_reweighting_completed" logs/agent06_paper_trading.log | wc -l

# 3. Check for errors
grep -i "hrp.*error" logs/agent06_paper_trading.log

# 4. Watch live activity
tail -f logs/agent06_paper_trading.log | grep --color=always "hrp\|rebalanc\|category"
```

---

## 🎯 Expected Behavior

**First 5 minutes**:
- HRP initializes with configuration
- Waits for first multi-order trade planning
- Logs show HRP components ready

**First 30 minutes**:
- First HRP optimization when 2+ orders planned
- Category limits enforced
- Portfolio variance calculated

**First 24 hours**:
- Initial rebalance triggered
- Multiple optimizations
- Category distribution visible

---

## ⚠️ Troubleshooting

### If HRP doesn't appear in logs:

**Check environment variable**:
```bash
echo $USE_HRP_PORTFOLIO_OPTIMIZATION
# Should show: true
```

**Check paper trading is using it**:
```bash
ps aux | grep paper_trading_simulator
# Should show the process running
```

**Restart with explicit env var**:
```bash
USE_HRP_PORTFOLIO_OPTIMIZATION=true python scripts/paper_trading_simulator.py ...
```

### If you see errors:

**Check logs**:
```bash
grep -i "error" logs/agent06_paper_trading.log | tail -20
```

**Rollback if needed**:
```bash
./scripts/rollback_agent13.sh
```

---

## 📞 Quick Commands Reference

```bash
# Deploy
./START_AGENT13.sh

# Monitor
./scripts/monitor_agent13.sh

# Check status
tail -100 logs/agent06_paper_trading.log | grep "hrp"

# Rollback
./scripts/rollback_agent13.sh
```

---

## 🎉 You're Almost There!

**Current Status**:
- ✅ Environment configured
- ✅ Scripts ready
- ✅ System running

**Next Step**:
Just run `./START_AGENT13.sh` and follow the prompts!

---

**Agent 13 is ready to deploy!** 🚀✅
