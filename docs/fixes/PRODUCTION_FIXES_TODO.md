# Production Fixes TODO List
## Real Issues That Need Fixing (Post-Audit Review)

**Last Updated**: 2026-02-10
**Status**: 6 critical bugs confirmed, 8 important improvements needed

---

## 🔴 CRITICAL (Must Fix Before ANY Production Deployment)

### 1. Enhanced Validation Fails Silently ✗
**File**: `src/polytrader/execution/polymarket/execution_service.py:843-857`
**Estimated Time**: 30 minutes
**Complexity**: Easy

**Current Code**:
```python
except Exception as e:
    logger.warning("enhanced_validation_failed_using_basic", ...)
    return RiskValidationResult(
        approved=True,  # ← APPROVES ON FAILURE!
    )
```

**Fix**:
```python
except Exception as e:
    logger.error("enhanced_validation_failed_blocking_order", ...)
    return RiskValidationResult(
        approved=False,  # ← BLOCK ON FAILURE
        reason=f"Enhanced validation failed: {e}",
        severity="critical",
    )
```

**Test Plan**:
- Modify test to trigger validation exception
- Verify order is rejected (not approved)
- Verify error logged as ERROR (not WARNING)

---

### 2. Emergency Halt Not Persistent ✗
**File**: `src/polytrader/risk/polymarket/max_drawdown_protector.py:79`
**Estimated Time**: 4 hours
**Complexity**: Medium

**Current Code**:
```python
self._emergency_halt = False  # In-memory only
```

**Fix Required**:
1. Create database table `emergency_halts`
   ```sql
   CREATE TABLE emergency_halts (
       id SERIAL PRIMARY KEY,
       halt_active BOOLEAN NOT NULL DEFAULT TRUE,
       reason TEXT NOT NULL,
       triggered_at TIMESTAMP NOT NULL,
       cleared_at TIMESTAMP,
       cleared_by TEXT
   );
   ```

2. Check database before every trade:
   ```python
   def is_halted(self) -> bool:
       with self.database.session() as session:
           active_halt = session.execute(
               "SELECT * FROM emergency_halts WHERE halt_active = TRUE"
           ).first()
           return active_halt is not None
   ```

3. Persist halt to database:
   ```python
   def trigger_halt(self, reason: str):
       with self.database.session() as session:
           session.execute(
               """INSERT INTO emergency_halts (reason, triggered_at)
                  VALUES (:reason, NOW())""",
               {"reason": reason}
           )
           session.commit()
   ```

**Test Plan**:
- Trigger emergency halt
- Restart service
- Verify halt persists
- Verify trading blocked
- Test manual halt clearance

---

### 3. Division by Zero in Kelly Engine ✗
**File**: `src/polytrader/risk/polymarket/kelly/engine.py:579`
**Estimated Time**: 1 hour
**Complexity**: Easy

**Current Code**:
```python
# Line 579: No zero-check!
position_size = Decimal(str(final_fraction)) * account_equity / effective_entry_price
```

**Fix**:
```python
# Add guard before line 579
if effective_entry_price <= 0 or effective_entry_price < Decimal("0.01"):
    logger.error(
        "invalid_entry_price_cannot_size_position",
        price=str(effective_entry_price),
        market_id=market.id,
    )
    return PositionSize(
        shares=Decimal("0"),
        position_value=Decimal("0"),
        reason="invalid_entry_price",
        warnings=["Entry price too low or zero"],
    )

position_size = Decimal(str(final_fraction)) * account_equity / effective_entry_price
```

**Also check line 1050**:
```python
# Before: win_payoff = (1.0 - price) / price
if price <= 0 or price >= 1:
    logger.warning("invalid_price_for_prediction_market", price=price)
    return None  # Skip this market

win_payoff = (1.0 - price) / price
```

**Test Plan**:
- Unit test with price = 0
- Unit test with price = 0.001 (very small)
- Verify PositionSize(shares=0) returned
- Verify error logged

---

### 4. Verify Transaction Boundaries (Non-Atomic Updates) ⚠️
**File**: `src/polytrader/execution/polymarket/execution_service.py:717-740`
**Estimated Time**: 3 hours
**Complexity**: Medium (requires code review + testing)

