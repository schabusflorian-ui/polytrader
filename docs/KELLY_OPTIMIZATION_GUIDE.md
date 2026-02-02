# Kelly Optimization Agent - Usage Guide

**Agent**: Agent Kelly  
**Purpose**: Optimize Kelly Criterion bet sizing parameters through comprehensive backtesting

---

## Overview

The Kelly Optimization Agent (Agent Kelly) systematically optimizes Kelly Criterion parameters to maximize long-term geometric growth while controlling risk. It performs 6 key optimization tasks:

1. **Base Fraction Optimization** - Find optimal fractional Kelly (default: 0.5)
2. **Calibration Alpha Optimization** - Optimize probability calibration blend (default: 0.7)
3. **Calibration Validation** - Validate probability estimates match outcomes
4. **Edge Estimation Accuracy** - Track edge estimation errors and biases
5. **Regime-Conditional Kelly** - Optimize Kelly multipliers per market regime
6. **Correlation Impact Analysis** - Analyze correlation adjustment effectiveness

---

## Quick Start

### Run All Optimization Tasks

```bash
python scripts/run_kelly_optimization.py --task all
```

### Run Specific Task

```bash
# Optimize base fraction only
python scripts/run_kelly_optimization.py --task base_fraction

# Validate calibration only
python scripts/run_kelly_optimization.py --task calibration

# Analyze edge accuracy only
python scripts/run_kelly_optimization.py --task edge_accuracy
```

### Custom Date Range

```bash
python scripts/run_kelly_optimization.py \
    --task all \
    --start-date 2025-01-01 \
    --end-date 2026-01-01 \
    --initial-capital 10000
```

---

## Output

### Report Location

Reports are saved to: `reports/kelly_optimization/KELLY_OPTIMIZATION_REPORT_YYYYMMDD_HHMMSS.yaml`

### Report Structure

```yaml
report_date: "2026-01-23T12:00:00"
data_range:
  start: "2025-10-01"
  end: "2026-01-23"
  resolved_markets: 1234
  total_trades: 5678

task_1_base_fraction:
  status: "complete"
  optimal_base_fraction: 0.35
  geometric_mean_return: 0.0234
  max_drawdown: 0.18
  risk_of_ruin: 0.008
  recommendation: "Use base_fraction=0.35 because..."

task_2_calibration_alpha:
  status: "complete"
  optimal_alpha: 0.65
  brier_score: 0.15
  # ...

summary:
  key_findings:
    - "Finding 1"
    - "Finding 2"
  recommended_changes:
    - parameter: "base_fraction"
      current: 0.5
      recommended: 0.35
      confidence: "high"
  risks:
    - "Risk 1"

critical_issues:
  - "CRITICAL: Brier score 0.32 > 0.3 (poor calibration)"
```

---

## Key Metrics Explained

### Geometric Mean Return

**Formula**: `exp(mean(log(1 + returns))) - 1`

**Why it matters**: Kelly Criterion maximizes geometric mean (long-term growth), not arithmetic mean or Sharpe ratio.

**Interpretation**: Higher is better. Represents compound growth rate.

### Risk of Ruin

**Definition**: Probability of losing entire bankroll.

**Target**: < 1% (critical threshold: 5%)

**Calculation**: Based on Kelly fraction, win rate, and volatility.

### Kelly Number

**Formula**: `E[log(1 + f * R)]` where f is Kelly fraction, R is return.

**Why it matters**: This is the growth rate that Kelly maximizes.

**Interpretation**: Higher is better. Represents expected log growth.

### Brier Score

**Formula**: `mean((predicted_prob - actual_outcome)^2)`

**Range**: 0.0 (perfect) to 1.0 (worst). Random guessing = 0.25.

**Target**: < 0.2 (good), < 0.3 (acceptable), > 0.3 (poor - CRITICAL)

**Interpretation**: Lower is better. Measures calibration accuracy.

### Edge Estimation Error

**Formula**: `estimated_edge - realized_edge`

