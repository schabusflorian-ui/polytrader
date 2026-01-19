# HRP Portfolio Deployment Guide

**Date**: 2026-01-17  
**Status**: Ready for Deployment

---

## Overview

This guide provides step-by-step instructions for deploying the HRP portfolio optimization system to production.

---

## Pre-Deployment Checklist

### ✅ Prerequisites

- [ ] Agent 13 implementation complete (core HRP components)
- [ ] All unit tests passing (25 tests)
- [ ] Configuration file created (`config/portfolio_optimization.yaml`)
- [ ] Monitoring infrastructure available
- [ ] Database with price history (7+ days preferred)
- [ ] Current positions tracked in database

### ✅ Dependencies

- [ ] `numpy` installed
- [ ] `scipy` installed (graceful fallback if unavailable)
- [ ] Existing Kelly engine operational
- [ ] Correlation estimator functional
- [ ] Trade planner working

---

## Deployment Phases

### Phase 1: Shadow Mode (Week 1)

**Goal**: Run HRP in parallel without affecting live trading

**Steps**:

1. **Enable HRP in shadow mode**:
```python
# In orchestration/trading_loop.py or main.py

from polytrader.portfolio import HRPTradePlanner

# Initialize HRP planner
hrp_planner = HRPTradePlanner(
    database=database,
    enable_hrp=True,  # Enable HRP
    hrp_config=load_config('config/portfolio_optimization.yaml'),
)

# Run in shadow mode (log but don't execute)
shadow_orders = hrp_planner.plan_trades(
    account_equity=account_equity,
    max_trades=10,
    min_signal_strength=0.6,
)

# Log for comparison
logger.info(
    "shadow_hrp_orders",
    n_orders=len(shadow_orders),
    total_size=sum(o.size for o in shadow_orders),
)

# Continue using existing planner for actual execution
actual_orders = base_planner.plan_trades(...)
```

2. **Monitor shadow metrics**:
   - Compare HRP vs baseline order sizes
   - Check category exposures
   - Validate rebalancing triggers
   - Review HRP weights distribution

3. **Success criteria** (end of week 1):
   - ✓ HRP runs without errors
   - ✓ Category limits respected
   - ✓ Weights reasonable (no extreme allocations)
   - ✓ Rebalancing triggers appropriately (~weekly)

---

### Phase 2: Paper Trading (Week 2)

**Goal**: Execute HRP trades in paper trading environment

**Steps**:

1. **Switch to paper trading**:
```python
# Enable paper trading mode
paper_trading_mode = True

if paper_trading_mode:
    # Use HRP planner
    orders = hrp_planner.plan_trades(
        account_equity=paper_account_equity,
        max_trades=10,
        min_signal_strength=0.6,
    )
    
    # Execute in paper account
    executed = paper_execution_service.execute_orders(orders)
else:
    # Use base planner (live account)
    orders = base_planner.plan_trades(...)
```

2. **Track performance metrics**:
   - Portfolio variance over time
   - Category exposures (should stay within limits)
   - P&L vs baseline
   - Rebalancing frequency
   - Transaction costs

3. **Success criteria** (end of week 2):
   - ✓ Paper P&L positive or neutral
   - ✓ Max drawdown ≤ baseline
   - ✓ Sharpe ratio ≥ baseline
   - ✓ No category violations
   - ✓ Rebalancing costs acceptable

---

### Phase 3: Limited Live Deployment (Week 3)

**Goal**: Deploy HRP with 25% of live bankroll

**Steps**:

1. **Configure limited deployment**:
```yaml
# config/portfolio_optimization.yaml

portfolio_optimization:
  enabled: true
  allocation_pct: 0.25  # Use 25% of bankroll for HRP
  
  hrp:
    min_weight: 0.02
    max_weight: 0.25
```

2. **Deploy to production**:
```python
# Gradual rollout: 25% HRP, 75% baseline
hrp_bankroll = account_equity * Decimal("0.25")
base_bankroll = account_equity * Decimal("0.75")

# HRP orders (25%)
hrp_orders = hrp_planner.plan_trades(
    account_equity=hrp_bankroll,
    max_trades=3,  # Limit to 3 positions
)

# Baseline orders (75%)
base_orders = base_planner.plan_trades(
    account_equity=base_bankroll,
    max_trades=7,
)

# Execute both
all_orders = hrp_orders + base_orders
execute_orders(all_orders)
```

3. **Monitor closely**:
   - **Daily** monitoring of HRP positions
   - Alert on category limit violations
   - Track portfolio variance
   - Compare HRP vs baseline performance

4. **Success criteria** (end of week 3):
   - ✓ No production errors
   - ✓ HRP positions profitable or neutral
   - ✓ Category limits maintained
   - ✓ Rebalancing working as expected
   - ✓ No operational issues

---

### Phase 4: Full Production Rollout (Week 4)

**Goal**: Scale to 100% of bankroll

**Steps**:

1. **Scale up gradually**:
```yaml
# Week 4, Day 1: 50%
allocation_pct: 0.50

# Week 4, Day 3: 75%
allocation_pct: 0.75

# Week 4, Day 5: 100%
allocation_pct: 1.00
```

2. **Full production configuration**:
```python
from polytrader.portfolio import HRPTradePlanner

# Replace base planner with HRP planner
planner = HRPTradePlanner(
    database=database,
    enable_hrp=True,
    hrp_config=load_config('config/portfolio_optimization.yaml'),
)

# Use for all trade planning
orders = planner.plan_trades(
    account_equity=account_equity,
    max_trades=10,
    min_signal_strength=0.6,
)
```

3. **Ongoing monitoring**:
   - Portfolio variance (target: -20% vs baseline)
   - Max drawdown (target: -15% vs baseline)
   - Sharpe ratio (target: ≥ baseline)
   - Category exposures (max 40%)
   - Rebalancing frequency (~weekly)

