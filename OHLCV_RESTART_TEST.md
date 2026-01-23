# OHLCV Collection Restart & Test

**Date:** 2026-01-22  
**Status:** 🔄 **TESTING IN PROGRESS**

---

## Actions Taken

### 1. ✅ Stopped Old Process
- Killed previous OHLCV collection (PID 3123)
- Confirmed process stopped

### 2. ✅ Restarted with Fixes
- New PID: 51500
- Command: `python3 scripts/start_realtime_collection.py --all --limit 100 --ohlcv-interval 5`
- Log file: `logs/ohlcv_collection.log`

### 3. ⏳ Monitoring (In Progress)
- Waiting for WebSocket connection
- Waiting for price updates
- Waiting for OHLCV bar creation

---

## Expected Behavior

### Within 1 Minute
- ✅ WebSocket connection established
- ✅ Subscriptions sent to 100 markets
- ✅ Price updates start flowing

### Within 5 Minutes
- ✅ Price buffer populating
- ✅ First OHLCV bars created
- ✅ Logs show `ohlcv_bars_created`

### Within 10 Minutes
- ✅ Multiple OHLCV bars in database
- ✅ Continuous price updates
- ✅ Stable collection

---

## Monitoring Commands

```bash
# Watch logs in real-time
tail -f logs/ohlcv_collection.log

# Check for price updates
tail -f logs/ohlcv_collection.log | grep -E "(price_update|price_change|last_trade)"

# Check for OHLCV creation
tail -f logs/ohlcv_collection.log | grep "ohlcv_bars_created"

# Check database
watch -n 30 'psql ... -c "SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp > NOW() - INTERVAL '\''10 minutes'\'';"'
```

---

## Success Indicators

1. **Logs show:**
   - `websocket_connected`
   - `websocket_subscribed` (100 subscriptions)
   - `price_update_buffered` (periodic)
   - `ohlcv_bars_created` (every 5 minutes)

2. **Database shows:**
   - New OHLCV bars created
   - Timestamps within last 10 minutes
   - Increasing count over time

3. **No errors:**
   - No routing errors
   - No callback errors
   - Minimal invalid JSON warnings

---

**Status:** Monitoring in progress. Check logs and database in 5-10 minutes.
