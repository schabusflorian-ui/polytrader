# Tail Dependency Module - Status Note

**File**: `tail_dependency.py`  
**Status**: ⚠️ NOT CURRENTLY INTEGRATED  
**Date**: 2026-01-21

---

## Current Status

This module exists but is **NOT currently integrated** into the production Kelly engine or correlation estimator.

**Why it exists**: Created as part of advanced correlation features implementation

**Why not integrated**: The existing `tail_risk_manager.py` already provides tail risk functionality

---

## Options

### Option 1: Leave for Future Integration
- Keep the module for potential future use
- Integrate when crisis correlation becomes critical
- Good for: Research, advanced scenarios

### Option 2: Delete
- Remove to avoid confusion
- Existing tail_risk_manager.py covers tail risk
- Good for: Code cleanliness

### Option 3: Integrate into correlation_estimator.py
- Add crisis_correlation methods to CorrelationEstimator
- Use in regime-based correlation adjustment
- Good for: Full feature completion

---

## How to Use (If Integrating)

```python
from polytrader.risk.polymarket.kelly.tail_dependency import TailDependencyEstimator

estimator = TailDependencyEstimator()

# Calculate crisis correlation
crisis_corr = estimator.calculate_crisis_correlation(returns1, returns2)

# Compare crisis vs calm
comparison = estimator.compare_crisis_vs_calm(returns1, returns2)

# Get tail risk multiplier
multiplier = estimator.get_tail_risk_multiplier(returns1, returns2, regime="crisis")
```

---

## Decision Needed

Before using in production, decide:
1. Is crisis-specific correlation needed? (Current correlation_estimator may be sufficient)
2. Does existing tail_risk_manager.py cover this use case?
3. Is the complexity worth the benefit?

**Current Recommendation**: Monitor if crisis correlations differ significantly from normal correlations. If yes, integrate. If no, delete.

---

**Created**: 2026-01-18  
**Last Updated**: 2026-01-21  
**Status**: Pending decision on integration
