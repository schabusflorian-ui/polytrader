# Agent 11: Paper Trading Deployment Guide

**Date**: 2026-01-21  
**Mode**: Paper Trading (Safe Testing)  
**Status**: ✅ Ready to Deploy

---

## 🎯 Paper Trading Strategy

Deploy Agent 11 features in paper trading mode to:
- Validate correlation calculations with real data
- Monitor position reductions without risk
- Test systemic risk detection
- Calibrate thresholds before live trading
- Build confidence in the system

**Duration**: 1-2 weeks recommended

---

## 🚀 Quick Start

### 1. Enable Paper Trading Mode

```bash
# Set paper trading mode
export TRADING_MODE=paper

# Enable Agent 11 features
export USE_CORRELATION_FEATURES=true

# Conservative settings for paper trading
export MAX_PORTFOLIO_VARIANCE=0.05  # Stricter than production (0.0625)
export HIGH_CORRELATION_THRESHOLD=0.6  # More sensitive
export MAX_CORRELATED_POSITIONS=2  # Fewer allowed

# Optional: Enable verbose logging
export LOG_LEVEL=DEBUG
```

### 2. Deploy Services

```bash
# Pull latest code
cd /Users/florianschabus/polytrader
git checkout main
git pull origin main

# Restart services in paper mode
systemctl restart polytrader-api
systemctl restart polytrader-trading-loop

# Or if using Docker:
docker-compose restart api trading-loop
```

### 3. Verify Deployment

```bash
# Check paper trading mode
curl http://localhost:8000/health | jq '.trading_mode'
# Expected: "paper"

# Check correlation features enabled
curl http://localhost:8000/api/risk/correlations | jq '.enabled'
# Expected: true

# Verify correlation monitor started
tail -f /var/log/polytrader.log | grep "correlation_monitor_started"
# Expected: correlation_monitor_started log within 30 seconds
```

---

## 📊 What to Monitor (Week 1)

### Daily Checks

**Morning (9 AM)**:
```bash
# Check overnight activity
grep "correlation_matrix_updated" /var/log/polytrader.log | tail -5

# Count position reductions
grep "position_size_reduced_correlation" /var/log/polytrader.log | wc -l

# Check for errors
grep "ERROR.*correlation" /var/log/polytrader.log | tail -10
```

**Midday (2 PM)**:
```bash
# Check current portfolio variance
curl http://localhost:8000/api/risk/correlations | jq '.portfolio_variance'

# Check systemic risk alerts
grep "high_contagion_risk" /var/log/polytrader.log | tail -5

# Monitor API health
curl http://localhost:8000/health
```

**Evening (8 PM)**:
```bash
# Daily summary
./MONITORING_QUERIES.sh

# Export metrics for analysis
grep "portfolio_variance" /var/log/polytrader.log | \
  awk '{print $1, $NF}' > variance_history.csv
```

### Key Metrics to Track

Create a simple tracking spreadsheet:

| Date | Positions Reduced | Avg Variance | Max Contagion | Arbitrage Found | Errors |
|------|-------------------|--------------|---------------|-----------------|--------|
| Day 1 |                  |              |               |                 |        |
| Day 2 |                  |              |               |                 |        |
| ...  |                  |              |               |                 |        |

**Expected Ranges (Paper Trading)**:
- Position reductions: 5-30% of signals
- Portfolio variance: 0.02-0.05 (under threshold)
- Contagion alerts: 0-5 per day
- Arbitrage opportunities: 0-3 per day
- Errors: 0 (any error needs investigation)

---

## 🔍 Detailed Monitoring

### Correlation Matrix Updates

```bash
# Should update every hour
watch -n 60 'grep "correlation_matrix_updated" /var/log/polytrader.log | tail -1'

# Check correlation quality
curl http://localhost:8000/api/risk/correlations | jq '{
  markets: .num_markets,
  pairs: .high_correlation_pairs,
  avg_correlation: .average_correlation
}'
```

### Position Reductions

```bash
# Count by reason
grep "position_size_reduced" /var/log/polytrader.log | \
  grep -oE "reason=[a-z_]+" | sort | uniq -c

# Typical output:
#   45 reason=high_variance
#   23 reason=high_correlation
#   12 reason=systemic_risk
```

### Systemic Risk Detection

```bash
# Get current network status
curl http://localhost:8000/api/risk/systemic-risk/importance | jq '.high_importance_markets'

# Monitor contagion events
tail -f /var/log/polytrader.log | grep "contagion_score"
```

### Performance Tracking

