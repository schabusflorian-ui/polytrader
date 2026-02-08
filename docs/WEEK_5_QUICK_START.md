# Week 5 Quick Start Guide

**Status**: 4 agents deployed and ready for paper trading
**Date**: 2026-02-08

---

## ✅ Current State

### Deployed Agents

| Agent | Name | Strategies | Capital | Specialization |
|-------|------|------------|---------|----------------|
| agent_01 | Value Hunter | 2 | $10,000 | Illiquid markets, mispricing |
| agent_02 | Sentiment Trader | 3 | $10,000 | Sentiment, whale tracking |
| agent_06 | Market Maker | 3 | $10,000 | Orderflow, spread capture |
| agent_15 | Microstructure | 2 | $10,000 | Imbalance, informed flow |
| **TOTAL** | **4 agents** | **10 strategies** | **$40,000** | **Diversified** |

---

## 🚀 Setup Steps (5 minutes)

### Step 1: Configure Hourly Learning Checks

This sets up automated performance monitoring that runs every hour.

```bash
# Open crontab editor
crontab -e

# Add this line (paste it, then save with :wq):
0 * * * * cd /Users/florianschabus/polytrader && /usr/local/bin/python3 /Users/florianschabus/polytrader/scripts/learning/run_learning_checks.py >> /tmp/learning_checks.log 2>&1

# Verify it's added
crontab -l
```

**What this does**: Every hour, checks all agents for optimization triggers, performance degradation, consecutive losses.

**Test it manually first**:
```bash
# Dry run (no changes)
python3 scripts/learning/run_learning_checks.py --dry-run

# Verbose output
python3 scripts/learning/run_learning_checks.py --verbose

# Check the log later
tail -f /tmp/learning_checks.log
```

---

### Step 2: Start Paper Trading (Option A - Quick Test)

**5-hour test run**:
```bash
# Start paper trading (5 hours, checks every 5 min)
python3 scripts/core/deploy/deploy_all_agents_paper_trading.py \
    --duration-minutes 300 \
    --cycle-interval 5 \
    --capital 10000

# This will:
# - Fetch open markets every 5 minutes
# - Run all 10 strategies across markets
# - Generate signals
# - Track performance (no real money)
# - You'll see output like:
#   CYCLE 1 - 2026-02-08 20:30:00
#   📊 Found 450 active markets
#   🤖 Agent 01 (Value Hunter)
#      📶 value_based_market_selection | Will Trump win? | LONG | 0.85
```

**Overnight run** (8 hours):
```bash
# Run overnight
nohup python3 scripts/core/deploy/deploy_all_agents_paper_trading.py \
    --duration-minutes 480 \
    --cycle-interval 5 \
    --capital 10000 \
    > paper_trading_$(date +%Y%m%d_%H%M).log 2>&1 &

# Check it's running
ps aux | grep paper_trading

# Monitor logs
tail -f paper_trading_*.log
```

---

### Step 3: Monitor Learning System

While paper trading runs, monitor the learning system:

**Live Dashboard** (updates every 5 min):
```bash
# In a separate terminal
python3 scripts/monitoring/paper_trading_monitor.py --live

# You'll see:
# Week 5 Self-Learning System - Live Monitor
#
# Period: Real-time (last 5 minutes)
# Learning events: 12
# Trade outcomes: 5 (3 wins, 2 losses)
# Market preferences: 0 agents (need 30+ trades)
# Regime transitions: 0
#
# Agents with recent activity:
#   agent_06: 3 trades (2 wins, 1 loss)
#   agent_01: 2 trades (1 win, 1 loss)
```

**Daily Summary**:
```bash
# Last 24 hours
python3 scripts/monitoring/paper_trading_monitor.py --days 1

# Last 7 days
python3 scripts/monitoring/paper_trading_monitor.py --days 7
```

**Validation Check** (after 7 days):
```bash
python3 scripts/monitoring/paper_trading_monitor.py --validate --days 7

# Reports:
# ✅ Trade outcomes captured
# ✅ Learning events recorded
# ⚠️  Market preferences not yet populated (need 30+ trades)
# ⚠️  No regime transitions yet
```

---

### Step 4: Check Learning Data

After a few hours of trading, check if learning data is being captured:

```bash
# Quick database check
python3 -c "
from polytrader.data.storage.database import get_engine
from sqlalchemy import text

engine = get_engine()
with engine.connect() as conn:
    # Learning events
    result = conn.execute(text('''
        SELECT
            agent_name,
            strategy_name,
            COUNT(*) as events,
            SUM(CASE WHEN metadata->>\'was_profitable\' = \'true\' THEN 1 ELSE 0 END) as wins
        FROM agent_learning_events
        WHERE event_time > NOW() - INTERVAL \'24 hours\'
        GROUP BY agent_name, strategy_name
        ORDER BY events DESC
    '''))

    print('Learning Events (Last 24h):')
    print('Agent       Strategy                Trades  Wins')
    print('-' * 60)
    for row in result:
        print(f'{row[0]:<12} {row[1]:<23} {row[2]:<7} {row[3]}')
"
```

Expected output after a few hours:
```
Learning Events (Last 24h):
Agent       Strategy                Trades  Wins
------------------------------------------------------------
agent_06     orderflow_strategy      8       5
agent_01     value_based_market_sel  6       4
agent_02     contrarian_enhanced     4       2
agent_15     imbalance_reversion_st  3       2
```

---

## 📋 What to Watch For (First 24 Hours)

