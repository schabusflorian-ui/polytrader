# Correlation Validation - Quick Reference Card

## 🚀 One Command to Rule Them All

```bash
python scripts/run_full_validation.py --start-date 2023-01-01 --end-date 2024-01-01
```

**Duration**: 30-60 minutes  
**Output**: `validation_results/VALIDATION_REPORT.md`

---

## ✅ Success Criteria (AUTO-CHECKED)

| Metric | Target | Pass/Fail |
|--------|--------|-----------|
| Drawdown Reduction | ≥ 20% | AUTO |
| Sharpe Maintained | Change > -0.1 | AUTO |
| Adjustment Rate | 30-50% | AUTO |

**Verdict**: Clear APPROVE/CAUTION/REJECT recommendation

---

## 📊 What You Get

### 1. Backtest Comparison
```
Baseline vs Correlation-Adjusted:
  Drawdown: -28.5% → -19.3% (32% reduction) ✅
  Sharpe: 1.45 → 1.52 (+0.07) ✅
  Adjustments: 38.5% of trades ✅
```

### 2. Correlation Calibration
```
Learned from 90 days of your data:
  politics × politics: 0.60 → 0.73 (update!)
  'musk' × 'musk': 0.71 (add new keyword!)
  Threshold: 0.70 → 0.76 (optimize!)
```

### 3. Threshold Tuning
```
Tested 5 thresholds:
  Kelly 15%: Sharpe 1.58, DD -15.3%
  Kelly 20%: Sharpe 1.62, DD -18.7% ← OPTIMAL
  Kelly 25%: Sharpe 1.55, DD -22.1% (current)
```

---

## 🔧 Individual Scripts

### Backtest Only (20 min)
```bash
python scripts/backtest_correlation_impact.py \
  --start-date 2023-01-01 \
  --end-date 2024-01-01 \
  --output backtest.json
```

### Calibration Only (15 min)
```bash
python scripts/calibrate_correlation_defaults.py \
  --lookback-days 90 \
  --output calibration.json
```

### Tuning Only (30 min)
```bash
python scripts/tune_variance_threshold.py \
  --start-date 2023-01-01 \
  --end-date 2024-01-01 \
  --output tuning.json
```

---

## 📋 Deployment Workflow

### Week 0: Validation ✓
```bash
python scripts/run_full_validation.py
# → Review validation_results/VALIDATION_REPORT.md
# → Apply recommended config updates
```

### Week 1: Paper Trading
```bash
# Monitor dashboard: http://localhost:3000/risk
# Check logs: grep correlation /var/log/polytrader.log
# Verify adjustment rate 30-40%
```

### Week 2-5: Staged Rollout
```
Week 2: 25% bankroll → Monitor daily
Week 3: 50% bankroll → Monitor daily
Week 4: 75% bankroll → Monitor daily
Week 5: 100% bankroll → Monitor weekly
```

---

## 🎯 Expected Results

### PASS (Deploy to Production)
```
✅ Drawdown reduced by 32%
✅ Sharpe improved by +0.07
✅ 38% of trades adjusted
→ Deploy with full bankroll
```

### CAUTION (Paper Trade First)
```
⚠️ Drawdown reduced by 15%
⚠️ Sharpe maintained
⚠️ 25% of trades adjusted
→ Paper trade 1 week, then 50% bankroll
```

### FAIL (Do Not Deploy)
```
❌ Drawdown reduced by 5%
❌ Sharpe decreased
❌ Only 10% of trades adjusted
→ Investigate issues, re-calibrate, re-run
```

---

## 🔍 Troubleshooting

### "No OHLCV data found"
```bash
# Check data collection
psql polytrader -c "SELECT COUNT(*) FROM ohlcv_bars;"
# Wait 24-48 hours if empty
```

### "Adjustment rate is 0%"
```python
# Variance threshold too high
# Edit config.py:
max_portfolio_variance = 0.0400  # Lower from 0.0625
```

### "Backtest runs too slow"
```bash
# Use shorter period
--start-date 2024-01-01 --end-date 2024-06-30
```

