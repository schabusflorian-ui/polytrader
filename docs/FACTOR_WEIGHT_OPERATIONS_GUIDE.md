# Factor Weight System - Operations Guide

**Version**: 1.0  
**Last Updated**: January 19, 2026  
**Status**: ✅ Production Ready

---

## 📋 **Table of Contents**

1. [Overview](#overview)
2. [Daily Operations](#daily-operations)
3. [Weekly Monitoring](#weekly-monitoring)
4. [Monthly Maintenance](#monthly-maintenance)
5. [Troubleshooting](#troubleshooting)
6. [Cron Job Setup](#cron-job-setup)

---

## 🎯 **Overview**

The Factor Weight System automatically filters and ranks markets based on empirically validated factors:
- **Momentum** (IC = 0.491)
- **Liquidity** (IC = -0.170, contrarian signal)
- **Volume** (IC = 0.113)

**Key Features**:
- ✅ Category-specific weights (crypto ≠ sports ≠ politics)
- ✅ Automatic IC drift detection (20% threshold)
- ✅ Semi-automated weight optimization
- ✅ Regime detection and adaptation

---

## 📊 **Daily Operations**

### **1. Monitor Factor Scores in Logs**

**Location**: `/var/log/polytrader/signals.log` (or wherever your logs are)

**What to Look For**:
```bash
# Check that composite scores are being calculated
tail -f /var/log/polytrader/signals.log | grep "composite_score_calculated"

# Expected output:
# composite_score_calculated market_id=0x1234... category=crypto momentum=0.8 liquidity=0.3 volume=0.6 composite=75.2

# Check that markets are being filtered by factor score
tail -f /var/log/polytrader/signals.log | grep "markets_filtered_by_factors"

# Expected output:
# markets_filtered_by_factors original_count=50 filtered_count=15 removed=35
```

**Health Check**: You should see these messages for every trade planning cycle.

### **2. Verify Category Weights Are Applied**

```bash
# Check category-specific weight application
tail -f /var/log/polytrader/signals.log | grep "applied_category_weights"

# Expected output:
# applied_category_weights category=crypto weights={'momentum': 0.60, 'liquidity': 0.30, 'volume': 0.10}
```

**What to Expect**:
- **Crypto**: 60% momentum (not 63.5%!)
- **Sports**: 70% momentum
- **NBA**: 60% momentum + 30% volume
- **Politics**: 50% momentum

If you see the global weights (63.5% momentum) for crypto, category overrides aren't working!

### **3. Spot Check Market Selection**

**Manual Check** (once per day):
```python
# Quick test
from polytrader.analytics.factors import FactorCalculator
from polytrader.data.storage import get_database

db = get_database()
with db.session() as session:
    calc = FactorCalculator(session)
    
    # Check crypto weights
    crypto_weights = calc._load_factor_weights('crypto')
    print(f"Crypto momentum weight: {crypto_weights['momentum']}")
    
    # Should print: 0.60 (not 0.635!)
    assert crypto_weights['momentum'] == 0.60, "Category weights not applied!"
    print("✅ Category weights working!")
```

---

## 📈 **Weekly Monitoring**

### **1. Run IC Monitoring Script**

**Frequency**: Every Monday at 9:00 AM

**Command**:
```bash
cd /Users/florianschabus/polytrader
venv310/bin/python scripts/monitor_factor_ic_weekly.py
```

**What It Does**:
1. Calculates ICs on markets resolved in last 30 days
2. Compares to baseline ICs (momentum=0.491, liquidity=-0.170, volume=0.113)
3. Alerts if any factor degrades >20%

**Expected Output** (healthy):
```
WEEKLY FACTOR IC MONITORING - 2026-01-20 09:00:00
================================================================================

Baseline ICs (from 910-market validation):
  momentum       : +0.4910
  liquidity      : -0.1700
  volume         : +0.1130

Analyzing last 30 days of resolutions...

IC Drift Analysis:
  momentum       : +5.2% (+0.4910 → +0.5165) ✅
  liquidity      : -3.1% (-0.1700 → -0.1647) ✅
  volume         : +8.4% (+0.1130 → +0.1225) ✅

✅ All factors stable! No alerts triggered.
```

**Expected Output** (alert):
```
IC Drift Analysis:
  momentum       : -22.5% (+0.4910 → +0.3805) 🚨
  liquidity      : +5.0% (-0.1700 → -0.1615) ✅
  volume         : +3.2% (+0.1130 → +0.1166) ✅

================================================================================
🚨 ALERTS TRIGGERED
================================================================================

⚠️  MOMENTUM has degraded -22.5%
   Baseline IC: +0.4910
   Recent IC:   +0.3805
   Change:      -22.5%

📋 RECOMMENDED ACTIONS:
1. Investigate why IC has degraded
2. Check if market regime has changed (trending → mean-reverting?)
3. Consider running weight optimizer to adjust
4. Review recent resolved markets for anomalies

🤖 AUTO-ADJUSTMENT AVAILABLE:
   Run: python scripts/optimize_factor_weights.py --auto-adjust
```

### **2. Review Performance Metrics**

**Check**:
- Win rate (should be +5-10% vs. pre-factor baseline)
- Sharpe ratio (should be +15-25% vs. baseline)
- Factor score distribution (avg should be >60)

**How to Track**:
```sql
-- Query recent trade performance
SELECT 
    DATE(created_at) as trade_date,
    COUNT(*) as trades,
    AVG(CASE WHEN profitable THEN 1 ELSE 0 END) * 100 as win_rate_pct
FROM trades
WHERE created_at > NOW() - INTERVAL '7 days'
GROUP BY DATE(created_at)
ORDER BY trade_date;
```

---

## 🔧 **Monthly Maintenance**

### **1. Weight Optimization (Optional)**

**When to Run**:
- If IC monitoring shows persistent degradation
- After major market regime change (e.g., election → post-election)
- Every 3 months as routine maintenance

**Process**:

**Step 1**: Dry run (see what would change)
```bash
python scripts/optimize_factor_weights.py --dry-run
```

**Step 2**: Review output
```
Optimized Weights (max adjustment: 10%):
  momentum       : 0.698 (change: +0.063 / +9.9%)
  liquidity      : 0.198 (change: -0.022 / -10.0%)
  volume         : 0.104 (change: -0.041 / -28.3%)
```

**Step 3**: Apply if changes make sense
```bash
python scripts/optimize_factor_weights.py --auto-adjust
```

**Step 4**: Restart trading system
```bash
# Your restart command here, e.g.:
systemctl restart polytrader
# or
supervisorctl restart polytrader
```

**Step 5**: Monitor for 1 week
- Check that new weights are being used
- Verify performance improves (or at least doesn't degrade)

### **2. Out-of-Sample Validation**

**Frequency**: Every 3 months

**Purpose**: Ensure factors aren't overfitting

**How to Run**:
```python
from polytrader.analytics.factors import FactorValidator
from polytrader.data.storage import get_database

db = get_database()
with db.session() as session:
    validator = FactorValidator(session)
    
    # Walk-forward validation
    results = validator.walk_forward_validation(
        train_months=12,
        test_months=3
    )
    
    # Check for overfitting
    is_overfit, reason = validator.is_overfitted(
        results,
        degradation_threshold=0.30  # Alert if >30% degradation
    )
    
    if is_overfit:
        print(f"⚠️  OVERFITTING DETECTED: {reason}")
        print("Consider reducing factor complexity or adjusting lookback periods")
    else:
        print("✅ Factors validate out-of-sample")
```

---

## 🚨 **Troubleshooting**

### **Issue 1: No "composite_score_calculated" in Logs**

**Symptom**: Factor scores aren't being calculated

**Check**:
```bash
# Verify TradePlanner has factor filtering enabled
grep "enable_factor_analysis" src/polytrader/signals/polymarket/trade_planner.py
```

**Fix**: Ensure `enable_factor_analysis=True` in TradePlanner initialization

---

### **Issue 2: All Markets Getting Global Weights**

**Symptom**: No "applied_category_weights" messages, or crypto shows 63.5% momentum

**Check**:
```bash
# Verify config has category overrides
cat config/factor_analysis.yaml | grep -A 10 "category_overrides"
```

**Fix**: Ensure `config/factor_analysis.yaml` has:
```yaml
factor_weights:
  global:
    momentum: 0.635
    liquidity: 0.220
    volume: 0.145
  
  category_overrides:
    crypto:
      momentum: 0.60
      liquidity: 0.30
      volume: 0.10
```

---

### **Issue 3: IC Monitoring Shows No Recent Data**

**Symptom**: "No recent resolutions found"

**Root Cause**: No markets have resolved in last 30 days

**Action**: 
- This is normal if markets resolve slowly
- Consider increasing lookback period: `--lookback-days 60`
- Or wait until more markets resolve

---

### **Issue 4: Factor Scores All Very Low**

**Symptom**: All markets scoring <40/100

**Possible Causes**:
1. **Market regime changed**: Trending → mean-reverting
2. **Factor data issue**: OHLCV data not updating
3. **Normalization issue**: Factor values out of expected range

**Debug**:
```python
from polytrader.analytics.factors import FactorCalculator
from polytrader.data.storage import get_database

db = get_database()
with db.session() as session:
    calc = FactorCalculator(session)
    
    # Check raw factor values
    from polytrader.data.storage.repositories import MarketRepository
    market = MarketRepository(session).get_active_markets(limit=1)[0]
    
    factors = calc.calculate_factors(market)
    print(f"Raw factors:")
    print(f"  Momentum: {factors.momentum_factor}")
    print(f"  Liquidity: {factors.liquidity_factor}")
    print(f"  Volume: {factors.volume_factor}")
    
    # Should be in range [-3, +3] typically
    # If all are very negative, data issue!
```

---

## ⏰ **Cron Job Setup**

### **Weekly IC Monitoring**

Add to crontab (`crontab -e`):

```bash
# Weekly Factor IC Monitoring (every Monday at 9:00 AM)
0 9 * * 1 cd /Users/florianschabus/polytrader && venv310/bin/python scripts/monitor_factor_ic_weekly.py >> /var/log/polytrader/ic_monitoring.log 2>&1

# Email results (optional)
5 9 * * 1 tail -50 /var/log/polytrader/ic_monitoring.log | mail -s "Weekly Factor IC Report" you@example.com
```

### **Monthly Weight Optimization (Manual Approval)**

**Don't automate weight changes!** Run manually with dry-run, review, then apply.

**Reminder cron**:
```bash
# Monthly reminder to review weights (1st Monday of month at 10:00 AM)
0 10 1-7 * 1 echo "Time to review factor weights! Run: python scripts/optimize_factor_weights.py --dry-run" | mail -s "Monthly Factor Weight Review" you@example.com
```

---

## 📚 **Quick Reference Commands**

```bash
# Daily: Check logs
tail -f /var/log/polytrader/signals.log | grep "composite_score\|markets_filtered"

# Weekly: Run IC monitoring
venv310/bin/python scripts/monitor_factor_ic_weekly.py

# Monthly: Review weights (dry run)
venv310/bin/python scripts/optimize_factor_weights.py --dry-run

# Monthly: Apply weight changes
venv310/bin/python scripts/optimize_factor_weights.py --auto-adjust

# Validate integration
venv310/bin/python scripts/validate_factor_integration.py

# Check config
cat config/factor_analysis.yaml | grep -A 20 "factor_weights"
```

---

## 🎯 **Success Metrics**

Track these metrics to validate the system is working:

| Metric | Target | How to Check |
|--------|--------|--------------|
| **Factor scores logged** | 100% of markets | `grep "composite_score" logs \| wc -l` |
| **Category weights applied** | crypto ≠ politics | `grep "applied_category" logs` |
| **Markets filtered** | Avg score >60 | Check "avg_score" in logs |
| **Win rate improvement** | +5-10% vs baseline | Weekly performance query |
| **Sharpe ratio improvement** | +15-25% vs baseline | Monthly backtest |
| **IC stability** | <20% drift/month | Weekly IC monitoring |

---

## 📞 **Support**

**Issues?**
- Check logs first: `/var/log/polytrader/`
- Run validation: `python scripts/validate_factor_integration.py`
- Review troubleshooting section above

**Documentation**:
- Implementation: `FACTOR_WEIGHT_INTEGRATION_COMPLETE.md`
- IC Results: `MASSIVE_EXPANSION_RESULTS.md`
- This Guide: `docs/FACTOR_WEIGHT_OPERATIONS_GUIDE.md`

---

**Last Updated**: January 19, 2026  
**System Version**: 1.0  
**Status**: 🟢 Production Ready
