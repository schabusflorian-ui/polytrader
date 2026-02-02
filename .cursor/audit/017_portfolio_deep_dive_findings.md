# Audit Findings: Portfolio Deep Dive (Phase 4 Extended)

**Files Audited:** 8 files (all except `hrp_engine.py` which was audited earlier)
**Audit Status:** MINOR ISSUES
**Date:** 2026-02-02

---

## Summary

The portfolio module is well-implemented with comprehensive functionality for HRP optimization, category diversification, rebalancing, and strategy feedback. One P2 issue found in `hrp_trade_planner.py`.

---

## Files Reviewed

| File | Lines | Status | Notes |
|------|-------|--------|-------|
| `optimizer_service.py` | 371 | PASS | Clean HRP + Kelly integration |
| `rebalancing_manager.py` | 195 | PASS | Time/variance/drift triggers |
| `hrp_trade_planner.py` | 648 | P2 | Event loop issue |
| `category_diversification.py` | 208 | PASS | Category exposure limits |
| `monitoring.py` | 261 | PASS | Metrics with availability check |
| `strategy_context.py` | 343 | PASS | Strategy feedback system |
| `models.py` | 105 | PASS | Clean data models |

---

## Issue Found

### P2: Deprecated Event Loop Pattern in HRP Trade Planner

**File:** `hrp_trade_planner.py`
**Location:** Lines 552-566

**Problem:** The `_optimize_portfolio_async_wrapper` method creates a new event loop using the deprecated pattern `asyncio.new_event_loop()`. In Python 3.10+, this can cause issues and `asyncio.run()` is preferred. Additionally, if called from within an existing event loop (e.g., FastAPI endpoint), this will raise `RuntimeError: This event loop is already running`.

**Code with Bug:**

```python
def _optimize_portfolio_async_wrapper(
    self,
    signals: list[Signal],
    markets: dict[str, Market],
    current_positions: list[Position],
    bankroll: Decimal,
):
    import asyncio
    
    # Load price history for volatility/correlation estimation
    market_ids = [sig.market_id for sig in signals if sig.market_id]
    price_history = self._get_price_history(market_ids)
    
    # Run async optimization in sync context
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        allocation = loop.run_until_complete(
            self.portfolio_optimizer.optimize_portfolio(...)
        )
        return allocation
    finally:
        loop.close()
```

**Recommended Fix:**

```python
def _optimize_portfolio_async_wrapper(
    self,
    signals: list[Signal],
    markets: dict[str, Market],
    current_positions: list[Position],
    bankroll: Decimal,
):
    import asyncio
    
    market_ids = [sig.market_id for sig in signals if sig.market_id]
    price_history = self._get_price_history(market_ids)
    
    # Check if already in an event loop
    try:
        loop = asyncio.get_running_loop()
        # Already in async context - use nest_asyncio or refactor caller
        import nest_asyncio
        nest_asyncio.apply()
        return loop.run_until_complete(
            self.portfolio_optimizer.optimize_portfolio(
                signals=signals,
                markets=markets,
                current_positions=current_positions,
                bankroll=bankroll,
                price_history=price_history,
            )
        )
    except RuntimeError:
        # No running loop - safe to use asyncio.run()
        return asyncio.run(
            self.portfolio_optimizer.optimize_portfolio(
                signals=signals,
                markets=markets,
                current_positions=current_positions,
                bankroll=bankroll,
                price_history=price_history,
            )
        )
```

**Alternative Fix (Better):** Make `plan_trades` async end-to-end and remove the sync wrapper entirely.

---

## Architecture Observations

### Strengths

1. **HRP Integration:** Clean integration of Hierarchical Risk Parity with Kelly sizing
2. **Category Limits:** Proper enforcement of category exposure limits
3. **Rebalancing Triggers:** Multiple trigger types (time, variance, drift)
4. **Strategy Feedback:** Comprehensive feedback system for strategy self-regulation
5. **Metrics:** Proper observability with availability checking

### Design Notes

1. **Optimizer Service** correctly falls back to equal weights on HRP failure
2. **Category Filter** scales down positions proportionally when limits exceeded
3. **Monitoring** gracefully handles missing metrics module
4. **Strategy Context** provides strategies with portfolio state awareness

---

## Checklist

- [x] optimizer_service.py - No issues
- [x] rebalancing_manager.py - No issues
- [x] hrp_trade_planner.py - P2 event loop issue documented
- [x] category_diversification.py - No issues
- [x] monitoring.py - No issues
- [x] strategy_context.py - No issues
- [x] models.py - No issues

---

## Revised Phase 4 Rating

**Previous Rating:** PASS (based on hrp_engine.py only)
**New Rating:** MINOR ISSUES (P2 event loop pattern)

The P2 issue is non-critical for most use cases but will fail if HRP Trade Planner is called from async context.
