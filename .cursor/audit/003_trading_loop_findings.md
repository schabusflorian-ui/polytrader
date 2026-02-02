# Audit Findings: Trading Loop Orchestrator

**Component:** `src/polytrader/orchestration/trading_loop.py`  
**Audit Status:** ISSUES FOUND  
**Date:** 2026-02-02
**Lines:** 1422

---

## Instructions for Fix Agent

The Trading Loop is the central coordinator of the entire trading system. Issues here can cause system-wide failures or silent degradation.

---

## P0 - Critical

### Issue 1: Incorrect Async Context Manager Usage

**Locations:** Lines 1099, 1271, 1311, 1331, 1358  
**Problem:** Uses `async with self.database.session()` but `Database.session()` returns a synchronous context manager, not an async one. This will raise `TypeError: 'contextmanager' object does not support the context manager protocol` or similar.

**Code with bug:**
```python
# Line 1099 (in _check_ohlcv_health)
async with self.database.session() as session:
    ohlcv_repo = OHLCVBarRepository(session)

# Line 1271 (in _monitor_whale_positions)
async with self.database.session() as session:
    monitor = WhalePositionMonitor(session)

# Line 1311 (in _update_trader_profiles)
async with self.database.session() as session:
    profiler = TraderProfiler(session)

# Line 1331 (in _collect_whale_snapshots)  
async with self.database.session() as session:
    data_client = DataClient()

# Line 1358 (in _save_trader_performance_history)
async with self.database.session() as session:
    ranker = PerformanceRanker(session)
```

**Fix:** Use regular `with` statement since database sessions are synchronous:
```python
# Option A: Use sync context manager
with self.database.session() as session:
    # ... sync code ...

# Option B: If truly async is needed, wrap in asyncio.to_thread:
def _do_whale_monitoring(self) -> dict:
    with self.database.session() as session:
        monitor = WhalePositionMonitor(session)
        return monitor.monitor_all_whales(...)

result = await asyncio.to_thread(self._do_whale_monitoring)
```

**Note:** The code pattern at lines 879-882 shows the correct usage:
```python
with self.database.session() as session:
    market_repo = MarketRepository(session)
```

**Verification:**
- Search for all `async with self.database.session()` patterns
- Replace with sync `with` or wrap in `asyncio.to_thread`
- Test whale monitoring, trader profiling, and OHLCV health check tasks

---

## P1 - High Priority

### Issue 2: No Test Coverage for Trading Orchestrator

**Location:** N/A  
**Problem:** TradingOrchestrator has no unit or integration tests. The only reference found was in `tests/load/README.md`. This is a 1400+ line file with complex async orchestration and zero direct test coverage.

**Fix:** Create `tests/unit/test_trading_loop.py` and `tests/integration/test_trading_orchestrator.py` with tests for:
- Initialization and startup sequence
- Scheduled task execution
- Error handling and recovery
- Graceful shutdown
- Event publishing
- Main loop iteration

---

### Issue 3: Type Annotation Error

**Location:** Line 186  
**Problem:** `Optional[any]` is not valid Python - should be `Optional[Any]` with `Any` imported from `typing`.

**Code with bug:**
```python
self.risk_dashboard: Optional[any] = None  # type: ignore[type-arg]
```

**Fix:**
```python
from typing import Any  # Add to imports at top

self.risk_dashboard: Optional[Any] = None
```

---

### Issue 4: Silent Failure in Agent Infrastructure Initialization

**Location:** Lines 360-369  
**Problem:** If agent infrastructure fails to initialize, it's logged but `outcome_store`, `outcome_tracker`, and `ic_service` are set to `None`. Downstream code may not handle `None` gracefully.

**Code with bug:**
```python
except Exception as e:
    logger.error(
        "agent_infrastructure_initialization_failed",
        error=str(e),
        hint="Agents 10 & 12 will not function correctly",
    )
    # Set to None so we don't try to use them
    self.outcome_store = None
    self.outcome_tracker = None
    self.ic_service = None
```

**Fix:** Add explicit checks wherever these are used:
```python
# Before using outcome_tracker
if self.outcome_tracker:
    self.outcome_tracker.track_outcome(...)
else:
    logger.warning("outcome_tracker_not_available", reason="initialization_failed")
```

Or consider making the error fatal if agents 10 & 12 are critical:
```python
except Exception as e:
    logger.error(...)
    raise RuntimeError(f"Agent infrastructure required but failed: {e}") from e
```

---

## P2 - Medium Priority

### Issue 5: Error Loop Risk in Main Loop

**Location:** Lines 625-637  
**Problem:** If `_trading_cycle()` consistently throws exceptions, the loop will run forever logging errors and sleeping. There's no circuit breaker or error threshold.

