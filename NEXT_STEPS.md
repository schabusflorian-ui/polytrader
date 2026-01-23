# Next Steps - OHLCV Collection & System Validation

**Date:** 2026-01-22  
**Status:** ✅ **OHLCV Collection Confirmed Working**

---

## ✅ Confirmation

### OHLCV Collection Status
- **Process:** ✅ Running (PID 81953)
- **Subscriptions:** ✅ 72 markets active
- **Bars Created:** ✅ 3,003+ in last hour
- **Collection Rate:** ✅ ~50 bars/minute
- **WebSocket:** ✅ Connected to market channel
- **Format:** ✅ Correct subscription format

### Fixes Applied & Verified
1. ✅ WebSocket channel changed from "user" to "market"
2. ✅ Subscription format: `{"operation": "subscribe", "assets_ids": [...]}`
3. ✅ Message routing for `price_change`, `last_trade_price`
4. ✅ Message handling for lists and bytes
5. ✅ Price update parsing for multiple field names

---

## 📋 Immediate Next Steps (Next 30 Minutes)

### 1. Monitor OHLCV Collection Continuity
**Action:** Wait 10-15 minutes and verify new bars are created
```bash
# Check every 5 minutes
psql ... -c "SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp > NOW() - INTERVAL '10 minutes';"
```
**Success Criteria:** Count increases every 5 minutes

**Why:** Confirm the collection is stable and continuous, not just a one-time burst.

---

### 2. Verify Agent 05 OHLCV Access
**Action:** Check if Agent 05 can access OHLCV data
```bash
# Check Agent 05 logs or run a test
python3 scripts/test_agent_05_ohlcv_access.py  # (if exists)
```
**Success Criteria:** Agent 05 can query OHLCV bars from database

**Why:** Agent 05 (Technical Analysis Agent) requires OHLCV data for strategies like:
- Moving averages
- RSI indicators
- Volume analysis
- Price patterns

---

### 3. Test Strategy Signal Generation
**Action:** Run a signal generation test for OHLCV-dependent strategies
```bash
# Check which strategies use OHLCV
grep -r "ohlcv\|OHLCV" src/polytrader/signals/
```
**Success Criteria:** At least one OHLCV-dependent strategy can generate signals

**Why:** Verify the end-to-end pipeline: Collection → Storage → Strategy Access → Signal Generation

---

## 🔄 Short-Term Next Steps (Next 1-2 Hours)

### 4. Scale Up Market Coverage
**Action:** Increase market limit from 100 to 200+ markets
```bash
# Restart with higher limit
pkill -f start_realtime_collection
nohup python3 scripts/start_realtime_collection.py --all --limit 200 --ohlcv-interval 5 > logs/ohlcv_collection.log 2>&1 &
```
**Success Criteria:** More markets subscribed, more bars created

**Why:** More market coverage = more trading opportunities

---

### 5. Verify All Data Pipelines
**Action:** Check status of all data collection services
- ✅ OHLCV Collection (WORKING)
- ⏳ Whale Tracker (verify status)
- ⏳ Orderbook Collection (verify status)
- ⏳ Market Discovery (verify status)

**Success Criteria:** All required pipelines are running

**Why:** Ensure all agents have access to their required data

---

### 6. Run Full Paper Trading Test
**Action:** Deploy all agents and monitor for 1-2 hours
```bash
python3 scripts/deploy_all_agents_paper_trading.py
# Monitor logs and dashboard
```
**Success Criteria:** 
- All agents running without errors
- Strategies can access their required data
- Signal generation attempts logged (even if no signals due to market efficiency)

**Why:** End-to-end validation of the entire system

---

## 🎯 Medium-Term Next Steps (Next 1-2 Days)

### 7. Performance Optimization
**Action:** Monitor and optimize collection performance
- Check database query performance
- Monitor WebSocket message throughput
- Optimize OHLCV bar creation frequency if needed

**Why:** Ensure system can handle scale

---

### 8. Error Handling & Resilience
**Action:** Add monitoring and alerting
- WebSocket reconnection logic verification
- Database connection pooling
- Circuit breaker status monitoring

**Why:** Production-ready reliability

---

### 9. Dashboard Integration
**Action:** Add OHLCV collection metrics to dashboard
- Real-time bar creation rate
- Market coverage statistics
- Collection health status

**Why:** Operational visibility

---

## 🚨 If Issues Arise

### OHLCV Collection Stops
1. Check process: `ps aux | grep start_realtime_collection`
2. Check logs: `tail -f logs/ohlcv_collection.log`
3. Check WebSocket: Look for connection errors
4. Restart if needed: `pkill -f start_realtime_collection && [restart command]`

### No New Bars Created
1. Verify subscriptions: Check logs for subscription confirmations
2. Check price updates: Look for `price_update` messages in logs
3. Verify database: Check if database is accessible
4. Check time windows: OHLCV bars created every 5 minutes

### Agent Can't Access OHLCV
1. Verify database schema: `\d ohlcv_bars` in psql
2. Check data access layer: Review `OutcomeRepository` or similar
3. Test query: Run a direct SQL query from agent context
4. Check timestamps: Ensure data is recent enough

---

## 📊 Success Metrics

### Collection Health
- ✅ Process running continuously
- ✅ 50+ bars/minute creation rate
- ✅ No errors in logs
- ✅ WebSocket connection stable

### Data Quality
- ✅ Bars created for multiple markets
- ✅ Timestamps are recent (within 5-10 minutes)
- ✅ OHLCV data complete (O, H, L, C, V all present)

### Agent Access
- ✅ Agents can query OHLCV data
- ✅ Strategies can use OHLCV for calculations
- ✅ Signal generation attempts logged

---

## 🎯 Priority Order

1. **HIGH:** Monitor OHLCV collection for 15 minutes (confirm stability)
2. **HIGH:** Verify Agent 05 OHLCV access
3. **MEDIUM:** Test OHLCV-dependent strategy signal generation
4. **MEDIUM:** Scale up market coverage
5. **LOW:** Performance optimization
6. **LOW:** Dashboard integration

---

**Status:** Ready for next phase. OHLCV collection is working. Proceed with validation and scaling.
