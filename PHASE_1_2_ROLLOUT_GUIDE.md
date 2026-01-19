# 🚀 Phase 1-2 Rollout Guide

**Status:** ✅ Ready to Deploy  
**Date:** 2026-01-18

---

## 📋 Overview

This guide walks you through deploying Phases 1-2 of the autonomous optimization system:
- **Phase 1:** Monitoring Only (Week 1)
- **Phase 2:** Manual Approval (Week 2)

---

## ✅ Pre-Flight Checklist

Before starting rollout:

- [x] Database migration applied (`020_add_live_metrics_tables.sql`)
- [x] Configuration files created
- [x] Scripts prepared and executable
- [x] Existing strategies identified
- [ ] Baseline performance documented
- [ ] Team briefed on new system

---

## 📊 Phase 1: Monitoring Only (Week 1)

### Goal
Collect baseline performance data without any automated actions.

### What's Enabled
✅ Live performance tracking  
✅ Rolling metrics (1h, 24h, 7d, 30d)  
✅ Database persistence  
✅ Alert detection (logged only)  

### What's Disabled
❌ Automated ranking  
❌ Capital reallocation  
❌ A/B testing  
❌ Strategy changes  

### Setup

1. **Verify Database Migration**
   ```bash
   sqlite3 polytrader.db "SELECT COUNT(*) FROM live_strategy_metrics;"
   # Should return 0 (empty table, ready to use)
   ```

2. **Test Phase 1 Standalone**
   ```bash
   cd /Users/florianschabus/polytrader
   python scripts/start_autonomous_phase1.py
   ```
   
   Expected output:
   ```
   PHASE 1: MONITORING ONLY - STARTED
   ✅ Simulated 30 trades
   📊 PERFORMANCE SUMMARY
   ✅ Phase 1 is working correctly!
   ```

3. **Integrate with Your Trading Loop**
   
   In your `TradingLoop` class:
   ```python
   from polytrader.orchestration.autonomous_system import (
       AutonomousSystem,
       AutonomousSystemConfig,
   )
   from polytrader.orchestration.live_performance_monitor import AlertThresholds
   
   class TradingLoop:
       def __init__(self, ...):
           # ... existing code ...
           
           # Add Phase 1 monitoring
           config = AutonomousSystemConfig(
               live_monitoring_enabled=True,
               # All other features disabled
               ranking_loop_enabled=False,
               ab_testing_enabled=False,
               online_learning_enabled=False,
               regime_detection_enabled=False,
               bandit_allocation_enabled=False,
               feedback_control_enabled=False,
               alert_thresholds=AlertThresholds(
                   min_sharpe=0.3,
                   max_drawdown=0.40,
                   min_win_rate=0.35,
               ),
           )
           
           self.autonomous_system = AutonomousSystem(
               strategies=[s.name for s in self.strategies],
               database=self.database,
               config=config,
           )
       
       async def start(self):
           # ... existing start code ...
           await self.autonomous_system.start()
       
       def _on_trade_completed(self, outcome):
           # ... existing trade completion logic ...
           
           # Add this line to track with autonomous system
           self.autonomous_system.on_trade_completed(
               outcome.strategy_name,
               outcome,
           )
   ```

4. **Start Trading with Monitoring**
   ```bash
   # Start your normal trading loop
   # Monitoring will run automatically in the background
   ```

### Monitoring Phase 1

**Daily Checks:**

1. **View Recent Metrics**
   ```sql
   sqlite3 polytrader.db "
   SELECT strategy_name, 
          timestamp,
          sharpe_24h,
          win_rate_24h,
          pnl_24h,
          trades_24h
   FROM live_strategy_metrics
   ORDER BY timestamp DESC
   LIMIT 20;"
   ```

2. **Check for Alerts**
   ```sql
   sqlite3 polytrader.db "
   SELECT strategy_name,
          alert_type,
          severity,
          timestamp
   FROM performance_alerts
   ORDER BY timestamp DESC
   LIMIT 10;"
   ```

3. **View Logs**
   ```bash
   grep "live_monitor\|performance" logs/polytrader.log | tail -50
   ```

### Success Criteria for Phase 1

After 1 week, verify:

- ✅ All strategies are being tracked
- ✅ Metrics update after each trade
- ✅ Database contains 7 days of data
- ✅ No errors in logs
- ✅ Performance matches your expectations

**Query to verify:**
```sql
SELECT strategy_name, 
       COUNT(*) as metric_count,
       MIN(timestamp) as first_entry,
       MAX(timestamp) as last_entry
FROM live_strategy_metrics
GROUP BY strategy_name;
```

