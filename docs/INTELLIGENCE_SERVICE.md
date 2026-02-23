# Polymarket Intelligence Service

## Overview

The **Polymarket Intelligence Service** is a continuous, automated system that discovers, monitors, and analyzes all Polymarket markets to provide strategic insights and trading opportunities for all trading agents.

## Architecture

The Intelligence Service consists of six main components:

```
┌─────────────────────────────────────────────────────────────┐
│                Intelligence Orchestrator                      │
│  (Coordinates all intelligence gathering and analysis)        │
└───────────────┬─────────────────────────────────────────────┘
                │
      ┌─────────┴────────┐
      │                  │
┌─────▼─────┐     ┌─────▼──────┐     ┌──────────────┐
│ Discovery │ --> │  Collector  │ --> │   Analyzer   │
└───────────┘     └─────────────┘     └──────┬───────┘
                                              │
                                    ┌─────────┴────────┐
                                    │                  │
                              ┌─────▼──────┐    ┌─────▼────────┐
                              │    Cache    │    │ Alert Engine │
                              └─────────────┘    └──────────────┘
                                    │
                              ┌─────▼──────┐
                              │  Agent API  │
                              └─────────────┘
```

### Components

1. **Intelligence Orchestrator** - Coordinates all components and manages lifecycle
2. **Discovery** - Discovers new markets continuously from Polymarket
3. **Collector** - Collects OHLCV data, orderbook snapshots, and market metadata
4. **Analyzer** - Analyzes data to generate intelligence and detect opportunities
5. **Alert Engine** - Generates alerts for significant events
6. **Cache** - Fast in-memory cache for intelligence data
7. **Agent API** - Provides agents access to intelligence

## Features

### Continuous Market Discovery
- Automatically discovers all Polymarket markets every 15 minutes
- Tracks market lifecycle (new → active → closing → resolved)
- Filters markets by category, liquidity, and activity

### Multi-Tier Data Collection
Markets are categorized into three tiers based on liquidity:

- **High Value** (>$100k liquidity): Collected every 5 minutes
- **Medium Value** ($10k-$100k): Collected every 15 minutes
- **Low Value** (<$10k): Collected hourly

Data collected includes:
- OHLCV price bars (1h timeframe)
- Orderbook snapshots
- Market metadata (volume, liquidity, spread)
- Resolution data for calibration

### Intelligence Analysis

The analyzer generates:

1. **Market Quality Scores** (0-1):
   - Liquidity score
   - Efficiency score
   - Volatility score
   - Spread score
   - Volume score

2. **Trading Opportunities**:
   - Arbitrage opportunities
   - Mispricing detection
   - Momentum signals
   - Mean reversion patterns
   - Liquidity opportunities

3. **Market Intelligence**:
   - Price trends (bullish/bearish/neutral)
   - Risk factors
   - Structural features
   - Historical patterns

### Real-Time Alerts

Alerts are generated for:
- High-confidence trading opportunities (>70% confidence)
- Market quality changes
- Price/volume anomalies
- Resolution announcements

## Usage

### For Trading Agents

Agents can access intelligence through the `MarketData` container:

```python
from polytrader.signals.polymarket.strategies import BaseStrategy, StrategyResult
from polytrader.signals.polymarket.strategies.market_data import MarketData

class MyStrategy(BaseStrategy):
    def analyze(self, market_data: MarketData, context: StrategyContext) -> StrategyResult:
        # Access market intelligence
        intel = market_data.intelligence
        if intel:
            # Filter by quality
            if intel.quality_score < 0.5:
                return StrategyResult(signals=[], confidence=0.0)
            
            # Check opportunities
            for opp in intel.opportunities:
                if opp.confidence > 0.8:
                    # Generate signal based on opportunity
                    pass
        
        # Access historical resolutions for calibration
        resolutions = market_data.historical_resolutions
        if resolutions:
            # Calculate historical win rates
            win_rate = self._calculate_win_rate(resolutions)
        
        # Access quality score
        quality = market_data.market_quality
        if quality:
            print(f"Liquidity score: {quality.liquidity_score}")
```

### Using the Intelligence API

Direct API access for advanced use cases:

```python
from polytrader.data.intelligence import get_intelligence_api

api = get_intelligence_api()

# Get market intelligence
intelligence = api.get_market_intelligence("market_id")

# Get quality score
quality = api.get_market_quality_score("market_id")

# Get opportunities
opportunities = api.get_market_opportunities("market_id")

# Search markets
from polytrader.data.intelligence.models import MarketQuery, PriceTrend

query = MarketQuery(
    min_quality_score=0.7,
    min_liquidity=50000,
    price_trend=PriceTrend.BULLISH,
    limit=20
)
market_ids = api.search_markets(query)

# Get top markets
top_markets = api.get_top_markets(criteria="quality", limit=50)

# Get all opportunities
all_opportunities = api.get_all_opportunities(min_confidence=0.7)

# Get historical resolutions (for calibration)
resolutions = api.get_historical_resolutions(category="Politics", limit=100)
```

### Event-Driven Usage

Subscribe to intelligence events:

```python
from polytrader.orchestration.events import EventBus, EventType

event_bus = get_event_bus()

async def handle_opportunity(event):
    market_id = event.data.get("market_id")
    confidence = event.data.get("confidence")
    print(f"Opportunity detected: {market_id} (confidence: {confidence})")

# Subscribe to opportunity events
event_bus.subscribe(
    EventType.OPPORTUNITY_DETECTED,
    handle_opportunity,
    async_handler=True
)
```

## Configuration

Configure the intelligence service in `config.py` or via environment variables:

