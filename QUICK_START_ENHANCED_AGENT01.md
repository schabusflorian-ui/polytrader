# Quick Start: Enhanced Agent 01

## 🚀 Get Started in 5 Minutes

### Step 1: Register Enhanced Strategies

```bash
cd /Users/florianschabus/polytrader
python scripts/register_agent01_enhanced.py
```

**Expected Output:**
```
========================================================================
AGENT 01 - ENHANCED STRATEGY REGISTRATION
========================================================================

✅ Registered: value_based_market_selection
   Class: ValueBasedMarketSelection
   Version: 2.0.0
   Parameters: {'margin_of_safety': 0.2, 'min_edge_threshold': 0.05, ...}

✅ Registered: clear_win_detection
✅ Registered: momentum_value_strategy
✅ Registered: mean_reversion_value_strategy
✅ Registered: time_decay_value_strategy

========================================================================
TOTAL REGISTERED: 5 strategies
========================================================================
```

---

### Step 2: Start Background Services

```bash
# Start resolution monitor (updates category priors)
python scripts/monitor_resolutions.py > resolution_monitor.log 2>&1 &

# Start price updater (keeps prices fresh)
python scripts/continuous_price_updater.py > price_updater.log 2>&1 &
```

---

### Step 3: Monitor for Signals

**Option A: Test with current data**
```bash
python scripts/diagnose_signal_thresholds.py
```

**Option B: Continuous monitoring**
```bash
python scripts/monitor_signals_continuous.py
```

---

### Step 4: (Optional) Optimize Parameters

```bash
# Run walk-forward optimization
python scripts/optimize_agent01_parameters.py

# Check results
cat optimization_results.json
```

---

### Step 5: (Optional) Validate Performance

```bash
# Run comprehensive validation
python scripts/validate_agent01_strategies.py

# Check results
cat validation_results.json
```

---

## 📊 What Changed from Original Agent 01?

### Original (2 strategies):
1. ValueBasedMarketSelection
2. ClearWinDetection

### Enhanced (5 strategies):
1. **ValueBasedMarketSelection** (ENHANCED with category priors & features)
2. **ClearWinDetection** (unchanged)
3. **MomentumValueStrategy** (NEW - catch trending markets)
4. **MeanReversionValueStrategy** (NEW - fade overreactions)
5. **TimeDecayValueStrategy** (NEW - exploit convergence near expiry)

### New Features:
- ✅ 20+ engineered features
- ✅ Category-based Bayesian priors
- ✅ Orderbook integration
- ✅ Enhanced edge calculator
- ✅ Parameter optimization
- ✅ Comprehensive validation

---

## 🎯 Expected Improvements

| Metric | Before | After (Target) | Improvement |
|--------|--------|----------------|-------------|
| Signals/day | 5-10 | 15-30 | **+100-200%** |
| Accuracy | 55-58% | 62-68% | **+7-13%** |
| Sharpe ratio | 0.5-0.8 | 1.5-2.0 | **+100-150%** |
| Edge realization | 60% | 75-85% | **+15-25%** |
| Max drawdown | -15% | -8-10% | **-40-50%** |

---

## 🔍 Quick Diagnostics

### Check if strategies are working:
```bash
python scripts/diagnose_signal_thresholds.py
```

Look for:
- ✅ Markets passing each filter
- ✅ Signals generated per strategy
- ❌ Common failure reasons

### Check signal quality:
```bash
# View recent signals
tail -f signals_detected.jsonl | jq '.'
```

### Check background processes:
```bash
# Resolution monitor
tail -f resolution_monitor.log

# Price updater
tail -f price_updater.log

# Signal monitor
tail -f signal_monitor.log
```

---

## 🐛 Troubleshooting

### No signals generated?

**Check 1: Are prices up to date?**
```bash
python scripts/quick_price_fix.py
```

**Check 2: Are thresholds too strict?**
```bash
# Edit monitor script to lower thresholds
python scripts/test_adjusted_thresholds.py
```

