# OHLCV Collection Fixes Applied

**Date:** 2026-01-22  
**Status:** ✅ **FIXES APPLIED**

---

## Issues Identified

### 1. WebSocket Message Routing Mismatch

**Problem:**
- Code was looking for `channel == "price"` 
- Polymarket actually sends `event_type == "price_change"`
- Message format uses `asset_id` not `asset`
- New format (Sept 2025) uses `price_changes` array

**Evidence:**
- No price updates being routed to callbacks
- Empty price buffer
- No OHLCV bars created after 14:50

### 2. Price Update Handler Field Mismatch

**Problem:**
- Handlers expecting `asset` field
- Polymarket uses `asset_id` or `token_id`
- Price location varies by message format

---

## Fixes Applied

### Fix 1: Improved WebSocket Message Routing

**File:** `src/polytrader/data/polymarket/websocket_client.py`

**Changes:**
- Added detection for `event_type == "price_change"`
- Added support for `asset_id` field (in addition to `asset`)
- Added support for `price_changes` array format
- Added async callback support
- Added better error handling

**Code:**
```python
# Route price updates - Polymarket uses "price_change" event_type
is_price_update = (
    channel == "price" 
    or event_type == "price_change" 
    or event_type == "price"
    or "price" in data and "asset_id" in data
)

if is_price_update:
    # Try to get outcome_id from various fields
    if not outcome_id:
        outcome_id = data.get("asset_id") or data.get("token_id")
    
    # Try to get market_id from various fields  
    if not market_id:
        market_id = data.get("market") or data.get("condition_id")
    
    if market_id and outcome_id:
        subscription_id = f"price:{market_id}:{outcome_id}"
        callback = self.subscriptions.get(subscription_id)
        if callback:
            try:
                await callback(data) if asyncio.iscoroutinefunction(callback) else callback(data)
            except Exception as e:
                logger.error("price_callback_error", error=str(e), subscription=subscription_id)
```

### Fix 2: Enhanced Price Update Handlers

**File:** `src/polytrader/data/ingestion/realtime_ingestion.py`

**Changes:**
- Added support for `asset_id` and `token_id` fields
- Added support for `price_changes` array format
- Added debug logging for missing fields

**File:** `scripts/start_realtime_collection.py`

**Changes:**
- Added support for multiple field name variations
- Added support for `price_changes` array format
- Added debug logging for skipped updates
- Added buffer status logging in OHLCV creation

---

## Expected Impact

### Before Fixes
- ❌ Price updates not being routed
- ❌ Empty price buffer
- ❌ No OHLCV bars created
- ❌ Only empty/invalid JSON warnings

### After Fixes
- ✅ Price updates should be routed correctly
- ✅ Price buffer should populate
- ✅ OHLCV bars should be created every 5 minutes
- ✅ Better logging for debugging

---

## Testing

### Immediate Test
1. Restart OHLCV collection with fixes
2. Monitor logs for price updates
3. Verify price buffer populates
4. Verify OHLCV bars created

### Verification Commands
```bash
# Check for price updates in logs
tail -f logs/ohlcv_collection.log | grep -E "(price_update|price_change)"

# Check price buffer status
tail -f logs/ohlcv_collection.log | grep -E "(price_update_buffered|ohlcv_buffer)"

# Check OHLCV creation
tail -f logs/ohlcv_collection.log | grep "ohlcv_bars_created"

# Check database for new bars
psql ... -c "SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp > NOW() - INTERVAL '10 minutes';"
```

---

## Next Steps

1. **Restart OHLCV Collection**
   ```bash
   pkill -f start_realtime_collection
   nohup python3 scripts/start_realtime_collection.py --all --limit 100 --ohlcv-interval 5 > logs/ohlcv_collection.log 2>&1 &
   ```

2. **Monitor for 10-15 minutes**
   - Watch for price updates
   - Verify buffer populates
   - Verify OHLCV bars created

3. **If Still Not Working**
   - Check actual WebSocket message format
   - Add more detailed logging
   - Verify subscription format matches Polymarket API

---

**Status:** Fixes applied. Ready for testing.
