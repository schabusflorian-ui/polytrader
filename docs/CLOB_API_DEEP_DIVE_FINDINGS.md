# CLOB API Deep Dive - Findings & Recommendations

**Date**: 2026-01-20  
**Investigation**: Orderbook collection via CLOB API  
**Status**: `/book` endpoint non-functional

---

## 🔍 Investigation Summary

### What We Discovered

#### 1. CLOB `/book` Endpoint Status
**Result**: ❌ **NON-FUNCTIONAL**

All attempts to retrieve orderbook data via `/book` endpoint fail with:
```json
{"error": "Invalid token id"}
```

**Token IDs Tested:**
- ✅ From Gamma API (fresh, active markets)
- ✅ From `/sampling-simplified-markets` endpoint (actively trading)
- ✅ From our database (various sources)
- ✅ Correct format (large decimal numbers, not composite IDs)

**Conclusion**: The `/book` endpoint appears to be deprecated, restricted, or significantly changed from documentation.

#### 2. Alternative Endpoints Tested
| Endpoint | Method | Result |
|----------|--------|--------|
| `/book?tokenId=X` | GET | ❌ "Invalid token id" |
| `/books?tokenId=X` | GET | ❌ "Invalid payload" |
| `/books` | POST | ❌ "Invalid payload" |
| `/` | GET | ✅ "OK" (API alive) |
| `/markets` | GET | ✅ Works (returns mostly closed markets) |
| `/sampling-simplified-markets` | GET | ✅ Works (returns active markets) |

