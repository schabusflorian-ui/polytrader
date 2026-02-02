# Audit Findings: Risk Enforcer

**Component:** `src/polytrader/risk/polymarket/risk_enforcer.py`  
**Audit Status:** ISSUES FOUND  
**Date:** 2026-02-02
**Related Files:** 
- `src/polytrader/risk/polymarket/risk_policy.py` (reviewed - no issues)
- `src/polytrader/risk/polymarket/dynamic_limits.py` (reviewed - contains RegimeDetector duplicate)

---

## Instructions for Fix Agent

Address issues in priority order. The Risk Enforcer is a critical component that protects against excessive risk. Bugs here can allow dangerous trades.

---

## P0 - Critical

### Issue 1: Position Size Calculation Ignores Order Side

**Location:** Lines 134-136  
**Problem:** Position size calculation always ADDS order quantity, but for SELL orders it should SUBTRACT. This means SELL orders that would reduce a large position are incorrectly flagged as violations, while SELL orders creating new short positions aren't properly validated.

**Code with bug:**
```python
# Calculate new position size
new_position_size = order.quantity
if current_position:
    new_position_size = current_position.quantity + order.quantity
```

**Fix:**
```python
# Calculate new position size (accounting for order side)
if order.side == OrderSide.BUY:
    new_position_size = order.quantity
    if current_position:
        new_position_size = current_position.quantity + order.quantity
else:  # SELL
    new_position_size = -order.quantity  # Short position
    if current_position:
        new_position_size = current_position.quantity - order.quantity
```

**Also update line 143 to check absolute value:**
```python
# Check maximum position size (absolute value for both long and short)
if abs(new_position_size) > policy.max_position_size:
    critical_violations.append(
        f"Position size ({abs(new_position_size)}) exceeds maximum ({policy.max_position_size})"
    )
```

**Verification:**
- Add test: SELL order that reduces large LONG position should be approved
- Add test: SELL order creating large SHORT position should be rejected
- Add test: BUY order increasing position beyond limit should be rejected

---

## P1 - High Priority

### Issue 2: Drawdown Check Failure Silently Ignored

**Location:** Lines 171-172  
**Problem:** If drawdown check throws an exception, it's logged as a warning but the order proceeds. Drawdown protection is a critical safety feature - failures should block trades.

**Code with bug:**
```python
except Exception as e:
    logger.warning("drawdown_check_failed", error=str(e))
```

**Fix:**
```python
except Exception as e:
    logger.error("drawdown_check_failed", error=str(e), exc_info=True)
    critical_violations.append(
        f"Drawdown check failed unexpectedly: {e}. Order blocked for safety."
    )
```

---

### Issue 3: Dynamic Limit Application Failure Silently Ignored

**Location:** Lines 119-121  
**Problem:** If dynamic limit application fails, falls back to base policy silently. During market stress (when dynamic limits matter most), this could allow trades that should be blocked.

**Code with bug:**
```python
except Exception as e:
    logger.warning("failed_to_apply_dynamic_limits", error=str(e))
    policy = base_policy
```

**Fix:**
```python
except Exception as e:
    logger.error("failed_to_apply_dynamic_limits", error=str(e), exc_info=True)
    # During stress/crisis conditions, failing to apply dynamic limits is dangerous
    # Use conservative fallback: assume we're in stress regime
    policy = base_policy.update(
        max_position_size=base_policy.max_position_size * Decimal("0.5"),
        max_portfolio_exposure=base_policy.max_portfolio_exposure * Decimal("0.5"),
        policy_id=f"{base_policy.policy_id}_failsafe",
    )
    warnings.append(
        "Dynamic limit calculation failed - using 50% conservative limits as failsafe"
    )
```

**Note:** This requires passing `warnings` list into the scope where dynamic limits are applied (move the warnings initialization earlier or restructure).

---

## P2 - Medium Priority

### Issue 4: Missing Import for OrderSide

**Location:** Top of file  
**Problem:** The fix for Issue 1 requires `OrderSide` to be imported, but it's not currently imported in `risk_enforcer.py`.

**Fix:** Add to imports:
```python
from polytrader.core.types import OrderSide
```

---

### Issue 5: Exposure Calculation Doesn't Account for Order Side

**Location:** Line 150, method `_calculate_order_exposure()` at lines 242-256  
**Problem:** Exposure calculation always treats orders as positive exposure. A SELL order that closes a position should REDUCE exposure, not add to it.

**Code with bug (lines 242-256):**
```python
def _calculate_order_exposure(self, order: Order, market: Market) -> Decimal:
    """Calculate exposure for an order."""
    price = order.price if order.price else (
        market.current_price if market.current_price else Decimal("0.5")
    )
    return order.quantity * price
```

**Fix:**
```python
def _calculate_order_exposure(self, order: Order, market: Market) -> Decimal:
    """Calculate exposure change for an order.
    
    BUY orders increase exposure, SELL orders decrease exposure.
    """
    price = order.price if order.price else (
        market.current_price if market.current_price else Decimal("0.5")
    )
    exposure = order.quantity * price
    
    # SELL orders reduce exposure (negative delta)
    if order.side == OrderSide.SELL:
        return -exposure
    return exposure
```

---

### Issue 6: No Test for SELL Order Handling

**Location:** `tests/unit/risk/test_risk_enforcer.py`  
**Problem:** All existing tests use BUY orders. No tests verify SELL order handling.

**Fix:** Add test cases:
```python
def test_sell_order_reduces_position(self):
    """Test that SELL order reducing position is approved."""
    # Setup: Create position, then validate SELL that reduces it
    pass

def test_sell_order_creating_large_short_rejected(self):
    """Test that SELL order creating oversized short is rejected."""
    pass
```

---

## P3 - Low Priority

### Issue 7: Category Exposure Check Missing Database Index

**Location:** Lines 258-286, method `_calculate_category_exposure()`  
**Problem:** SQL query joins Position and Market tables filtering by category. If there are many positions and markets, this could be slow without an index on `MarketModel.category`.

**Recommendation:** Verify index exists:
```sql
CREATE INDEX IF NOT EXISTS idx_market_category ON markets(category);
```

---

## Additional Notes

### RegimeDetector Duplicate (Flagged for Special Investigation)

**Location:** `src/polytrader/risk/polymarket/dynamic_limits.py` contains `RegimeDetector` class.

This is one of 4 `RegimeDetector` implementations in the codebase. See special investigation task `duplicate-regime` for consolidation review.

---

## Test Commands

```bash
# Run risk enforcer tests
pytest tests/unit/risk/test_risk_enforcer.py -v

# Run risk enforcement integration tests
pytest tests/integration/test_risk_enforcement.py -v

# Run all risk-related tests
pytest -k "risk" -v
```

---

## Checklist

- [ ] P0-1: Fix position size calculation to account for order side
- [ ] P1-2: Make drawdown check failures block trades
- [ ] P1-3: Add failsafe behavior when dynamic limits fail
- [ ] P2-4: Add OrderSide import
- [ ] P2-5: Fix exposure calculation for SELL orders
- [ ] P2-6: Add tests for SELL order handling
- [ ] P3-7: Verify category index exists
- [ ] Verify all tests pass after fixes