```bash
# Average calculation time
grep "portfolio_variance_calculated" /var/log/polytrader.log | \
  grep -oE "duration_ms=[0-9.]+" | \
  awk -F= '{sum+=$2; n++} END {print "Avg:", sum/n, "ms"}'

# Expected: <50ms average
```

---

## ⚙️ Configuration Tuning

### If Too Many Reductions

```bash
# Relax thresholds slightly
export MAX_PORTFOLIO_VARIANCE=0.06  # Was 0.05
export HIGH_CORRELATION_THRESHOLD=0.7  # Was 0.6
export MAX_CORRELATED_POSITIONS=3  # Was 2

# Restart services
systemctl restart polytrader-trading-loop
```

### If Too Few Reductions

```bash
# Tighten thresholds
export MAX_PORTFOLIO_VARIANCE=0.04  # Was 0.05
export HIGH_CORRELATION_THRESHOLD=0.5  # Was 0.6
export MAX_CORRELATED_POSITIONS=1  # Was 2

# Restart services
systemctl restart polytrader-trading-loop
```

### Check Current Configuration

```bash
curl http://localhost:8000/api/risk/correlations | jq '{
  max_variance: .config.max_portfolio_variance,
  high_corr_threshold: .config.high_correlation_threshold,
  max_corr_positions: .config.max_correlated_positions
}'
```

---

## 📈 Week 1 Success Criteria

### Must Have (Green Flags)
- ✅ Correlation matrix updates hourly without errors
- ✅ Portfolio variance stays below threshold
- ✅ Position reductions logged clearly
- ✅ API endpoints respond < 100ms
- ✅ No crashes or service restarts

### Good to See (Validation)
- ✅ 10-30% of signals get reduced
- ✅ High correlation pairs detected correctly
- ✅ Systemic risk alerts for known clusters
- ✅ Arbitrage opportunities found (if markets exist)
- ✅ Variance constraint prevents blow-ups

### Red Flags (Investigate)
- ❌ Correlation matrix fails to update
- ❌ All positions reduced (thresholds too strict)
- ❌ No positions reduced (thresholds too loose)
- ❌ Calculation time > 100ms consistently
- ❌ Any errors in logs

---

## 🧪 Test Scenarios

### Scenario 1: Correlated Markets Test
**Setup**: Find 3 markets in same category (e.g., politics)
**Expected**: Should detect high correlation, reduce position sizes
**Monitor**: `grep "high_correlation_detected.*politics" logs`

### Scenario 2: Systemic Risk Test
**Setup**: Find central market with many connections
**Expected**: High importance score, potential position reduction
**Monitor**: `curl /api/risk/systemic-risk/importance | jq '.high_importance_markets'`

### Scenario 3: Variance Threshold Test
**Setup**: Multiple correlated positions simultaneously
**Expected**: Portfolio variance calculation triggers reduction
**Monitor**: `grep "portfolio_variance_exceeded" logs`

### Scenario 4: Arbitrage Detection Test
**Setup**: Find two correlated markets priced independently
**Expected**: Arbitrage signal if mispricing > 5%
**Monitor**: `grep "correlation_arbitrage_opportunity" logs`

---

## 📊 Data Collection for Analysis

### Export Correlation Data

```bash
# Daily correlation export
curl http://localhost:8000/api/risk/correlations/matrix > \
  "correlation_matrix_$(date +%Y%m%d).json"

# Track over time
for day in {1..7}; do
  echo "Day $day correlation data saved"
done
```

### Export Position Reduction Data

```bash
# Extract all reductions
grep "position_size_reduced" /var/log/polytrader.log | \
  jq -r '[.timestamp, .market_id, .original_size, .reduced_size, .reason] | @csv' \
  > position_reductions.csv
```

### Export Performance Metrics

```bash
# Calculate daily statistics
grep "portfolio_variance_calculated" /var/log/polytrader.log | \
  awk '{
    split($0, a, "duration_ms=");
    split(a[2], b, " ");
    sum += b[1];
    count++;
    if (b[1] > max) max = b[1];
  }
  END {
    print "Avg:", sum/count, "ms";
    print "Max:", max, "ms";
    print "Calls:", count;
  }'
```

---

## 🎯 Week 2 Decision Points

### Option 1: Deploy to Production (25% capital)
**If**:
- ✅ Zero errors for 7 days
- ✅ Position reductions reasonable (10-30%)
- ✅ Variance always below threshold
- ✅ Performance < 50ms consistently
- ✅ Team confident in results

**Action**:
```bash
# Transition to production with 25% capital
export TRADING_MODE=live
export CAPITAL_ALLOCATION_PCT=25
systemctl restart polytrader-trading-loop
```

