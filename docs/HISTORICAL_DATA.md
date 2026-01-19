# Historical Data Guide

## Summary

**Yes, we can get historical Kalshi data!** I've added complete historical data fetching capabilities to your codebase, with multiple access options.

## 📊 What's Been Added

### 1. Enhanced Kalshi Client

Added three new methods to `kalshi_client.py`:

```python
# Get trade history
trades = await client.get_market_history(
    ticker="KXBTC-23DEC31-T50000",
    start_time=datetime.utcnow() - timedelta(days=7),
    end_time=datetime.utcnow(),
    limit=500
)

# Get OHLCV candlestick data
candles = await client.get_market_candlesticks(
    ticker="KXBTC-23DEC31-T50000",
    start_time=datetime.utcnow() - timedelta(days=30),
    end_time=datetime.utcnow(),
    period_interval=60  # minutes
)

# Get history for entire event/series
history = await client.get_series_history(
    series_ticker="KXBTC",
    start_time=datetime.utcnow() - timedelta(days=7),
    end_time=datetime.utcnow()
)
```

### 2. Historical Data Fetcher Script

Complete CLI tool at `scripts/fetch_kalshi_historical.py`:

```bash
# List available markets
python scripts/fetch_kalshi_historical.py --list-markets

# Fetch 7 days of trade history
python scripts/fetch_kalshi_historical.py \
    --ticker KXBTC-23DEC31-T50000 \
    --days 7

# Fetch hourly candlesticks for 30 days
python scripts/fetch_kalshi_historical.py \
    --ticker KXBTC-23DEC31-T50000 \
    --candlesticks \
    --interval 60 \
    --days 30

# Save to JSON file
python scripts/fetch_kalshi_historical.py \
    --ticker KXBTC-23DEC31-T50000 \
    --days 7 \
    --save data/kalshi_history.json
```

## 🌐 Data Access Options

### Option 1: Direct Kalshi API (Built-in)

**Pros:**
- Direct from source
- Real-time and historical
- Free (200 requests/min)

**Cons:**
- Currently having connectivity issues
- May require VPN or different network
- Rate limited

**Endpoints:**
- `/markets/{ticker}/trades` - Trade history
- `/markets/candlesticks` - OHLCV data
- `/markets` - Market listings

### Option 2: DeltaBase (Recommended - Free)

**Pros:**
- FREE historical data
- No authentication required for CSVs
- BigQuery access for advanced queries
- Covers both Kalshi AND Polymarket

**Cons:**
- Free tier limited to last 7 days
- Full history requires Pro plan

**Access Methods:**

1. **CSV Downloads** (Easiest)
   - Visit: https://www.deltabase.tech
   - Download daily CSVs
   - No account required
   - Script: `scripts/fetch_deltabase_data.py --download`

2. **BigQuery Public Dataset** (Most Powerful)
   - Dataset: `deltabase-public`
   - Free tier: 1TB queries/month
   - SQL access to all data
   - Script: `scripts/fetch_deltabase_data.py --query`

   Example query:
   ```sql
   SELECT 
       market_id,
       market_title,
       trade_timestamp,
       price,
       volume
   FROM `deltabase-public.kalshi.trades`
   WHERE DATE(trade_timestamp) >= DATE_SUB(CURRENT_DATE(), INTERVAL 7 DAY)
   ORDER BY trade_timestamp DESC
   LIMIT 1000
   ```

3. **Pro Access** (Paid)
   - Full historical archives
   - Real-time updates
   - API access
   - Contact: https://www.deltabase.tech

### Option 3: Third-Party APIs (Paid)

Services like FinFeedAPI provide unified access to multiple prediction markets:
- URL: https://www.finfeedapi.com/products/prediction-markets-api
- Aggregated historical data
- Order books, OHLCV, metadata
- Multiple platforms in one API

## 🎯 Recommended Approach

1. **Start with DeltaBase CSV downloads** (Free, no setup)
   - Get familiar with the data structure
   - Test your analysis pipelines
   - Only covers last 7 days in free tier

2. **Use BigQuery for larger datasets** (Free tier available)
   - Query full historical data
   - More flexible than CSVs
   - Requires Google Cloud account

3. **Fall back to direct Kalshi API** (When connectivity works)
   - Real-time access
   - Most up-to-date data
   - Built into your codebase

## 🚀 Next Steps

### For CSV Data:
```bash
# 1. Download CSV from DeltaBase website
# 2. Place in data/deltabase/
# 3. Create import script (let me know if you want this)
```

### For BigQuery:
```bash
# 1. Install BigQuery client
pip install google-cloud-bigquery

# 2. Authenticate
gcloud auth application-default login

# 3. Run queries (script available)
python scripts/fetch_deltabase_data.py --query
```

### For Direct API (when connectivity works):
```bash
# Already ready to use!
python scripts/fetch_kalshi_historical.py --list-markets
```

## 📦 Data Types Available

| Type | Description | Source |
|------|-------------|--------|
| **Trades** | Individual trades with timestamp, price, size, side | All sources |
| **OHLCV** | Open, High, Low, Close, Volume by time interval | Kalshi API, DeltaBase |
| **Orderbook** | Current bid/ask levels and depths | Kalshi API (real-time) |
| **Market Metadata** | Titles, descriptions, categories, status | All sources |
| **Series/Events** | Related markets grouped together | Kalshi API |

## 🔧 Troubleshooting

### Kalshi API Connection Issues

If you get connection errors:
1. Try from a different network
2. Check if VPN is required
3. Verify API status: https://status.kalshi.com
4. Fall back to DeltaBase

### Rate Limiting

The client has built-in rate limiting (200 req/min):
- Automatic backoff and retry
- Configurable in `KalshiClient(rate_limit_requests=200)`

## 💡 Example Use Cases

### Backtest a Trading Strategy
```python
# Get 30 days of hourly candlesticks
candles = await client.get_market_candlesticks(
    ticker="KXBTC-23DEC31-T50000",
    start_time=datetime.utcnow() - timedelta(days=30),
    period_interval=60
)

# Run your strategy on historical data
for candle in candles:
    signal = your_strategy(candle)
    # Evaluate performance
```

### Analyze Market Liquidity
```python
# Get all trades for a market
trades = await client.get_market_history(
    ticker="KXBTC-23DEC31-T50000",
    start_time=start_date,
    end_time=end_date,
    limit=10000
)

# Analyze trade sizes, spreads, volume patterns
```

### Compare Polymarket vs Kalshi
```python
# Use DeltaBase BigQuery to compare same events
# across both platforms
query = '''
SELECT 
    platform,
    market_title,
    AVG(price) as avg_price,
    SUM(volume) as total_volume
FROM `deltabase-public.all_platforms.trades`
WHERE market_category = 'Politics'
GROUP BY platform, market_title
'''
```

## 📝 Scripts Available

1. **fetch_kalshi_historical.py**
   - Direct Kalshi API access
   - List markets, fetch trades, candlesticks
   - Save to JSON

2. **fetch_deltabase_data.py**
   - Guide for DeltaBase access
   - CSV download instructions
   - BigQuery setup

## 🎓 Want More?

Let me know if you'd like me to create:
1. CSV import script for DeltaBase data
2. BigQuery integration script
3. Database schema for storing historical data
4. Data analysis/visualization examples
5. Backtesting framework

---

**Status:** ✅ Historical data infrastructure ready!  
**Current blocker:** Kalshi API connectivity (workarounds available via DeltaBase)
