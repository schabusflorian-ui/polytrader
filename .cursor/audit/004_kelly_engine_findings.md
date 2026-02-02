# Audit Findings: Kelly Engine

**Component:** `src/polytrader/risk/polymarket/kelly/engine.py`  
**Audit Status:** CRITICAL ISSUES FOUND  
**Date:** 2026-02-02
**Lines:** 1099
**Test Coverage:** Excellent (19 test files)

---

## Instructions for Fix Agent

The Kelly Engine is a critical bet sizing component with excellent test coverage, but has severe issues with undefined variables that will cause runtime failures.

---

## P0 - Critical

### Issue 1: Multiple Variables Used Before Definition - NameError at Runtime

**Problem:** The `calculate_position_size()` method uses multiple variables before they are defined, which will cause `NameError` at runtime. This suggests missing code was accidentally deleted or a merge conflict was resolved incorrectly.

**Undefined variables and first usage:**

| Variable | First Used | Lines Used |
|----------|------------|------------|
| `effective_entry_price` | Line 250 | 250, 254, 543, 590, 598, 620, 725, 739, 836 |
| `current_regime` | Line 282 | 282, 663, 821, 864 |
| `regime_adjustment` | Line 320 | 320, 822 |
| `max_safe_size` | Line 546 | 546, 547, 742 |
| `liquidity_analysis` | Line 737 | 737, 738, 741, 767, 771, 834, 835 |
| `bankroll_metrics` | Line 818 | 818, 819, 820, 865 |
| `total_kelly_fraction` | Line 837 | 837 |

**Expected code that's missing (should appear before line 250):**

```python
# Analyze liquidity and calculate effective price
liquidity_analysis = self.liquidity_analyzer.analyze_liquidity(
    market=market,
    order_size=...,  # Initial estimate
    orderbook=request.orderbook,  # If available
)

# Calculate effective entry price (with slippage)
effective_entry_price = entry_price + liquidity_analysis.slippage
if signal.direction.value < 0:  # SHORT
    effective_entry_price = entry_price - liquidity_analysis.slippage

# Get maximum safe size
max_safe_size = liquidity_analysis.max_safe_size

# Detect current regime
current_regime = self.regime_detector.get_current_regime()

# Get regime adjustment factor
regime_adjustment = self.regime_detector.get_regime_adjustment(current_regime)

# Calculate bankroll metrics
bankroll_metrics = self.bankroll_manager.calculate_bankroll_metrics(account_equity)

# Calculate total Kelly fraction across all bets
total_kelly_fraction = sum(b.current_fraction for b in self._active_bets.values())
```

**Fix approach:**
1. Review git history for recent changes to this file
2. Look for missing initialization block
3. Add proper variable initialization before usage
4. Ensure all tests pass after fix

**Verification:**
```bash
# Run Kelly engine tests - they should fail currently if this code path is exercised
pytest tests/integration/test_kelly_engine.py -v
pytest tests/integration/test_kelly_end_to_end.py -v
```

---

## P1 - High Priority

### Issue 2: Fragile Variable Existence Checks

**Location:** Lines 654-655, 663  
**Problem:** Uses `'variable' in locals()` pattern to check if variable exists, indicating awareness of the undefined variable problem but papering over it instead of fixing it.

**Code with issue:**
```python
# Line 654-655
orderbook=orderbook if 'orderbook' in locals() else None,

# Line 663
regime=current_regime if 'current_regime' in locals() else "normal",
```

**Fix:** Remove these checks after properly defining variables.

---

### Issue 3: Silent Error Recovery Returns Zero Size

**Location:** Lines 880-901  
**Problem:** On any exception, returns zero position size with generic error. This masks the underlying bugs and makes debugging difficult.

**Code with issue:**
```python
except Exception as e:
    logger.error(...)
    return BetSizingResult(
        recommended_size=Decimal("0"),
        kelly_fraction=0.0,
        ...
        warnings=["calculation_error"],
    )
```

