# Polymarket API Documentation for Agents

**Version**: 1.0  
**Date**: January 17, 2026  
**Author**: Data Engineering Agent

---

## 📋 Table of Contents

1. [Quick Reference](#quick-reference)
2. [API Endpoints](#api-endpoints)
3. [Data Model](#data-model)
4. [Best Practices](#best-practices)
5. [Common Patterns](#common-patterns)
6. [Troubleshooting](#troubleshooting)

---

## 🎯 Quick Reference

### Working Endpoints (Verified ✅)

| Endpoint | Purpose | Auth | Rate Limit | Status |
|----------|---------|------|------------|--------|
| **Data API /trades** | Real-time trades | No | ~0.2s | ✅ BEST |
| Gamma API /events | Market discovery | No | Normal | ✅ Good |
| Gamma API /markets | Market details | No | Normal | ✅ Good |
| CLOB API /book | Orderbook | No | Normal | ✅ Good |
| CLOB API /price | Current price | No | Normal | ✅ Good |

### Not Working (Tested ❌)

| Endpoint | Issue | Alternative |
|----------|-------|-------------|
| CLOB API /prices-history | Returns empty | Use /trades |
| CLOB API /markets | Only old markets | Use Gamma /events |

---

## 🔌 API Endpoints

### 1. Data API (PRIMARY DATA SOURCE) ⭐⭐⭐

**Base URL**: `https://data-api.polymarket.com`

#### GET /trades

**Purpose**: Real-time trade feed with historical data

**Parameters**:
- `limit` (integer): Max trades to return (default: 1000, max: ~1000)
- `offset` (integer): Pagination offset

**Response**:
```json
[
  {
    "conditionId": "0x...",
    "asset": "token_id",
    "price": 0.56,
    "size": 1.89,
    "timestamp": 1768679278,
    "side": "BUY",
    "title": "Market question",
    "slug": "market-slug",
    "outcome": "Yes",
    "outcomeIndex": 0,
    "transactionHash": "0x..."
  }
]
```

**Key Features**:
- ✅ No authentication required
- ✅ Returns 1000+ trades per request
- ✅ Includes market metadata
- ✅ Real-time updates
- ✅ Covers 689+ active markets

**Example**:
```bash
curl "https://data-api.polymarket.com/trades?limit=100"
```

**Use Cases**:
1. **Historical data** - Paginate through all trades
2. **OHLCV construction** - Build bars from raw trades
3. **Market discovery** - Find active markets by trade activity
4. **Volume analysis** - Calculate trading volumes

**Rate Limiting**: ~0.2s between requests recommended

---

### 2. Gamma API (MARKET DISCOVERY)

**Base URL**: `https://gamma-api.polymarket.com`

#### GET /events

**Purpose**: Discover markets and events

**Parameters**:
- `active` (boolean): Filter for active markets (`true`)
- `closed` (boolean): Exclude closed markets (`false`)
- `limit` (integer): Max results (default: 100)
- `offset` (integer): Pagination offset
- `series_id` (integer): Filter by sports league
- `tag_id` (integer): Filter by category
- `order` (string): Sort field (`startTime`, `volume`, etc.)
- `ascending` (boolean): Sort direction

**Important Filters**:
```bash
# Get ACTIVE, OPEN markets (recommended)
?active=true&closed=false

# Get sports by league
?series_id=10345&active=true&closed=false

# Get by category/tag
?tag_id=2&active=true&closed=false
```

**Response**:
```json
[
  {
    "id": "event_id",
    "slug": "event-slug",
    "question": "Will X happen?",
    "markets": [
      {
        "id": "market_id",
        "slug": "market-slug",
        "question": "Market question",
        "outcomes": ["Yes", "No"],
        "outcomePrices": ["0.45", "0.55"],
        "clobTokenIds": ["token_1", "token_2"]
      }
    ]
  }
]
```

**Example**:
```bash
# Get active events
curl "https://gamma-api.polymarket.com/events?active=true&closed=false&limit=10"
```

#### GET /markets

**Purpose**: Get detailed market information

**Parameters**:
- `slug` (string): Market slug
- `id` (string): Market ID
- `limit` (integer): Max results
- `offset` (integer): Pagination

**Response**: Same as market object in /events

**Example**:
```bash
curl "https://gamma-api.polymarket.com/markets?slug=bitcoin-100k-2025"
```

#### GET /sports

**Purpose**: List available sports leagues

**Response**:
```json
[
  {
    "id": 10345,
    "name": "NBA",
    "slug": "nba"
  }
]
```

#### GET /tags

**Purpose**: List market categories/tags

**Parameters**:
- `limit` (integer): Max results

**Response**:
```json
[
  {
    "id": 2,
    "label": "Politics",
    "slug": "politics"
  }
]
```

---

### 3. CLOB API (TRADING & PRICES)

**Base URL**: `https://clob.polymarket.com`

#### GET /price

**Purpose**: Get current price for a token

**Parameters**:
- `token_id` (string, required): CLOB token ID
- `side` (string): `buy` or `sell`

**Response**:
```json
{
  "price": "0.56",
  "timestamp": 1768679278
}
```

**Example**:
```bash
curl "https://clob.polymarket.com/price?token_id=TOKEN_ID&side=buy"
```

#### GET /book

**Purpose**: Get orderbook for a token

**Parameters**:
- `token_id` (string, required): CLOB token ID

**Response**:
```json
{
  "timestamp": 1768679278,
  "market": "market_id",
  "asset": "token_id",
  "bids": [
    {"price": "0.55", "size": "100.5"},
    {"price": "0.54", "size": "250.0"}
  ],
  "asks": [
    {"price": "0.56", "size": "150.0"},
    {"price": "0.57", "size": "200.0"}
  ]
}
```

**Example**:
```bash
curl "https://clob.polymarket.com/book?token_id=TOKEN_ID"
```

#### GET /midpoint

**Purpose**: Get midpoint price

**Parameters**:
- `market` (string): Market ID
- `asset` (string): Token ID

**Response**:
```json
{
  "midpoint": "0.555"
}
```

#### GET /prices-history ❌

**Status**: NOT WORKING

**Issue**: Returns empty arrays for all tested markets (old and active)

**Tested**:
- 200+ old markets (2021-2024): Empty
- 10+ active markets (2026): Empty
- Multiple intervals (max, 1d, 1h): All empty

**Alternative**: Use Data API `/trades` to build historical data

---

## 📊 Data Model

### Hierarchy

```
Event (top-level)
  └─ Market (tradable binary outcome)
      └─ Outcomes (Yes/No)
          └─ CLOB Token IDs (tradable tokens)
```

### Example Structure

```json
{
  "event": {
    "id": "event_123",
    "question": "Will Bitcoin reach $100k in 2025?",
    "markets": [
      {
        "id": "market_456",
        "question": "By March 2025?",
        "outcomes": ["Yes", "No"],
        "outcomePrices": ["0.20", "0.80"],
        "clobTokenIds": [
          "TOKEN_ID_YES",
          "TOKEN_ID_NO"
        ]
      }
    ]
  }
}
```

### Key Identifiers

1. **conditionId** (from /trades): Unique market identifier (hash)
2. **market_id** (from Gamma): Numeric or hash market ID
3. **clobTokenId**: Unique token ID for each outcome
4. **asset**: Same as clobTokenId

### Mapping

```
conditionId (trades) → market_id (our DB)
asset (trades) → clobTokenId (Gamma) → outcome token
```

---

## 💡 Best Practices

### 1. Market Discovery

**Recommended Approach**:
```bash
# Step 1: Get active events
GET /events?active=true&closed=false&limit=100

# Step 2: Extract market details
- Parse markets array from each event
- Extract clobTokenIds and outcomes
- Map to database

# Step 3: Filter by activity
- Use /trades to identify active markets
- Focus on markets with recent trades
```

**DO**:
- ✅ Use `active=true&closed=false` for live markets
- ✅ Check trades API for actual activity
- ✅ Filter by series_id for sports
- ✅ Use tag_id for categories

**DON'T**:
- ❌ Rely on CLOB /markets (returns old markets)
- ❌ Use /prices-history (returns empty)
- ❌ Assume all Gamma markets are active

### 2. Data Collection

**Primary Method** (RECOMMENDED):
```python
# Use Data API /trades
trades = fetch_trades(limit=1000, offset=0)

# Build OHLCV from trades
ohlcv_bars = build_ohlcv(trades, interval=5m)

# Sync markets to database
sync_markets_from_trades(trades)
```

**Why This Works**:
- ✅ Guaranteed to have data
- ✅ Covers all active markets
- ✅ Real-time updates
- ✅ Build any timeframe

**Alternative Methods**:
1. WebSocket (for real-time only)
2. Manual polling of /price (inefficient)
3. Orderbook snapshots (not historical)

### 3. Rate Limiting

**Recommended Delays**:
- Data API /trades: 0.2s between requests
- Gamma API: 0.1s between requests
- CLOB API: 0.1s between requests

**Batch Processing**:
- Fetch 1000 trades per request
- Process in batches
- Use pagination for large datasets

### 4. Error Handling

**Common Errors**:
```python
# 1. Empty clobTokenIds
if not clob_token_ids:
    # Market not tradable yet
    skip_market()

# 2. JSON string fields
if isinstance(outcomes, str):
    outcomes = json.loads(outcomes)

# 3. Missing market in database
if not market:
    # Sync from trades first
    sync_market_from_trade(trade)
```

---

## 🔄 Common Patterns

### Pattern 1: Discover Active Markets

```python
import httpx

client = httpx.Client()

# Get active events
response = client.get(
    'https://gamma-api.polymarket.com/events',
    params={
        'active': 'true',
        'closed': 'false',
        'limit': 100
    }
)

events = response.json()

# Extract markets with clobTokenIds
active_markets = []
for event in events:
    for market in event.get('markets', []):
        clob_ids = market.get('clobTokenIds', [])
        if clob_ids:
            active_markets.append(market)
```

### Pattern 2: Collect Historical Trades

```python
def collect_trades(total_trades=50000):
    all_trades = []
    offset = 0
    
    while len(all_trades) < total_trades:
        response = client.get(
            'https://data-api.polymarket.com/trades',
            params={'limit': 1000, 'offset': offset}
        )
        
        trades = response.json()
        if not trades:
            break
            
        all_trades.extend(trades)
        offset += len(trades)
        
        time.sleep(0.2)  # Rate limiting
    
    return all_trades
```

### Pattern 3: Build OHLCV Bars

```python
from collections import defaultdict

def build_ohlcv(trades, interval_minutes=5):
    # Group by market and time bucket
    market_bars = defaultdict(lambda: defaultdict(list))
    
    for trade in trades:
        condition_id = trade['conditionId']
        timestamp = trade['timestamp']
        price = float(trade['price'])
        size = float(trade['size'])
        
        # Calculate bucket
        bucket = (timestamp // (interval_minutes * 60)) * (interval_minutes * 60)
        
        market_bars[condition_id][bucket].append({
            'price': price,
            'size': size
        })
    
    # Build bars
    ohlcv = {}
    for market_id, buckets in market_bars.items():
        bars = []
        for bucket_ts, bucket_trades in sorted(buckets.items()):
            prices = [t['price'] for t in bucket_trades]
            sizes = [t['size'] for t in bucket_trades]
            
            bars.append({
                'timestamp': bucket_ts,
                'open': prices[0],
                'high': max(prices),
                'low': min(prices),
                'close': prices[-1],
                'volume': sum(sizes)
            })
        
        ohlcv[market_id] = bars
    
    return ohlcv
```

### Pattern 4: Sync Markets from Trades

```python
def sync_markets_from_trades(trades):
    # Extract unique markets
    markets = {}
    for trade in trades:
        condition_id = trade['conditionId']
        if condition_id not in markets:
            markets[condition_id] = {
                'id': condition_id,
                'question': trade['title'],
                'slug': trade['slug'],
                'outcome': trade['outcome'],
                'asset': trade['asset']
            }
    
    # Save to database
    for market_id, data in markets.items():
        market = Market(
            id=market_id,
            question=data['question'],
            slug=data['slug'],
            # ... other fields
        )
        market_repo.create(market)
        
        outcome = Outcome(
            id=f"{market_id}-{data['asset'][:8]}",
            market_id=market_id,
            name=data['outcome'],
            clob_token_id=data['asset']
        )
        outcome_repo.create(outcome)
```

---

## 🔧 Troubleshooting

### Issue 1: Empty Price History

**Problem**: `/prices-history` returns empty

**Solution**: Use `/trades` instead
```bash
# Don't use this:
GET /prices-history?market=ID&interval=max  # Returns []

# Use this instead:
GET /trades?limit=1000  # Returns real trades
```

### Issue 2: No Active Markets Found

**Problem**: Gamma API returns old markets

**Solution**: Use proper filters
```bash
# Wrong:
GET /events?limit=100

# Right:
GET /events?active=true&closed=false&limit=100
```

### Issue 3: Missing clobTokenIds

**Problem**: Markets don't have tradable tokens

**Solution**: Get detailed market info
```bash
# Get full market details
GET /markets?slug=market-slug

# Check clobTokenIds field
# If empty, market not tradable yet
```

### Issue 4: Foreign Key Violations

**Problem**: Outcomes inserted before markets

**Solution**: Use proper transaction order
```python
# Create market first
market_repo.create(market)
session.flush()  # Ensure in DB

# Then create outcomes
outcome_repo.create(outcome)
session.commit()
```

---

## 📚 Production Scripts

### Available Tools

1. **`collect_trades_to_db.py`** ⭐
   - Collect trades and save to database
   - Build OHLCV bars
   - Sync markets automatically

2. **`collect_trades_to_ohlcv.py`**
   - Convert trades to OHLCV
   - Save to JSON
   - Analysis and reporting

3. **`explore_data_api.py`**
   - Discover API endpoints
   - Test functionality
   - Generate reports

### Quick Start

```bash
# Collect 50K trades to database
python scripts/collect_trades_to_db.py --trades 50000 --interval 5m

# Collect 100K trades to JSON
python scripts/collect_trades_to_ohlcv.py --trades 100000 --interval 5m --output data.json

# Explore API
python scripts/explore_data_api.py --verbose
```

---

## 🎓 Key Learnings

### What Works ✅

1. **Data API /trades**
   - Most reliable source
   - Complete coverage
   - Real-time + historical

2. **Gamma API for discovery**
   - Good for finding markets
   - Use `active=true&closed=false`
   - Check clobTokenIds

3. **CLOB API for current data**
   - `/price` for current prices
   - `/book` for orderbook
   - Good for real-time

### What Doesn't Work ❌

1. **CLOB /prices-history**
   - Returns empty for all markets
   - Not reliable for historical data
   - Use /trades instead

2. **CLOB /markets**
   - Returns only old markets (2021-2024)
   - No current markets (2026)
   - Use Gamma /events instead

3. **Assuming data availability**
   - Not all markets have trades
   - Some markets just created
   - Always check for actual data

### Best Approach

```
1. Discover markets: Gamma API /events (active=true&closed=false)
2. Get trades: Data API /trades (pagination)
3. Build OHLCV: From raw trades
4. Real-time: WebSocket or polling /trades
5. Current prices: CLOB /price (if needed)
```

---

## 📞 Support & Resources

### Documentation
- Official Docs: https://docs.polymarket.com
- This Guide: `docs/POLYMARKET_API_GUIDE.md`

### Internal Tools
- `scripts/collect_trades_to_db.py` - Data collection
- `scripts/explore_data_api.py` - API exploration
- `DATA_COLLECTION_BREAKTHROUGH.md` - Full investigation report

### For Questions
- Check troubleshooting section first
- Review investigation reports
- Test with exploration scripts

---

**Last Updated**: January 17, 2026  
**Version**: 1.0  
**Status**: Production Ready ✅