**Investigation Needed**:
1. Trace database session scope from trade creation to cash update
2. Verify if same session used or separate sessions
3. Check if commit happens between position and cash update

**If Bug Confirmed**:
```python
# Ensure single transaction for trade + position + cash
with self.database.session() as session:
    # Save trade
    trade_repo = TradeRepository(session)
    trade = trade_repo.create(trade)

    # Update position with SELECT FOR UPDATE
    position_repo = PositionRepository(session)
    position = position_repo.get(market_id, outcome_id, for_update=True)
    position_repo.update(position)

    # Update cash in SAME session
    account_service.update_cash_in_session(session, delta, ...)

    # All commit together
    session.commit()
```

**Test Plan**:
- Write integration test with 2 concurrent trades
- Inject failure between position and cash update
- Verify consistent state (both updated or both rolled back)

---

### 5. Verify Position Lock Scope ⚠️
**File**: `src/polytrader/execution/polymarket/execution_service.py:588,726`
**Estimated Time**: 2 hours
**Complexity**: Medium

**Investigation Needed**:
1. Verify position lock (SELECT FOR UPDATE) held across cash update
2. Check session scope
3. Test concurrent trade scenarios

**If Bug Confirmed**:
- Use SERIALIZABLE isolation level
- Keep same session for position + cash update
- Or use optimistic locking with version numbers

**Test Plan**:
- Write concurrency test: 2 trades updating same position
- Verify no race condition
- Verify final balances correct

---

### 6. Idempotency Store Persistence 🤔
**File**: `src/polytrader/core/idempotency.py`
**Estimated Time**: 4 hours
**Complexity**: Medium
**Decision Required**: Accept in-memory risk or implement database-backed store?

**Current**: In-memory cache with 1-hour TTL
**Risk**: Service restart loses idempotency, duplicate orders possible

**Option A: Accept Risk** (Recommended for now)
- Risk window is small (only orders in-flight during crash)
- Restarts should be rare in production
- Monitor for duplicates

**Option B: Database-Backed Store**
```python
class DatabaseIdempotencyStore:
    def set(self, key: str, value: Any, ttl: int):
        expires_at = datetime.utcnow() + timedelta(seconds=ttl)
        with db.session() as session:
            session.execute(
                """INSERT INTO idempotency_keys (key, value, expires_at)
                   VALUES (:key, :value, :expires_at)
                   ON CONFLICT (key) DO NOTHING""",
                {"key": key, "value": json.dumps(value), "expires_at": expires_at}
            )

    def get(self, key: str) -> Optional[Any]:
        with db.session() as session:
            result = session.execute(
                """SELECT value FROM idempotency_keys
                   WHERE key = :key AND expires_at > NOW()""",
                {"key": key}
            ).first()
            return json.loads(result[0]) if result else None
```

**Recommendation**: Start with Option A, implement Option B if duplicates detected.

---

## 🟠 HIGH PRIORITY (Should Fix Before Launch)

### 7. Schedule Alert Delivery Background Task ✗
**Estimated Time**: 2 hours
**Complexity**: Easy

**Fix**: Add to orchestration startup
```python
# In src/polytrader/orchestration/orchestrator.py or main.py

async def start_alert_delivery_loop():
    """Background task to deliver pending alerts."""
    alert_delivery = get_alert_delivery_service()

    while True:
        try:
            delivered = await alert_delivery.deliver_pending_alerts()
            logger.info("alerts_delivered", count=delivered)
            await asyncio.sleep(30)  # Check every 30 seconds
        except Exception as e:
            logger.error("alert_delivery_failed", error=str(e))
            await asyncio.sleep(60)  # Back off on error

# Add to background tasks
asyncio.create_task(start_alert_delivery_loop())
```

**Test Plan**:
- Create test alert
- Verify delivery loop picks it up
- Verify Slack/email notification sent
- Test error handling (network failure)

---

### 8. Schedule Position Reconciliation ✗
**Estimated Time**: 2 hours
**Complexity**: Easy

