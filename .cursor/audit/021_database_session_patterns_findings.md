# Audit Findings: Database Session Handling Patterns (Cross-Component)

**Category:** Cross-Component Integration
**Severity:** P1 HIGH
**Date:** 2026-02-02

---

## Executive Summary

Database session handling across the codebase shows inconsistent patterns, including anti-patterns that can cause connection leaks, stale data, and transaction issues.

---

## Issue 1: Session Storage as Instance Variable (Anti-Pattern)

**File:** `src/polytrader/agents/agent_01/database_recorder.py`
**Severity:** P1 - Connection leaks, stale data
**Lines:** 33-39, 81, 132, 250, 273

### Problem

The `DatabaseRecorder` class stores a database session as an instance variable and reuses it across method calls. This violates SQLAlchemy best practices.

### Code with Bug

```python
class DatabaseRecorder:
    def __init__(self, database: Optional[Database] = None):
        self.database = database or get_database()
        self._session = None  # ANTI-PATTERN: storing session
    
    def _get_session(self):
        """Get database session."""
        if self._session is None:
            self._session = self.database.get_session()  # WRONG: get_session doesn't exist
        return self._session  # ANTI-PATTERN: reusing session
    
    def save_backtest_result(self, ...):
        session = self._get_session()  # ANTI-PATTERN: reusing stored session
        repo = BacktestResultRepository(session)
        # ... operations without proper commit/close
```

### Problems

1. `database.get_session()` doesn't exist (will raise `AttributeError`)
2. Session stored as instance variable (memory leak risk)
3. Session never properly closed per operation
4. Potential stale data if session is reused across requests
5. Transaction boundaries unclear

### Recommended Fix

```python
class DatabaseRecorder:
    def __init__(self, database: Optional[Database] = None):
        self.database = database or get_database()
        # Remove self._session - don't store sessions
    
    def save_backtest_result(self, ...):
        # Use context manager for proper lifecycle
        with self.database.session() as session:
            repo = BacktestResultRepository(session)
            result = repo.save_result(...)
            session.commit()
            return result
    
    def query_recent_results(self, ...):
        with self.database.session() as session:
            repo = BacktestResultRepository(session)
            return repo.get_by_agent(...)
    
    # Remove close() method - not needed with context managers
```

### Why Context Managers Are Better

1. **Automatic cleanup:** Session is closed when block exits
2. **Transaction safety:** Rollback on exception
3. **No stale data:** Fresh session for each operation
4. **No memory leaks:** No long-lived session objects

---

## Issue 2: Inconsistent Session Access Patterns

**Severity:** P2 - Code maintainability, potential bugs
**Files:** Multiple across codebase

### Patterns Found

| Pattern | Files Using | Status |
|---------|-------------|--------|
| `self.database.session()` | Most class-based code | CORRECT |
| `get_database().session()` | API routes, standalone functions | CORRECT |
| `database.session()` (local var) | Some scripts | CORRECT |
| `database.get_session()` | trader_detection.py, database_recorder.py | WRONG |
| `db.async_session()` | Some async routes | CORRECT |

### Recommendation

Standardize on:
- **Class methods:** `self.database.session()` or `self.database.async_session()`
- **Standalone functions:** `get_database().session()` or `get_database().async_session()`
- **Never:** `database.get_session()` (doesn't exist)

---

## Issue 3: Missing Session in Async Routes

**File:** `src/polytrader/api/routes/cross_platform.py`
**Severity:** P1 - Will crash
**Line:** 88

### Problem

The `get_session()` dependency incorrectly uses sync session with `async with`.

### Code with Bug

```python
async def get_session() -> AsyncSession:
    """Get database session."""
    db = get_database()
    async with db.session() as session:  # WRONG: session() is sync
        yield session
```

### Recommended Fix

```python
async def get_session() -> AsyncSession:
    """Get database session."""
    db = get_database()
    async with db.async_session() as session:  # CORRECT: use async_session()
        yield session
```

---

## Issue 4: Correct Patterns (For Reference)

### Pattern A: Sync Context Manager (Most Common)

```python
# CORRECT - Used in most repository code
def get_market(self, market_id: str) -> Optional[Market]:
    with self.database.session() as session:
        repo = MarketRepository(session)
        return repo.get_by_id(market_id)
```

**Files using correctly:**
- `src/polytrader/api/services/account_service.py`
- `src/polytrader/signals/polymarket/signal_engine.py`
- `src/polytrader/risk/polymarket/risk_manager.py`
- Most repository code

### Pattern B: Async Context Manager

```python
# CORRECT - For async routes/operations
async def get_markets():
    async with database.async_session() as session:
        result = await session.execute(query)
        return result.scalars().all()
```

**Files using correctly:**
- `src/polytrader/signals/polymarket/trade_planner.py` (line 1559)
- `src/polytrader/core/database_circuit_breaker.py` (line 258)

### Pattern C: Async Thread Wrapper

```python
# CORRECT - Running sync session in async context
async def _check_database_health(self) -> bool:
    def _check():
        with self.database.session() as session:
            session.execute(text("SELECT 1"))
        return True
    return await asyncio.to_thread(_check)
```

**File using correctly:**
- `src/polytrader/orchestration/lifecycle.py` (line 199)

---

## Database Class Reference

**File:** `src/polytrader/data/storage/database.py`

### Available Methods

| Method | Type | Usage |
|--------|------|-------|
| `session()` | Sync context manager | `with db.session() as session:` |
| `async_session()` | Async context manager | `async with db.async_session() as session:` |

### Methods That DON'T Exist

| Method | Status |
|--------|--------|
| `get_session()` | DOES NOT EXIST |
| `get_async_session()` | DOES NOT EXIST |

---

## Checklist for Fix Agent

- [ ] Refactor `database_recorder.py` to use context managers (lines 33-39, 81, 132, 250, 273, 278-282)
- [ ] Replace `database.get_session()` with `database.async_session()` in `trader_detection.py`
- [ ] Replace `database.get_session()` with `database.async_session()` in `run_trader_detector.py`
- [ ] Fix `cross_platform.py` line 88 to use `async_session()`
- [ ] Review all files for session pattern consistency
- [ ] Add linter rule to detect `get_session()` calls

---

## Verification Commands

```bash
# Find all session patterns
grep -rn "\.session()" src/polytrader/ | head -50
grep -rn "\.async_session()" src/polytrader/
grep -rn "\.get_session()" src/polytrader/

# Find stored sessions (anti-pattern)
grep -rn "self\._session" src/polytrader/

# Run database tests
pytest tests/ -v -k "database or session"
```
