# Correlation-Aware Position Sizing - Validation Guide

## Overview

This guide walks you through validating the correlation-aware position sizing system before deploying to production.

## Validation Steps

### Quick Start: Run Everything at Once

```bash
# Run full validation suite (all 3 steps)
python scripts/run_full_validation.py \
  --start-date 2023-01-01 \
  --end-date 2024-01-01 \
  --bankroll 10000 \
  --output-dir validation_results
```

This will:
1. ✅ Run backtest comparison (baseline vs correlation-adjusted)
2. ✅ Calibrate correlation defaults from your data
3. ✅ Tune variance threshold for optimal risk/return
4. ✅ Generate comprehensive validation report

**Results**: Check `validation_results/VALIDATION_REPORT.md`

---

## Step-by-Step Validation

### Step 1: Backtest Comparison

**Purpose**: Validate that correlation-aware sizing reduces drawdowns by 20%+ vs baseline Kelly.

```bash
python scripts/backtest_correlation_impact.py \
  --start-date 2023-01-01 \
  --end-date 2024-01-01 \
  --bankroll 10000 \
  --output backtest_results.json
```

**Expected Output**:
```
CORRELATION BACKTEST COMPARISON SUMMARY
========================================

Performance Metrics:
  Baseline Sharpe:        1.45
  Correlation Sharpe:     1.52
  Improvement:            +0.07

Risk Metrics:
  Baseline Max Drawdown:  -28.50%
  Correlation Drawdown:   -19.30%
  Reduction:              32.3%

Position Sizing:
  Trades Adjusted:        145
  Adjustment Rate:        38.5%
  Size Change:            -12.3%

Verdict:
  ✅ Drawdown reduced by 32.3% (exceeds 20% target)
  ✅ Sharpe ratio improved by +0.07
  ✅ 38% of trades adjusted (correlation system actively working)

STRONG APPROVE: Correlation-aware sizing shows significant improvement.
Recommend deploying to production with full bankroll allocation.
```

**Success Criteria**:
- ✅ Drawdown reduction ≥ 20%
- ✅ Sharpe ratio maintained or improved
- ✅ Adjustment rate ≥ 30% (system actively working)

---

### Step 2: Correlation Calibration

**Purpose**: Learn actual correlations from your market data to improve defaults.

```bash
python scripts/calibrate_correlation_defaults.py \
  --lookback-days 90 \
  --output correlation_calibration.json
```

**Expected Output**:
```
CORRELATION CALIBRATION REPORT
===============================

Analysis Period: 90 days
Markets Analyzed: 47
Correlations Computed: 1081

📊 TOP CATEGORY MISMATCHES:

politics × politics:
  Current:     0.60
  Recommended: 0.73
  Reason: Observed 234 correlations, median 0.73 vs default 0.60

crypto × crypto:
  Current:     0.50
  Recommended: 0.58
  Reason: Observed 89 correlations, median 0.58 vs default 0.50

🔑 TOP KEYWORD UPDATES:

'trump' × 'trump':
  Current:     0.80
  Recommended: 0.82
  Observations: 45

'biden' × 'biden':
  Current:     0.80
  Recommended: 0.75
  Observations: 23

✨ NEW KEYWORDS TO ADD:

'musk' × 'musk': 0.71
  Confidence: HIGH (18 observations)

'ai' × 'ai': 0.64
  Confidence: MEDIUM (12 observations)

🎯 THRESHOLD TUNING:

Current high correlation threshold: 0.70
95th percentile: 0.82
90th percentile: 0.76
75th percentile: 0.68

Consider threshold of 0.76 to capture top 10% of correlations
```

**Actions**:
1. Update `category_defaults.py` with recommended values
2. Add new keywords that were discovered
3. Adjust thresholds based on percentile analysis

---

### Step 3: Threshold Tuning

**Purpose**: Find optimal `max_portfolio_variance` threshold.

```bash
python scripts/tune_variance_threshold.py \
  --start-date 2023-01-01 \
  --end-date 2024-01-01 \
  --bankroll 10000 \
  --output threshold_tuning_results.json
```

**Expected Output**:
```
VARIANCE THRESHOLD TUNING RESULTS
==================================

Thresholds Tested: 5

📊 RESULTS BY THRESHOLD:
Kelly%   Threshold    Sharpe   Return   Drawdown   Adjusted%
----------------------------------------------------------------
15       0.0225       1.58     45.2%    -15.3%     45        
20       0.0400       1.62     52.8%    -18.7%     42        
25       0.0625       1.55     58.3%    -22.1%     38        
30       0.0900       1.48     61.2%    -26.8%     31        
35       0.1225       1.41     63.5%    -31.2%     24        

🎯 RECOMMENDATION:
----------------------------------------------------------------
Recommended Threshold: 0.0400
Recommended Kelly Fraction: 20.00%

Rationale:
  • Threshold 0.0400 (Kelly 20%) provides best risk-adjusted returns
  • Expected Sharpe ratio: 1.62
  • Expected max drawdown: -18.70%

Alternatives:

  Most Conservative:
    Threshold: 0.0225 (Kelly 15%)
    Reason: Minimizes drawdown at cost of some returns

  Most Aggressive:
    Threshold: 0.1225 (Kelly 35%)
    Reason: Maximizes absolute returns but higher risk
```

**Actions**:
1. Update `config.py` with recommended threshold
2. Consider alternatives based on your risk appetite

---

## Interpreting Results

### Backtest Comparison

**PASS**: Deploy to production
- Drawdown reduction ≥ 20%
- Sharpe maintained or improved
- Adjustment rate 30-50%

**CAUTION**: Paper trade first
- Drawdown reduction 10-20%
- OR Sharpe decreased slightly
- Adjustment rate 15-30%

