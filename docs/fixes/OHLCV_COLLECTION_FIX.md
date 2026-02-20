# OHLCV Collection Service Fix - CRITICAL

**Issue:** OHLCV data collection stopped on February 3rd, 2026 at 14:59 UTC
**Status:** 🔴 CRITICAL - Service down for 6.9 days
**Impact:** Trading system cannot operate safely with 7-day-old data
**Discovery:** Stress testing revealed data staleness on February 10th, 2026

---

## Executive Summary

The Railway `collection` service that collects real-time OHLCV data has been stopped or failing since February 3rd. The database contains 7.7M historical bars with excellent coverage (199,280 markets), but **0 new bars have been added in the last 7 days**.

**Trading on this data would be CATASTROPHIC** - prices, probabilities, and market conditions from a week ago have no relevance to current opportunities.

---

## Diagnostic Results

### Data Freshness
```
Total bars: 7,772,844
Unique markets: 199,280
Latest data: 2026-02-03 14:59:42 UTC
Current time: 2026-02-10 12:35:50 UTC
Age: 6.9 days (165.6 hours, 9,936 minutes)
Status: 🔴 CRITICALLY STALE
```

### Collection Activity
```
Bars added (last 24h): 0
Last collection: 2026-02-03 14:59
Last market discovery: 2026-02-04 13:22
Service status: ❌ NOT RUNNING or FAILING
```

### Historical Coverage
```
Markets with OHLCV data: 199,280
Open liquid markets (≥$500): 4,214
Coverage: 4,729% (includes historical markets)
```

**Note:** The >100% coverage is because many markets that had OHLCV data are now closed or delisted, but historic data remains.

---

## Root Cause Analysis

### Most Likely Causes

1. **Service Crash (Most Likely)**
   - WebSocket connection error → service crashed → no auto-restart configured
   - Fatal Python exception → process exited → Railway didn't restart
   - Resource exhaustion (OOM) → Railway killed service

2. **Manual Stop**
   - Service was manually stopped in Railway dashboard
   - Deployment changed and service wasn't restarted
   - Service was temporarily disabled for debugging

3. **API/Network Issue**
   - Polymarket WebSocket API changed/broke on Feb 3rd
   - Circuit breaker opened due to repeated failures
   - Rate limiter exhausted and prevented reconnection
   - Network connectivity issue on Railway

4. **Configuration Issue**
   - Environment variable missing/changed
   - Database connection lost (but other services still work)
   - Insufficient Railway credits/billing issue

### Evidence to Investigate

**Check Railway logs for errors around Feb 3rd 14:59 UTC:**
```bash
railway logs --service collection --since 2026-02-03T14:00:00Z --until 2026-02-03T16:00:00Z
```

**Look for:**
- `WebSocket connection closed`
- `Max reconnection attempts reached`
- `Circuit breaker opened`
- `Rate limit exceeded`
- Python exceptions (KeyError, AttributeError, etc.)
- `Service exiting` or `Process terminated`

---

## Immediate Fix Actions

### Step 1: Check Service Status

```bash
# Check if service is running
railway status --service collection

# Check recent logs (last 100 lines)
railway logs --service collection --tail 100

# Check service health
railway service info collection
```

### Step 2: Restart Collection Service

**If service is stopped:**
```bash
# Restart the service
railway service restart collection

# Watch logs to verify startup
railway logs --service collection --follow
```

**Expected startup logs:**
```
[INFO] POLYTRADER DATA COLLECTION STARTUP
[INFO] [1/3] Running bootstrap...
[INFO] Bootstrap complete
[INFO] [2/3] Running migrations...
[INFO] Migrations complete
[INFO] [3/3] Starting data collection...
[INFO] Configuration:
  - Min liquidity: 500
  - OHLCV limit: 500 markets
  - OHLCV interval: 5 minutes
  - Discovery interval: 15 minutes
[INFO] realtime_ingestion_service_initialized
[INFO] subscribing_to_markets count=500
[INFO] websocket_connection_established
```

**If errors appear:**
- Check for missing environment variables (DATABASE_URL, POLYMARKET_WS_URL, etc.)
- Check for authentication errors
- Check for network connectivity issues