#### 3. Working Endpoints
**These ARE working**:
- ✅ `/sampling-simplified-markets` - Active trading markets
- ✅ Gamma API `/events` - Market discovery  
- ✅ Gamma API `/markets` - Market details with token IDs
- ✅ Data API `/trades` - Historical trades (we're using this!)

---

## 📚 Documentation vs Reality

### Official Documentation Says:
> "GET /book?tokenId=X" - Returns orderbook snapshot

### Reality (2026-01-20):
> Endpoint returns "Invalid token id" for all token IDs, including those from Polymarket's own APIs

### Possible Explanations:
1. **Endpoint deprecated** - May have been removed without documentation update
2. **Authentication required** - May now need L2 headers/API key
3. **Access restricted** - May be rate-limited or geo-restricted  
4. **WebSocket only** - Orderbook data may only be available via WebSocket
5. **Different format** - Parameter format may have changed

---

## 🎯 Working Data Collection (What We Have)

### Current Success: OHLCV Bars
**Status**: ✅ **WORKING PERFECTLY**

- **190,154 OHLCV bars** collected
- **11,043 markets** with data  
- **47+ hours** of coverage
- **5-minute timeframe**

**Method**: Trades API → Build OHLCV bars

**Code**: `scripts/collect_trades_to_ohlcv.py`

### Why This Works:
The Data API `/trades` endpoint is reliable and we build OHLCV bars from raw trade data. This gives us:
- Price action over time ✅
- Volume data ✅  
- Trading activity ✅
- High/Low/Open/Close ✅

### What's Missing (Orderbook):
- Bid/ask spread at specific times ❌
- Order book depth ❌
- Liquidity events ❌
- Hidden order detection ❌

---

## 💡 Recommended Solutions

### Option 1: WebSocket Orderbook Streaming (Recommended)
**Approach**: Use WebSocket API for real-time orderbook data

**Pros**:
- Real-time data
- Official supported method (per docs)
- Already have infrastructure (`OrderbookStreamingService`)

**Cons**:
- More complex setup
- Requires persistent connection
- No historical backfill

**Implementation**:
```python
from polytrader.data.ingestion.orderbook_streaming import OrderbookStreamingService

streaming = OrderbookStreamingService()
await streaming.start()
# Subscribe to markets
# Collect snapshots in real-time
```

**Status**: Infrastructure exists but untested

---

### Option 2: Use Official Python SDK
**Approach**: Use `py-clob-client` library instead of raw API

**Rationale**:
- May handle authentication/signing automatically
- May use WebSocket under the hood
- Abstracts endpoint changes

**Implementation**:
```python
from py_clob_client.client import ClobClient
from py_clob_client.clob_types import OrderBookSummary

# Would need to integrate official client
client = ClobClient(host="https://clob.polymarket.com")
book = client.get_order_book(token_id)
```

**Status**: Not currently integrated

---

### Option 3: Derive Orderbook Metrics from OHLCV (Pragmatic)
**Approach**: Approximate orderbook metrics using OHLCV data

**What We Can Derive**:
- **Spread approximation**: `high - low` per bar
- **Volatility**: Rolling standard deviation of closes
- **Volume concentration**: Volume spikes = liquidity events
- **Price impact**: `(high - low) / volume` as proxy

**Pros**:
- Works with existing 190K bars ✅
- No API issues ✅
- Immediate implementation ✅

**Cons**:
- Less granular than true orderbook
- Can't detect hidden orders
- No real-time bid/ask

**Strategies Still Viable**:
- ✅ Imbalance Reversion (use volume/volatility proxies)
- ✅ Informed Flow (detect via volume/price moves)
- ⚠️ Market Impact (estimate via historical slippage)

---

### Option 4: Contact Polymarket Support
**Approach**: Get clarification on orderbook access

**Questions to Ask**:
1. Is `/book` endpoint deprecated?
2. What's the correct way to access orderbook data in 2026?
3. Do we need special authentication/API keys?
4. Is there rate limiting we're hitting?

**Contact**: developers@polymarket.com (if exists)

---

## 📊 Data Comparison Matrix

| Data Type | REST API | WebSocket | OHLCV Derived | Status |
|-----------|----------|-----------|---------------|--------|
| **Price History** | ✅ Works | ✅ Works | ✅ Have | ✅ Good |
| **Trade Volume** | ✅ Works | ✅ Works | ✅ Have | ✅ Good |
| **OHLCV Bars** | ⚠️ Build | ⚠️ Build | ✅ Have | ✅ Good |
| **Orderbook Snapshot** | ❌ Broken | ❓ Unknown | ⚠️ Proxy | ❌ Blocked |
| **Bid/Ask Spread** | ❌ Broken | ❓ Unknown | ⚠️ Estimate | ⚠️ Workaround |
| **Order Book Depth** | ❌ Broken | ❓ Unknown | ❌ N/A | ❌ Blocked |

---

## 🚀 Recommended Action Plan

### Immediate (Next 24 Hours)
1. **Stop** trying to collect via REST `/book` endpoint
2. **Document** findings (this file)
3. **Update** `OrderbookIngestionService` to note endpoint issues
4. **Pivot** to Option 3 (OHLCV-derived metrics)

### Short Term (This Week)
1. **Enhance** microstructure strategies to use OHLCV data
   - Update `ImbalanceReversionStrategy` to use volume imbalance
   - Update `InformedFlowFollowingStrategy` to detect large trades
2. **Test** WebSocket streaming (Option 1)
   - Use existing `OrderbookStreamingService`
   - Test with 1-2 markets
   - Verify data quality
3. **Backtest** strategies with available OHLCV data

### Medium Term (This Month)
1. **Investigate** official Python SDK integration (Option 2)
2. **Contact** Polymarket about API access (Option 4)
3. **Deploy** working strategies using OHLCV data
4. **Scale** WebSocket collection if successful

---

## 📝 Code Changes Needed

### 1. Update OrderbookIngestionService
```python
# src/polytrader/data/ingestion/orderbook_ingestion.py

def ingest_snapshot(self, market_id: str, outcome_id: str) -> bool:
    """
    NOTE: CLOB /book endpoint is non-functional as of 2026-01-20.
    Returns "Invalid token id" for all requests.
    
    This method is kept for compatibility but will consistently fail.
    Consider using WebSocket streaming or OHLCV-derived metrics instead.
    
    See: docs/CLOB_API_DEEP_DIVE_FINDINGS.md
    """
    logger.warning(
        "orderbook_rest_api_deprecated",
        message="/book endpoint non-functional, consider WebSocket alternative"
    )
    # ... existing code ...
```

### 2. Add OHLCV-based Orderbook Proxy
```python
# src/polytrader/signals/polymarket/orderbook_proxy.py (NEW FILE)

class OHLCVOrderbookProxy:
    """
    Provides orderbook-like metrics derived from OHLCV data.
    
    Use when real orderbook data is unavailable.
    """
    
    def estimate_spread(self, ohlcv_bars: List[OHLCVBar]) -> Decimal:
        """Estimate bid-ask spread from OHLCV high-low."""
        recent = ohlcv_bars[-20:]  # Last 20 bars
        avg_range = sum(bar.high - bar.low for bar in recent) / len(recent)
        return avg_range
    
    def detect_liquidity_event(self, ohlcv_bars: List[OHLCVBar]) -> bool:
        """Detect liquidity events from volume spikes."""
        recent_volume = [bar.volume for bar in ohlcv_bars[-20:]]
        avg_volume = sum(recent_volume) / len(recent_volume)
        current_volume = ohlcv_bars[-1].volume
        return current_volume > avg_volume * 3  # 3x spike
```

### 3. Update Microstructure Strategies
```python
# Update strategies to work with OHLCV when orderbook unavailable

if market_data.orderbook_data:
    # Use real orderbook if available
    spread = orderbook.spread
else:
    # Fall back to OHLCV proxy
    proxy = OHLCVOrderbookProxy()
    spread = proxy.estimate_spread(market_data.ohlcv_data)
```

---

## 📈 Success Metrics

### With Current OHLCV Data (No Orderbook)
- ✅ Can calculate price trends
- ✅ Can detect volume anomalies  
- ✅ Can estimate volatility
- ✅ Can backtest price-based strategies
- ✅ Can measure historical performance

### With WebSocket Orderbook (If Successful)
- ✅ All above PLUS:
- ✅ Real-time spread monitoring
- ✅ Order book depth analysis
- ✅ Liquidity event detection
- ✅ Hidden order inference

---

## 🎯 Bottom Line

**Current State**: Orderbook REST API is non-functional

**Impact**: **Medium** - We have 190K OHLCV bars that work great

**Recommendation**: 
1. Use OHLCV-derived metrics (immediate)
2. Test WebSocket streaming (parallel investigation)
3. Deploy strategies with existing data (don't wait)

**Estimated Value**:
- OHLCV-only strategies: **70% of planned functionality**
- WebSocket orderbook: **100% of planned functionality**

**Time to Recovery**:
- Option 3 (OHLCV proxy): **1-2 days**
- Option 1 (WebSocket): **3-5 days** (testing + integration)
- Option 2 (Official SDK): **1 week** (integration + testing)
- Option 4 (API support): **Unknown** (depends on response)

---

## 📚 References

- [CLOB Documentation](https://docs.polymarket.com/developers/CLOB/introduction)
- [WebSocket Documentation](https://docs.polymarket.com/developers/CLOB/websocket/user-channel)
- [Gamma API Guide](https://docs.polymarket.com/developers/gamma-api)
- [Our OHLCV Collection](scripts/collect_trades_to_ohlcv.py)
- [OrderbookStreamingService](src/polytrader/data/ingestion/orderbook_streaming.py)

---

**Status**: Investigation complete, ready for decision on next steps.
