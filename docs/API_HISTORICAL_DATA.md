# Polymarket API Historical Data Sources

This document provides comprehensive information about historical data sources in Polymarket APIs, including implementation details, known limitations, and alternative approaches.

## Current Implementation

The codebase uses the CLOB API `/prices-history` endpoint for historical price data:

- **Location**: `src/polytrader/data/polymarket/clob_client.py` (lines 543-610)
- **Method**: `CLOBClient.get_price_history()`
- **Endpoint**: `GET https://clob.polymarket.com/prices-history`

### Parameters

- `tokenID` (required): CLOB token ID (outcome identifier)
- `market` (required): **The CLOB token ID for which to fetch price history**
  - **Note**: Despite the confusing parameter name "market", this parameter expects the token ID (same as tokenID), not a market ID
  - Per official API docs: "market (string, required): The CLOB token ID for which to fetch price history"
- `interval`: Time interval (`1m`, `1w`, `1d`, `6h`, `1h`, `max`)
  - Mutually exclusive with startTs and endTs
- `startTs`: Start timestamp in Unix seconds (optional)
- `endTs`: End timestamp in Unix seconds (optional)
- `fidelity`: Resolution in minutes (optional)

### Response Format

The API returns either:

```json
{
  "history": [
    {"t": 1697875200, "p": 0.65},
    {"t": 1697878800, "p": 0.66}
  ]
}
```

Or directly as a list:

```json
[
  {"t": 1697875200, "p": 0.65},
  {"t": 1697878800, "p": 0.66}
]
```

**Note**: The API uses abbreviated keys: `t` for timestamp and `p` for price. Our implementation handles both formats.

### Documentation References

- **Internal Documentation**: 
  - `PROMPTS/AGENT_DATA_ENGINEERING.md` (lines 155-157)
  - `docs/API_CONTRACTS.md` (lines 365-384)
- **External API Docs**: https://docs.polymarket.com/developers/CLOB/timeseries

## Known Limitations & Issues

### 1. Empty Response Problem

The `/prices-history` endpoint often returns empty arrays (`[]`) even with valid parameters. This occurs for:

- **Recently created markets**: No trading activity has occurred yet
- **Markets with minimal liquidity**: Insufficient trading volume to generate history
- **Older resolved markets**: Historical data may be archived or unavailable
- **Invalid date ranges**: The API rejects ranges that are too long (see below)

**Expected Behavior**: Empty responses are normal for many markets, especially new or inactive ones.

### 2. Data Availability

Historical data is typically only available for:

- **Currently active/open markets** with active trading
- **Recently resolved markets** (within weeks of resolution)
- **Markets with significant trading activity** (higher volume/liquidity)

**Recommendation**: Check market status and activity before attempting to fetch historical data.

### 3. Interval Limitations

Different intervals have varying success rates:

- **Fine-grained intervals** (`1m`, `5m`): Often return empty data, even for active markets
- **Coarser intervals** (`1d`, `max`): More likely to return data
- **Best practice**: Try `interval=max` or `interval=1d` first, then fall back to finer intervals if needed

### 4. Date Range Limitations

The API rejects date ranges that are too long:

- **Error**: `"invalid filters: 'startTs' and 'endTs' interval is too long"`
- **Workaround**: Split long date ranges into smaller chunks (e.g., 7-30 days)
- **Implementation**: The `BackfillService` automatically handles this with date range splitting

### 5. No Orderbook History

The API does **not** provide historical orderbook snapshots (bids/asks with sizes). Only midpoint price time-series are available. For high-fidelity orderbook data, you must:

1. Collect real-time data via WebSocket
2. Store snapshots as they occur
3. Build historical dataset progressively over time

## Alternative Data Sources

### 1. Data API - Trades Endpoint

**Location**: `src/polytrader/data/polymarket/data_client.py` (lines 90-136)

**Method**: `DataClient.get_trades()`

**Endpoint**: `GET https://data-api.polymarket.com/trades`

**Parameters**:
- `market_id` (optional): Filter by market
- `limit`: Maximum number of results
- `offset`: Pagination offset

**Limitations**:
- Provides **user-specific** trade history, not general market price history
- Requires authentication (user API credentials)
- Only shows trades made by the authenticated user

**Use Case**: User position history and trade reconciliation.

### 2. WebSocket Real-Time Collection

For high-fidelity historical data going forward:

**Implementation**: `src/polytrader/data/ingestion/realtime_ingestion.py`

**Approach**:
- Use CLOB WebSocket for real-time price updates
- Use RTDS (Real-Time Data Stream) for orderbook snapshots
- Store snapshots in `orderbook_snapshots` table (TimescaleDB hypertable)

**Benefits**:
- Full orderbook depth (bids/asks with sizes)
- High-frequency updates (sub-second granularity)
- Real-time price changes

**Trade-offs**:
- Only provides data from the time collection starts
- Requires persistent connection and storage
- Higher resource requirements (network, storage, processing)

**Recommendation**: Start WebSocket collection for markets of interest to build historical dataset over time.

### 3. Gamma API - Market Metadata