### Step 3: Verify Fix (Wait 10 Minutes)

**After restart, wait 10 minutes, then run diagnostic:**
```bash
python3 scripts/diagnostic/diagnose_ohlcv_collection.py
```

**Expected results:**
```
Data Freshness:
  Latest data: 2026-02-10 [current time]
  Age: <10 minutes
  Status: ✅ FRESH (OK)

Recent Collection Activity:
  Bars added (last 24h): [positive number]
  ✅ Collection service appears active
```

### Step 4: Monitor for 1 Hour

**Watch logs continuously:**
```bash
railway logs --service collection --follow | grep -E "(error|exception|failed|websocket|bars_saved)"
```

**Expected logs every 5 minutes:**
```
[INFO] saving_ohlcv_bars count=500
[INFO] ohlcv_bars_saved count=500 duration_ms=250
[INFO] bar_save_completed markets=500
```

**Bad signs:**
- `WebSocket connection lost`
- `Reconnection failed`
- `Circuit breaker opened`
- `Rate limit exceeded`
- No logs for >10 minutes (service may have crashed again)

---

## Long-Term Fixes

### 1. Add Service Health Monitoring

**Create health check endpoint** in `start_unified_collection.py`:
```python
# Add simple HTTP server for health checks
from http.server import HTTPServer, BaseHTTPRequestHandler
import threading

class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        # Check if data is fresh (<10 min)
        db = get_database()
        with db.session() as session:
            latest = session.execute(text("SELECT MAX(timestamp) FROM ohlcv_bars")).scalar()
            if latest:
                age_minutes = (datetime.utcnow() - latest).total_seconds() / 60
                if age_minutes < 10:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"OK")
                else:
                    self.send_response(503)
                    self.end_headers()
                    self.wfile.write(f"STALE: {age_minutes:.1f} min old".encode())

# Start health server in background
health_server = HTTPServer(('0.0.0.0', 8001), HealthCheckHandler)
threading.Thread(target=health_server.serve_forever, daemon=True).start()
```

**Configure Railway health checks:**
- Health Check Path: `/` on port 8001
- Interval: 60 seconds
- Timeout: 10 seconds
- Restart on failure: Yes

### 2. Add Data Freshness Alerts

**Create monitoring script** `scripts/monitoring/check_data_freshness.py`:
```python
#!/usr/bin/env python3
"""Alert if OHLCV data becomes stale."""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../src'))

from datetime import datetime
from sqlalchemy import text
from polytrader.data.storage import get_database

db = get_database()
with db.session() as session:
    latest = session.execute(text("SELECT MAX(timestamp) FROM ohlcv_bars")).scalar()
    if latest:
        age_minutes = (datetime.utcnow() - latest).total_seconds() / 60
        if age_minutes > 15:  # Alert threshold
            print(f"ALERT: OHLCV data is {age_minutes:.1f} minutes old")
            sys.exit(1)  # Non-zero exit = alert
        else:
            print(f"OK: Data is {age_minutes:.1f} minutes old")
            sys.exit(0)
```

**Set up cron job** (Railway or external monitoring service):
```bash
# Run every 15 minutes
*/15 * * * * python3 /app/scripts/monitoring/check_data_freshness.py || curl -X POST https://alerts.example.com/webhook
```

### 3. Add Auto-Restart on WebSocket Failure

**In `src/polytrader/data/ingestion/realtime_ingestion.py`:**

Currently has 10 retry limit. Change to **unlimited retries with exponential backoff**:
```python
# Current (line ~185-245):
for attempt in range(10):  # Only 10 attempts!
    try:
        await self._connect_websocket()
        break
    except Exception as e:
        if attempt == 9:  # Give up after 10 attempts
            raise

# Better (unlimited with backoff):
attempt = 0
while True:
    try:
        await self._connect_websocket()
        attempt = 0  # Reset on success
        break
    except Exception as e:
        attempt += 1
        # Exponential backoff: 1s, 2s, 4s, 8s, ..., max 5 minutes
        backoff = min(2 ** attempt, 300)
        logger.warning(
            "websocket_connection_failed",
            attempt=attempt,
            backoff_seconds=backoff,
            error=str(e),
        )
        await asyncio.sleep(backoff)
        # Never give up, keep retrying forever
```

