# Audit Findings: Risk Manager

**Component:** `src/polytrader/risk/polymarket/risk_manager.py`  
**Audit Status:** ISSUES FOUND  
**Date:** 2026-02-02
**Lines:** 420

---

## Instructions for Fix Agent

The Risk Manager has critical bugs related to variable scope and type handling that will cause runtime errors.

---

## P0 - Critical

### Issue 1: Undefined Variable - adjusted_risk

**Location:** Lines 96-137  
**Problem:** If `kelly_fraction` is provided (line 96), the code sets `position_size` directly and skips the `else` block (lines 108-119) where `adjusted_risk` is defined. But then line 135 uses `adjusted_risk` which doesn't exist.

**Code with bug:**
```python
# Use Kelly fraction if provided (world-class approach)
if kelly_fraction is not None and kelly_fraction > 0:
    # Use fractional Kelly (50% of full Kelly for safety)
    fractional_kelly = kelly_fraction * 0.5
    position_size = account_equity * Decimal(str(fractional_kelly))
    # ... logging ...
else:
    # Legacy approach: base risk per trade
    base_risk = account_equity * self.settings.risk_per_trade
    # ... sets adjusted_risk ...

# For LONG positions (buying outcome tokens):
if entry_price > 0:
    position_size = adjusted_risk / entry_price  # BUG: adjusted_risk undefined when kelly_fraction provided
else:
    position_size = Decimal("0")
```

**Fix:** Restructure the code to handle both paths correctly:
```python
if kelly_fraction is not None and kelly_fraction > 0:
    # Use fractional Kelly (50% of full Kelly for safety)
    fractional_kelly = kelly_fraction * 0.5
    position_size = account_equity * Decimal(str(fractional_kelly))
    
    logger.debug(
        "position_size_calculated_with_kelly",
        market_id=market.id,
        kelly_fraction=kelly_fraction,
        fractional_kelly=fractional_kelly,
        position_size=str(position_size),
    )
else:
    # Legacy approach: base risk per trade
    base_risk = account_equity * self.settings.risk_per_trade

    # Scale by signal strength (or edge if provided)
    if edge is not None:
        edge_multiplier = max(0.0, min(2.0, 1.0 + edge * 2.0))
        adjusted_risk = base_risk * Decimal(str(edge_multiplier))
    else:
        adjusted_risk = base_risk * Decimal(str(signal_strength))
    
    # For LONG positions: quantity = risk / entry_price
    if entry_price > 0:
        position_size = adjusted_risk / entry_price
    else:
        position_size = Decimal("0")

# Now apply limits (outside the if/else)
# Apply maximum position size limit
max_size = self.settings.max_position_size
position_size = min(position_size, max_size)
```

**Note:** The Kelly branch already calculates position_size, so the entry_price calculation should only apply to the legacy branch.

---

### Issue 2: TypeError - time_until_close Returns timedelta, Not int

**Location:** Line 259  
**Problem:** `market.time_until_close()` returns a `timedelta` object, but the code divides it by 3600 as if it were seconds (int/float).

**Code with bug:**
```python
time_to_close = market.time_until_close()
if time_to_close is None:
    return True

hours_to_close = time_to_close / 3600  # BUG: timedelta / int doesn't give hours
```

**Fix:**
```python
time_to_close = market.time_until_close()
if time_to_close is None:
    return True

hours_to_close = time_to_close.total_seconds() / 3600
```

---

## P1 - High Priority

### Issue 3: Position Calculation Ignores Order Side (Same as Risk Enforcer)

**Location:** Lines 349-351  
**Problem:** When calculating new position size, always adds `order.quantity` regardless of order side. For SELL orders, should subtract.

**Code with bug:**
```python
new_position_size = order.quantity
if current_position:
    # Add to existing position
    new_position_size = current_position.quantity + order.quantity
```

**Fix:**
```python
if order.side == OrderSide.BUY:
    new_position_size = order.quantity
    if current_position:
        new_position_size = current_position.quantity + order.quantity
else:  # SELL
    new_position_size = -order.quantity
    if current_position:
        new_position_size = current_position.quantity - order.quantity
```

---

### Issue 4: Order Mutation in validate_order

**Location:** Lines 326-332  
**Problem:** `validate_order()` directly mutates the `order.quantity` parameter when drawdown protection is active. This is a side effect that callers may not expect.

**Code with bug:**
```python
if multiplier < 1.0:
    order.quantity = order.quantity * Decimal(str(multiplier))  # Mutates input!
    logger.warning(...)
```

**Fix:** Return the adjusted quantity instead of mutating:
```python
def validate_order(...) -> tuple[bool, Optional[Decimal]]:
    """...
    
    Returns:
        Tuple of (is_valid, adjusted_quantity). adjusted_quantity is set if
        drawdown protection reduced the position size.
    """
    adjusted_quantity = None
    
    if multiplier < 1.0:
        adjusted_quantity = order.quantity * Decimal(str(multiplier))
        logger.warning(...)
    
    return True, adjusted_quantity
```

---

## P2 - Medium Priority

### Issue 5: Hardcoded Limits

**Location:** Multiple  
**Problem:** Several limits are hardcoded instead of configurable:

- Line 54: `hard_stop_threshold = max_drawdown * 1.25`
- Line 56: `recovery_threshold = max_drawdown * 0.75`
- Line 164: `min_size = Decimal("0.01")`
- Line 234: `max_category_exposure = max_position_size * 5`
- Line 260: `min_hours = 1.0`
- Line 282: `min_liquidity_ratio = Decimal("0.1")`

**Recommendation:** Move to configuration or make configurable via constructor parameters.

---

## Test Commands

```bash
# Check for existing tests
pytest -k "risk_manager" -v --collect-only

# Run related tests
pytest tests/unit/risk/ -v
```

---

## Checklist

- [ ] P0-1: Fix undefined `adjusted_risk` variable in Kelly branch
- [ ] P0-2: Fix `time_until_close()` return type handling
- [ ] P1-3: Fix position calculation to account for order side
- [ ] P1-4: Refactor validate_order to not mutate input
- [ ] P2-5: Consider making hardcoded limits configurable
- [ ] Verify all tests pass after fixes