**Location**: `src/polytrader/data/polymarket/gamma_client.py`

**Methods**:
- `get_markets()`: List markets with metadata
- `get_market()`: Get specific market details
- `get_market_outcomes()`: Get outcome details with current prices

**Capabilities**:
- Market structure (outcomes, categories, status)
- Current prices (latest snapshot)
- Market metadata (liquidity, volume, end dates)

**Limitations**:
- Provides **current state only**, not historical price series
- Prices are snapshots, not time-series

**Use Case**: Market discovery and current price checks.

### 4. CLOB API - Orderbook (Current Snapshot Only)

**Location**: `src/polytrader/data/polymarket/clob_client.py` (lines 289-323)

**Method**: `CLOBClient.get_orderbook()`

**Endpoint**: `GET https://clob.polymarket.com/book?tokenId={outcome_id}`

**Capabilities**:
- Current orderbook snapshot (bids and asks with sizes)
- Best bid/ask prices
- Orderbook depth

**Limitations**:
- **Current snapshot only** - not historical
- Must be polled repeatedly to build time-series

**Use Case**: Current market depth and best prices.

### 5. Third-Party Services

External services like **DeltaBase** (https://www.deltabase.tech) provide downloadable historical trade and market metadata.

**Note**: These are outside the official Polymarket API and may have different data structures, licensing, or costs.

## Recommended Workflows

### For Current Markets (2024+)

1. **Start with coarse intervals**: Use `interval=max` or `interval=1d` first
2. **If empty, try finer intervals**: Fall back to `interval=1h` or `interval=5m` for recent data
3. **Check market status**: Verify market is open and has trading activity
4. **Set up real-time collection**: Use WebSocket for markets going forward

**Example**:
```python
# Try max interval first
history = clob_client.get_price_history(
    token_id=outcome_id,
    market_id=market_id,
    interval="max"
)

# If empty, try 1d
if not history:
    history = clob_client.get_price_history(
        token_id=outcome_id,
        market_id=market_id,
        interval="1d",
        start_ts=int(start_date.timestamp()),
        end_ts=int(end_date.timestamp())
    )
```

### For Older Markets

1. **Expect limited data**: Historical data may not be available via API
2. **Consider third-party services**: Use DeltaBase or similar for backtesting
3. **Focus on forward-looking analysis**: Use real-time collection for new markets

### For High-Fidelity Data

1. **Implement WebSocket listeners**: Set up real-time collection for active markets
2. **Store orderbook snapshots**: Capture full orderbook depth in real-time
3. **Build progressively**: Historical dataset accumulates over time

### Troubleshooting Empty Responses

When `/prices-history` returns empty data:

1. **Verify market is active**: Check market status and trading activity
2. **Try different intervals**: Start with `max`, then `1d`, then `1h`
3. **Check date range**: Ensure it's not too long (API limit is ~30 days)
4. **Verify token ID**: Ensure the CLOB token ID is correct
5. **Check market age**: Very new markets may not have data yet

**If all else fails**: The data may simply not be available. Consider:
- Starting real-time collection going forward
- Using third-party data services
- Accepting that historical data isn't available for this market

## Implementation Notes

### Date Range Splitting

The `BackfillService` automatically splits long date ranges into smaller chunks:

```python
# Automatically handles date ranges > 30 days
backfill_service.backfill_ohlcv_from_api(
    market_id=market_id,
    outcome_id=outcome_id,
    timeframe=Timeframe.HOUR_1,
    start_date=datetime(2024, 1, 1),
    end_date=datetime(2024, 12, 31),  # 365 days - automatically split
    rate_limit_delay=0.5
)
```

### Interval Mapping

Timeframes are mapped to API intervals:

- `1m` → `1m`
- `5m` → `5m`
- `15m` → `5m` (aggregated client-side)
- `30m` → `5m` (aggregated client-side)
- `1h` → `1h`
- `4h` → `1h` (aggregated client-side)
- `1d` → `1d`

### Error Handling

The service handles various error conditions:

- **Date range too long**: Automatically splits into smaller chunks
- **Empty responses**: Logs warning and returns 0 (expected for many markets)
- **API errors**: Retries with exponential backoff (via `@retry_api_call`)
- **Network errors**: Falls back gracefully

## Best Practices

1. **Check before fetching**: Verify market status and activity
2. **Start coarse**: Use `max` or `1d` intervals first
3. **Handle empty gracefully**: Empty responses are normal - log and continue
4. **Rate limit**: Add delays between API calls (0.3-0.5 seconds recommended)
5. **Set up real-time collection**: For important markets, collect going forward
6. **Store what you get**: Even partial data is valuable for analysis

## Related Files

- **CLOB Client**: `src/polytrader/data/polymarket/clob_client.py`
- **Backfill Service**: `src/polytrader/data/ingestion/backfill.py`
- **Backfill Script**: `scripts/backfill_historical.py`
- **Data API Client**: `src/polytrader/data/polymarket/data_client.py`
- **Real-time Ingestion**: `src/polytrader/data/ingestion/realtime_ingestion.py`
