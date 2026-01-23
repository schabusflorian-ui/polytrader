# OHLCV Real-Time Collection - Issues & Fixes

**Date:** 2026-01-22  
**Status:** ✅ **FIXES APPLIED - READY FOR TESTING**

---

## 🔍 Root Cause Analysis

### Issue: No Recent OHLCV Bars

**Symptoms:**
- Last OHLCV bar: 14:50:00 (7+ minutes ago)
- Expected: Bars every 5 minutes
- Process running but not creating bars
- Only `websocket_invalid_json` warnings in logs

**Root Cause:**
**WebSocket message routing mismatch** - Code was looking for wrong message format.

---

## 📚 Polymarket WebSocket Message Format (From Official Docs)

### Price Update Messages

Polymarket sends price updates in these formats:

#### 1. `price_change` Message (New Format - Sept 2025)
```json
{
  "event_type": "price_change",
  "market": "0x...",  // condition ID
  "price_changes": [
    {
      "asset_id": "...",  // token ID
      "price": "0.5",
      "size": "200",
      "side": "BUY",
      "best_bid": "0.5",
      "best_ask": "1.0"
    }
  ],
  "timestamp": "1757908892351"
}
```

#### 2. `last_trade_price` Message
```json
{
  "event_type": "last_trade_price",
  "asset_id": "...",
  "market": "0x...",
  "price": "0.456",
  "side": "BUY",
  "size": "219.217767",
  "timestamp": "1750428146322"
}
```

#### 3. `best_bid_ask` Message
```json
{
  "event_type": "best_bid_ask",
  "market": "0x...",
  "asset_id": "...",
  "best_bid": "0.73",
  "best_ask": "0.77",
  "spread": "0.04",
  "timestamp": "1766789469958"
}
```

### What Our Code Was Looking For

```python
# OLD CODE - WRONG
if channel == "price" and market_id and outcome_id:
    # This never matched because:
    # - No "channel" field in Polymarket messages
    # - Uses "event_type" instead
    # - Uses "asset_id" not "asset"
```

---

## ✅ Fixes Applied

### Fix 1: WebSocket Message Routing

**File:** `src/polytrader/data/polymarket/websocket_client.py`

**Changes:**
1. ✅ Detect `event_type == "price_change"` (not `channel == "price"`)
2. ✅ Handle `price_changes` array format (new Sept 2025 format)
3. ✅ Support `last_trade_price` messages
4. ✅ Support `best_bid_ask` messages
5. ✅ Extract price from `best_bid`/`best_ask` midpoint
6. ✅ Normalize message format for callbacks
7. ✅ Handle async callbacks correctly

**Key Code:**
```python
# Detect price updates by event_type
is_price_update = (
    event_type == "price_change" 
    or event_type == "last_trade_price"
    or event_type == "best_bid_ask"
)

# Handle price_change array format
if event_type == "price_change" and "price_changes" in data:
    for price_change in price_changes:
        asset_id = price_change.get("asset_id")
        # Extract price from best_bid/best_ask or price field
        # Route to callback
```

### Fix 2: Price Update Handlers

**Files:**
- `src/polytrader/data/ingestion/realtime_ingestion.py`
- `scripts/start_realtime_collection.py`

**Changes:**
1. ✅ Support `asset_id` field (in addition to `asset`)
2. ✅ Handle `price_changes` array format
3. ✅ Extract price from multiple locations
4. ✅ Better debug logging for missing fields
5. ✅ Buffer status logging

---

## 🧪 Testing Plan

### Step 1: Restart OHLCV Collection

```bash
# Stop current process
pkill -f start_realtime_collection

# Start with fixes
nohup python3 scripts/start_realtime_collection.py \
  --all --limit 100 --ohlcv-interval 5 \
  > logs/ohlcv_collection.log 2>&1 &
```

### Step 2: Monitor for 10-15 Minutes

**Watch for:**
1. ✅ Price updates being received
2. ✅ Price buffer populating
3. ✅ OHLCV bars being created
4. ✅ No more routing errors

**Commands:**
```bash
# Watch for price updates
tail -f logs/ohlcv_collection.log | grep -E "(price_update|price_change|last_trade)"

# Watch for OHLCV creation
tail -f logs/ohlcv_collection.log | grep "ohlcv_bars_created"

# Check database
watch -n 30 'psql ... -c "SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp > NOW() - INTERVAL '\''10 minutes'\'';"'
```

### Step 3: Verify Results

**Expected:**
- Price updates logged every few seconds
- Price buffer growing
- OHLCV bars created every 5 minutes
- New bars in database

**Success Criteria:**
- ✅ At least 1 OHLCV bar created in 10 minutes
- ✅ Price updates visible in logs
- ✅ No routing errors

---

## 📊 Expected Behavior After Fixes

### Before Fixes
```
WebSocket Message → Not Routed → No Callback → Empty Buffer → No OHLCV
```

### After Fixes
```
WebSocket Message → Routed Correctly → Callback → Price Buffer → OHLCV Bars ✅
```

---

## 🔧 Additional Improvements Made

### 1. Better Error Handling
- Async callback support
- Error logging with context
- Graceful degradation

### 2. Enhanced Logging
- Debug logs for unhandled messages
- Buffer status logging
- Price update tracking

### 3. Message Format Flexibility
- Support multiple Polymarket message formats
- Handle field name variations
- Extract price from multiple locations

---

## ⚠️ Potential Remaining Issues

### 1. Subscription Format

**Current:**
```python
message = {
    "type": "market",
    "assets_ids": [outcome_id],
}
```

**May Need:**
- Verify this matches Polymarket's expected format
- Check if additional fields needed

### 2. Market ID vs Condition ID

**Issue:** 
- We're using `market_id` (Gamma API format)
- WebSocket uses `condition_id` (CLOB format)
- Need to map between them

**Solution:** Already handled - using `outcome_id` (token ID) which works for both

### 3. Price Source

**Options:**
- `last_trade_price` - Actual trade price (best for OHLCV)
- `best_bid_ask` midpoint - Orderbook mid price
- `price_change.price` - Price level affected

**Recommendation:** Use `last_trade_price` when available (most accurate)

---

## 📋 Next Steps

1. **Restart OHLCV Collection** (with fixes)
2. **Monitor for 10-15 minutes**
3. **Verify price updates received**
4. **Verify OHLCV bars created**
5. **If still not working:**
   - Add more detailed message logging
   - Verify subscription format
   - Check WebSocket connection status

---

## 🎯 Success Indicators

After restart, you should see:

1. **In Logs:**
   ```
   price_update_buffered (every 100 ticks)
   ohlcv_bars_created (every 5 minutes)
   ```

2. **In Database:**
   ```sql
   SELECT COUNT(*) FROM ohlcv_bars 
   WHERE timestamp > NOW() - INTERVAL '10 minutes';
   -- Should show increasing count
   ```

3. **No Errors:**
   - No routing errors
   - No callback errors
   - Minimal invalid JSON warnings

---

**Status:** ✅ **FIXES APPLIED - READY FOR TESTING**

**Recommendation:** Restart OHLCV collection and monitor for 10-15 minutes to verify fixes work.
