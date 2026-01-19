# Integration Analysis: Eliminating Duplication

## Problem Identified

There are **TWO separate systems** doing similar things:

### 1. Existing Kelly Engine (`kelly/engine.py`)
- ✅ Full portfolio optimization
- ✅ Correlation handling
- ✅ Constraint enforcement
- ✅ Probability calibration (`kelly/probability_calibrator.py`)
- ✅ Fractional Kelly scaling
- ❌ **Missing**: True edge calculation (uses signal strength as proxy)
- ❌ **Missing**: Value betting logic
- ❌ **Missing**: Integration with signal pipeline

### 2. New Integrated Evaluator (`integrated_strategy_evaluator.py`)
- ✅ True edge calculation
- ✅ Value betting logic
- ✅ Probability calibration (`risk/polymarket/probability_calibrator.py`) - **DUPLICATE**
- ✅ Binary Kelly calculation - **DUPLICATE** (simpler version)
- ❌ **Missing**: Portfolio optimization
- ❌ **Missing**: Correlation handling
- ❌ **Missing**: Constraint enforcement

## Solution: Integrate, Don't Duplicate

**Strategy**: Use the existing Kelly engine as the foundation, and add the missing features (edge calculation, value betting) to work WITH it.

### Integration Plan

1. **Keep Kelly Engine** as the primary bet sizing engine
2. **Add Edge Calculator** as a pre-filter (value betting)
3. **Enhance Kelly Engine** to use true edge instead of signal strength
4. **Use Integrated Evaluator** as a wrapper that:
   - Calculates edge
   - Filters value bets
   - Calls Kelly engine for sizing
   - Provides unified interface

### Architecture

```
Signal → Integrated Evaluator
  ↓
  ├─ Edge Calculator (true edge, value betting)
  ├─ Probability Calibrator (use Kelly's existing one)
  └─ Kelly Engine (portfolio optimization, sizing)
      ↓
  Order
```

## Implementation Steps

1. Remove duplicate `probability_calibrator.py` from `risk/polymarket/`
2. Update `IntegratedStrategyEvaluator` to use Kelly engine's calibrator
3. Enhance Kelly engine to accept edge instead of signal strength
4. Integrate edge calculator with Kelly engine
5. Update signal pipeline to use integrated flow