**Code with bug:**
```python
except Exception as e:
    logger.error(
        "trading_loop_error",
        error=str(e),
        exc_info=True,
    )
    await self.event_bus.publish(...)
    # Continue running despite errors
    await asyncio.sleep(self.loop_interval)
```

**Fix:** Add error counting and circuit breaker:
```python
consecutive_errors = 0
MAX_CONSECUTIVE_ERRORS = 10

# In the except block:
except Exception as e:
    consecutive_errors += 1
    logger.error(
        "trading_loop_error",
        error=str(e),
        consecutive_errors=consecutive_errors,
        exc_info=True,
    )
    
    if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
        logger.critical(
            "trading_loop_circuit_breaker_triggered",
            consecutive_errors=consecutive_errors,
        )
        self.running = False
        break
    
    await asyncio.sleep(self.loop_interval)

# Reset on success (in try block after successful cycle):
consecutive_errors = 0
```

---

### Issue 6: Inconsistent Exception Handling Pattern

**Location:** Throughout file (20+ locations)  
**Problem:** Many exceptions are caught, logged as warning, and execution continues. Some should be critical failures that stop the system.

**Examples of potentially critical failures being swallowed:**
- Line 379-380: `account_initialization_failed` - logged as warning
- Line 400-401: `autonomous_system_startup_failed` - logged as warning  
- Line 440-441: `database_initialization_failed` - logged as warning

**Fix:** Categorize exceptions:
1. **Fatal** - should stop the system: database init, account init
2. **Degraded** - continue with reduced functionality: autonomous system, risk dashboard
3. **Recoverable** - retry or continue: market discovery, individual task failures

Add severity classification:
```python
except DatabaseInitializationError as e:
    logger.critical("database_initialization_failed", error=str(e))
    raise  # Fatal - cannot continue

except AutonomousSystemError as e:
    logger.warning("autonomous_system_startup_failed", error=str(e))
    # Degraded - continue without autonomous system
```

---

### Issue 7: Double Database Session in OHLCV Health Check

**Location:** Lines 1099-1139  
**Problem:** Opens two database sessions when one would suffice.

**Code with bug:**
```python
async with self.database.session() as session:  # First session
    ohlcv_repo = OHLCVBarRepository(session)
    
    with self.database.session() as market_session:  # Second session
        market_repo = MarketRepository(market_session)
```

**Fix:** Use single session:
```python
with self.database.session() as session:
    ohlcv_repo = OHLCVBarRepository(session)
    market_repo = MarketRepository(session)
    # Use same session for both
```

---

## P3 - Low Priority

### Issue 8: Hardcoded Values

**Location:** Multiple lines  
**Problem:** Several values are hardcoded that should be configurable.

**Examples:**
- Line 320: `min_samples=80` - hardcoded IC calculator parameter
- Line 506-507: `interval_seconds=120` - hardcoded position valuation interval
- Line 514-515: `interval_seconds=300` - hardcoded reconciliation interval
- Line 529: `interval_seconds=30` - hardcoded drawdown check interval

**Fix:** Move to Settings:
```python
self.scheduler.add_periodic_task(
    task_id="position_valuation",
    func=self._position_valuation_task,
    interval_seconds=self.settings.position_valuation_interval_seconds,  # From config
)
```

---

### Issue 9: TODO Comment in Production Code

**Location:** Lines 350-356  
**Problem:** TODO comment indicates incomplete implementation for IC scheduling.

**Code:**
```python
# Schedule daily IC computation (Agent 12)
# Note: Will need to add daily scheduling support to TaskScheduler
# For now, IC can be triggered manually or via periodic task
logger.info(
    "ic_computation_service_ready",
    note="Run manually: await ic_service.compute_all_strategy_ic()",
    scheduled="TODO: Add to daily scheduler",
)
```

**Fix:** Either implement the daily scheduling or remove the misleading TODO log message.

---

## Test Commands

```bash
# No existing tests - need to create them first
# After creating tests:
pytest tests/unit/test_trading_loop.py -v
pytest tests/integration/test_trading_orchestrator.py -v
```

---

## Checklist

- [ ] P0-1: Fix all `async with self.database.session()` to sync `with`
- [ ] P1-2: Create test suite for TradingOrchestrator
- [ ] P1-3: Fix type annotation `Optional[any]` → `Optional[Any]`
- [ ] P1-4: Add null checks for agent infrastructure components
- [ ] P2-5: Add circuit breaker for consecutive errors
- [ ] P2-6: Categorize exceptions by severity
- [ ] P2-7: Fix double database session in OHLCV health check
- [ ] P3-8: Move hardcoded values to config
- [ ] P3-9: Resolve or remove TODO comment
- [ ] Verify all async/sync patterns are correct
- [ ] Verify all tests pass after fixes
