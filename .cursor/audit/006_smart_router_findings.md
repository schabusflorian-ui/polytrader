# Audit Findings: Smart Order Router

**Component:** `src/polytrader/execution/polymarket/smart_router.py`  
**Audit Status:** ISSUES FOUND  
**Date:** 2026-02-02
**Lines:** 480

---

## Instructions for Fix Agent

The Smart Order Router handles order splitting and execution strategy selection. It has one critical bug and a placeholder implementation that should be documented.

---

## P0 - Critical

### Issue 1: AttributeError - Market Has No midpoint Attribute

**Location:** Line 194  
**Problem:** Code references `market.midpoint` but `Market` class has no `midpoint` attribute. Only `OrderbookSnapshot` has `midpoint`. This will throw `AttributeError` at runtime.

**Code with bug:**
```python
return MarketImpactEstimate(
    estimated_impact_bps=50.0,
    estimated_slippage_bps=20.0,
    orderbook_depth_utilization=0.0,
    recommended_split=float(order.quantity) > float(self.min_split_size),
    recommended_chunk_size=self.max_chunk_size if float(order.quantity) > float(self.min_split_size) else None,
    estimated_fill_price=order.price or market.midpoint,  # BUG: Market has no midpoint
)
```

**Fix:** Use a sensible fallback since we don't have orderbook data in this code path:
```python
# When no orderbook is available, use order price or default 0.5 for binary markets
estimated_fill_price = order.price or Decimal("0.5")

return MarketImpactEstimate(
    estimated_impact_bps=50.0,
    estimated_slippage_bps=20.0,
    orderbook_depth_utilization=0.0,
    recommended_split=float(order.quantity) > float(self.min_split_size),
    recommended_chunk_size=self.max_chunk_size if float(order.quantity) > float(self.min_split_size) else None,
    estimated_fill_price=estimated_fill_price,
)
```

**Verification:**
```python
# Test: Call route_order with orderbook=None
router = SmartOrderRouter()
order = Order(quantity=Decimal("2000"), side=OrderSide.BUY, ...)
market = Market(id="test", question="Test?")
result = router.route_order(order, market, orderbook=None)  # Should not raise AttributeError
```

---

## P2 - Medium Priority

### Issue 2: VWAP Implementation is Placeholder

**Location:** Lines 437-479  
**Problem:** `calculate_vwap_schedule()` is documented as VWAP but is actually just TWAP. The comment acknowledges this but it could mislead users.

**Current behavior:**
```python
def calculate_vwap_schedule(
    self,
    order: Order,
    orderbook: Optional[OrderbookSnapshot],
    window_seconds: int,
) -> list[tuple[datetime, Decimal]]:
    """Calculate VWAP execution schedule based on volume profile."""
    # For now, use TWAP as fallback
    # Future: analyze historical volume patterns to optimize timing
    if not orderbook:
        return self.calculate_twap_schedule(order, window_seconds)
    
    # ... rest is identical to TWAP ...
```

**Fix options:**
1. **Document clearly:** Add explicit warning in docstring that this is TWAP, not true VWAP
2. **Implement real VWAP:** Use historical volume data to weight execution
3. **Remove VWAP option:** If not implemented, don't offer it

**Recommended fix (option 1 - minimal):**
```python
def calculate_vwap_schedule(...):
    """Calculate execution schedule.
    
    WARNING: Current implementation is TWAP, not true VWAP.
    True VWAP would use historical volume patterns.
    This is a placeholder for future enhancement.
    """
```

---

### Issue 3: No Test Coverage

**Location:** N/A  
**Problem:** No dedicated test file for SmartOrderRouter.

**Fix:** Create `tests/unit/test_smart_router.py` with tests for:
- `route_order()` with and without orderbook
- `estimate_market_impact()` edge cases
- `_split_order()` quantity distribution
- `calculate_twap_schedule()` timing
- VWAP fallback behavior

---

## P3 - Low Priority

### Issue 4: Hardcoded Impact Model

**Location:** Lines 212-218  
**Problem:** Market impact model uses hardcoded constants. These may not be accurate for prediction markets.

**Current model:**
```python
base_slippage_bps = 10.0  # Base 0.1% slippage
utilization_penalty_bps = utilization * 100.0  # Additional 1% per 100% utilization
estimated_slippage_bps = base_slippage_bps + utilization_penalty_bps
estimated_impact_bps = estimated_slippage_bps * 2.0  # Impact is 2x slippage
```

**Recommendation:** Make these configurable or calibrate based on historical execution data.

---

### Issue 5: Division by Zero Risk

**Location:** Line 209  
**Problem:** Division could be problematic if `available_liquidity` is zero or very small.

**Code:**
```python
utilization = float(order.quantity / available_liquidity) if available_liquidity > 0 else 1.0
```

**Current handling:** The `> 0` check is present, so this is LOW risk. But consider adding explicit handling for very small liquidity values that could cause unrealistic utilization numbers.

---

## Code Quality Notes

**Strengths:**
- Well-documented with clear docstrings
- Reasonable defaults
- Clean data structures (MarketImpactEstimate, RoutedOrder)
- Good logging

**Opportunities:**
- Add configurable impact model parameters
- Implement actual VWAP using historical volume
- Add unit tests

---

## Test Commands

```bash
# Check for existing tests (likely none)
pytest -k "smart_router" -v --collect-only

# After creating tests
pytest tests/unit/test_smart_router.py -v
```

---

## Checklist

- [ ] P0-1: Fix `market.midpoint` AttributeError - use sensible fallback
- [ ] P2-2: Add explicit warning that VWAP is actually TWAP placeholder
- [ ] P2-3: Create unit tests for SmartOrderRouter
- [ ] P3-4: Consider making impact model configurable
- [ ] Verify fix with manual test (route_order with orderbook=None)
