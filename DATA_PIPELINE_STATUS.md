# Data Pipeline Status - What's Connected vs What's Needed

**Date:** 2026-01-21  
**Issue:** Most strategies can't generate signals due to missing data

---

## Current Data Availability

### ✅ Connected & Working

| Data Source | Status | Coverage | Used By |
|-------------|--------|----------|---------|
| **Gamma API** | ✅ Live | 500 markets | All agents |
| **Outcome Prices** | ✅ Live | All markets | Agent 01, 03 |
| **Market Metadata** | ✅ Live | All markets | All agents |
| **OHLCV Historical** | ✅ DB | 190K+ bars | Not loaded into MarketData |

### ❌ Not Connected

| Data Source | Status | Impact | Blocks |
|-------------|--------|--------|--------|
| **Orderbook Snapshots** | ❌ Empty DB | No microstructure data | Agent 06 (4 strategies) |
| **Whale Tracker** | ❌ Not running | No large trade data | Agent 02, 04 (8 strategies) |
| **Sentiment Data** | ❌ Not connected | No sentiment signals | Agent 02 (4 strategies) |
| **OHLCV in MarketData** | ❌ Not loaded | No price history | Agent 05 (3 strategies) |

---

## Strategy Breakdown by Data Needs

### Can Work Now (5 strategies)

**Agent 01 - Value Hunter**
- ✅ `value_based_market_selection` - Uses outcome prices
- ✅ `clear_win_detection` - Uses outcome prices

**Agent 03 - Arbitrage Specialist**
- ✅ `statistical_arbitrage` - Uses outcome prices
- ⚠️ `correlation_arbitrage` - Needs multiple markets (works but needs more data)
- ⚠️ `cross_platform_arbitrage` - Needs Kalshi integration

---

### Cannot Work - Missing Data (15 strategies)

**Agent 02 - Sentiment Trader (4 strategies) ❌**
```python
# All check for whale_activity first:
if not market_data.whale_activity:
    return StrategyResult(signals=[], confidence=0.0)
```
- `sentiment_divergence`
- `contrarian_reversal`
- `sentiment_mean_reversion`
- `volatility_sentiment`

**Needs:** Whale tracker + sentiment data

---

**Agent 04 - Information Edge (4 strategies) ❌**
```python
# All check for whale_tracker_data:
if not context.whale_tracker_data:
    return empty
```
- `information_asymmetry`
- `whale_following`
- `information_flow`
- `predictive_orderflow`

**Needs:** Whale tracker integration

---

**Agent 05 - Timing Master (3 strategies) ❌**
```python
# All check for OHLCV data:
if not market_data.ohlcv:
    return empty
```
- `time_decay_strategy`
- `temporal_pattern_strategy`
- `optimal_timing_strategy`

**Needs:** Load OHLCV into MarketData from existing DB

---

**Agent 06 - Market Maker (4 strategies) ⚠️**
```python
# Orderflow strategies check for snapshots:
if not orderbook_snapshots:
    # Falls back to OHLCV proxy (works but suboptimal)
```
- `orderflow_strategy` - Needs orderbook snapshots
- `spread_capture_strategy` - Can work with outcome prices
- `liquidity_farming_strategy` - Can work with outcome prices
- `bonding_strategy` - Can work with outcome prices

**Needs:** Orderbook collection running (optional - has fallback)

---

## Priority Fixes

### HIGH PRIORITY - Enable 7 More Strategies

**1. Load OHLCV into MarketData** → Enables Agent 05 (3 strategies)

Current: 190K+ OHLCV bars in DB  
Issue: Not loaded into `MarketData.ohlcv` during analysis

```python
# In deploy_all_agents_paper_trading.py
# After creating market_data:
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository

ohlcv_repo = OHLCVBarRepository(db)
recent_bars = ohlcv_repo.get_recent_bars(
    market_id=mock_market.id,
    limit=100  # Last 100 bars (8+ hours of 5min data)
)
market_data.ohlcv = recent_bars
```

**Impact:** Agent 05 can immediately start generating timing signals

---

**2. Connect Whale Tracker** → Enables Agents 02 & 04 (8 strategies)

Current: Whale tracker code exists  
Issue: Not running/integrated

Steps:
1. Start whale tracker collection
2. Add `whale_tracker_data` to `StrategyContext`
3. Add `whale_activity` to `MarketData`

**Impact:** 8 strategies (40% of total!) can start working

---

### MEDIUM PRIORITY - Enhance Existing

**3. Start Orderbook Collection** → Enhances Agent 06 (4 strategies)

Current: Has OHLCV proxy fallback  
Enhancement: Real orderbook data for better signals

Note: CLOB REST API `/book` endpoint is non-functional, need WebSocket

---

### LOW PRIORITY - Future

**4. Sentiment Data Integration**
**5. Kalshi Integration for cross-platform arb**

---

## Implementation Plan

### Phase 1: Quick Win - OHLCV Loading (30 min)
```bash
# Modify deploy_all_agents_paper_trading.py
# Add OHLCV repository and load recent bars
# → Enables Agent 05 immediately
```

### Phase 2: Whale Tracker (2-3 hours)
```bash
# Start whale tracker collection
# Integrate into paper trading orchestrator  
# → Enables Agents 02 & 04
```

### Phase 3: Orderbook Collection (4+ hours)
```bash
# Implement WebSocket orderbook streaming
# OR use OHLCV proxy (already working)
```

---

## Expected Impact After Fixes

| Phase | Strategies Working | % of Total |
|-------|-------------------|------------|
| **Current** | 5/20 | 25% |
| **+ OHLCV** | 8/20 | 40% |
| **+ Whale Tracker** | 16/20 | 80% |
| **+ Orderbook** | 20/20 | 100% |

---

## Bottom Line

**Problem:** Only 5/20 strategies can work with current data pipeline  
**Solution:** Connect existing data sources (OHLCV, whale tracker)  
**Impact:** Will enable 11 additional strategies (55% increase!)

**Quick wins available** - OHLCV data is already in DB, just needs loading!
