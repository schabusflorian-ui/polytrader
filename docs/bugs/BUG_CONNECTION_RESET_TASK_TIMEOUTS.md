# BUG: Connection Reset from Task Timeouts & Long Transactions

**Severity:** P0 - CRITICAL
**Impact:** Trading interruptions, connection pool exhaustion, "unexpected EOF on client connection"
**Date:** 2026-02-24

---

## Summary

Railway logs show frequent **"Connection reset by peer"** errors caused by:
1. **Task timeouts** killing processes mid-transaction
2. **Long-running transactions** holding database connections
3. **Missing table from failed migration** (kelly_bet_sizing_history)

### Evidence from Logs

```
LOG: unexpected EOF on client connection with an open transaction
Task signal_generation exceeded 45s timeout
Task market_discovery exceeded 600s timeout (10 minutes!)
```

**Root Cause:** Tasks start transactions → run for minutes → timeout kills process → connection reset while transaction still open

---

## Issue #1: Task Timeouts Too Aggressive ⚠️

### Current Configuration

**File:** [src/polytrader/orchestration/trading_loop.py](../../src/polytrader/orchestration/trading_loop.py#L656-L668)

```python
# market_discovery task
self.scheduler.add_periodic_task(
    task_id="market_discovery",
    func=self.market_tasks.discover_markets_task,
    interval_seconds=self.settings.market_discovery_interval_minutes * 60,
    timeout_seconds=self.settings.market_discovery_timeout_seconds,  # ← 600s (10 min)
)

# signal_generation task
self.scheduler.add_periodic_task(
    task_id="signal_generation",
    func=self._generate_signals_task,
    interval_seconds=self.settings.signal_generation_interval_minutes * 60,
    timeout_seconds=45,  # ← HARD-CODED 45 seconds!
)
```

### Problems

1. **signal_generation: 45s is too short**
   - Needs to: Load strategies, calculate factors, query orderbook, generate signals
   - Realistic time: 60-120s for complex strategies
   - **Current: Gets killed at 45s** → connection reset

2. **market_discovery: 600s might be too short on cold start**
   - First run loads entire market cache (100K+ markets)
   - Gamma API pagination can be slow
   - **Current: Gets killed at 10min** → connection reset

### Impact

When timeout fires:
1. `asyncio.wait_for()` cancels the task
2. Task is mid-database operation
3. Database connection is abandoned
4. **PostgreSQL logs: "unexpected EOF with open transaction"**
5. Connection pool polluted with dead connections

---

## Issue #2: Long-Running Transactions 🔴

### Pattern Found

**File:** [src/polytrader/data/ingestion/market_discovery.py](../../src/polytrader/data/ingestion/market_discovery.py#L90-L140)

```python
# GOOD PATTERN - Short transaction
def _load_market_cache_keyset(self, status: str):
    market_ids = set()
    market_slugs = set()

    with self.database.session() as session:  # ← Transaction opens
        batch_size = 5000
        last_id = ""

        while True:  # ← Loop loads ALL markets
            result = session.execute(
                text("""SELECT id, slug FROM markets WHERE ..."""),
                {"status": status, "limit": batch_size, "last_id": last_id}
            )
            rows = result.fetchall()
            # Process rows...
            if len(rows) < batch_size:
                break
    # ← Transaction releases here (good!)

    return market_ids, market_slugs
```

This pattern is **GOOD** - transaction is released quickly even though the loop runs multiple queries.

**But need to check signal_generation for bad patterns:**

```python
# BAD PATTERN (hypothetical - need to verify)
async def generate_signals_task():
    with db.session() as session:  # ← Transaction opens
        markets = get_all_markets(session)  # Query 1

        for market in markets:  # ← Loop over 1000s of markets
            orderbook = get_orderbook(market.id, session)  # Query per market
            factors = calculate_factors(market.id, session)  # Query per market
            signal = generate_signal(market, orderbook, factors)  # CPU work
            save_signal(signal, session)  # Write per market

        session.commit()  # ← Only commits at END (45+ seconds later)
    # Transaction held for 45+ seconds!
```

If signal_generation follows this pattern, it explains:
- 45s timeout being hit
- Connection resets when task is killed
- "Open transaction" errors

---

## Issue #3: Missing Table from Failed Migration ❌

### The Problem

**Migration 066 was marked as applied** on 2026-02-17:

```sql
SELECT filename, applied_at, status FROM _migrations WHERE filename LIKE '%066%';
```

Result:
```
066_add_kelly_bet_sizing_history.sql | 2026-02-17 08:39:15.368684 | applied
```

**But the table doesn't exist:**

```sql
SELECT table_name FROM information_schema.tables
WHERE table_name = 'kelly_bet_sizing_history';
```

Result: **0 rows** ❌

### Why This Happened

**File:** [migrations/066_add_kelly_bet_sizing_history.sql](../../migrations/066_add_kelly_bet_sizing_history.sql#L5)

```sql
-- Create table if it doesn't exist
CREATE TABLE IF NOT EXISTS kelly_bet_sizing_history (
    id SERIAL PRIMARY KEY,
    ...
);
```

Possible causes:
1. **Migration ran but was rolled back** (transaction issue)
2. **Table was created then dropped** by a later migration or manual operation
3. **CREATE TABLE IF NOT EXISTS failed silently** (permissions issue)
4. **Migration script error** but marked as applied anyway

### Impact

If any code tries to INSERT into kelly_bet_sizing_history:
- **IntegrityError** or **Table does not exist error**
- Causes strategy execution to fail
- May contribute to timeout issues if retry loops occur

---

## Recommended Fixes

### Fix #1: Increase Task Timeouts ✅

**File:** [src/polytrader/orchestration/trading_loop.py](../../src/polytrader/orchestration/trading_loop.py#L664-L668)

```python
# BEFORE
self.scheduler.add_periodic_task(
    task_id="signal_generation",
    func=self._generate_signals_task,
    interval_seconds=self.settings.signal_generation_interval_minutes * 60,
    timeout_seconds=45,  # ← Too aggressive
)

# AFTER
self.scheduler.add_periodic_task(
    task_id="signal_generation",
    func=self._generate_signals_task,
    interval_seconds=self.settings.signal_generation_interval_minutes * 60,
    timeout_seconds=self.settings.signal_generation_timeout_seconds or 120,  # ← 2 minutes
)
```

**Add to config:**

**File:** [src/polytrader/core/config.py](../../src/polytrader/core/config.py)

```python
class Settings(BaseSettings):
    # ... existing settings ...

    # Task timeouts
    market_discovery_timeout_seconds: int = Field(
        default=1200,  # 20 minutes (was 600)
        description="Timeout for market discovery task (seconds)"
    )
    signal_generation_timeout_seconds: int = Field(
        default=120,  # 2 minutes (was hard-coded 45s)
        description="Timeout for signal generation task (seconds)"
    )
```

### Fix #2: Verify Transaction Patterns in Signal Generation ✅

**Need to audit:** [src/polytrader/orchestration/hot_paths/signal_pipeline.py](../../src/polytrader/orchestration/hot_paths/signal_pipeline.py)

**Check for this anti-pattern:**

```python
# BAD - holds transaction for entire loop
async def generate_signals():
    with db.session() as session:
        for market in markets:  # 1000s of iterations
            # Complex logic here
            pass
        session.commit()  # Only at end

# GOOD - commit frequently
async def generate_signals():
    for market in markets:
        with db.session() as session:  # New transaction per market
            # Process market
            session.commit()  # Commit immediately
```

**If using bulk operations:**

```python
# GOOD - batch commits
async def generate_signals():
    with db.session() as session:
        batch = []
        for market in markets:
            signal = generate_signal(market)
            batch.append(signal)

            if len(batch) >= 100:  # Commit every 100
                session.bulk_insert_mappings(Signal, batch)
                session.commit()
                batch = []

        # Final batch
        if batch:
            session.bulk_insert_mappings(Signal, batch)
            session.commit()
```

### Fix #3: Recreate Missing Kelly Table ✅

Run migration manually to ensure table is created:

```bash
echo "
-- Recreate kelly_bet_sizing_history table
DROP TABLE IF EXISTS kelly_bet_sizing_history CASCADE;

CREATE TABLE kelly_bet_sizing_history (
    id SERIAL PRIMARY KEY,
    bet_id VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    timestamp TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),

    -- Inputs
    raw_probability NUMERIC(5, 4) NOT NULL,
    calibrated_probability NUMERIC(5, 4) NOT NULL,
    uncertainty NUMERIC(5, 4) NOT NULL,
    strategy_confidence NUMERIC(3, 2) NOT NULL,
    entry_price NUMERIC(20, 8) NOT NULL,
    account_equity NUMERIC(20, 8) NOT NULL,

    -- Outputs
    kelly_fraction_full NUMERIC(5, 4) NOT NULL,
    kelly_fraction_scaled NUMERIC(5, 4) NOT NULL,
    kelly_fraction_final NUMERIC(5, 4) NOT NULL,
    recommended_size NUMERIC(20, 8) NOT NULL,

    -- Additional data
    calculation_method VARCHAR(50) NOT NULL,
    risk_metrics JSONB,
    warnings JSONB,
    calibration_method VARCHAR(50)
);

CREATE INDEX idx_kelly_history_market_id ON kelly_bet_sizing_history(market_id);
CREATE INDEX idx_kelly_history_bet_id ON kelly_bet_sizing_history(bet_id);
CREATE INDEX idx_kelly_history_timestamp ON kelly_bet_sizing_history(timestamp DESC);
" | railway connect Postgres
```

### Fix #4: Add Connection Pool Health Monitoring ✅

**File:** [src/polytrader/data/storage/database.py](../../src/polytrader/data/storage/database.py)

Add periodic pool health check:

```python
def check_pool_health(self) -> dict:
    """Check connection pool health and detect stale connections."""
    pool_status = self.get_pool_status()

    # Detect issues
    issues = []
    if pool_status["sync_active"] > pool_status["sync_size"] * 0.9:
        issues.append("sync_pool_nearly_exhausted")
    if pool_status["async_active"] > pool_status["async_size"] * 0.9:
        issues.append("async_pool_nearly_exhausted")

    return {
        "healthy": len(issues) == 0,
        "issues": issues,
        "pool_status": pool_status
    }
```

Call this from scheduler every 60 seconds:

```python
self.scheduler.add_periodic_task(
    task_id="pool_health_check",
    func=self._check_pool_health,
    interval_seconds=60,
    timeout_seconds=5,
)
```

---

## Deployment Plan

### Step 1: Recreate Missing Table (Immediate)

```bash
railway connect Postgres < migrations/066_add_kelly_bet_sizing_history.sql
```

Verify:
```bash
echo "SELECT table_name FROM information_schema.tables WHERE table_name = 'kelly_bet_sizing_history';" | railway connect Postgres
```

Expected: 1 row

### Step 2: Update Timeout Configuration

1. Edit [src/polytrader/core/config.py](../../src/polytrader/core/config.py)
2. Add `signal_generation_timeout_seconds` setting
3. Update `market_discovery_timeout_seconds` default to 1200

### Step 3: Fix Hard-coded Timeout in Trading Loop

1. Edit [src/polytrader/orchestration/trading_loop.py](../../src/polytrader/orchestration/trading_loop.py#L667)
2. Replace `timeout_seconds=45` with `timeout_seconds=self.settings.signal_generation_timeout_seconds`

### Step 4: Audit Signal Generation Transactions

1. Review [signal_pipeline.py](../../src/polytrader/orchestration/hot_paths/signal_pipeline.py)
2. Check for long-running `with session()` blocks
3. Refactor to commit frequently if found

### Step 5: Deploy and Monitor

```bash
git add src/polytrader/core/config.py
git add src/polytrader/orchestration/trading_loop.py
git commit -m "fix(critical): increase task timeouts to prevent connection resets

- signal_generation: 45s → 120s
- market_discovery: 600s → 1200s
- Make timeouts configurable via settings
- Prevents 'unexpected EOF on client connection' errors

See: docs/bugs/BUG_CONNECTION_RESET_TASK_TIMEOUTS.md"

git push origin main
```

Monitor Railway logs for:
- ✅ No more "Task exceeded timeout" errors
- ✅ No more "unexpected EOF on client connection"
- ✅ Reduced connection pool churn

---

## Verification Checklist

- [ ] kelly_bet_sizing_history table exists in Postgres
- [ ] signal_generation timeout increased to 120s
- [ ] market_discovery timeout increased to 1200s
- [ ] No task timeout errors in logs for 24 hours
- [ ] No connection reset errors in logs for 24 hours
- [ ] Pool health check shows <80% utilization
- [ ] Signal generation completes successfully

---

## Related Issues

- Connection pool recycling: FIXED separately
- market_flow_metrics duplication: FIXED separately
- This fixes the "unexpected EOF" errors

---

## Long-term Improvements

1. **Add transaction duration monitoring**
   - Log transactions taking >5 seconds
   - Alert on transactions >30 seconds

2. **Implement connection timeout middleware**
   - Auto-kill connections idle >60 seconds
   - Prevent transaction leaks

3. **Add circuit breaker for long tasks**
   - If task consistently times out, disable it
   - Alert operators instead of crashing loop

4. **Batch signal generation better**
   - Process markets in chunks of 100
   - Commit after each chunk
   - Prevents holding transaction for all markets