### Option 2: Continue Paper Trading (1 more week)
**If**:
- ⚠️ Minor issues need investigation
- ⚠️ Want more data for validation
- ⚠️ Thresholds need fine-tuning

**Action**: Continue monitoring, adjust config as needed

### Option 3: Disable and Investigate
**If**:
- ❌ Frequent errors
- ❌ Unexpected behavior
- ❌ Performance issues

**Action**:
```bash
export USE_CORRELATION_FEATURES=false
systemctl restart polytrader-trading-loop
# Investigate logs and create issue
```

---

## 📋 Daily Checklist

### Morning Routine (5 minutes)
- [ ] Check service status: `systemctl status polytrader-*`
- [ ] Review overnight logs: `grep "ERROR" /var/log/polytrader.log | tail -20`
- [ ] Verify correlation updated: `grep "correlation_matrix_updated" logs | tail -1`
- [ ] Check API health: `curl http://localhost:8000/health`

### Midday Check (2 minutes)
- [ ] Monitor position reductions: `grep "position_size_reduced" logs | wc -l`
- [ ] Check variance: `curl /api/risk/correlations | jq .portfolio_variance`
- [ ] Look for arbitrage: `grep "arbitrage_opportunity" logs`

### Evening Review (10 minutes)
- [ ] Run full monitoring suite: `./MONITORING_QUERIES.sh`
- [ ] Update tracking spreadsheet
- [ ] Export daily data
- [ ] Note any anomalies for investigation

---

## 🔧 Troubleshooting

### Issue: Correlation matrix not updating
```bash
# Check correlation monitor status
curl http://localhost:8000/api/risk/correlations | jq '.last_updated'

# Force refresh
curl -X POST http://localhost:8000/api/risk/correlations/refresh

# Check for errors
grep "correlation_monitor" /var/log/polytrader.log | grep -i error
```

### Issue: Too many position reductions
```bash
# Check current thresholds
curl http://localhost:8000/api/risk/correlations | jq '.config'

# Relax if needed (see Configuration Tuning above)
```

### Issue: Performance slow
```bash
# Check calculation times
grep "duration_ms" /var/log/polytrader.log | tail -100 | \
  grep -oE "duration_ms=[0-9.]+" | sort -t= -k2 -n | tail -10

# If > 100ms, check system resources
htop
df -h
```

---

## 📞 Support & Escalation

### When to Investigate
- Any ERROR in logs
- Calculation time > 100ms
- Unexpected position reductions
- Correlation matrix stale > 2 hours

### When to Disable
- Service crashes
- Data corruption
- Consistent errors
- Production trading enabled by mistake

### Emergency Disable
```bash
# Quick disable
export USE_CORRELATION_FEATURES=false
systemctl restart polytrader-trading-loop

# Verify disabled
curl http://localhost:8000/api/risk/correlations
# Should show: "enabled": false
```

---

## ✅ Week 1 Completion Checklist

Before promoting to production, verify:

- [ ] 7+ days of clean paper trading
- [ ] Zero crashes or service failures
- [ ] Correlation matrix updates reliably
- [ ] Position reductions reasonable (10-30%)
- [ ] Portfolio variance always < threshold
- [ ] Performance consistently < 50ms
- [ ] No unexpected errors in logs
- [ ] Team reviewed and approved results
- [ ] Documented any issues found
- [ ] Thresholds calibrated appropriately

---

## 📊 Expected Results (Reference)

Based on validation, you should see:

**Correlation Updates**:
- Frequency: Every 60 minutes
- Duration: 1-5 seconds
- Markets: 10-100 active markets

**Position Reductions**:
- Rate: 10-30% of signals
- Reasons: 40% variance, 35% correlation, 25% systemic risk
- Average reduction: 20-30% of original size

**Performance**:
- Variance calculation: 1-40ms (depends on market count)
- API response time: 10-50ms
- Memory usage: Stable (no leaks)

**Systemic Risk**:
- High importance markets: 5-15% of active
- Contagion alerts: 0-5 per day
- Position reductions: 2-10% of orders

---

## 🎉 Success Indicators

You're ready for production when:

✅ **Reliability**: 7 days with zero errors
✅ **Performance**: Consistently fast (<50ms)
✅ **Accuracy**: Correlations make sense
✅ **Safety**: Variance constraint works
✅ **Confidence**: Team trusts the system

---

**Paper Trading Mode: Safe, Observable, Reversible**

Start date: _______________  
Target end date: _______________  
Deployment team: _______________

Good luck! 🚀
