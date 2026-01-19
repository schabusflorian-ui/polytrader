# HRP Deployment - Week 1-2

**Complete deployment infrastructure for Agent 13 (Portfolio Construction & HRP)**

---

## 🎯 Overview

This directory contains everything needed to deploy HRP in a phased, validated approach:

- **Week 1**: Shadow Mode (run HRP alongside baseline, compare)
- **Week 2**: Paper Trading (simulate HRP trading, validate performance)

---

## 📁 Files

### Core Deployment Scripts

| File | Purpose |
|------|---------|
| `deploy.py` | **Master orchestrator** - Runs full Week 1-2 deployment |
| `shadow_mode.py` | Shadow mode runner - Compares HRP vs baseline |
| `paper_trading.py` | Paper trading simulator - Tests HRP with paper account |
| `comparison_analyzer.py` | Analysis tool - Generates insights from shadow mode |
| `monitoring_dashboard.py` | Real-time monitoring - Tracks metrics and alerts |
| `config.yaml` | **Configuration** - All deployment settings |

### Output Files (Generated)

| File | Content |
|------|---------|
| `shadow_mode_results.jsonl` | Shadow mode comparison data |
| `paper_trading_results.jsonl` | Paper trading performance data |
| `metrics.jsonl` | Real-time monitoring metrics |
| `charts_data.json` | Data for visualization |
| `deployment.log` | Deployment logs |

---

## 🚀 Quick Start

### Prerequisites

```bash
# 1. Ensure Agent 13 is built
ls src/polytrader/portfolio/hrp_engine.py  # Should exist

# 2. Configuration exists
ls config/portfolio_optimization.yaml  # Should exist

# 3. Python environment ready
python3 --version  # Should be 3.10+
pip install numpy scipy  # Required for HRP
```

### Run Full Week 1-2 Deployment

```bash
# Run complete deployment (shadow mode + paper trading)
cd /Users/florianschabus/polytrader
python3 deployment/deploy.py --phase full

# This will:
#   1. Run 5 shadow mode comparisons (Week 1)
#   2. Analyze results and check success criteria
#   3. Run 5 days of paper trading (Week 2)
#   4. Analyze performance and check success criteria
#   5. Report if ready for limited live deployment
```

### Run Individual Phases

```bash
# Week 1: Shadow Mode only
python3 deployment/deploy.py --phase shadow --runs 10

# Week 2: Paper Trading only
python3 deployment/deploy.py --phase paper --runs 7

# Custom configuration
python3 deployment/deploy.py --config my_config.yaml
```

---

## 📊 Week 1: Shadow Mode

### What It Does

1. Runs **both** baseline and HRP planners in parallel
2. Compares their allocations (sizes, markets, categories)
3. Logs detailed comparisons for analysis
4. **Does NOT execute** any trades (shadow only)

### How to Run

```python
# Option A: Via deploy.py
python3 deployment/deploy.py --phase shadow --runs 5

# Option B: Directly
python3 deployment/shadow_mode.py
```

### Output

```
=== Shadow Mode Comparison ===
Baseline: 8 orders, $7,200
HRP:      7 orders, $6,800
Difference: -5.6%
Overlap:    6 markets
HRP Only:   1 markets

HRP Category Exposure:
  politics: 32.0%
  crypto:   28.0%
  sports:   18.0%
```

### Analysis

```python
# Analyze all comparisons
python3 deployment/comparison_analyzer.py

# Output:
# - Average size differences
# - Category exposure patterns
# - Optimization success rate
# - Quality checks
# - Recommendations
```

### Success Criteria (Week 1)

- ✅ At least 5 comparisons
- ✅ Category violations ≤ 3
- ✅ Optimization failure rate ≤ 5%
- ✅ Average max weight ≤ 35%

---

## 📈 Week 2: Paper Trading

### What It Does

1. Simulates HRP trading with paper account ($10,000 default)
2. Tracks positions, P&L, and performance metrics
3. Validates HRP performance vs success criteria
4. **Does NOT execute** real trades (paper only)

### How to Run

```python
# Option A: Via deploy.py
python3 deployment/deploy.py --phase paper --runs 7

# Option B: Directly
python3 deployment/paper_trading.py
```