**Fix**: Add reconciliation cron/loop
```python
async def run_reconciliation_loop():
    """Background task for position reconciliation."""
    reconciliation_service = get_reconciliation_service()

    while True:
        try:
            result = await reconciliation_service.reconcile_positions()

            if not result.all_matched:
                logger.critical(
                    "position_mismatch_detected",
                    discrepancies=result.discrepancies
                )
                # Trigger kill switch or halt trading

            await asyncio.sleep(300)  # Every 5 minutes

        except Exception as e:
            logger.error("reconciliation_failed", error=str(e))
            await asyncio.sleep(300)

asyncio.create_task(run_reconciliation_loop())
```

**Test Plan**:
- Manually create position mismatch
- Verify reconciliation detects it
- Verify alert triggered
- Test kill switch activation

---

### 9. Add Rate Limiting to Missing Methods ✗
**File**: `src/polytrader/data/polymarket/clob_client.py`
**Estimated Time**: 1 hour
**Complexity**: Easy

**Current**: Only some methods have rate limiting

**Fix**: Add to all API methods
```python
async def get_price(self, market_id: str, outcome_id: str) -> Decimal:
    await self.rate_limiter.acquire()  # Add this line
    # ... rest of implementation

async def get_midpoint(self, market_id: str, outcome_id: str) -> Decimal:
    await self.rate_limiter.acquire()  # Add this line
    # ... rest of implementation
```

**Test Plan**:
- Call methods in tight loop
- Verify rate limiting applied
- Measure actual request rate
- Verify no API ban

---

### 10. Configure httpx Connection Pooling ✗
**File**: `src/polytrader/data/polymarket/clob_client.py:44`
**Estimated Time**: 30 minutes
**Complexity**: Easy

**Current**:
```python
self.client = httpx.AsyncClient(timeout=timeout)
```

**Fix**:
```python
limits = httpx.Limits(
    max_connections=100,        # Total connections
    max_keepalive_connections=20,  # Persistent connections
    keepalive_expiry=60.0       # Keep-alive duration
)
self.client = httpx.AsyncClient(
    timeout=timeout,
    limits=limits,
    http2=True  # Enable HTTP/2 if supported
)
```

**Test Plan**:
- Load test with 200 concurrent requests
- Verify connection pooling working
- Check for connection exhaustion
- Monitor memory usage

---

## 🟡 MEDIUM PRIORITY (Fix Within First Week)

### 11. Drawdown Protection Race Condition ✗
**File**: `src/polytrader/risk/polymarket/max_drawdown_protector.py:125-296`
**Estimated Time**: 3 hours
**Complexity**: Medium

**Issue**: Position closure happens one-by-one, if one hangs, others remain open

**Fix**:
```python
async def _close_all_positions(self) -> dict:
    positions = self._get_all_positions()

    results = {
        "total": len(positions),
        "closed": 0,
        "failed": [],
    }

    for position in positions:
        try:
            # Add per-position timeout
            async with asyncio.timeout(30):  # 30 second timeout
                await self._close_position(position)
                results["closed"] += 1
        except asyncio.TimeoutError:
            logger.error("position_closure_timeout", position_id=position.id)
            results["failed"].append(position.id)
        except Exception as e:
            logger.error("position_closure_failed", position_id=position.id, error=str(e))
            results["failed"].append(position.id)

    # Don't return success if any failed
    if results["failed"]:
        raise PositionClosureError(f"Failed to close {len(results['failed'])} positions")

    return results
```

---

### 12. Data Staleness for OHLCV/Orderbook ✗
**File**: `src/polytrader/monitoring/data_staleness_monitor.py`
**Estimated Time**: 2 hours
**Complexity**: Easy

**Add checks for**:
- OHLCV bar timestamps (per market)
- Orderbook snapshot timestamps (per market)
- Position update timestamps

**Block trading if price data > 5 minutes old**

---

### 13. Reduce Circuit Breaker Threshold ✗
**File**: `src/polytrader/data/polymarket/clob_client.py:53-60`
**Estimated Time**: 15 minutes
**Complexity**: Easy

**Change**:
```python
CircuitBreakerConfig(
    failure_threshold=3,  # Was 10, now 3
    timeout_seconds=30,   # Was 60, now 30
)
```