```python
# Enable/disable intelligence service
intelligence_enabled: bool = True

# Collection intervals
intelligence_discovery_interval_minutes: int = 15
intelligence_collection_interval_minutes: int = 5
intelligence_analysis_interval_minutes: int = 60

# Liquidity tier thresholds
high_value_market_threshold: float = 100000.0  # $100k
medium_value_market_threshold: float = 10000.0  # $10k

# Collection intervals by tier
high_value_collection_interval_seconds: int = 300  # 5 min
medium_value_collection_interval_seconds: int = 900  # 15 min
low_value_collection_interval_seconds: int = 3600  # 1 hour

# Quality thresholds
min_market_quality_score: float = 0.3
min_liquidity_for_analysis: float = 1000.0  # $1k

# Cache settings
intelligence_cache_ttl_seconds: int = 300  # 5 minutes
max_cached_markets: int = 5000
```

## Integration with Trading System

The Intelligence Service integrates automatically with the Trading Orchestrator:

```python
from polytrader.orchestration import TradingOrchestrator

# Intelligence service starts automatically if enabled
orchestrator = TradingOrchestrator()
await orchestrator.run()
```

Scheduled tasks run automatically:
- Market discovery: Every 15 minutes
- Data collection: Every 5 minutes
- Intelligence analysis: Every hour

## Database Schema

The service uses the following tables:

- `market_intelligence` - Latest intelligence per market
- `intelligence_history` - Historical intelligence snapshots
- `market_quality_scores` - Quality score history
- `trading_opportunities` - Detected opportunities
- `intelligence_alerts` - Alert history
- `market_lifecycle_state` - Market lifecycle tracking

Run the migration to create these tables:

```bash
psql $DATABASE_URL < migrations/009_add_intelligence_tables.sql
```

## Performance

The Intelligence Service is designed for high performance:

- **Cache-first architecture**: When the cache is warm, API response times can be under 50ms **within the same process** (see [Cache behavior across services](#cache-behavior-across-services) below).
- **Multi-tier collection**: Prioritizes high-value markets
- **Batch processing**: Analyzes up to 100 markets per cycle
- **Incremental discovery**: Only fetches new markets

### Cache behavior across services

The intelligence **cache is process-local** (in-memory only). This has important implications in a multi-service deployment (e.g. Railway):

- **polytrader-intelligence** is the only process that **fills** the cache (orchestrator → analyzer → cache). This process has a **warm** cache and can serve intelligence in under 50ms when data is cached.
- **api** and **paper-trading** each create their own `IntelligenceAPI` with `get_intelligence_cache()`, which returns a **separate, empty** in-memory cache per process. For these services, cache lookups miss and intelligence is read **from the database**. Response latency for api and paper-trading therefore depends on DB latency, not the 50ms cache target.
- The HTTP `/api/intelligence/*` endpoints and the signal engine (in paper-trading) both read intelligence via their process-local API; they do **not** share the polytrader-intelligence process’s cache.

To get sub-50ms intelligence responses from the **api** or **paper-trading** services, a shared cache (e.g. Redis) would need to be introduced and documented separately.

## Monitoring

Monitor the service via:

1. **Logs**: Structured logging with metrics
2. **Event Bus**: Published intelligence events
3. **Stats API**: Get orchestrator statistics

```python
stats = orchestrator.intelligence.get_stats()
print(stats)
# {
#   "running": True,
#   "cache_stats": {...},
#   "discovery_stats": {...},
#   "collector_stats": {...},
#   "analyzer_stats": {...}
# }
```

## Benefits for Agents

### 1. Rich Historical Data
Access to 100+ resolved markets for:
- Probability calibration
- Win rate calculation
- Strategy validation

**Critical for Value Hunter** strategies that need to compare market prices to historical outcomes.

### 2. Market Quality Filtering
Pre-screened markets save computation:
- Only analyze high-quality markets
- Filter out illiquid/dormant markets
- Focus on tradable opportunities

### 3. Pre-Identified Opportunities
Agents get:
- High-confidence opportunities
- Expected edge calculations
- Recommended trading sides
- Supporting rationale

### 4. Fast Access
- Cached intelligence (no database queries) **when called from within the polytrader-intelligence process**
- Sub-50ms response times **only in that process**; api and paper-trading read from DB (see [Cache behavior across services](#cache-behavior-across-services))
- Real-time updates via events

### 5. Comprehensive Coverage
- 100% of open markets tracked
- Continuous monitoring
- Lifecycle state tracking

## Troubleshooting

### Intelligence Service Not Starting

Check if enabled:
```python
from polytrader.core.config import get_settings
settings = get_settings()
print(settings.intelligence_enabled)
```

Check logs:
```bash
grep "intelligence" logs/polytrader.log
```

### No Intelligence Data in Cache

Ensure analysis has run:
```python
await orchestrator.intelligence.analyze_markets()
```

Check cache stats:
```python
from polytrader.data.intelligence import get_intelligence_cache
cache = get_intelligence_cache()
print(cache.get_stats())
```

### Database Connection Issues

Verify database connection:
```bash
psql $DATABASE_URL -c "SELECT COUNT(*) FROM market_intelligence;"
```

Run migration if needed:
```bash
psql $DATABASE_URL < migrations/009_add_intelligence_tables.sql
```

## Future Enhancements

Planned features:
1. WebSocket real-time streaming
2. External data integration (news, sentiment)
3. ML-based opportunity detection
4. Cross-market arbitrage detection
5. Portfolio optimization recommendations

## Support

For issues or questions:
1. Check logs for errors
2. Review configuration settings
3. Verify database migrations
4. Check cache statistics
5. Monitor event bus activity