### "Correlations all 0.2"
```bash
# Need more price history
correlation_min_observations = 10  # Lower from 20
```

---

## 📁 Output Files

```
validation_results/
├── VALIDATION_REPORT.md           ← Start here!
├── backtest_comparison.json       ← Detailed metrics
├── correlation_calibration.json   ← Config updates
├── threshold_tuning.json          ← Optimal threshold
└── validation_report.json         ← Master report
```

---

## ⚙️ Configuration Updates

### After validation passes, apply recommendations:

**1. Update category defaults**
```python
# src/polytrader/risk/polymarket/kelly/category_defaults.py
CATEGORY_DEFAULTS = {
    ('politics', 'politics'): 0.73,  # Was 0.60
    # ... copy from calibration.json
}
```

**2. Update variance threshold**
```python
# src/polytrader/risk/polymarket/kelly/config.py
max_portfolio_variance: float = 0.0400  # Was 0.0625
```

**3. Add new keywords**
```python
# src/polytrader/risk/polymarket/kelly/category_defaults.py
KEYWORD_OVERRIDES = {
    ('musk', 'musk'): 0.71,  # New!
    # ... copy from calibration.json
}
```

---

## 📈 Monitoring (Post-Deployment)

### Daily Checks
```bash
# Dashboard
open http://localhost:3000/risk

# API
curl http://localhost:8000/api/risk/correlations

# Logs
tail -f /var/log/polytrader.log | grep correlation
```

### Weekly Review
```bash
# Re-run calibration if >10 new markets
python scripts/calibrate_correlation_defaults.py

# Check for new patterns
grep "correlation_adjusted" /var/log/polytrader.log | wc -l
```

### Monthly Re-Calibration
```bash
# Full validation with latest data
python scripts/run_full_validation.py \
  --start-date $(date -d '1 year ago' +%Y-%m-%d) \
  --end-date $(date +%Y-%m-%d)
```

---

## 🎯 Key Metrics to Watch

| Metric | Healthy Range | Action If Outside |
|--------|---------------|-------------------|
| Adjustment Rate | 30-40% | Tune threshold |
| Portfolio Variance | < 0.0625 | Check calculations |
| Correlation Updates | Every hour | Restart monitor |
| P&L Attribution | Match backtest | Investigate |

---

## 📞 Quick Links

- **Full Guide**: `VALIDATION_GUIDE.md`
- **User Guide**: `CORRELATION_QUICK_START.md`
- **Technical**: `AGENT_11_IMPLEMENTATION_COMPLETE.md`
- **Summary**: `AGENT_11_COMPLETE_WITH_VALIDATION.md`

---

## 💡 Pro Tips

1. **First validation?** Use 1 year of data minimum
2. **Multiple markets?** Calibration is critical
3. **High volatility?** Use conservative threshold
4. **Low adjustment rate?** Your markets might be uncorrelated (that's ok!)
5. **Failed validation?** Check OHLCV data completeness first

---

## 🚨 Red Flags

| Issue | Meaning | Fix |
|-------|---------|-----|
| Adjustment rate < 10% | System not working | Lower threshold |
| All correlations 0.2 | No price data | Wait 24h or check DB |
| Backtest DD worse | Bug or bad config | Check implementation |
| High variance with low corr | Calculation error | Verify formula |

---

## ✅ Final Checklist

Before deploying to production:

- [ ] Validation passed (drawdown ≥ 20%)
- [ ] Config updated with calibrated values
- [ ] Paper traded for 1 week
- [ ] Dashboard monitoring set up
- [ ] Alert thresholds configured
- [ ] Rollout plan documented
- [ ] Rollback procedure ready

---

## 🎉 You're Ready!

Run validation:
```bash
python scripts/run_full_validation.py --start-date 2023-01-01 --end-date 2024-01-01
```

Review results:
```bash
cat validation_results/VALIDATION_REPORT.md
```

Deploy if passed:
```bash
# Apply config updates
# Paper trade 1 week
# Staged rollout: 25% → 50% → 100%
```

**Good luck!** 🚀
