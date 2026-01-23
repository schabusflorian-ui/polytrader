# OHLCV Real-Time Collection Investigation

**Date:** 2026-01-22  
**Status:** 🔍 **INVESTIGATING**

---

## Current Status

### ✅ What's Working

1. **OHLCV Bars ARE Being Created**
   - Total bars: 298,154
   - Markets with bars: 16,348
   - Most recent bar: 2026-01-22 14:50:00
   - Bars in last hour: 428 bars

2. **WebSocket Connection**
   - Connected and subscribed to 100 markets
   - Last reconnection: 14:09:36
   - Subscriptions active

3. **Process Running**
   - PID 3123 running since 3:16 PM (yesterday)
   - Process is alive

### ⚠️ Issues Identified

1. **No Recent OHLCV Bars**
   - Last bar: 14:50:00 (7 minutes ago)
   - Expected: Should create bars every 5 minutes
   - Current time: 14:57
   - **Gap:** Missing bars for 14:55 and 14:50+ intervals

2. **WebSocket Message Routing**
   - Receiving empty/invalid JSON messages
   - Price updates may not be routed correctly
   - Message format may not match expected structure

3. **Price Buffer Empty**
   - If no price updates received, buffer stays empty
   - OHLCV creation returns early if buffer is empty

---

## Root Cause Analysis

### Issue 1: WebSocket Message Format Mismatch

**Problem:**
The `_handle_message` method in `websocket_client.py` routes messages based on:
- `channel == "price"` for price updates
- `channel == "orderbook"` for orderbook updates

**But Polymarket WebSocket messages might use:**
- Different field names
- Different message structure
- No `channel` field, using `type` instead

**Evidence:**
- WebSocket reconnected at 14:09:36
- Resubscribed to all markets
- But no price updates logged after that
- Only `websocket_invalid_json` warnings

### Issue 2: Price Updates Not Being Received

**Possible Causes:**
1. WebSocket subscription format incorrect
2. Message routing not matching actual message format
3. Price updates coming through but not triggering callbacks
4. Empty messages (keep-alives) blocking real messages

**Evidence:**
- No `price_update_buffered` logs in last hour
- No `ohlcv_bars_created` logs after 14:50
- Price buffer likely empty

### Issue 3: OHLCV Creation Logic

**Current Logic:**
```python
async def _create_ohlcv_bars(self) -> None:
    if not price_buffer:  # Returns early if buffer empty
        return
```

**Problem:**
- If no price updates received, buffer stays empty
- OHLCV creation returns early
- No bars created even if process is running

---

## Investigation Steps

### Step 1: Check WebSocket Message Format

Need to verify:
1. What format do Polymarket WebSocket messages actually use?
2. Do price updates have a `channel` field?
3. What fields do price update messages contain?

### Step 2: Check Price Update Routing

Verify:
1. Are price updates being received?
2. Are they being routed to callbacks?
3. Are callbacks being called?

### Step 3: Check Price Buffer

Verify:
1. Is price_buffer being populated?
2. Are price ticks being added?
3. Why is buffer empty?

---

## Potential Fixes

### Fix 1: Improve Message Routing

**Current Code:**
```python
if channel == "price" and market_id and outcome_id:
    subscription_id = f"price:{market_id}:{outcome_id}"
    callback = self.subscriptions.get(subscription_id)
    if callback:
        callback(data)
```

**Issue:** May not match actual message format

**Fix:** Add more flexible routing:
```python
# Try multiple message format patterns
if (channel == "price" or event_type == "price" or "price" in data) and market_id and outcome_id:
    # Route to price callback
```

### Fix 2: Add Debug Logging

Add logging to see:
1. What messages are being received
2. What format they use
3. Why they're not being routed

### Fix 3: Handle Empty Buffer Gracefully

Instead of returning early, log why buffer is empty:
```python
if not price_buffer:
    logger.warning("ohlcv_buffer_empty", message="No price updates received")
    return
```

---

## Next Steps

1. **Add debug logging** to WebSocket message handling
2. **Check actual message format** from Polymarket WebSocket
3. **Fix message routing** to match actual format
4. **Add buffer monitoring** to track price update reception
5. **Restart collection** with fixes applied

---

## Recommendations

### Immediate Actions

1. **Add comprehensive logging** to see what messages are received
2. **Check Polymarket WebSocket documentation** for actual message format
3. **Test WebSocket connection** manually to see message structure

### Short-term Fixes

1. **Improve message routing** to handle multiple formats
2. **Add fallback routing** for unrecognized message types
3. **Monitor price buffer** to track update reception

### Long-term Improvements

1. **Add WebSocket health monitoring**
2. **Implement automatic reconnection** with subscription recovery
3. **Add metrics** for price update rate and OHLCV creation rate

---

**Status:** Investigation in progress. Need to verify WebSocket message format and routing logic.
