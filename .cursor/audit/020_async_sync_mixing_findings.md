# Audit Findings: Async/Sync Mixing Issues (Cross-Component)

**Category:** Cross-Component Integration
**Severity:** P0 CRITICAL
**Date:** 2026-02-02

---

## Executive Summary

Multiple files across the codebase incorrectly use `async with` on synchronous context managers, or call non-existent database methods. These will cause `TypeError` or `AttributeError` crashes at runtime.

**Total Issues Found:** 17+ instances across 6+ files

---

## Issue 1: `async with self.database.session()` in Trading Loop

**File:** `src/polytrader/orchestration/trading_loop.py`
**Severity:** P0 - Will crash at runtime
**Count:** 5 instances

### Problem

`Database.session()` returns a synchronous context manager (`Generator[Session, None, None]`), but the code uses `async with` which requires an async context manager.

### Locations

| Line | Method | Code |
|------|--------|------|
| 1099 | `_check_ohlcv_health` | `async with self.database.session() as session:` |
| 1271 | `_monitor_whale_positions` | `async with self.database.session() as session:` |
| 1311 | `_update_trader_profiles` | `async with self.database.session() as session:` |
| 1331 | `_collect_whale_snapshots` | `async with self.database.session() as session:` |
| 1358 | `_save_trader_performance_history` | `async with self.database.session() as session:` |

### Error at Runtime

```
TypeError: 'contextmanager' object does not support the asynchronous context manager protocol
```

### Recommended Fix

**Option A:** Use sync context manager (if operations are sync)
```python
# Before (WRONG)
async with self.database.session() as session:
    result = await some_async_operation(session)

# After (if operations can be sync)
with self.database.session() as session:
    result = some_sync_operation(session)
```

**Option B:** Use async session (if operations need async)
```python
# Before (WRONG)
async with self.database.session() as session:
    result = await session.execute(query)

# After (for async operations)
async with self.database.async_session() as session:
    result = await session.execute(query)
```

### Verification

```bash
# Search for all instances
grep -rn "async with.*\.session()" src/polytrader/orchestration/
```

---

## Issue 2: Non-existent `database.get_session()` Method

**Files:** `api/routes/trader_detection.py`, `scripts/agents/run_trader_detector.py`
**Severity:** P0 - Will crash at runtime
**Count:** 7 instances

### Problem

Code calls `database.get_session()` but this method does not exist on the `Database` class. The correct methods are:
- `database.session()` - sync context manager
- `database.async_session()` - async context manager

### Locations in `api/routes/trader_detection.py`

| Line | Code |
|------|------|
| 154 | `async with database.get_session() as session:` |
| 219 | `async with database.get_session() as session:` |
| 298 | `async with database.get_session() as session:` |
| 356 | `async with database.get_session() as session:` |
| 417 | `async with database.get_session() as session:` |

### Locations in `scripts/agents/run_trader_detector.py`

| Line | Code |
|------|------|
| 88 | `async with database.get_session() as session:` |
| 157 | `async with database.get_session() as session:` |

### Error at Runtime

```
AttributeError: 'Database' object has no attribute 'get_session'
```

### Recommended Fix

```python
# Before (WRONG)
async with database.get_session() as session:
    await session.execute(query)

# After (CORRECT)
async with database.async_session() as session:
    await session.execute(query)
```

### Verification

```bash
# Search for all instances
grep -rn "\.get_session()" src/ scripts/
```

---

## Issue 3: `async with db.session()` with Async Operations

**Files:** Multiple scripts and examples
**Severity:** P0 - Will crash at runtime
**Count:** 5+ instances

### Problem

Using `async with db.session()` (sync) when the code inside uses `await session.execute()` (async).

### Locations

| File | Line | Code |
|------|------|------|
| `api/routes/cross_platform.py` | 88 | `async with db.session() as session:` |
| `scripts/analysis/integrate_factor_validation.py` | 35 | `async with db.session() as session:` |
| `scripts/analysis/integrate_factor_validation.py` | 88 | `async with db.session() as session:` |
| `scripts/analysis/integrate_factor_validation.py` | 142 | `async with db.session() as session:` |
| `examples/view_sample_data.py` | 20 | `async with db.session() as session:` |
| `scripts/analysis/integrate_factor_analysis.py` | 61 | `async with db.session() as session:` |

### Error at Runtime

```
TypeError: 'contextmanager' object does not support the asynchronous context manager protocol
```

### Recommended Fix

```python
# Before (WRONG)
async with db.session() as session:
    result = await session.execute(query)

# After (CORRECT)
async with db.async_session() as session:
    result = await session.execute(query)
```

---

## Issue 4: Awaiting Potentially Sync Methods

**File:** `src/polytrader/orchestration/trading_loop.py`
**Severity:** P1 - May crash depending on implementation
**Count:** 4+ instances

### Problem

Methods are awaited but may be synchronous, or receive sync sessions when they expect async sessions.

### Locations

| Line | Code | Risk |
|------|------|------|
| 1273 | `changes = await monitor.monitor_all_whales(...)` | Sync session passed |
| 1313 | `updated_count = await profiler.update_all_trader_profiles(...)` | Sync session passed |
| 1336 | `stats = await monitor.save_historical_snapshots(...)` | Sync session passed |
| 1362 | `rankings = await ranker.calculate_all_rankings(...)` | Sync session passed |

### Error at Runtime (if sync)

```
TypeError: object <method> can't be used in 'await' expression
```

### Recommended Fix

Verify method signatures and:
1. If methods are sync, wrap with `asyncio.to_thread()`
2. If methods are async, ensure they receive async sessions

```python
# If sync method
result = await asyncio.to_thread(sync_method, args)

# If async method needing async session
async with self.database.async_session() as session:
    result = await async_method(session, args)
```

---

## Issue 5: Mixed Patterns in Same File

**File:** `src/polytrader/orchestration/trading_loop.py`
**Severity:** P2 - Indicates confusion about patterns

### Example (lines 1099-1114)

```python
async with self.database.session() as session:  # WRONG: async with sync session
    # ... code ...
    with self.database.session() as market_session:  # CORRECT: sync with sync session
        # ... code ...
```

The inner `with` is correct while the outer `async with` is wrong, indicating inconsistent understanding.

---

## Checklist for Fix Agent

- [ ] Fix 5 instances in `orchestration/trading_loop.py` (lines 1099, 1271, 1311, 1331, 1358)
- [ ] Fix 5 instances in `api/routes/trader_detection.py` (lines 154, 219, 298, 356, 417)
- [ ] Fix 2 instances in `scripts/agents/run_trader_detector.py` (lines 88, 157)
- [ ] Fix 1 instance in `api/routes/cross_platform.py` (line 88)
- [ ] Fix 3 instances in `scripts/analysis/integrate_factor_validation.py` (lines 35, 88, 142)
- [ ] Fix 1 instance in `examples/view_sample_data.py` (line 20)
- [ ] Fix 1 instance in `scripts/analysis/integrate_factor_analysis.py` (line 61)
- [ ] Verify method signatures for awaited calls in trading_loop.py
- [ ] Run tests to verify fixes

---

## Verification Commands

```bash
# Find all async with session patterns
grep -rn "async with.*\.session()" src/ scripts/ examples/

# Find all get_session calls
grep -rn "\.get_session()" src/ scripts/

# Run tests
pytest tests/ -v -k "session or database"
```