**FAIL**: Do not deploy
- Drawdown reduction < 10%
- Sharpe significantly decreased
- Adjustment rate < 15% (system not working)

### Correlation Calibration

**High Confidence**: 20+ observations
- Update defaults immediately

**Medium Confidence**: 10-19 observations
- Test in paper trading first

**Low Confidence**: < 10 observations
- Keep current defaults

### Threshold Tuning

**Aggressive** (Kelly 25-35%):
- Higher returns, higher drawdowns
- For experienced traders
- Need larger bankroll

**Moderate** (Kelly 20-25%):
- Balanced risk/return
- **RECOMMENDED for most**
- Current default (25%)

**Conservative** (Kelly 15-20%):
- Lower drawdowns, lower returns
- For risk-averse traders
- Good for starting out

---

## Sample Workflow

### Week 1: Initial Validation

```bash
# Day 1: Run backtest
python scripts/backtest_correlation_impact.py \
  --start-date 2023-01-01 \
  --end-date 2024-01-01 \
  --output backtest_results.json

# Day 2: Calibrate correlations
python scripts/calibrate_correlation_defaults.py \
  --lookback-days 90 \
  --output calibration.json

# Day 3: Tune thresholds
python scripts/tune_variance_threshold.py \
  --start-date 2023-01-01 \
  --end-date 2024-01-01 \
  --output tuning.json

# Day 4-5: Review results, update config
# Edit: src/polytrader/risk/polymarket/kelly/category_defaults.py
# Edit: src/polytrader/risk/polymarket/kelly/config.py
```

### Week 2: Paper Trading

```bash
# Run system in paper trading mode with updated config
# Monitor correlation adjustments in logs
# Check Risk Management dashboard daily
```

### Week 3-4: Live Trading (Staged Rollout)

```bash
# Week 3: Deploy with 25% of intended bankroll
# Week 4: If metrics good, scale to 50%
# Week 5: If metrics good, scale to 100%
```

---

## Continuous Monitoring

### Daily

- Check Risk Management dashboard
- Review correlation warnings
- Monitor adjustment rate (should be 20-40%)

### Weekly

- Re-run calibration (if >10 new markets)
- Check for new keyword patterns
- Review position size adjustments

### Monthly

- Full backtest with latest data
- Update category defaults
- Tune thresholds if needed

---

## Troubleshooting

### "Adjustment rate too low (<15%)"

**Possible causes**:
- Markets not actually correlated
- Variance threshold too high (too permissive)
- Insufficient price history

**Solutions**:
1. Lower `max_portfolio_variance` threshold
2. Add more keyword overrides
3. Wait for more price data to accumulate

### "Adjustment rate too high (>60%)"

**Possible causes**:
- Threshold too conservative
- Too many correlated markets in universe
- Category defaults too high

**Solutions**:
1. Increase `max_portfolio_variance` threshold
2. Diversify market selection
3. Re-run calibration to check defaults

### "Backtest shows no improvement"

**Possible causes**:
- Historical period had low correlation events
- Markets genuinely uncorrelated
- Data quality issues

**Solutions**:
1. Test different time periods
2. Check OHLCV data completeness
3. Manually verify correlation calculations

---

## Advanced: Custom Validation

### Test Specific Scenario

```python
from scripts.backtest_correlation_impact import CorrelationBacktestComparison

# Test high-volatility period
comparison = CorrelationBacktestComparison(
    start_date=datetime(2024, 10, 1),  # Election period
    end_date=datetime(2024, 11, 15),
    initial_bankroll=Decimal("10000"),
)

report = await comparison.run_comparison()
```

### Custom Threshold Range

```python
from scripts.tune_variance_threshold import VarianceThresholdTuner

tuner = VarianceThresholdTuner(...)

# Test fine-grained range around current optimal
thresholds = [0.055, 0.060, 0.0625, 0.065, 0.070]
report = await tuner.run_grid_search(thresholds=thresholds)
```

---

## Success Metrics

### Phase 1: Validation (1 week)
- ✅ Backtest shows 20%+ drawdown reduction
- ✅ Correlations calibrated from data
- ✅ Optimal threshold identified

### Phase 2: Paper Trading (1 week)
- ✅ Adjustment rate 30-40%
- ✅ Portfolio variance < threshold
- ✅ No system errors

### Phase 3: Live Trading (2-4 weeks)
- ✅ Actual drawdown < backtest prediction
- ✅ Sharpe ratio ≥ baseline
- ✅ Correlation adjustments working as expected

---

## Next Steps

After successful validation:

1. **Update Configuration**
   - Apply calibrated category defaults
   - Set optimal variance threshold
   - Add discovered keywords

2. **Deploy Monitoring**
   - Set up correlation alerts
   - Create dashboard widgets
   - Configure logging

3. **Staged Rollout**
   - Week 1: 25% bankroll
   - Week 2-3: 50% bankroll
   - Week 4+: 100% bankroll

4. **Ongoing Optimization**
   - Monthly re-calibration
   - Quarterly threshold tuning
   - Continuous keyword discovery

---

## Support

**Issues?** Check:
- Logs: `grep correlation /var/log/polytrader.log`
- Dashboard: http://localhost:3000/risk
- API: `curl http://localhost:8000/api/risk/correlations`

**Questions?** Review:
- `CORRELATION_QUICK_START.md` - User guide
- `AGENT_11_IMPLEMENTATION_COMPLETE.md` - Technical details
- `CORRELATION_POSITION_SIZING.md` - Agent 11 prompt

---

**Ready to validate?** Run:

```bash
python scripts/run_full_validation.py --start-date 2023-01-01 --end-date 2024-01-01
```

Good luck! 🚀