### ✅ Good Signs
- **Signals generating**: Agents finding opportunities
- **Learning events**: Database populating with trade outcomes
- **No crashes**: Scripts running without errors
- **Win rate > 50%**: Strategies working in paper trading
- **Hourly checks running**: Cron job executing

### ⚠️ Warning Signs
- **No signals**: Check market data fetching
- **No learning events**: Check ResolutionMonitor wiring
- **All losses**: May need to adjust strategy thresholds
- **Crashes**: Check logs for errors
- **Cron not running**: Verify crontab entry

---

## 📊 Expected Timeline

### Day 1-2: Initial Activity
**Goals**:
- [x] Agents deployed
- [ ] Paper trading running
- [ ] Learning events captured (>10)
- [ ] No crashes

**Check**:
```bash
# Verify learning events
python3 scripts/monitoring/paper_trading_monitor.py --days 1

# Should see:
# Learning events: 10+ (growing)
# Trade outcomes: 5+ (win rate ~55%)
```

### Day 3-4: Learning Begins
**Goals**:
- [ ] 30+ trades per agent
- [ ] Market preferences starting to update
- [ ] Criteria confidence > 0.3

**Check**:
```bash
# Check market preferences
python3 -c "
from polytrader.data.storage.database import get_engine
from sqlalchemy import text

engine = get_engine()
with engine.connect() as conn:
    result = conn.execute(text('''
        SELECT agent_name, sample_size,
               criteria->>\'confidence\' as confidence
        FROM agent_market_preferences
        ORDER BY last_updated DESC
    '''))

    print('Market Preferences:')
    for row in result:
        print(f'  {row[0]}: {row[1]} trades, confidence={row[2]}')
"
```

### Day 5-6: Regime Detection
**Goals**:
- [ ] Regime transitions detected (if market changes)
- [ ] Strategy switching working
- [ ] No false transitions (smoothing working)

### Day 7: Full Validation
**Goals**:
- [ ] 100+ learning events
- [ ] All 5 phases operational
- [ ] System stable and autonomous

---

## 🔧 Troubleshooting

### No Learning Events After 4 Hours

**Check paper trading is running**:
```bash
ps aux | grep paper_trading
```

**Check ResolutionMonitor is wired**:
```bash
# Look for learning wiring in code
grep -n "on_trade_closed" src/polytrader/execution/polymarket/resolution_monitor.py
# Should show learning_manager.on_trade_closed() call
```

**Check database**:
```bash
python3 -c "
from polytrader.data.storage.database import get_engine
from sqlalchemy import text

engine = get_engine()
with engine.connect() as conn:
    result = conn.execute(text('SELECT COUNT(*) FROM agent_learning_events'))
    count = result.scalar()
    print(f'Learning events in database: {count}')
"
```

### Cron Not Running

**Check crontab**:
```bash
crontab -l | grep learning
```

**Check cron logs** (macOS):
```bash
# macOS logs
log show --predicate 'process == "cron"' --info --last 1h | grep learning

# Check our log file
tail /tmp/learning_checks.log
```

**Test manually**:
```bash
python3 scripts/learning/run_learning_checks.py --verbose
```

### Paper Trading Crashes

**Check logs**:
```bash
# If running in background
tail -f paper_trading_*.log

# Look for errors
grep ERROR paper_trading_*.log
```

**Common issues**:
- API rate limits → Reduce `--cycle-interval`
- Database connection → Check `DATABASE_URL`
- Missing strategies → Register strategies first

---

## 📈 Success Metrics (After 7 Days)

Run full validation:
```bash
python3 scripts/monitoring/paper_trading_monitor.py --validate --days 7
```

**Minimum requirements**:
- ✅ 100+ learning events captured
- ✅ 30+ trades per agent
- ✅ Market preferences updated (confidence > 0.3)
- ✅ No crashes or errors
- ✅ Hourly checks running

**Indicators of success**:
- Win rate > 55%
- Sharpe > 0.8
- Learning criteria adapting
- System autonomous (no manual intervention)

**Ready for production** when:
- All minimum requirements met
- 7 consecutive days stable
- Performance within expected ranges
- PRE_GO_LIVE_CHECKLIST.md completed

---

## 🎯 Quick Commands Reference

```bash
# Deploy agents
python3 scripts/deployment/deploy_all_week5_agents.py

# Start paper trading (5 hours)
python3 scripts/core/deploy/deploy_all_agents_paper_trading.py --duration-minutes 300

# Monitor live
python3 scripts/monitoring/paper_trading_monitor.py --live

# Daily summary
python3 scripts/monitoring/paper_trading_monitor.py --days 1

# Validate after 7 days
python3 scripts/monitoring/paper_trading_monitor.py --validate --days 7

# Check deployed agents
python3 -c "from polytrader.agents.state_manager import AgentStateManager; print(AgentStateManager().list_all_agents())"

# Check learning events
python3 -c "from polytrader.data.storage.database import get_engine; from sqlalchemy import text; engine = get_engine(); conn = engine.connect(); print(conn.execute(text('SELECT COUNT(*) FROM agent_learning_events')).scalar())"

# Test hourly checks
python3 scripts/learning/run_learning_checks.py --dry-run --verbose
```

---

## ✅ Next Steps

1. **Configure cron** (5 min) ← Do this first
2. **Start paper trading** (5 hours minimum)
3. **Monitor for 24 hours** (check hourly)
4. **Review after 3 days** (verify learning begins)
5. **Validate after 7 days** (full system check)

**You're ready to start!** 🚀
