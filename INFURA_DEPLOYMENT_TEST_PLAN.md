# Infura Deployment Testing Plan

**Purpose:** Validate Infura WebSocket integration before full production deployment
**Date:** 2026-02-24
**Status:** TESTING IN PROGRESS

---

## Test Summary

| Provider | Topic Filtering | Latency | Est. Monthly Cost | Status |
|----------|----------------|---------|-------------------|--------|
| **Alchemy** | ❌ BROKEN | <1s | $15-30/mo | ⚠️ Rate limited |
| **Infura** | ✅ WORKS | <1s | $0-50/mo | ✅ READY TO TEST |

**Initial Infura Test Results (60s sample):**
- ✅ Topic filtering: 100% OrderFilled events (2,384/2,384)
- ✅ Latency: Real-time WebSocket (<1s)
- ✅ Volume measured: ~40 events/sec (~3.4M/day, ~103M/month)
- ⚠️ Connection timeout after 60s (expected with high volume)

---

## Phase 1: Local Environment Tests

### Test 1.1: Verify Topic Filtering in Production Code ✅ COMPLETED

**Objective:** Confirm event_subscriber.py correctly implements topic filtering

**Steps:**
1. ✅ Read [event_subscriber.py](src/polytrader/data/polygon/event_subscriber.py#L493-L530)
2. ✅ Verify topic filter in eth_subscribe (line 510-512)
3. ✅ Verify topic hash computation (line 276-292)
4. ✅ Confirm filter sent to WebSocket provider

**Expected Result:**
- `topics: [ORDER_FILLED_TOPIC]` present in eth_subscribe params
- Topic hash: `0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6`

**Result:** ✅ PASS - Code correctly implements topic filtering


### Test 1.2: Verify Configuration Loading

**Objective:** Ensure config.py correctly reads Infura credentials

**Steps:**
1. Check config.py for Alchemy settings (lines 778-789)
2. Verify wss_url property in event_subscriber.py (lines 389-406)
3. Test environment variable fallback logic

**Environment Variables to Set:**
```bash
ALCHEMY_API_KEY=b580b33c230d40cf96a789da4733e61d  # Infura/MetaMask key
ALCHEMY_POLYGON_WSS_URL=wss://polygon-mainnet.infura.io/ws/v3/b580b33c230d40cf96a789da4733e61d
```

**Expected Result:**
- Settings load Infura WebSocket URL
- URL format: `wss://polygon-mainnet.infura.io/ws/v3/{API_KEY}`

**Command:**
```bash
cd /Users/florianschabus/polytrader
python3 -c "
from polytrader.core.config import get_settings
s = get_settings()
print('API Key:', s.alchemy_api_key.get_secret_value()[:20] + '...')
print('WSS URL:', s.alchemy_polygon_wss_url[:60] + '...')
"
```

**Result:** _PENDING_


### Test 1.3: Local Integration Test (5 minutes)

**Objective:** Run event subscriber locally to verify end-to-end flow

**Steps:**
1. Set environment variables (Infura credentials)
2. Run subscriber with on_trade callback that logs events
3. Monitor for 5 minutes
4. Verify OrderFilled events are received
5. Check reconnection behavior

**Command:**
```bash
cd /Users/florianschabus/polytrader

# Set environment
export ALCHEMY_API_KEY=b580b33c230d40cf96a789da4733e61d
export ALCHEMY_POLYGON_WSS_URL=wss://polygon-mainnet.infura.io/ws/v3/b580b33c230d40cf96a789da4733e61d

# Run for 5 minutes
timeout 300 python3 scripts/agents/run_trader_detector.py \
  --mode realtime \
  --min-trade-size 500 \
  --dry-run
```

**Expected Result:**
- WebSocket connects successfully
- Receives ~12,000 events in 5 minutes (40/sec)
- All events are OrderFilled (no other event types)
- Logs show successful trade parsing
- Clean reconnection if disconnect occurs

**Metrics to Collect:**
- Events received per minute
- Parse success rate
- Reconnection count
- Error count

**Result:** _PENDING_


### Test 1.4: Parse Event Data Validation

**Objective:** Verify ParsedTrade objects contain correct data

**Steps:**
1. Capture 10 sample events
2. Verify all fields populated:
   - transaction_hash
   - block_number
   - timestamp
   - maker/taker addresses
   - asset IDs
   - amounts (maker/taker)
   - fee
   - side (BUY/SELL)
   - size_usd
   - price
3. Validate data types (addresses lowercase, Decimals for amounts)

**Expected Result:**
- All fields populated correctly
- No parsing errors
- Maker/taker addresses start with "0x"
- USDC amounts (6 decimals) converted correctly

**Result:** _PENDING_

---

## Phase 2: Database Integration Tests

### Test 2.1: Token ID to Market ID Mapping

**Objective:** Verify IdentifierMapper integration works

**Steps:**
1. Enable market mapping in subscriber
2. Process 20 trades
3. Check how many trades get market_id populated
4. Verify market_id matches token_id correctly

**Expected Result:**
- 80%+ trades mapped to market_id
- No database errors during mapping
- Mapping lookup completes in <100ms

**Command:**
```bash
# Check identifier_tokens table exists
psql $DATABASE_URL -c "SELECT COUNT(*) FROM identifier_tokens LIMIT 5;"

# Check sample mappings
psql $DATABASE_URL -c "
SELECT token_id, market_id
FROM identifier_tokens
ORDER BY created_at DESC
LIMIT 10;
"
```

**Result:** _PENDING_


### Test 2.2: Wallet Trades Storage

**Objective:** Verify trades are stored correctly in wallet_trades table

**Steps:**
1. Run detector for 5 minutes with dry-run=false
2. Query wallet_trades table for new entries
3. Verify data integrity (no NULLs in required fields)
4. Check timestamp format (UTC)

**Expected Result:**
- New trades inserted successfully
- All required fields populated
- No duplicate transactions (unique constraint on tx_hash)

**Command:**
```bash
# Check recent trades
psql $DATABASE_URL -c "
SELECT
  transaction_hash,
  trader_address,
  side,
  size_usd,
  timestamp
FROM wallet_trades
WHERE timestamp > NOW() - INTERVAL '10 minutes'
ORDER BY timestamp DESC
LIMIT 20;
"
```

**Result:** _PENDING_


### Test 2.3: Database Connection Pool Under Load

**Objective:** Ensure database can handle 40 events/sec write load

**Steps:**
1. Monitor connection pool usage
2. Run for 10 minutes
3. Check for connection pool exhaustion errors
4. Verify no DetachedInstanceError (recent fix)

**Expected Result:**
- Connection pool handles load without exhaustion
- No "connection pool limit" errors
- Max connections stay below limit

**Monitoring:**
```bash
# Check Railway logs for connection errors
railway logs -s polytrader-production -f | grep -i "connection"

# Check active connections
psql $DATABASE_URL -c "
SELECT count(*) as active_connections
FROM pg_stat_activity
WHERE datname = current_database();
"
```

**Result:** _PENDING_

---

## Phase 3: API Limits & Cost Validation

### Test 3.1: Infura Credit Consumption Monitoring

**Objective:** Measure actual Infura credit consumption rate

**Steps:**
1. Record starting credit balance in Infura dashboard
2. Run for 1 hour
3. Record ending credit balance
4. Calculate credits/event and daily projection

**Expected Consumption:**
- 1 hour = ~144,000 events
- Free tier = 6,000,000 credits/day = 250,000 credits/hour
- Target: <250,000 credits in 1 hour test

**Monitoring:**
- Dashboard: https://app.infura.io/ (MetaMask login)
- Check "Usage" tab for credit consumption graph

**Result:** _PENDING_


### Test 3.2: Rate Limiting Behavior

**Objective:** Verify Infura doesn't rate limit at our volume

**Steps:**
1. Run for 2 hours continuously
2. Monitor for HTTP 429 errors
3. Check for connection drops
4. Verify reconnection works if rate limited

**Expected Result:**
- No rate limit errors
- If rate limited, exponential backoff works correctly
- Service recovers automatically

**Monitoring:**
```bash
# Watch logs for HTTP 429
railway logs -s insider-detection -f | grep -E "(429|rate.limit)"
```

**Result:** _PENDING_


### Test 3.3: WebSocket Connection Stability

**Objective:** Ensure WebSocket stays connected over time

**Steps:**
1. Run for 24 hours
2. Track connection lifetime
3. Count reconnection events
4. Verify keepalive pings work

**Expected Result:**
- Connection stays alive >1 hour at a time
- Reconnections complete successfully
- No "keepalive timeout" errors (or auto-recovery)

**Metrics to Track:**
- Average connection lifetime
- Reconnections per hour
- Total uptime percentage

**Result:** _PENDING_

---

## Phase 4: Railway Canary Deployment

### Test 4.1: Deploy to Railway with Limited Scope

**Objective:** Deploy to Railway in safe mode before full production

**Steps:**
1. Update Railway environment variables:
   ```
   ALCHEMY_API_KEY=b580b33c230d40cf96a789da4733e61d
   ALCHEMY_POLYGON_WSS_URL=wss://polygon-mainnet.infura.io/ws/v3/b580b33c230d40cf96a789da4733e61d
   ```

2. Scale insider-detection service to 1 replica

3. Monitor logs for 1 hour

4. Validate metrics:
   - Events received/min
   - Parse success rate
   - Database writes/min
   - Error rate

**Railway Commands:**
```bash
# Update environment variables
railway variables set ALCHEMY_API_KEY=b580b33c230d40cf96a789da4733e61d
railway variables set ALCHEMY_POLYGON_WSS_URL=wss://polygon-mainnet.infura.io/ws/v3/b580b33c230d40cf96a789da4733e61d

# Scale up
railway up -s insider-detection --replica 1

# Monitor logs
railway logs -s insider-detection -f
```

**Success Criteria:**
- ✅ Service starts successfully
- ✅ WebSocket connection established
- ✅ Events flowing (2,000-3,000/min)
- ✅ Trades stored in database
- ✅ No error rate >1%
- ✅ Infura credits consumed at expected rate

**Rollback Plan:**
If test fails, immediately:
```bash
# Scale down
railway down -s insider-detection

# Revert to Alchemy (after rate limit expires)
railway variables set ALCHEMY_API_KEY=<old_alchemy_key>
railway variables set ALCHEMY_POLYGON_WSS_URL=<old_alchemy_url>
```

**Result:** _PENDING_


### Test 4.2: Extended Canary (24 hours)

**Objective:** Validate stability over full day

**Steps:**
1. Continue monitoring canary deployment
2. Check at 6h, 12h, 18h, 24h intervals
3. Verify no degradation over time
4. Review Infura credit consumption trend

**Checkpoints:**

| Time | Events Received | Credit Consumption | Errors | Status |
|------|----------------|-------------------|--------|--------|
| 0h | 0 | 0 | 0 | START |
| 6h | ~518,400 | <1.5M credits | <10 | _PENDING_ |
| 12h | ~1,036,800 | <3M credits | <20 | _PENDING_ |
| 18h | ~1,555,200 | <4.5M credits | <30 | _PENDING_ |
| 24h | ~3,456,000 | <6M credits | <50 | _PENDING_ |

**Success Criteria:**
- Daily credit usage stays within free tier (6M credits)
- Error rate <0.1%
- No service crashes
- Database healthy

**Result:** _PENDING_

---

## Phase 5: Production Deployment

### Test 5.1: Full Production Cutover

**Objective:** Switch all traffic to Infura permanently

**Prerequisites:**
- ✅ All Phase 1-4 tests passing
- ✅ 24-hour canary successful
- ✅ Infura credits within budget

**Steps:**
1. Verify environment variables are set correctly
2. Confirm insider-detection service is running
3. Remove Alchemy API keys from Railway (optional)
4. Update documentation

**Deployment Checklist:**
- [ ] All test phases completed
- [ ] Railway environment variables verified
- [ ] Service scaled to 1 replica
- [ ] Monitoring dashboard configured
- [ ] Alert thresholds set (error rate, credit usage)
- [ ] Runbook updated with Infura endpoints

**Result:** _PENDING_


### Test 5.2: Post-Deployment Monitoring (Week 1)

**Objective:** Ensure production stability over first week

**Daily Checkpoints:**
- Credit consumption trend
- Error rate
- Event processing rate
- Database growth rate

**Weekly Review:**
- Total events processed
- Total Infura credits used
- Any incidents or outages
- Cost projection for month

**Success Criteria:**
- Cost stays within $0-50/month
- 99.9% uptime
- <0.1% error rate
- All events processed successfully

**Result:** _PENDING_

---

## Rollback Procedures

### Scenario 1: Infura Rate Limiting

**Symptoms:** HTTP 429 errors, connection drops

**Action:**
1. Check Infura dashboard for credit exhaustion
2. If free tier exceeded, upgrade to Developer plan ($50/month)
3. If quota issue, contact Infura support

### Scenario 2: Topic Filtering Breaks

**Symptoms:** Receiving non-OrderFilled events

**Action:**
1. Verify topic hash in logs
2. Check Infura documentation for changes
3. Implement client-side filtering as fallback
4. Investigate alternative providers

### Scenario 3: Service Instability

**Symptoms:** Frequent crashes, high error rate

**Action:**
1. Scale down to 0 replicas immediately
2. Review Railway logs for root cause
3. Consider reverting to Alchemy (if rate limit cleared)
4. Fix issues in dev environment before redeploying

---

## Success Metrics

### Technical Metrics

| Metric | Target | Measurement |
|--------|--------|-------------|
| Topic Filtering Accuracy | 100% OrderFilled | Event type distribution |
| Event Processing Rate | 40/sec | Events/min in logs |
| Parse Success Rate | >99% | Parsed trades / total events |
| Database Write Success | >99.9% | Successful inserts / attempts |
| WebSocket Uptime | >99.5% | Connection time / total time |
| Error Rate | <0.1% | Errors / total events |

### Cost Metrics

| Metric | Target | Measurement |
|--------|--------|-------------|
| Daily Infura Credits | <6M (free tier) | Infura dashboard |
| Monthly Cost | $0-50 | Billing projection |
| Cost per Million Events | <$0.50 | Monthly cost / total events |

### Operational Metrics

| Metric | Target | Measurement |
|--------|--------|-------------|
| Latency (event to storage) | <5s | Timestamp diffs |
| Reconnection Recovery Time | <30s | Time between disconnect and recovery |
| Alert Response Time | <15min | Time to acknowledge alerts |

---

## Next Steps

**Immediate (Today):**
1. ✅ Create test plan document
2. ⏳ Run Test 1.2: Configuration Loading
3. ⏳ Run Test 1.3: Local Integration Test (5 min)
4. ⏳ Run Test 1.4: Parse Event Validation

**Short-term (This Week):**
1. Complete Phase 2: Database Integration Tests
2. Complete Phase 3: API Limits & Cost Validation
3. Deploy Phase 4: Railway Canary (1 hour)
4. If successful, extend to 24-hour canary

**Long-term (Next Week):**
1. Production cutover if canary successful
2. Week 1 monitoring and optimization
3. Document lessons learned
4. Update runbooks with Infura procedures

---

## Open Questions

1. **Client-side filtering fallback:** Should we implement client-side filtering as a safety net?
   - **Decision:** Not needed if topic filtering works consistently

2. **Alchemy account status:** Can we remove Alchemy rate limit or wait it out?
   - **Decision:** Wait for limit to expire, keep as backup provider

3. **Infura free tier sustainability:** What if we exceed 6M credits/day?
   - **Decision:** Upgrade to Developer plan ($50/month) - within budget

4. **Multi-provider strategy:** Should we support multiple providers simultaneously?
   - **Decision:** Not needed now, can revisit if single provider becomes unreliable

---

## Contact Information

- **Infura Support:** https://support.infura.io/
- **Infura Dashboard:** https://app.infura.io/ (MetaMask login)
- **API Key:** b580b33c230d40cf96a789da4733e61d
- **Railway Project:** polytrader-production
- **Railway Service:** insider-detection

---

**Document Version:** 1.0
**Last Updated:** 2026-02-24
**Owner:** Development Team
**Status:** Testing in progress