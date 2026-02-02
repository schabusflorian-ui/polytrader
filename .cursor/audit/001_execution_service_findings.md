# Audit Findings: Execution Service

**Component:** `src/polytrader/execution/polymarket/execution_service.py`  
**Audit Status:** CRITICAL ISSUES FOUND  
**Date:** 2026-02-02

---

## Instructions for Fix Agent

You are tasked with fixing the issues identified in this audit. Address them in priority order (P0 first). After each fix, ensure tests pass and no regressions are introduced.

---

## P0 - Critical (Fix Immediately)

### Issue 1: Missing Imports - NameError at Runtime

**Location:** Lines 601, 606, 613  
**Problem:** Code uses `dt` and `uuid` but they are not imported. This will throw `NameError` when `recommend_exit_time` is set in order metadata.

**Code with bug:**
```python
# Line 601
exit_at = dt.fromisoformat(exit_at_str.replace("Z", "+00:00"))
# Line 606
control_id=str(uuid.uuid4()),
# Line 613
created_at=dt.utcnow(),
```

**Fix:** Add missing imports at the top of the file (after line 35):
```python
import uuid
from datetime import datetime as dt
```

**Verification:** 
- Search for all uses of `dt.` and `uuid.` in the file
- Ensure imports cover all usages

---

### Issue 2: Fail-Open Risk Validation

**Location:** Lines 220-227  
**Problem:** If risk validation throws an unexpected exception, the order proceeds anyway with only a warning log. This is dangerous - risk validation failures should block trades.

**Code with bug:**
```python
except Exception as e:
    # Log but don't block on risk validation errors (fail open for resilience)
    logger.warning(
        "risk_validation_error",
        order_id=order.id,
        error=str(e),
        message="Proceeding with order execution despite risk validation error",
    )
```

**Fix:** Change to fail-closed behavior:
```python
except Exception as e:
    # Fail closed - unexpected risk validation errors should block trades
    logger.error(
        "risk_validation_error",
        order_id=order.id,
        error=str(e),
        exc_info=True,
    )
    raise RiskLimitExceededError(
        f"Risk validation failed unexpectedly: {e}. Order blocked for safety."
    ) from e
```

**Verification:**
- Write a test that mocks RiskEnforcer to throw an exception
- Verify order is NOT executed when risk validation fails

---

### Issue 3: Silent Fallback to Paper Trading

**Location:** Lines 415-426  
**Problem:** When CLOB API fails, silently falls back to paper trading. In production, you could think you're live trading but actually paper trading.

**Code with bug:**
```python
except Exception as e:
    logger.warning(
        "clob_api_failed_fallback_to_paper",
        order_id=order.id,
        error=str(e),
    )
    result = self.paper_service.execute_order(order, market, orderbook, current_price)
```

**Fix:** Make fallback explicit and configurable:
```python
except Exception as e:
    logger.error(
        "clob_api_failed",
        order_id=order.id,
        error=str(e),
        exc_info=True,
    )
    
    # Only fall back to paper trading if explicitly configured
    if self.settings.fallback_to_paper_on_error:
        logger.warning(
            "falling_back_to_paper_trading",
            order_id=order.id,
            reason="CLOB API failure with fallback enabled",
        )
        result = self.paper_service.execute_order(order, market, orderbook, current_price)
    else:
        raise ExecutionError(
            f"CLOB API failed and paper trading fallback is disabled: {e}"
        ) from e
```

**Also:** Add `fallback_to_paper_on_error: bool = False` to Settings class in `core/config.py`

**Verification:**
- Test with fallback disabled: CLOB failure should raise ExecutionError
- Test with fallback enabled: CLOB failure should use paper trading with explicit log

---

## P1 - High Priority

### Issue 4: Null Check Missing in cancel_order()

**Location:** Line 686  
**Problem:** `cancel_order()` calls `self.clob_client.cancel_order()` but `clob_client` can be `None` in paper trading mode.

**Code with bug:**
```python
# Cancel via CLOB API
self.clob_client.cancel_order(db_order.broker_order_id)
```

**Fix:**
```python
# Cancel via CLOB API (if available)
if self.clob_client:
    self.clob_client.cancel_order(db_order.broker_order_id)
elif db_order.broker_order_id and db_order.broker_order_id.startswith("PAPER-"):
    # Paper trading order - just update status
    logger.info("paper_order_cancel", order_id=order_id)
else:
    logger.warning("cannot_cancel_order_no_client", order_id=order_id)
    return False
```

---

### Issue 5: Create Test Suite

**Location:** N/A (missing file)  
**Problem:** No dedicated test file for execution service.

**Fix:** Create `tests/unit/test_execution_service.py` with tests for:
- `execute_order()` happy path (paper trading)
- `execute_order()` with risk validation failure
- `execute_order()` with CLOB API failure
- `record_trade()` position creation
- `record_trade()` position update
- `cancel_order()` in paper mode
- `cancel_order()` in live mode
- Idempotency handling
- Adaptive execution slicing for arbitrage strategies

---

## P2 - Medium Priority

### Issue 6: Race Condition in Position Update

**Location:** Lines 556-595  
**Problem:** Position read-modify-write is not atomic. Concurrent trades could corrupt position state.

**Fix:** Use `SELECT ... FOR UPDATE` or implement optimistic locking:
```python
# In position update section, use FOR UPDATE to lock the row
position = position_repo.get_for_update(
    market_id=trade.market_id,
    outcome_id=trade.outcome_id,
)
```

**Note:** This requires adding `get_for_update()` method to PositionRepository.

---

### Issue 7: Duplicate Code in Idempotency

**Location:** Lines 336-343 and 347-353  
**Problem:** `request_data` dict is constructed twice with identical content.

**Fix:** Remove the second construction (lines 347-353), it's unused after the first assignment.

---

## P3 - Low Priority

### Issue 8: Placeholder Values in Risk Events

**Location:** Lines 178, 202-205  
**Problem:** Hardcoded placeholder values instead of actual limits.

**Fix:** Pass actual values from validation_result or policy.

---

## Test Commands

After fixes, run:
```bash
# Run specific tests
pytest tests/unit/test_execution_service.py -v

# Run integration tests
pytest tests/integration/test_risk_enforcement.py -v

# Run all execution-related tests
pytest -k "execution" -v
```

---

## Checklist

- [ ] P0-1: Add missing `dt` and `uuid` imports
- [ ] P0-2: Change risk validation to fail-closed
- [ ] P0-3: Make paper trading fallback explicit/configurable
- [ ] P1-4: Add null check in cancel_order()
- [ ] P1-5: Create test suite
- [ ] P2-6: Add locking for position updates
- [ ] P2-7: Remove duplicate request_data construction
- [ ] P3-8: Fix placeholder values in risk events
- [ ] Verify all tests pass after fixes
