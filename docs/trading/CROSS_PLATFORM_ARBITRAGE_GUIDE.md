# Cross-Platform Arbitrage - Getting Started Guide

Complete guide to deploying and operating the cross-platform arbitrage detection system.

---

## Table of Contents

1. [Quick Start](#quick-start)
2. [System Setup](#system-setup)
3. [Database Setup](#database-setup)
4. [Market Matching](#market-matching)
5. [Running the Service](#running-the-service)
6. [Monitoring & Operations](#monitoring--operations)
7. [Troubleshooting](#troubleshooting)

---

## Quick Start

### Prerequisites

```bash
# 1. PostgreSQL with TimescaleDB
psql --version  # Should be PostgreSQL 14+

# 2. Python 3.9+
python3 --version

# 3. Install dependencies
pip install -e .
```

### 5-Minute Setup

```bash
# 1. Run migrations
psql $DATABASE_URL -f migrations/030_enhance_cross_platform_matches.sql
psql $DATABASE_URL -f migrations/031_enhance_cross_platform_prices.sql
psql $DATABASE_URL -f migrations/032_add_arbitrage_opportunities.sql

# 2. Test the system
python3 tests/verify_arbitrage.py

# 3. Run demo
python3 examples/cross_platform_arbitrage_demo.py

# 4. Start service (see Running the Service section)
```

---

## System Setup

### Environment Variables

Add to your `.env` file:

```bash
# Database
DATABASE_URL=postgresql://user:pass@localhost:5432/polytrader

# Arbitrage Configuration
ARBITRAGE_ENABLED=true
ARBITRAGE_MIN_NET_PROFIT=0.03  # 3% minimum
ARBITRAGE_UPDATE_INTERVAL=60   # seconds
ARBITRAGE_MAX_POSITION_SIZE=50000  # $50k max

# Kalshi API (optional - for private endpoints)
KALSHI_API_KEY=your_api_key_here
KALSHI_API_SECRET=your_secret_here

# Risk Controls
ARBITRAGE_MAX_CAPITAL_LOCK_DAYS=90
ARBITRAGE_MIN_LIQUIDITY_SCORE=0.3
```

### Dependencies

The system requires these packages (already in `pyproject.toml`):

```bash
# Core
aiohttp>=3.9.0           # Async HTTP for Kalshi
fuzzywuzzy>=0.18.0       # Fuzzy matching
python-Levenshtein>=0.23.0  # String distance

# Optional (for enhanced matching)
sentence-transformers>=2.2.0  # Semantic similarity
spacy>=3.7.0             # Entity extraction
```

Install all:
```bash
pip install -e ".[dev]"
```

---

## Database Setup

### Step 1: Run Migrations

The system adds 3 new tables and enhances existing ones.

```bash
# Migration 030: Enhanced market matches
psql $DATABASE_URL -f migrations/030_enhance_cross_platform_matches.sql

# Migration 031: Enhanced price storage
psql $DATABASE_URL -f migrations/031_enhance_cross_platform_prices.sql

# Migration 032: Arbitrage opportunities
psql $DATABASE_URL -f migrations/032_add_arbitrage_opportunities.sql
```

### Step 2: Verify Tables

```sql
-- Check tables exist
SELECT table_name 
FROM information_schema.tables 
WHERE table_schema = 'public' 
  AND table_name LIKE '%cross_platform%'
  OR table_name = 'arbitrage_opportunities';

-- Should show:
-- cross_platform_markets
-- cross_platform_prices
-- arbitrage_opportunities
```

### Step 3: Check Indexes

```sql
-- Verify indexes for performance
SELECT tablename, indexname 
FROM pg_indexes 
WHERE tablename LIKE '%cross_platform%' 
   OR tablename = 'arbitrage_opportunities';
```

---

## Market Matching

### Understanding Market Matching

The system uses a **multi-stage pipeline** to match Polymarket and Kalshi markets:

1. **Keyword Filter** (fast) - Eliminates 80% of non-matches
2. **Fuzzy Matching** (baseline) - String similarity
3. **Semantic Similarity** (best) - Understands meaning
4. **Entity Extraction** (precise) - Matches people, events, dates
5. **Ensemble Scoring** - Combines all methods

### Initial Market Discovery

```python
from polytrader.data.alternative.kalshi_client import KalshiClient
from polytrader.data.alternative.cross_platform_matcher import EnhancedCrossPlatformMatcher
from polytrader.core.models_polymarket import Market
from polytrader.data.storage import get_database

# 1. Get Kalshi markets
kalshi = KalshiClient()
kalshi_markets = await kalshi.get_markets(status="open", limit=100)

# 2. Get Polymarket markets
db = get_database()
async with db.session() as session:
    poly_markets = await session.execute(
        "SELECT * FROM markets WHERE status = 'open' LIMIT 100"
    )
    poly_markets = poly_markets.fetchall()

# 3. Match markets
matcher = EnhancedCrossPlatformMatcher(min_similarity=0.7)

for poly_market in poly_markets:
    candidates = matcher.match_with_confidence(
        poly_market,
        kalshi_markets,
        platform="kalshi"
    )
    
    for candidate in candidates:
        print(f"Match found: {candidate.ensemble_score:.2f}")
        print(f"  Poly: {candidate.polymarket_question}")
        print(f"  Kalshi: {candidate.platform_question}")
        
        # Store in database for verification
        await store_match_candidate(candidate)
```

### Manual Verification

Use the API to verify matches:

```bash
# Get pending matches
curl http://localhost:8000/api/cross-platform/matches/pending

# Verify a match
curl -X POST http://localhost:8000/api/cross-platform/matches/{id}/verify \
  -H "Content-Type: application/json" \
  -d '{"verified": true, "notes": "Confirmed - same election market"}'

# Get verified matches
curl http://localhost:8000/api/cross-platform/matches/verified
```

### Auto-Verification Rules

High-confidence matches (>0.9) can be auto-verified:

```python
if candidate.ensemble_score > 0.9 and not candidate.requires_verification:
    # Auto-verify
    await verify_match(candidate.id, verified=True, verified_by="auto")
```

---

## Running the Service

### Option 1: Standalone Service

```python
from polytrader.data.alternative.arbitrage_service import CrossPlatformArbitrageService

# Create service
service = CrossPlatformArbitrageService(
    min_net_profit=0.03,  # 3% minimum
    update_interval_seconds=60,
)

# Start service
await service.start()

# Service will run continuously, detecting opportunities every 60 seconds

# Stop when done
await service.stop()
```

### Option 2: Integrated with Orchestrator

Add to your trading orchestrator:

```python
from polytrader.orchestration.trading_loop import TradingOrchestrator

class TradingOrchestrator:
    def __init__(self):
        # ... existing init ...
        
        # Add arbitrage service
        if self.settings.arbitrage_enabled:
            from polytrader.data.alternative.arbitrage_service import CrossPlatformArbitrageService
            self.arbitrage_service = CrossPlatformArbitrageService(
                min_net_profit=self.settings.arbitrage_min_net_profit,
                update_interval_seconds=self.settings.arbitrage_update_interval,
            )
    
    async def start(self):
        # ... existing startup ...
        
        # Start arbitrage detection
        if self.arbitrage_service:
            await self.arbitrage_service.start()
            logger.info("arbitrage_service_started")
```

### Option 3: One-Time Detection

```python
from polytrader.data.alternative.arbitrage_service import CrossPlatformArbitrageService

service = CrossPlatformArbitrageService()

# Run immediate detection
opportunities = await service.detect_opportunities_now()

for opp in opportunities:
    print(f"Opportunity: {opp.net_profit_pct:.2%} profit")
    print(f"  Market: {opp.polymarket_market_id}")
    print(f"  Direction: {opp.arbitrage_direction}")
    print(f"  Size: ${float(opp.optimal_size_usd):,.0f}")
```

---

## Monitoring & Operations

### Key Metrics to Track

```python
# 1. Detection Rate
# How many opportunities per hour?
SELECT COUNT(*) as opportunities_per_hour,
       AVG(net_profit_pct) as avg_profit
FROM arbitrage_opportunities
WHERE detected_at > NOW() - INTERVAL '1 hour'
  AND status = 'active';

# 2. Execution Success Rate
SELECT 
    COUNT(*) FILTER (WHERE status = 'executed') * 100.0 / COUNT(*) as execution_rate,
    AVG(realized_profit) FILTER (WHERE status = 'executed') as avg_realized_profit
FROM arbitrage_opportunities
WHERE detected_at > NOW() - INTERVAL '24 hours';

# 3. Top Profitable Markets
SELECT 
    polymarket_market_id,
    COUNT(*) as opportunity_count,
    AVG(net_profit_pct) as avg_profit,
    MAX(net_profit_pct) as max_profit
FROM arbitrage_opportunities
WHERE detected_at > NOW() - INTERVAL '7 days'
GROUP BY polymarket_market_id
ORDER BY avg_profit DESC
LIMIT 10;
```

### Logs to Watch

```bash
# Opportunity detection
tail -f logs/polytrader.log | grep "arbitrage_opportunity_detected"

# Signal generation
tail -f logs/polytrader.log | grep "arbitrage_signal_published"

# Errors
tail -f logs/polytrader.log | grep "ERROR"
```

### Alerts to Configure

1. **No Opportunities** - Alert if no opportunities detected in 6 hours
2. **High Cost Changes** - Alert if Kalshi fee structure changes
3. **API Failures** - Alert on Kalshi API connection issues
4. **Stale Data** - Alert if price data >5 minutes old

---

## Cost Management

### Understanding Costs

**For every $1,000 Kalshi arbitrage trade:**

| Cost Component | Amount | Percentage |
|----------------|--------|------------|
| Kalshi Trading Fee | $50 | 5% |
| Kalshi Settlement Fee | $20 | 2% |
| Polymarket Fee | $0 | 0% |
| Slippage (both sides) | ~$25 | 2.5% |
| Gas (Polygon) | $1 | 0.1% |
| Bridge (if needed) | $5 | 0.5% |
| Opportunity Cost (30 days) | $4 | 0.4% |
| **Total** | **$105** | **10.5%** |

**Breakeven:** Need >10.5% price differential

**Target:** Look for 12-20% differentials (1.5-9.5% net profit)

### Optimizing Costs

1. **Batch Trades** - Combine multiple small opportunities
2. **Skip Bridge** - Keep capital on both platforms
3. **Fast Execution** - Reduce opportunity cost
4. **High Volume Markets** - Better liquidity = less slippage

---

## Troubleshooting

### Common Issues

#### 1. "No module named 'fuzzywuzzy'"

```bash
pip install fuzzywuzzy python-Levenshtein
```

#### 2. "No verified matches found"

- Run market matching first
- Check `cross_platform_markets` table
- Verify matches via API: `/api/cross-platform/matches/pending`

#### 3. "No opportunities detected"

- Ensure verified matches exist
- Check price differentials: May be <10.5% (not profitable)
- Verify Kalshi API is accessible
- Check logs for API errors

#### 4. "Database connection failed"

```bash
# Check DATABASE_URL
echo $DATABASE_URL

# Verify PostgreSQL is running
psql $DATABASE_URL -c "SELECT NOW();"

# Check TimescaleDB extension
psql $DATABASE_URL -c "SELECT * FROM pg_extension WHERE extname = 'timescaledb';"
```

#### 5. "Rate limit exceeded"

- Kalshi limits: 200 req/min
- Client has built-in rate limiting
- If hitting limits, increase update interval
- Consider caching (already implemented)

### Debug Mode

Enable verbose logging:

```python
import logging
logging.getLogger("polytrader.data.alternative").setLevel(logging.DEBUG)
```

---

## API Reference

### Endpoints

**Market Matches:**
- `GET /api/cross-platform/matches/pending` - Get unverified matches
- `GET /api/cross-platform/matches/verified` - Get verified matches
- `GET /api/cross-platform/matches/{id}` - Get specific match
- `POST /api/cross-platform/matches/{id}/verify` - Verify/reject match
- `POST /api/cross-platform/matches/{id}/deactivate` - Disable match

**Arbitrage Opportunities:**
- `GET /api/cross-platform/arbitrage/opportunities` - Get current opportunities

### Example: Get Top Opportunities

```bash
curl "http://localhost:8000/api/cross-platform/arbitrage/opportunities?min_differential=0.05&limit=10"
```

Response:
```json
[
  {
    "polymarket_market_id": "poly_123",
    "platform": "kalshi",
    "platform_ticker": "PRES-2024-TRUMP",
    "timestamp": "2026-01-19T15:30:00Z",
    "price_differential": 0.12,
    "arbitrage_size": 0.12,
    "platform_price": 0.55,
    "volume_24h": 50000
  }
]
```

---

## Performance Optimization

### Database

```sql
-- Refresh materialized views (run hourly)
REFRESH MATERIALIZED VIEW latest_cross_platform_prices;
REFRESH MATERIALIZED VIEW arbitrage_opportunity_stats;

-- Clean up old opportunities (run daily)
DELETE FROM arbitrage_opportunities 
WHERE detected_at < NOW() - INTERVAL '30 days';

-- Analyze tables (run weekly)
ANALYZE cross_platform_markets;
ANALYZE cross_platform_prices;
ANALYZE arbitrage_opportunities;
```

### Caching

```python
# Adjust cache TTL based on your needs
kalshi = KalshiClient(
    cache_ttl_seconds=60,  # 1 minute for market data
)

# Price data not cached by default (real-time)
```

### Parallelization

```python
# Fetch prices in parallel
import asyncio

async def fetch_all_prices(matches):
    tasks = [price_aggregator.get_prices(match) for match in matches]
    prices = await asyncio.gather(*tasks, return_exceptions=True)
    return [p for p in prices if not isinstance(p, Exception)]
```

---

## Production Checklist

### Pre-Deployment

- [ ] Database migrations applied
- [ ] All dependencies installed
- [ ] Environment variables configured
- [ ] At least 20 markets matched and verified
- [ ] Test detection runs successfully
- [ ] API endpoints accessible
- [ ] Logs configured and accessible

### Deployment

- [ ] Service starts without errors
- [ ] Detection cycle runs every 60 seconds
- [ ] Opportunities being detected (check logs)
- [ ] Prices being stored in database
- [ ] No API rate limit errors

### Post-Deployment

- [ ] Monitor for 24 hours
- [ ] Verify opportunity quality
- [ ] Check execution success rate
- [ ] Review cost calculations
- [ ] Tune thresholds as needed

---

## Support & Maintenance

### Daily Tasks

- Review detected opportunities
- Check execution success rate
- Monitor API health

### Weekly Tasks

- Verify new market matches
- Review profitability metrics
- Update market match database
- Clean up expired opportunities

### Monthly Tasks

- Analyze historical performance
- Adjust detection thresholds
- Review fee structures (Kalshi may change)
- Optimize position sizing

---

## Success Metrics

### Week 1 Goals

- ✅ Service running continuously
- ✅ 50+ verified market matches
- ✅ Detecting 10+ opportunities/day
- ✅ 0 downtime

### Month 1 Goals

- ✅ 100+ verified market matches
- ✅ Execute first arbitrage trade
- ✅ Achieve 2%+ net profit on trades
- ✅ <5 minute average execution time

### Quarter 1 Goals

- ✅ $50k+ in realized profits
- ✅ 200+ verified market matches
- ✅ 80%+ execution success rate
- ✅ Fully automated operation

---

## Additional Resources

- **Implementation Guide**: `CROSS_PLATFORM_ARBITRAGE_IMPLEMENTATION_COMPLETE.md`
- **Testing Results**: `TESTING_RESULTS.md`
- **Demo Script**: `examples/cross_platform_arbitrage_demo.py`
- **API Routes**: `src/polytrader/api/routes/cross_platform.py`
- **Main Service**: `src/polytrader/data/alternative/arbitrage_service.py`

---

**Questions?** Check the troubleshooting section or review the demo script for working examples.

**Ready to start?** Run `python3 examples/cross_platform_arbitrage_demo.py` to see the system in action!
