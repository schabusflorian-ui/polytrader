# WebSocket Reconnection Analysis & Fix

**Date:** 2026-02-09 08:57 UTC
**Issue:** Stale WebSocket subscriptions (no messages for 9+ hours)
**Status:** Service restarted ⏳ | Code fix required ⚠️

---

## Summary

Investigated why hundreds of WebSocket subscriptions became stale (no messages for 32,532 seconds / ~9 hours) on Railway's data-collection service.

**Finding:** The system HAS reconnection logic, but it only triggers on connection exceptions. When Polymarket's WebSocket server stops sending messages but keeps the connection "open" (common after many hours), the client doesn't detect the failure and never reconnects.

---

## Root Cause Analysis

### What We Found

**✅ WebSocket Client HAS Auto-Reconnection:**
- Location: `src/polytrader/data/polymarket/websocket_client.py` lines 488-550
- Triggers on: `ConnectionClosed` exceptions, connection errors
- Exponential backoff: 1s → 2s → 4s → 8s → 16s → 32s → 60s (max)
- Max 10 attempts before giving up
- Automatically resubscribes to all subscriptions after reconnect

**✅ Pipeline Monitor DETECTS Staleness:**
- Location: `src/polytrader/data/ingestion/pipeline_monitor.py` lines 166-197
- Background check loop every 10 seconds
- Stale threshold: 60 seconds by default
- Successfully detected our 9-hour staleness

**❌ The Critical Gap:**

The pipeline monitor only LOGS warnings—it doesn't trigger reconnection!

**Code (pipeline_monitor.py:174-189):**
```python
for hb in stale:
    seconds = hb.seconds_since_last()
    logger.warning(
        "subscription_stale",
        subscription_id=hb.subscription_id,
        seconds_since_last=round(seconds, 1),
        message_count=hb.message_count,
        error_count=hb.error_count,
    )
    if self.on_stale:  # <-- This callback is KEY
        try:
            self.on_stale(hb.subscription_id, seconds)
        except Exception as e:
            logger.error("on_stale_callback_error", error=str(e))
```

### The Silent Failure Mode

**Scenario:**
1. WebSocket connects successfully to Polymarket
2. Subscriptions established, messages flowing
3. After 9 hours, Polymarket stops sending messages (common: idle timeout, server restart, network routing change)
4. Connection remains technically "open" (no exception thrown)
5. `websocket_client.listen()` waits for messages that never arrive
6. No `ConnectionClosed` exception → no auto-reconnection trigger
7. Pipeline monitor detects staleness → logs warnings → **does nothing else**

**Result:** Subscriptions stay stale indefinitely until manual restart

---

## Evidence

### Log Analysis

**From data-collection logs (2026-02-09 07:50):**
```json
{
  "event": "subscription_stale",
  "subscription_id": "price:1259963:90018630...",
  "seconds_since_last": 32532,  // ~9 hours!
  "message_count": 0,
  "error_count": 0
}
```

**Observations:**
- 32,532 seconds = 9.0 hours of silence
- message_count = 0 (never received any messages after initial subscription)
- error_count = 0 (no exceptions, connection appears "healthy")
- Hundreds of subscriptions in this state

---

## Recommended Fixes

### Fix 1: Wire Up the `on_stale` Callback (IMMEDIATE - Production Hotfix)

**Location:** Where `PipelineMonitor` is instantiated in realtime ingestion

**Action:** Pass a callback that forcibly reconnects stale subscriptions

**Example Implementation:**
```python
async def handle_stale_subscription(subscription_id: str, seconds_since_last: float) -> None:
    """Handle stale subscription by forcing reconnection."""
    logger.warning(
        "forcing_websocket_reconnection",
        subscription_id=subscription_id,
        seconds_stale=seconds_since_last,
    )

    # Close current connection to trigger reconnection logic
    if websocket_client.websocket and websocket_client.running:
        try:
            # Cancel listen task to break out of receive loop
            if websocket_client._listen_task:
                websocket_client._listen_task.cancel()

            # Close connection (this will trigger reconnection in listen())
            await websocket_client.websocket.close()
        except Exception as e:
            logger.error("failed_to_close_stale_connection", error=str(e))

# When creating PipelineMonitor:
monitor = PipelineMonitor(
    stale_threshold_seconds=120.0,  # 2 minutes (more aggressive than 60s)
    heartbeat_check_interval=30.0,  # Check every 30 seconds
    on_stale=handle_stale_subscription,  # <-- Wire up the callback!
)
```