**Check 3: Is there data?**
```bash
python scripts/check_data_readiness.py
```

### Strategies not registered?

```bash
# Re-register
python scripts/register_agent01_enhanced.py
```

### Need to see what's happening?

```bash
# Real-time dashboard
python scripts/agent01_dashboard.py
```

---

## 📈 Monitoring in Production

### Key Metrics to Track:

1. **Signal Generation Rate**
   - Target: 15-30 signals/day
   - Alert if: <5 signals/day

2. **Signal Quality**
   - Avg edge: >0.05 (5%)
   - Avg confidence: >0.70

3. **Strategy Distribution**
   - All 5 strategies should contribute
   - No single strategy >50% of signals

4. **Execution Quality**
   - Slippage: <1% average
   - Fill rate: >90%

---

## 🔄 Daily Operations

### Morning Routine:
```bash
# 1. Check overnight signals
tail -n 100 signals_detected.jsonl

# 2. Verify background services
ps aux | grep python | grep -E "monitor|updater"

# 3. Quick diagnostic
python scripts/diagnose_signal_thresholds.py
```

### Weekly Maintenance:
```bash
# 1. Review performance
python scripts/analyze_learnings.py

# 2. Re-optimize if needed
python scripts/optimize_agent01_parameters.py

# 3. Update validation
python scripts/validate_agent01_strategies.py
```

### Monthly Review:
```bash
# 1. Full backtest
python scripts/validate_agent01_strategies.py

# 2. Check IC stability
grep "information_coefficient" validation_results.json

# 3. Adjust if IC < 0.02
# Re-tune parameters or investigate data quality
```

---

## 📚 Key Files Reference

### Scripts:
- `register_agent01_enhanced.py` - Register all strategies
- `monitor_resolutions.py` - Track resolved markets
- `monitor_signals_continuous.py` - Generate signals
- `optimize_agent01_parameters.py` - Optimize parameters
- `validate_agent01_strategies.py` - Validate performance

### Strategy Files:
- `value_based_market_selection.py` - Core value strategy
- `momentum_value_strategy.py` - Momentum catching
- `mean_reversion_value_strategy.py` - Fade overreactions
- `time_decay_value_strategy.py` - Exploit convergence

### ML Files:
- `features.py` - Feature extraction (20+ features)
- `category_priors.py` - Bayesian priors
- `orderbook_features.py` - Orderbook analysis

### Data Files:
- `resolution_repository.py` - Track resolutions
- `models.py` - ResolutionModel

---

## 💡 Pro Tips

1. **Run resolution monitor 24/7** - Category priors improve over time
2. **Monitor IC weekly** - If IC drops below 0.02, investigate
3. **Use all 5 strategies** - Diversification reduces risk
4. **Validate before deployment** - Always run validation suite
5. **Start conservative** - Use higher thresholds initially
6. **Scale gradually** - Increase position sizes as confidence grows

---

## ✅ Checklist: First Time Setup

- [ ] Register enhanced strategies
- [ ] Start resolution monitor
- [ ] Start price updater
- [ ] Run diagnostics (check for signals)
- [ ] (Optional) Run parameter optimization
- [ ] (Optional) Run validation suite
- [ ] Start signal monitor
- [ ] Monitor logs for 24 hours
- [ ] Verify signal quality
- [ ] Begin paper trading

---

## 🆘 Get Help

**Check logs:**
```bash
# All errors
grep -i error *.log

# Strategy-specific issues
grep "strategy_name" signal_monitor.log
```

**Debug specific market:**
```bash
# Find market in database
python scripts/diagnose_failure_reasons.py
```

**Test single strategy:**
```bash
# Modify and run
python scripts/test_adjusted_thresholds.py
```

---

**Agent 01 Enhanced - Ready to Trade!** 🚀

*For detailed documentation, see `AGENT_01_ENHANCEMENTS_COMPLETE.md`*