### Output

```
=== Paper Trading Performance ===

📅 Period
  Start:  2026-01-18
  End:    2026-01-25
  Days:   7

💰 P&L
  Total:      $342.50
  Return:     +3.43%
  Avg daily:  +0.48%

📊 Risk
  Max drawdown:  8.2%
  Sharpe ratio:  1.24

🏷️  Category Exposure
  politics:  34.0%
  crypto:    26.0%
  sports:    18.0%

✅ READY TO PROCEED TO LIMITED LIVE DEPLOYMENT
```

### Success Criteria (Week 2)

- ✅ At least 5 trading days
- ✅ Return ≥ -5% (loss < 5%)
- ✅ Max drawdown ≤ 25%
- ✅ No category violations
- ✅ Sharpe ratio ≥ 0

---

## 📊 Monitoring Dashboard

### Real-Time Monitoring

```python
from deployment.monitoring_dashboard import dashboard

# Record metrics
dashboard.record_snapshot(
    equity=account_equity,
    positions=current_positions,
    allocation=hrp_allocation,
)

# View current status
dashboard.print_dashboard()
```

### Output

```
=== HRP MONITORING DASHBOARD ===

📊 Current Status
  Time:       2026-01-18 14:30:00
  Equity:     $10,245.50
  Positions:  7
  Variance:   0.0382

🏷️  Category Exposure
  politics        35.2%
  crypto          28.4%
  sports          18.1%

📈 Activity Today
  Trades:      3
  Rebalances:  1

✅ No alerts in last 24h
```

---

## ⚙️ Configuration

### Main Configuration: `config.yaml`

```yaml
deployment:
  phase: "shadow"  # Current phase

shadow_mode:
  enabled: true
  output_file: "deployment/shadow_mode_results.jsonl"

paper_trading:
  enabled: false  # Enable after shadow mode passes
  starting_bankroll: 10000.0
  max_trades_per_day: 10

success_criteria:
  shadow_mode:
    min_comparisons: 5
    max_category_violations: 3
  paper_trading:
    min_days: 5
    min_return_pct: -0.05
    max_drawdown_pct: 0.25
```

### HRP Configuration: `config/portfolio_optimization.yaml`

```yaml
portfolio_optimization:
  hrp:
    min_weight: 0.02
    max_weight: 0.25
    clustering_method: "single"

  category_limits:
    politics: 0.40
    crypto: 0.35
    sports: 0.30

  rebalancing:
    interval_days: 7
    variance_threshold: 0.20
    drift_threshold: 0.10
```

---

## 📈 Example Workflow

### Complete Week 1-2 Deployment

```bash
# 1. Review configuration
cat deployment/config.yaml
cat config/portfolio_optimization.yaml

# 2. Run full deployment
python3 deployment/deploy.py --phase full

# Expected output:
# ==================================================================
# HRP DEPLOYMENT: WEEK 1-2
# ==================================================================
#
# ==================================================================
# WEEK 1: SHADOW MODE DEPLOYMENT
# ==================================================================
#
# Running 5 shadow mode comparisons...
# [... comparison results ...]
#
# Analyzing shadow mode results...
# [... analysis report ...]
#
# ✅ Shadow mode validation PASSED!
#    Ready to proceed to Week 2: Paper Trading
#
# ==================================================================
# WEEK 2: PAPER TRADING DEPLOYMENT
# ==================================================================
#
# Simulating 5 trading days...
# [... paper trading results ...]
#
# Calculating performance...
# [... performance report ...]
#
# ✅ Paper trading validation PASSED!
#    Ready to proceed to Week 3: Limited Live Deployment
#
# ==================================================================
# ✅ WEEK 1-2 DEPLOYMENT COMPLETE!
# ==================================================================
#
# Next Steps:
#   1. Review all reports and metrics
#   2. Update deployment/config.yaml to enable limited_live
#   3. Proceed to Week 3: Limited Live Deployment (25% capital)
# ==================================================================

# 3. Review results
cat deployment/shadow_mode_results.jsonl | tail -5
cat deployment/paper_trading_results.jsonl | tail -5

# 4. Analyze in detail
python3 deployment/comparison_analyzer.py

# 5. If all passed, proceed to Week 3
# Update config.yaml:
#   limited_live.enabled = true
#   limited_live.allocation_pct = 0.25
```