### 4. Add Trading Loop Safety Check

**In `src/polytrader/orchestration/trading_loop.py`:**

**Add data freshness validation before signal generation:**
```python
async def _should_generate_signals(self) -> bool:
    """Check if we should generate signals."""
    # Existing time-based check...

    # NEW: Add data freshness check
    from datetime import datetime
    from sqlalchemy import text

    with self.database.session() as session:
        latest = session.execute(
            text("SELECT MAX(timestamp) FROM ohlcv_bars")
        ).scalar()

        if latest:
            age_minutes = (datetime.utcnow() - latest).total_seconds() / 60
            if age_minutes > 15:  # Don't trade on >15 min old data
                logger.error(
                    "data_too_stale_skipping_signals",
                    age_minutes=age_minutes,
                    latest_data=latest,
                )
                return False  # Skip signal generation

    return True
```

This ensures the trading loop **refuses to trade** if data is stale, even if collection service is down.

---

## Verification Checklist

After implementing fix, verify:

- [ ] Collection service is running on Railway (`railway status`)
- [ ] Latest OHLCV bar is <10 minutes old (run diagnostic script)
- [ ] New bars are being added every 5 minutes (watch logs)
- [ ] WebSocket connection is stable (no reconnection errors)
- [ ] Market discovery is running (new markets appearing every 15 min)
- [ ] No circuit breaker issues (check logs for "circuit_breaker_opened")
- [ ] No rate limiter violations (check logs for "rate_limit_exceeded")
- [ ] Health check endpoint returns 200 OK
- [ ] Trading loop validates data freshness before generating signals

---

## Rollout Plan

### Phase 1: Immediate Fix (Today)
1. ✅ Diagnose issue (COMPLETED)
2. ⏳ Check Railway service status
3. ⏳ Restart collection service
4. ⏳ Verify data freshness after 10 minutes
5. ⏳ Monitor for 1 hour

### Phase 2: Monitoring (This Week)
1. ⏸️ Add health check endpoint to collection service
2. ⏸️ Configure Railway health checks
3. ⏸️ Set up data freshness alerts (15-minute threshold)
4. ⏸️ Add trading loop data freshness validation

### Phase 3: Reliability (Next Week)
1. ⏸️ Implement unlimited WebSocket reconnection with exponential backoff
2. ⏸️ Add detailed error logging for connection failures
3. ⏸️ Create runbook for common failure scenarios
4. ⏸️ Add metrics dashboard for collection health

---

## Contact & Resources

**Diagnostic Script:**
```bash
python3 scripts/diagnostic/diagnose_ohlcv_collection.py
```

**Railway Commands:**
```bash
# Check status
railway status --service collection

# View logs
railway logs --service collection --tail 100
railway logs --service collection --follow

# Restart service
railway service restart collection

# Check service info
railway service info collection
```

**Key Files:**
- Collection service: `scripts/core/start/start_unified_collection.py`
- Railway startup: `deployment/railway/start-collection.sh`
- WebSocket ingestion: `src/polytrader/data/ingestion/realtime_ingestion.py`
- Diagnostic script: `scripts/diagnostic/diagnose_ohlcv_collection.py`

**Documentation:**
- Procfile: Line 22 defines collection service
- OHLCV collection docs: `docs/OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md`
- Phase 2 orderbook optimization: `docs/PHASE2_ORDERBOOK_COLLECTION_OPTIMIZATION.md`

---

## Success Criteria

**Collection service is healthy when:**
- ✅ Data age <10 minutes
- ✅ New bars added every 5 minutes
- ✅ WebSocket connection stable
- ✅ No circuit breaker or rate limiter issues
- ✅ Health check returns 200 OK
- ✅ Trading loop accepts data as fresh

**DO NOT TRADE until data age <10 minutes.**

---

**Last Updated:** 2026-02-10
**Issue ID:** OHLCV_COLLECTION_DOWN
**Severity:** 🔴 CRITICAL
**Status:** ⏳ INVESTIGATING / FIX IN PROGRESS
