# Audit Findings: Signal Generation Layer (Phase 2)

**Components:**
- `signals/polymarket/signal_engine.py` (958 lines)
- `signals/polymarket/signal_aggregator.py` (436 lines)
- `analytics/ic_calculator.py` (774 lines)

**Audit Status:** MINOR ISSUES  
**Date:** 2026-02-02

---

## Summary

The Signal Generation Layer is well-implemented with good performance optimizations. Only minor issues found.

---

## P2 - Medium Priority

### Issue 1: Cache Clear Without Null Check

**Location:** `signal_engine.py`, Line 917  
**Problem:** `clear_cache()` calls `self._cache.clear()` but `_cache` can be `None` if caching is disabled.

**Code with bug:**
```python
def clear_cache(self) -> None:
    """Clear the market data cache."""
    self._cache.clear()  # AttributeError if _cache is None
    logger.debug("signal_engine_cache_cleared")
```

**Fix:**
```python
def clear_cache(self) -> None:
    """Clear the market data cache."""
    if self._cache:
        self._cache.clear()
        logger.debug("signal_engine_cache_cleared")
```

---

### Issue 2: Latency Tracking Exits Before Async Work Completes

**Location:** `signal_engine.py`, Lines 104-121  
**Problem:** The latency tracking context manager exits at line 121, but the main signal generation work (lines 124-166) happens after. This means latency is only tracking batch data loading, not full signal generation.

**Code with bug:**
```python
async def generate_signals(...):
    # Track latency
    with self.latency_tracker.measure("signal_generation"):  # Starts here
        logger.info("signal_generation_started", ...)
        
        # OPTIMIZATION: Batch load all market data upfront
        start_batch_load = time.time()
        market_data_cache = self._batch_load_market_data(markets)
        # ... logging ...
    # Context exits here!
    
    # But main work happens AFTER the context:
    tasks = []
    for market in markets:
        # ... create tasks ...
    
    results = await asyncio.gather(*tasks, return_exceptions=True)
    # ... process results ...
```

**Fix:** Extend the context to cover full signal generation:
```python
async def generate_signals(...):
    with self.latency_tracker.measure("signal_generation"):
        logger.info("signal_generation_started", ...)
        
        # Batch load
        market_data_cache = self._batch_load_market_data(markets)
        
        # Create and execute tasks (inside context now)
        tasks = [...]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Process results
        valid_results = [...]
        
        logger.info("signal_generation_completed", ...)
        return valid_results
```

**Status (2026-02-22):** RESOLVED. The `with self.latency_tracker.measure("signal_generation")` block in `generate_signals` now wraps the full flow (batch load, `asyncio.gather`, persist). A comment was added to document that the scope is intentional for accurate latency.

---

## P3 - Low Priority

### Issue 3: ThreadPoolExecutor Cleanup in __del__

**Location:** `signal_engine.py`, Lines 954-957  
**Problem:** Using `__del__` for cleanup is unreliable - it may be called during interpreter shutdown when executor is already gone.

**Code with bug:**
```python
def __del__(self):
    """Cleanup executor on deletion."""
    if hasattr(self, "_executor"):
        self._executor.shutdown(wait=False)
```

**Recommendation:** Add explicit `close()` or `shutdown()` method and document that callers should use it:
```python
def shutdown(self, wait: bool = True) -> None:
    """Explicitly shutdown the signal engine.
    
    Should be called when done using the engine.
    """
    if self._executor:
        self._executor.shutdown(wait=wait)
        self._executor = None
```

---

### Issue 4: Persist Signals Error Handling Reference

**Location:** `signal_engine.py`, Line 893  
**Problem:** References `signals_to_persist` in except block but variable might not exist if exception happens early.

**Code with bug:**
```python
except Exception as e:
    logger.error(
        "signals_persistence_failed",
        error=str(e),
        signals_count=len(signals_to_persist) if 'signals_to_persist' in locals() else 0,
    )
```

**Note:** The `'signals_to_persist' in locals()` check is correct but fragile. Consider initializing at the start of the function.

---

## Signal Aggregator - PASS

The `signal_aggregator.py` is clean:
- Well-structured aggregation methods (weighted average, majority vote, max confidence, consensus)
- Good orderbook enhancement integration
- Proper use of dataclasses
- No issues found

---

## IC Calculator - PASS

The `ic_calculator.py` is well-implemented:
- Correct Spearman correlation calculation
- Good mutual information implementation
- Proper caching with TTL
- Decay-weighted IC for regime adaptation
- No issues found

---

## Strategy Registry - NOT FOUND

`strategy_registry.py` was not found at expected location. May be named differently or integrated elsewhere.

---

## Test Commands

```bash
# Run signal engine tests
pytest tests/unit/ -k "signal_engine" -v
pytest tests/integration/ -k "signal" -v

# Run IC calculator tests
pytest tests/unit/ -k "ic_calculator" -v
```

---

## Checklist

- [ ] P2-1: Add null check to clear_cache()
- [ ] P2-2: Extend latency tracking context to cover full signal generation
- [ ] P3-3: Add explicit shutdown() method for SignalEngine
- [ ] P3-4: Consider initializing signals_to_persist at function start
- [ ] Verify all tests pass after fixes