---

## 🚨 Alerts & Monitoring

### Alert Types

| Alert | Severity | Trigger | Action |
|-------|----------|---------|--------|
| Category violation | HIGH | Category > 40% | Check diversification filter |
| Optimization failure | MEDIUM | HRP fails | Check scipy, price history |
| Excessive rebalancing | LOW | > 2x per week | Increase thresholds |
| High concentration | MEDIUM | Max weight > 35% | Lower max_weight |

### Monitoring Metrics

```python
# View current dashboard
python3 -c "from deployment.monitoring_dashboard import dashboard; dashboard.print_dashboard()"

# Export metrics for visualization
python3 deployment/comparison_analyzer.py  # Exports charts_data.json
```

---

## 🔄 Rollback Plan

### Immediate Rollback

If issues arise, disable HRP immediately:

```yaml
# In deployment/config.yaml
rollback:
  manual:
    disable_hrp_flag: true  # Set to true
```

Or via code:

```python
hrp_planner = HRPTradePlanner(
    database=database,
    enable_hrp=False,  # Disable HRP
)
# Falls back to baseline planner automatically
```

### Automatic Rollback Triggers

Configured in `config.yaml`:

```yaml
rollback:
  auto_rollback:
    enabled: true
    triggers:
      - category_violations_per_day: 5
      - optimization_failure_rate: 0.10
      - portfolio_variance_multiplier: 3.0
```

---

## 📚 Next Steps After Week 1-2

### If Both Weeks Pass ✅

1. **Week 3**: Limited Live Deployment
   - Update `config.yaml`: `limited_live.enabled = true`
   - Deploy with 25% of capital
   - Monitor for 7 days

2. **Week 4**: Full Rollout
   - Gradually increase to 50%, 75%, 100%
   - Enable strategy feedback loop
   - Continuous monitoring

### If Shadow Mode Fails ❌

- Review category violations
- Check optimization failures
- Tune HRP configuration
- Re-run shadow mode

### If Paper Trading Fails ❌

- Review performance metrics
- Compare to baseline
- Adjust risk parameters
- Re-run paper trading

---

## 🛠️ Troubleshooting

### Issue: "scipy not installed"

```bash
pip install scipy
```

### Issue: "No price history data"

```python
# Check database
from polytrader.data.storage import Database
db = Database()
# Ensure price history table populated
```

### Issue: "Optimization always fails"

Check:
1. scipy installed (`pip show scipy`)
2. Price history available (7+ days)
3. Valid covariance matrix (>= 2 positions)

### Issue: "Category violations"

Check:
1. `CategoryDiversificationFilter` is applied
2. Category limits configured correctly
3. Markets have correct category assignments

---

## 📞 Support

### Documentation

- **Deployment Guide**: `AGENT_13_DEPLOYMENT_GUIDE.md`
- **Implementation**: `AGENT_13_IMPLEMENTATION_COMPLETE.md`
- **Integration**: `docs/HRP_INTEGRATION_GUIDE.md`
- **Kelly Integration**: `AGENT_13_KELLY_INTEGRATION_EXPLAINED.md`

### Examples

- **Portfolio HRP**: `examples/portfolio_hrp_example.py`
- **Adaptive Strategy**: `examples/adaptive_strategy_example.py`

---

## 🎉 Summary

**What You Have**:
- ✅ Complete Week 1-2 deployment infrastructure
- ✅ Shadow mode comparison tools
- ✅ Paper trading simulator
- ✅ Automated analysis and validation
- ✅ Real-time monitoring dashboard
- ✅ Success criteria validation
- ✅ Rollback mechanisms

**How to Use**:
```bash
python3 deployment/deploy.py --phase full
```

**Timeline**:
- Week 1: Shadow mode validation (5 runs)
- Week 2: Paper trading validation (5 days)
- Total: ~2 weeks to validated deployment

**Ready to Deploy!** 🚀