**Target**: Mean error ≈ 0 (unbiased), Mean absolute error < 30%

**Critical**: If mean error > 30%, we're systematically overestimating edge.

---

## Critical Issues

The agent automatically flags critical issues:

- **Brier score > 0.3**: Poor calibration - may lead to overbetting
- **Edge estimation error > 30%**: Systematic overestimation - reduce Kelly fraction
- **Max drawdown > 30%**: Excessive risk - reduce base fraction
- **Risk of ruin > 5%**: Unacceptable risk - reduce Kelly fraction

---

## Integration with Kelly Engine

After optimization, update `KellyConfig`:

```python
from polytrader.risk.polymarket.kelly.config import KellyConfig

# Use optimized parameters
config = KellyConfig(
    base_fraction=0.35,  # From optimization
    calibration_alpha=0.65,  # From optimization
)
```

---

## Walk-Forward Validation

All optimizations use walk-forward validation to prevent overfitting:

- **Train**: 60% of data
- **Test**: 20% of data  
- **Holdout**: 20% of data

Optimization is performed on train set, validated on test set, and final validation on holdout.

---

## Bootstrap Confidence Intervals

All key metrics include 95% confidence intervals via bootstrap resampling (1000 iterations).

This provides uncertainty quantification for all recommendations.

---

## Data Requirements

The agent requires:

- **Resolved markets**: Markets that have closed with known outcomes
- **Historical signals**: Signals with estimated probabilities
- **Trade outcomes**: Realized returns and PnL
- **Minimum samples**: 10+ trades per strategy for reliable analysis

**Data sources**:
- `trade_outcomes` table (Agent 10/12 integration)
- `signals` table with metadata
- `positions` table with PnL

---

## Best Practices

1. **Run regularly**: Re-optimize monthly or quarterly as data accumulates
2. **Check critical issues first**: Address flagged issues before making changes
3. **Use walk-forward**: Always validate on out-of-sample data
4. **Consider constraints**: Don't blindly follow optimal - consider practical limits
5. **Monitor in production**: Track if optimized parameters perform as expected

---

## Troubleshooting

### Problem: "No historical bets found"

**Cause**: Insufficient resolved markets or trades in date range.

**Solution**: 
- Extend date range
- Check `trade_outcomes` table has data
- Verify markets have resolved

### Problem: "No strategies found"

**Cause**: StrategyRegistry is empty.

**Solution**: Ensure strategies are registered before running optimization.

### Problem: High Brier score (> 0.3)

**Cause**: Poor probability calibration.

**Solution**:
- Reduce `calibration_alpha` (trust history more)
- Improve strategy probability estimation
- Check for overconfidence in high-confidence bins

### Problem: Edge overestimation

**Cause**: Strategies systematically overestimate edge.

**Solution**:
- Reduce `base_fraction` (use fractional Kelly)
- Improve edge estimation methods
- Add conservative adjustments

---

## Example Workflow

```bash
# 1. Run full optimization
python scripts/run_kelly_optimization.py --task all

# 2. Review report
cat reports/kelly_optimization/KELLY_OPTIMIZATION_REPORT_*.yaml

# 3. Check critical issues
grep -A 5 "critical_issues" reports/kelly_optimization/KELLY_OPTIMIZATION_REPORT_*.yaml

# 4. Update KellyConfig with recommended parameters
# (Manual step - review recommendations first)

# 5. Monitor in production
# Track if optimized parameters perform as expected
```

---

## Files

- `src/polytrader/backtest/kelly_optimizer.py` - Main optimizer
- `src/polytrader/backtest/probability_calibration_validator.py` - Calibration validation
- `src/polytrader/backtest/edge_estimation_accuracy.py` - Edge accuracy tracking
- `src/polytrader/backtest/historical_bet_loader.py` - Data loading
- `src/polytrader/backtest/kelly_report_generator.py` - Report generation
- `scripts/run_kelly_optimization.py` - Main agent script

---

**Last Updated**: January 23, 2026