**Files to Modify:**
1. `src/polytrader/data/ingestion/realtime_ingestion.py` (likely where monitor is created)
2. Search for: `PipelineMonitor(` instantiation

---

### Fix 2: Add Proactive Keep-Alive Ping (MEDIUM-TERM - More Robust)

**Problem:** Waiting for staleness detection (60-120s) means 1-2 minutes of missing data

**Solution:** Add periodic ping to detect dead connections faster

**Implementation in `websocket_client.py`:**
```python
async def _ping_loop(self) -> None:
    """Send periodic pings to detect dead connections."""
    while self.running:
        try:
            await asyncio.sleep(30)  # Ping every 30 seconds
            if self.websocket and self.running:
                # websockets library handles ping automatically via ping_interval
                # But we can also send custom pings for app-level heartbeat
                await self.websocket.ping()
        except websockets.exceptions.ConnectionClosed:
            logger.warning("ping_failed_connection_closed")
            await self._reconnect()
            break
        except Exception as e:
            logger.error("ping_loop_error", error=str(e))
```

**Start ping loop in `connect()` method:**
```python
async def connect(self, channel: str = "market") -> None:
    # ... existing connection code ...

    # Start ping loop after successful connection
    self._ping_task = asyncio.create_task(self._ping_loop())
```

---

### Fix 3: Add Subscription Health Metrics (LONG-TERM - Observability)

**Goal:** Surface WebSocket health in monitoring/alerts

**Add to `websocket_client.py`:**
```python
def health_status(self) -> dict:
    """Return health status of WebSocket connection."""
    return {
        "connected": self.running and self.websocket is not None,
        "subscriptions_count": len(self.subscriptions),
        "reconnect_attempts": self.reconnect_attempts,
        "circuit_breaker_state": self.circuit_breaker.get_state().state.value,
    }
```

**Export as Prometheus metrics** for Grafana dashboards

---

## Immediate Actions (Today)

### 1. ⚠️ Service Restart Blocked by Bootstrap Hang
```bash
railway restart --service "data-collection" --yes
```

**Status:** BLOCKED - Bootstrap script hanging at schema repair step

**Issue:** The service restart triggered the bootstrap script, which detected the database was already bootstrapped and began running schema repair. However, the schema repair process is hanging after printing "Database already bootstrapped — running schema repair..." with no further output for 2+ minutes.

**Evidence:**
- Last log entry: `Database already bootstrapped — running schema repair...`
- No subsequent logs showing repair completion (`OK:`, `FAIL:`, or `Schema repair complete.`)
- Service never progresses to migrations or data collection startup
- WebSocket connections remain stale (cannot reconnect until service fully starts)