---

### 14. Mark API Keys as SecretStr ✗
**File**: `src/polytrader/core/config.py`
**Estimated Time**: 30 minutes
**Complexity**: Easy

**Fix**:
```python
from pydantic import SecretStr

broker_api_key: SecretStr = Field(...)
broker_api_secret: SecretStr = Field(...)
```

---

## 🔧 INFRASTRUCTURE/DEPLOYMENT

### 15. Set Up Automated Database Backups
**Platform**: Railway
**Estimated Time**: 2 hours

Add to `railway.toml`:
```toml
[[services]]
name = "backup"
source = "."

[services.deploy]
startCommand = "bash scripts/backup/scheduled_backup.sh daily"
restartPolicyType = "NEVER"
cronExpression = "0 2 * * *"  # 2 AM daily
```

---

### 16. Add Worker Health Checks
**Estimated Time**: 3 hours

For `paper-trading` and `data-collection` Railway services:
```python
# Write heartbeat file every 60 seconds
def write_heartbeat():
    with open("/tmp/worker_heartbeat.txt", "w") as f:
        f.write(datetime.utcnow().isoformat())

# Health check script
def check_worker_health():
    heartbeat_file = "/tmp/worker_heartbeat.txt"
    if not os.path.exists(heartbeat_file):
        return False

    mtime = os.path.getmtime(heartbeat_file)
    age = time.time() - mtime

    return age < 300  # Alert if > 5 minutes old
```

---

### 17. Document Railway Connection Limits
**Estimated Time**: 1 hour

Research and document:
- PostgreSQL connection limit for Railway tier
- Adjust database pool size accordingly
- Add /health/pool monitoring endpoint

---

### 18. Review Restart Policy
**File**: `railway.toml`
**Estimated Time**: 30 minutes

Review and potentially adjust:
```toml
restartPolicyType = "ON_FAILURE"
restartPolicyMaxRetries = 3  # Reduce from 10 to 3
```

---

## 📊 SUMMARY

| Priority | Count | Estimated Time | Status |
|----------|-------|----------------|--------|
| 🔴 Critical | 6 | 2-3 days | 0/6 complete |
| 🟠 High | 4 | 1 day | 0/4 complete |
| 🟡 Medium | 4 | 1 day | 0/4 complete |
| 🔧 Infrastructure | 4 | 1 day | 0/4 complete |
| **TOTAL** | **18** | **5-6 days** | **0/18 complete** |

---

## 🎯 RECOMMENDED EXECUTION ORDER

### Day 1-2: Critical Code Fixes
1. Enhanced validation fails silently (30 min)
2. Division by zero in Kelly (1 hour)
3. Emergency halt persistence (4 hours)
4. Verify transaction boundaries (3 hours)
5. Verify position lock scope (2 hours)

### Day 3: High Priority
6. Schedule alert delivery (2 hours)
7. Schedule reconciliation (2 hours)
8. Add rate limiting (1 hour)
9. Configure connection pooling (30 min)

### Day 4: Medium Priority + Infrastructure
10. Drawdown protection race (3 hours)
11. Data staleness for prices (2 hours)
12. Circuit breaker tuning (15 min)
13. API keys security (30 min)
14. Automated backups (2 hours)

### Day 5-6: Infrastructure + Testing
15. Worker health checks (3 hours)
16. Document connection limits (1 hour)
17. Review restart policy (30 min)
18. Integration testing (1 day)

---

## ✅ COMPLETION CHECKLIST

### Before Starting Production
- [ ] All 6 critical bugs fixed
- [ ] Transaction boundaries verified
- [ ] Integration tests passing
- [ ] Alert delivery confirmed working
- [ ] Position reconciliation scheduled
- [ ] Automated backups configured
- [ ] Worker health checks active

### Before First Real Trade
- [ ] Paper trading validation (3-5 days)
- [ ] Manual verification of all fixes
- [ ] Emergency procedures tested
- [ ] Monitoring dashboard ready
- [ ] Alert thresholds configured
- [ ] Database backup verified

---

**End of TODO List**