Should show ~7 days of data for each strategy.

---

## 🔄 Phase 2: Manual Approval (Week 2)

### Goal
Add automated ranking with manual approval to build confidence in the system.

### What's New
✅ Daily ranking cycle  
✅ Capital allocation recommendations  
✅ Change detection and logging  
⚠️  **Manual approval required** for all changes  

### Setup

1. **Update Configuration**
   
   In your `TradingLoop`:
   ```python
   from polytrader.orchestration.automated_ranking_loop import RankingCycleConfig
   from polytrader.agents.competition import CompetitionConfig
   from decimal import Decimal
   
   # Update config to enable ranking
   config = AutonomousSystemConfig(
       live_monitoring_enabled=True,
       ranking_loop_enabled=True,  # ← NEW
       # Others still disabled
       ab_testing_enabled=False,
       online_learning_enabled=False,
       regime_detection_enabled=False,
       bandit_allocation_enabled=False,
       feedback_control_enabled=False,
       
       # Ranking configuration
       ranking_config=RankingCycleConfig(
           frequency_seconds=86400,  # Daily
           performance_window_days=7,
           min_trades=20,
           require_approval=True,  # ⭐ MANUAL APPROVAL
       ),
       
       # Competition config
       competition_config=CompetitionConfig(
           total_capital=Decimal("10000"),  # Your total capital
       ),
   )
   ```

2. **Test Phase 2 Standalone**
   ```bash
   python scripts/start_autonomous_phase2.py
   ```
   
   Expected output:
   ```
   PHASE 2: MANUAL APPROVAL - STARTED
   🔄 Running ranking cycle...
   ⚠️  3 RANKING CHANGES DETECTED
   ⚠️  These changes are PENDING your approval
   ✅ Phase 2 is working correctly!
   ```

3. **Start Trading with Phase 2**
   ```bash
   # Restart your trading loop with updated config
   ```

### Daily Phase 2 Workflow

**Each morning (or whenever ranking cycle runs):**

1. **Check for Pending Changes**
   ```bash
   python scripts/approve_ranking_changes.py
   ```
   
   Or programmatically:
   ```python
   pending = autonomous_system.ranking_loop.get_pending_changes()
   print(f"{len(pending)} changes pending")
   ```

2. **Review Performance Data**
   ```sql
   sqlite3 polytrader.db "
   SELECT strategy_name,
          sharpe_7d,
          win_rate_7d,
          pnl_7d,
          trades_7d,
          drawdown_7d
   FROM live_strategy_metrics
   WHERE timestamp = (
       SELECT MAX(timestamp) 
       FROM live_strategy_metrics
   )
   ORDER BY sharpe_7d DESC;"
   ```

3. **Review Recommended Changes**
   ```python
   for change in pending:
       print(f"{change.strategy_name}:")
       print(f"  Rank: {change.old_rank} → {change.new_rank}")
       print(f"  Allocation: ${change.old_allocation} → ${change.new_allocation}")
       print(f"  Reason: {change.reason}")
   ```

4. **Approve or Reject**
   
   **To approve:**
   ```python
   await autonomous_system.ranking_loop.approve_pending_changes()
   ```
   
   **To reject:**
   ```python
   autonomous_system.ranking_loop.reject_pending_changes()
   ```

### Decision Criteria

**Approve changes if:**
- ✅ Rank changes match observed performance
- ✅ Based on sufficient data (>30 trades)
- ✅ Allocation changes are reasonable (<50% change)
- ✅ No recent code changes to strategies
- ✅ Performance is stable (not erratic)

**Reject changes if:**
- ❌ Rank changes seem random or erratic
- ❌ Based on insufficient data (<20 trades)
- ❌ Strategy just had code update
- ❌ Performance is volatile or inconsistent
- ❌ External factors affecting market

### Monitoring Phase 2

**Track approval history:**
```sql
SELECT strategy_name,
       new_allocation,
       allocation_reason,
       timestamp
FROM capital_allocation_history
ORDER BY timestamp DESC
LIMIT 20;
```

### Success Criteria for Phase 2

After 1 week, verify:

- ✅ Ranking cycle runs daily without errors
- ✅ Recommendations match your intuition
- ✅ Manual approvals working correctly
- ✅ Allocation changes are being applied
- ✅ No unexpected behavior

---

## 🔍 Troubleshooting

### Issue: No trades being tracked

**Check:**
```python
# Verify on_trade_completed is being called
print(f"Monitor exists: {autonomous_system.monitor is not None}")
```