4. **Success criteria** (end of week 4):
   - ✓ All metrics meeting targets
   - ✓ No operational issues
   - ✓ Portfolio diversified
   - ✓ Risk well-managed

---

## Monitoring & Alerts

### Key Metrics to Track

```python
from polytrader.portfolio.monitoring import hrp_monitor

# After each optimization
hrp_monitor.record_optimization(
    allocation=allocation,
    duration_ms=duration,
    success=True,
)

# After each rebalancing
hrp_monitor.record_rebalancing(
    reason=reason,
    n_trades=len(trades),
    total_trade_size=total_size,
)

# Daily
hrp_monitor.record_portfolio_variance(variance)
hrp_monitor.record_category_exposure(allocation, markets)
```

### Alerts to Configure

1. **Category Limit Violation**:
   - Alert if any category > 40% exposure
   - Severity: HIGH

2. **Optimization Failure**:
   - Alert if HRP optimization fails
   - Severity: MEDIUM (falls back to equal-weight)

3. **Excessive Rebalancing**:
   - Alert if rebalancing > 2x per week
   - Severity: LOW (may indicate threshold too low)

4. **Portfolio Variance Spike**:
   - Alert if variance increases > 50%
   - Severity: HIGH

---

## Rollback Plan

If issues arise at any phase:

### Immediate Rollback

```python
# Disable HRP immediately
hrp_planner = HRPTradePlanner(
    database=database,
    enable_hrp=False,  # Disable HRP
)

# Falls back to base planner automatically
orders = hrp_planner.plan_trades(...)  # Uses base planner
```

### Gradual Rollback

```yaml
# Reduce allocation gradually
portfolio_optimization:
  enabled: true
  allocation_pct: 0.50  # Reduce from 100% to 50%
```

### Rollback Triggers

- Category limit violations > 3 times in 24 hours
- Portfolio variance > 2x baseline
- Optimization failures > 5% of attempts
- Sharpe ratio < 0.8x baseline for 7 days

---

## Configuration Tuning

### After 2 Weeks of Live Data

Review and adjust:

1. **Rebalancing Frequency**:
```yaml
rebalancing:
  interval_days: 7  # Increase if too frequent (e.g., 10)
  variance_threshold: 0.20  # Increase if too sensitive (e.g., 0.25)
  drift_threshold: 0.10  # Increase if too sensitive (e.g., 0.12)
```

2. **Category Limits**:
```yaml
category_limits:
  politics: 0.40  # Adjust based on actual portfolio
  crypto: 0.35    # Adjust based on opportunity set
```

3. **Weight Constraints**:
```yaml
hrp:
  min_weight: 0.02  # Increase if too many small positions (e.g., 0.03)
  max_weight: 0.25  # Decrease if concentration still high (e.g., 0.20)
```

---

## Troubleshooting

### Issue: HRP Optimization Fails

**Symptoms**: Falls back to equal-weight

**Causes**:
- scipy not installed
- Invalid covariance matrix
- Insufficient price history

**Fix**:
```bash
# Install scipy
pip install scipy

# Check price history
python3 -c "from polytrader.data.storage import Database; \\
  db = Database(); \\
  # Check if price history exists"
```

### Issue: Category Limits Violated

**Symptoms**: Category > 40% exposure

**Causes**:
- HRP weights before filtering
- Markets changing categories

**Fix**:
- Ensure `apply_category_limits()` is called
- Review category assignments in markets table

### Issue: Excessive Rebalancing

**Symptoms**: Rebalancing > 2x per week

**Causes**:
- Drift threshold too low
- Variance threshold too sensitive

**Fix**:
```yaml
rebalancing:
  drift_threshold: 0.12  # Increase from 0.10
  variance_threshold: 0.25  # Increase from 0.20
```

---

## Success Metrics Dashboard

Create dashboard tracking:

### Portfolio Health
- Portfolio variance (line chart)
- Max drawdown (line chart)
- Sharpe ratio (gauge)

### Category Diversification
- Category exposures (stacked bar chart)
- Category limit violations (counter)

### HRP Performance
- HRP vs baseline P&L (comparison line chart)
- Rebalancing frequency (histogram)
- Optimization duration (histogram)

### Risk Metrics
- Position concentration (HHI)
- Largest position size (gauge)
- Correlation heatmap

---

## Post-Deployment Review

### After 30 Days

Review metrics against targets:

| Metric | Target | Actual | Status |
|--------|--------|--------|--------|
| Portfolio variance reduction | -20% | ? | ? |
| Max drawdown reduction | -15% | ? | ? |
| Sharpe ratio | ≥ baseline | ? | ? |
| Category limit violations | 0 | ? | ? |
| Optimization success rate | >95% | ? | ? |
| Rebalancing frequency | ~4-5/month | ? | ? |

### Decision Points

- **All targets met**: Continue with HRP, consider reducing monitoring frequency
- **Most targets met**: Continue, tune configuration
- **Targets missed**: Review implementation, consider rollback

---

## Summary

**Deployment timeline**: 4 weeks
**Phases**: Shadow → Paper → Limited Live (25%) → Full (100%)
**Success rate target**: >95% of metrics met
**Rollback**: Immediate via config flag

**Next steps**:
1. Start with Phase 1 (Shadow Mode)
2. Monitor and validate for 1 week
3. Proceed to Phase 2 if successful
4. Continue through phases with careful monitoring

---

**Questions?** 
- Implementation: See `AGENT_13_IMPLEMENTATION_COMPLETE.md`
- Integration: See `docs/HRP_INTEGRATION_GUIDE.md`
- Usage: See `examples/portfolio_hrp_example.py`
