# Audit Findings: Edge Calculator

**Components:** 
- `src/polytrader/risk/polymarket/edge_calculator.py` (249 lines)
- `src/polytrader/risk/polymarket/enhanced_edge_calculator.py` (548 lines)

**Audit Status:** ISSUES FOUND  
**Date:** 2026-02-02

---

## Relationship Clarification

**Result:** NOT DUPLICATES - EnhancedEdgeCalculator wraps EdgeCalculator

**EdgeCalculator** (Base):
- Simple edge calculation: `edge = strategy_probability - market_price`
- Kelly fraction calculation for binary outcomes
- No cost adjustments, no uncertainty quantification
- Clean, well-documented, suitable for basic use

**EnhancedEdgeCalculator** (Enhanced Wrapper):
- Wraps EdgeCalculator (line 61: `self.base_calculator = base_calculator or EdgeCalculator(...)`)
- Adds: cost adjustments, regime adjustments, Bayesian calibration, uncertainty quantification
- Used for production bet sizing

**Verdict:** Keep both. Base provides foundational calculations; Enhanced provides production-grade enhancements.

---

## Instructions for Fix Agent

The EdgeCalculator is clean and well-structured. The EnhancedEdgeCalculator has a few bugs to fix.

---

## P1 - High Priority

### Issue 1: Missing Instance Variables

**Location:** `enhanced_edge_calculator.py`, Lines 331, 334  
**Problem:** References to `self.efficient_regime_factor` and `self.semi_efficient_regime_factor` but these are never defined in `__init__`.

**Code with bug:**
```python
# Line 331
adjustment_factor *= self.efficient_regime_factor
# Line 334
adjustment_factor *= self.semi_efficient_regime_factor
```

**Fix:** Add to `__init__`:
```python
def __init__(
    self,
    min_edge_threshold: float = 0.02,
    cost_model: Optional[ExecutionCostModel] = None,
    bayesian_calibrator: Optional[BayesianEdgeCalibrator] = None,
    base_calculator: Optional[EdgeCalculator] = None,
    efficient_regime_factor: float = 0.5,  # Add
    semi_efficient_regime_factor: float = 0.75,  # Add
):
    ...
    self.efficient_regime_factor = efficient_regime_factor
    self.semi_efficient_regime_factor = semi_efficient_regime_factor
```

---

## P2 - Medium Priority

### Issue 2: Duplicate Liquidity Tier Case

**Location:** `enhanced_edge_calculator.py`, Lines 287-291  
**Problem:** `LiquidityTier.MEDIUM` is checked twice with different adjustment factors. Second case is likely a typo.

**Code with bug:**
```python
if context.liquidity_tier == LiquidityTier.HIGH:
    adjustment_factor *= 1.0
elif context.liquidity_tier == LiquidityTier.MEDIUM:  # First check
    adjustment_factor *= 0.95
elif context.liquidity_tier == LiquidityTier.MEDIUM:  # DUPLICATE - bug!
    adjustment_factor *= 0.85
    reasons.append("medium_liquidity")
elif context.liquidity_tier == LiquidityTier.LOW:
    ...
```

**Fix:** Review LiquidityTier enum and fix the duplicate. Likely should be a different tier like `MEDIUM_LOW` or this case should be removed:
```python
if context.liquidity_tier == LiquidityTier.HIGH:
    adjustment_factor *= 1.0
elif context.liquidity_tier == LiquidityTier.MEDIUM:
    adjustment_factor *= 0.9  # Single MEDIUM handling
    reasons.append("medium_liquidity")
elif context.liquidity_tier == LiquidityTier.LOW:
    adjustment_factor *= 0.7
    reasons.append("low_liquidity")
```

---

### Issue 3: Duplicate Dict Key

**Location:** `enhanced_edge_calculator.py`, Lines 425-431  
**Problem:** `LiquidityTier.LOW` appears twice in dictionary, second value overwrites first.

**Code with bug:**
```python
liquidity_scores = {
    LiquidityTier.HIGH: 1.0,
    LiquidityTier.MEDIUM: 0.9,
    LiquidityTier.LOW: 0.7,      # First
    LiquidityTier.LOW: 0.5,      # DUPLICATE - overwrites
    LiquidityTier.FILTER: 0.2,
}
```

**Fix:** Review and fix - one entry might need a different tier:
```python
liquidity_scores = {
    LiquidityTier.HIGH: 1.0,
    LiquidityTier.MEDIUM: 0.9,
    LiquidityTier.LOW: 0.6,  # Single LOW entry
    LiquidityTier.FILTER: 0.2,
}
```

---

## P3 - Low Priority

### Issue 4: Base Calculator Not Actually Used

**Location:** `enhanced_edge_calculator.py`  
**Problem:** `self.base_calculator` is initialized but never used in the code. The raw edge calculation is done inline (line 99).

**Code:**
```python
# Line 61: base_calculator stored
self.base_calculator = base_calculator or EdgeCalculator(min_edge_threshold)

# Line 99: Inline calculation instead of using base_calculator
raw_edge = strategy_probability - float(market_price)
```

**Recommendation:** Either use the base calculator:
```python
# Use base calculator for edge calculation
edge_calc = self.base_calculator.calculate_edge(
    strategy_probability=strategy_probability,
    market_price=market_price,
    direction=direction,
)
raw_edge = edge_calc.edge
```

Or remove the unused `base_calculator` attribute to avoid confusion.

---

## EdgeCalculator (Base) - No Issues Found

The base `EdgeCalculator` is clean:
- Clear documentation
- Proper input validation
- Correct Kelly fraction formula
- Good logging

---

## Test Commands

```bash
# Check for existing tests
pytest -k "edge" -v --collect-only

# Run related tests
pytest tests/unit/test_edge_estimation.py -v  # If exists
```

---

## Checklist

- [ ] P1-1: Add missing `efficient_regime_factor` and `semi_efficient_regime_factor` to __init__
- [ ] P2-2: Fix duplicate `LiquidityTier.MEDIUM` case in adjust_for_regime()
- [ ] P2-3: Fix duplicate `LiquidityTier.LOW` key in _calculate_confidence_score()
- [ ] P3-4: Decide: use base_calculator or remove unused attribute
- [ ] Verify all tests pass after fixes