**Solution:** Ensure you're calling `autonomous_system.on_trade_completed()` after each trade.

### Issue: No ranking changes detected

**Possible reasons:**
- Not enough trades (need min_trades, default 20)
- Performance too similar across strategies
- Rebalance threshold too high

**Check:**
```sql
SELECT strategy_name, trades_7d, sharpe_7d, win_rate_7d
FROM live_strategy_metrics
WHERE timestamp = (SELECT MAX(timestamp) FROM live_strategy_metrics);
```

### Issue: Rankings don't match expectations

**Review calculation:**
- Rankings based on Sharpe ratio primarily
- Also considers win rate, profit factor, drawdown
- Check `AgentCompetition.rank_agents()` for formula

---

## 📊 Example: 1-Week Timeline

### Day 1 (Monday)
- ✅ Deploy Phase 1
- ✅ Verify monitoring works
- ✅ Check first metrics appear in DB

### Day 2-3 (Tue-Wed)
- ✅ Monitor daily
- ✅ Verify metrics across all strategies
- ✅ Check for any alerts

### Day 4-5 (Thu-Fri)
- ✅ Review accumulated data
- ✅ Compare with manual tracking
- ✅ Validate accuracy

### Day 6-7 (Weekend)
- ✅ Analyze 1-week results
- ✅ Document baseline performance
- ✅ Prepare for Phase 2

### Day 8 (Monday Week 2)
- ✅ Deploy Phase 2
- ✅ First ranking cycle runs
- ✅ Review and approve/reject changes

### Day 9-14 (Week 2)
- ✅ Daily review of recommendations
- ✅ Track approval/rejection patterns
- ✅ Build confidence in system

---

## 📈 What to Expect

### Phase 1 Outcomes

**You should see:**
- Accurate real-time performance tracking
- Clear differentiation between strategies
- Historical trends becoming visible
- Alerts on performance issues (if any)

**Typical metrics after 1 week:**
- 50-200 trades per strategy
- Sharpe ratios: 0.3 - 1.5 range
- Win rates: 40-70%
- Clear leaders and laggards

### Phase 2 Outcomes

**You should see:**
- Top performers get more capital
- Underperformers get less
- Reasonable allocation changes (10-30%)
- 1-3 changes per day typically

**Example ranking:**
```
Day 8 Recommendations:
  1. learning_strategy: +$500 (70% win rate, 1.8 Sharpe)
  2. mean_reversion: +$200 (65% win rate, 1.2 Sharpe)
  3. trend_following: -$700 (48% win rate, 0.4 Sharpe)
```

---

## 🎯 Next Steps After Phase 2

Once Phase 2 is successful for 1 week:

**Phase 3: Limited Automation** (Weeks 3-4)
- Enable feedback control (conservative thresholds)
- Enable A/B testing (5% allocation)
- Automatic approval for ranking (but conservative)

**Phase 4: Full Autonomy** (Week 5+)
- Enable all features
- Increase A/B test allocation to 20%
- Full autonomous operation

See `AUTONOMOUS_OPTIMIZATION_COMPLETE.md` for full rollout plan.

---

## 📞 Support

**If you encounter issues:**
1. Check logs: `logs/polytrader.log`
2. Query database for metrics
3. Run test scripts to isolate problem
4. Review this guide's troubleshooting section

**Common questions:**
- "When will I see first metrics?" → After first trade
- "How often do metrics update?" → After each trade
- "When does ranking run?" → Daily at midnight (configurable)
- "Can I force a ranking cycle?" → Yes, call `run_ranking_cycle()` manually

---

## ✅ Checklist

### Phase 1 Deployment
- [ ] Database migration applied
- [ ] Test script run successfully
- [ ] Integrated with trading loop
- [ ] Monitoring active for all strategies
- [ ] Daily checks scheduled
- [ ] 1 week of data collected

### Phase 2 Deployment
- [ ] Phase 1 successful
- [ ] Configuration updated for Phase 2
- [ ] Test script run successfully
- [ ] First ranking cycle completed
- [ ] Approval workflow tested
- [ ] Daily review process established

### Ready for Phase 3
- [ ] Phase 2 successful for 1 week
- [ ] Comfortable with recommendations
- [ ] Approval patterns are consistent
- [ ] No unexpected behavior
- [ ] Team ready for more automation

---

**Good luck with your rollout!** 🚀

The system is designed to be gradual and safe. Take your time, monitor closely, and build confidence before moving to the next phase.