**Fix:** For development/testing, fail loudly. For production, add more specific exception handling:
```python
except NameError as e:
    # This indicates a bug in the code - fail loudly
    logger.critical("undefined_variable_in_kelly_engine", error=str(e), exc_info=True)
    raise BetSizingError(f"Critical bug in Kelly engine: {e}") from e
except (BetSizingError, ValidationError):
    raise
except Exception as e:
    # Log and return safe fallback for operational resilience
    ...
```

---

## P2 - Medium Priority

### Issue 4: edge_estimate Variable Scope Issue

**Location:** Lines 634-635  
**Problem:** Uses `'edge_estimate' in locals()` check which is fragile.

**Code with issue:**
```python
if 'edge_estimate' in locals() and edge_estimate is not None:
    bet.edge_estimate = edge_estimate
```

**Fix:** Initialize `edge_estimate = None` at the start of the method and remove the locals() check.

---

### Issue 5: Code Complexity

**Location:** Lines 151-901 (750 lines in one method)  
**Problem:** The `calculate_position_size()` method is extremely long (~750 lines) and does too many things. This makes it hard to test, debug, and maintain.

**Recommendation:** Refactor into smaller methods:
```python
def calculate_position_size(self, request: BetSizingRequest) -> BetSizingResult:
    """Main entry point."""
    setup = self._setup_calculation(request)
    kelly_fraction = self._calculate_kelly_fraction(setup)
    scaled_fraction = self._apply_scaling(kelly_fraction, setup)
    constrained_fraction = self._apply_constraints(scaled_fraction, setup)
    position_size = self._calculate_final_size(constrained_fraction, setup)
    return self._build_result(position_size, setup)
```

---

## P3 - Low Priority

### Issue 6: Hardcoded Magic Numbers

**Location:** Multiple  
**Problem:** Various hardcoded values that should be configurable.

**Examples:**
- Line 200-201: `min(0.25, max(0.0, ...))` - edge proxy limits
- Line 779: `range(1000)` - Monte Carlo samples
- Line 999-1000: `100` - return history size
- Line 1044: `correlation_cache_ttl_seconds` - should verify exists in config

---

## Test File Information

The Kelly system has excellent test coverage with 19 test files:

**Unit Tests (16 files):**
- `test_kelly_bankroll_manager.py`
- `test_kelly_clv_tracker.py`
- `test_kelly_config.py`
- `test_kelly_constraint_enforcer.py`
- `test_kelly_correlation_estimator.py`
- `test_kelly_fractional_scaler.py`
- `test_kelly_liquidity_analyzer.py`
- `test_kelly_metrics.py`
- `test_kelly_models.py`
- `test_kelly_orderbook_aware_sizer.py`
- `test_kelly_portfolio_optimizer.py`
- `test_kelly_probability_calibrator.py`
- `test_kelly_rebalancer.py`
- `test_kelly_regime_detector.py`
- `test_kelly_robust_kelly.py`
- `test_kelly_tail_risk_manager.py`

**Integration Tests (3 files):**
- `test_kelly_engine.py`
- `test_kelly_end_to_end.py`
- `test_kelly_integration.py` (in backtest/)

---

## Test Commands

```bash
# Run all Kelly tests
pytest tests/unit/test_kelly*.py tests/integration/test_kelly*.py tests/backtest/test_kelly*.py -v

# Run just the engine tests (should catch the undefined variable issues)
pytest tests/integration/test_kelly_engine.py -v
```

---

## Checklist

- [ ] P0-1: Add missing variable initializations (effective_entry_price, current_regime, etc.)
- [ ] P0-1: Review git history for accidentally deleted code
- [ ] P1-2: Remove 'in locals()' fragile checks after proper initialization
- [ ] P1-3: Improve exception handling specificity
- [ ] P2-4: Initialize edge_estimate at method start
- [ ] P2-5: Consider refactoring large method (technical debt)
- [ ] P3-6: Move hardcoded values to config (technical debt)
- [ ] Verify all 19 test files pass after fixes