**Root Cause (Suspected):**
The `_run_schema_repair()` function in [bootstrap-database.py:565-598](deployment/railway/bootstrap-database.py#L565-L598) executes 15 ALTER TABLE statements. One of these may be:
- Waiting for a database table lock
- Timing out on database connection
- Causing a silent crash in the Python process

**Next Steps:**
1. **Option A (Quick Fix):** Skip bootstrap by modifying Procfile to run migrations directly
2. **Option B (Force Fix):** Restart again and hope for different outcome (not ideal)
3. **Option C (Debug):** Connect to Railway database and check for locks: `SELECT * FROM pg_locks WHERE NOT granted;`
4. **Option D (Alternative):** Use Railway dashboard to force restart instead of CLI

### 2. Monitor for Reconnection Success

**Commands:**
```bash
# Watch for WebSocket connection logs
railway logs --service "data-collection" --follow | grep -E "websocket_connected|subscription|heartbeat"

# Watch for subscription activity (message_count should increase)
railway logs --service "data-collection" --follow | grep "subscription_stale"
```

**Success Indicators:**
- `websocket_connected` log appears
- `seconds_since_last` resets to small values (< 10s)
- `message_count` starts increasing
- No more `subscription_stale` warnings (or much fewer)

### 3. ⏳ Troubleshoot Bootstrap Hang

**Priority:** IMMEDIATE - blocking all data collection

**Investigation Steps:**
1. Check for database locks that might be blocking ALTER TABLE statements
2. Review Railway dashboard for service health indicators
3. Check database connection pool status
4. Consider temporarily modifying Procfile to skip bootstrap

### 4. Implement Fix 1 (on_stale callback)

**Priority:** HIGH - prevents stale connections from happening again (AFTER service restart succeeds)

**Steps:**
1. Find where `PipelineMonitor` is instantiated (likely in `realtime_ingestion.py`)
2. Create `handle_stale_subscription()` callback function
3. Pass callback to `PipelineMonitor(on_stale=handle_stale_subscription)`
4. Test locally with artificial staleness
5. Deploy to Railway

---

## Verification After Restart

### Check 1: WebSocket Connected
```bash
railway logs --service "data-collection" | grep "websocket_connected"
```

**Expected:**
```
[info] websocket_connected url="wss://ws-subscriptions-clob.polymarket.com/ws/market" channel="market"
```

### Check 2: Subscriptions Active
```bash
railway logs --service "data-collection" | grep "subscription_stale" | head -10
```

**Expected:** Either no results, OR `seconds_since_last` should be < 60s

### Check 3: Message Flow
```bash
railway logs --service "data-collection" --follow | grep -E "price_update|orderbook_update"
```

**Expected:** Regular stream of price/orderbook updates

---

## Technical Details

### WebSocket Client Configuration

**File:** `src/polytrader/data/polymarket/websocket_client.py`

**Key Settings:**
- `ping_interval=30` - Send WebSocket ping every 30 seconds
- `ping_timeout=10` - Wait 10s for pong before considering connection dead
- `max_reconnect_attempts=10` - Try reconnecting up to 10 times
- `reconnect_delay=1.0` - Initial delay 1s, exponential backoff

**Circuit Breaker:**
- `failure_threshold=3` - Open circuit after 3 failures
- `timeout_seconds=30` - Stay open for 30s before attempting recovery

### Pipeline Monitor Configuration

**File:** `src/polytrader/data/ingestion/pipeline_monitor.py`

**Key Settings (Default):**
- `stale_threshold_seconds=60.0` - Warn after 60s of no messages
- `check_interval_seconds=10.0` - Check health every 10s
- `on_stale=None` - **NOT WIRED UP** (this is the problem!)

**Recommended Settings:**
```python
PipelineMonitor(
    stale_threshold_seconds=120.0,  # 2 minutes
    heartbeat_check_interval=30.0,  # Check every 30s
    on_stale=handle_stale_subscription,  # Fix: wire up callback!
)
```

---

## Related Issues

### Issue 1: Log Rate Limiting

**Observed:**
```
Railway rate limit of 500 logs/sec reached for replica, update your application to reduce the logging rate. Messages dropped: 459
```

**Problem:** Pipeline monitor logs warnings for EVERY stale subscription every 10 seconds

**With 500+ subscriptions stale:** 500 warnings × 6 checks/minute = 3,000 log lines/minute → hits rate limit

**Fix:**
1. Only log each stale subscription once (not every check)
2. OR: Aggregate stale count instead of individual logs
3. OR: Increase check interval to 60s when many subscriptions are stale

---

## Success Criteria

### Short-Term (Today)
- [ ] Service restart completes successfully
- [ ] WebSocket connections re-established
- [ ] Subscriptions receiving messages (`seconds_since_last` < 60s)
- [ ] No `subscription_stale` warnings (or much fewer)

### Medium-Term (This Week)
- [ ] Implement `on_stale` callback fix
- [ ] Deploy fix to Railway
- [ ] Monitor for 48 hours - ensure no new staleness
- [ ] Add health metrics to monitoring dashboard

### Long-Term (Next Sprint)
- [ ] Implement proactive ping loop
- [ ] Add WebSocket health to Prometheus/Grafana
- [ ] Set up PagerDuty alert for stale subscriptions
- [ ] Document WebSocket troubleshooting runbook

---

## References

**Code Files:**
- WebSocket Client: [src/polytrader/data/polymarket/websocket_client.py](src/polytrader/data/polymarket/websocket_client.py)
- Pipeline Monitor: [src/polytrader/data/ingestion/pipeline_monitor.py](src/polytrader/data/ingestion/pipeline_monitor.py)
- Realtime Ingestion: [src/polytrader/data/ingestion/realtime_ingestion.py](src/polytrader/data/ingestion/realtime_ingestion.py)

**Related Docs:**
- WebSocket Protocol: https://websockets.readthedocs.io/
- Polymarket WebSocket API: https://docs.polymarket.com/

---

**Last Updated:** 2026-02-09 08:57 UTC
**Status:** Service restarting | Fix designed | Ready for implementation
