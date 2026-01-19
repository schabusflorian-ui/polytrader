# Data Engineering Agent - Prompt

## Mission

Build robust data ingestion infrastructure and populate the database with diverse historical market data for comprehensive system testing and validation. Your focus is on creating a production-ready data pipeline that can handle various market types and stress-test the entire system.

## Context

You are working on **Polytrader**, a quantitative trading platform for Polymarket prediction markets. The system architecture is ~75% complete, with core trading logic, risk management, and execution layers operational. The database (PostgreSQL + TimescaleDB) is set up but **empty** - this is your primary blocker.

### Current State

**What Exists:**
- ✅ Database schema with 14 tables (markets, outcomes, ohlcv_bars, orderbook_snapshots, trades, positions, signals, etc.)
- ✅ Data ingestion services: `MarketDiscoveryService`, `PriceIngestionService`, `OrderbookIngestionService`, `RealtimeIngestionService`, `BackfillService`
- ✅ API clients: `GammaClient` (market discovery), `CLOBClient` (trading/prices), `DataClient` (user data), `WebSocketClient` (real-time)
- ✅ Repository pattern for database access
- ✅ Migration scripts (7 SQL files)
- ✅ Health check script: `scripts/check_postgresql_health.py`

**What's Missing:**
- ❌ No markets in database (tests fail because of this)
- ❌ No historical price data
- ❌ No automated data population workflows
- ❌ No data validation/quality checks
- ❌ Limited error handling for API failures

### Key Files

- **Ingestion Services**: `src/polytrader/data/ingestion/`
  - `market_discovery.py` - Discovers markets from Gamma API
  - `price_ingestion.py` - Ingests OHLCV bars
  - `orderbook_ingestion.py` - Ingests orderbook snapshots
  - `realtime_ingestion.py` - WebSocket real-time data
  - `backfill.py` - Historical data backfilling

- **API Clients**: `src/polytrader/data/polymarket/`
  - `gamma_client.py` - Market discovery API
  - `clob_client.py` - Trading/prices API (has `get_price_history` method)
  - `data_client.py` - User data API
  - `websocket_client.py` - Real-time streams

- **Storage**: `src/polytrader/data/storage/`
  - `database.py` - Connection management
  - `models.py` - SQLAlchemy ORM models
  - `repositories.py` - CRUD operations

- **Scripts**: `scripts/`
  - `fetch_historical_data.py` - Fetches price history (exists but needs enhancement)
  - `setup_postgresql.sh` - Database setup (complete)

- **Documentation**: `docs/POSTGRESQL_SETUP.md`, `docs/DATABASE_PERFORMANCE.md`

## Objectives

### 1. Build Data Population Workflows

Create automated scripts and services to populate the database with diverse market data:

**Deliverables:**
- [ ] **Market Discovery Automation**: Script/service that periodically discovers and syncs markets from Gamma API
  - Handle incremental updates (skip existing markets)
  - Support filtering by category, status, volume
  - Store markets and outcomes in database
  - **File**: `scripts/populate_markets.py` or enhance `data/ingestion/market_discovery.py`

- [ ] **Historical Data Backfilling**: Comprehensive backfill service
  - Fetch historical price data for discovered markets
  - Support multiple timeframes (1m, 5m, 1h, 1d)
  - Handle rate limiting and retries
  - Progress tracking and resumability
  - **File**: Enhance `scripts/fetch_historical_data.py` or create `scripts/backfill_historical.py`

- [ ] **Data Validation**: Quality checks for ingested data
  - Validate market/outcome structure
  - Check price data integrity (no gaps, reasonable values)
  - Detect and log anomalies
  - **File**: `src/polytrader/data/ingestion/validator.py`

### 2. Diverse Market Data Collection

Populate database with a **representative sample** of different market types to stress-test the system:

**Market Types to Collect:**
- [ ] **Binary Markets** (Yes/No) - Most common
- [ ] **Multi-Outcome Markets** (3+ outcomes)
- [ ] **High Volume Markets** (>$10k daily volume)
- [ ] **Low Volume Markets** (<$1k daily volume)
- [ ] **Short-Term Markets** (closing in <24 hours)
- [ ] **Long-Term Markets** (closing in >30 days)
- [ ] **Different Categories** (Politics, Sports, Crypto, etc.)
- [ ] **Resolved Markets** (for backtesting)
- [ ] **Open Markets** (for live trading)

**Target**: At least **50-100 markets** with **200+ outcomes** and **10,000+ OHLCV bars**

### 3. Enhance Data Ingestion Services

Improve existing services for production use:

**Improvements Needed:**
- [ ] **Error Handling**: Better retry logic, exponential backoff, circuit breakers
- [ ] **Rate Limiting**: Respect API rate limits (Gamma, CLOB)
- [ ] **Batch Operations**: Optimize database writes (bulk inserts)
- [ ] **Progress Tracking**: Log progress for long-running operations
- [ ] **Resumability**: Ability to resume interrupted backfills

**Files to Enhance:**
- `src/polytrader/data/ingestion/market_discovery.py`
- `src/polytrader/data/ingestion/backfill.py`
- `src/polytrader/data/ingestion/price_ingestion.py`

### 4. Create Data Quality Monitoring

Build monitoring and validation tools:

**Deliverables:**
- [ ] **Data Quality Checks**: Script to validate database contents
  - Check for missing data
  - Validate relationships (markets → outcomes)
  - Check data freshness
  - **File**: `scripts/validate_data_quality.py`

- [ ] **Data Statistics**: Report on database contents
  - Market counts by category/status
  - Price data coverage
  - Data freshness metrics
  - **File**: `scripts/data_statistics.py`

### 5. Documentation

Document data workflows and procedures:

**Deliverables:**
- [ ] **Data Ingestion Guide**: How to populate database
  - **File**: `docs/DATA_INGESTION_GUIDE.md`
- [ ] **Troubleshooting Guide**: Common issues and solutions
  - **File**: `docs/DATA_TROUBLESHOOTING.md`

## Technical Requirements

### API Constraints

**Gamma API** (`https://gamma-api.polymarket.com`):
- Public endpoint, no authentication required
- Rate limits: Unknown (be conservative, add delays)
- Endpoints: `/events`, `/markets/{id}`, `/categories`

**CLOB API** (`https://clob.polymarket.com`):
- Public endpoints: `/book`, `/price`, `/midpoint`, `/prices-history`
- Authenticated endpoints: `/orders` (requires API keys)
- Rate limits: Unknown (be conservative)
- **Note**: May have geo-restrictions (use paper trading if needed)

**Price History Endpoint** (`/prices-history`):
- Parameters: `tokenID`, `market`, `interval`, `startTs`, `endTs`, `fidelity`
- Returns: `{"history": [{"timestamp": ..., "price": ...}]}`

### Database Schema

Key tables you'll populate:
- `markets` - Market metadata
- `outcomes` - Market outcomes (Yes/No, or multiple)
- `ohlcv_bars` - Historical price data (TimescaleDB hypertable)
- `orderbook_snapshots` - Orderbook data (TimescaleDB hypertable)

See: `migrations/001_add_polymarket_schema.sql`, `migrations/002_extend_existing_tables_for_polymarket.sql`

### Code Standards

- Follow existing patterns in `src/polytrader/data/ingestion/`
- Use structured logging (`get_logger(__name__)`)
- Handle errors gracefully (retry, log, continue)
- Use type hints
- Add docstrings (Google style)
- Follow `CONVENTIONS.md`

## Acceptance Criteria

### Phase 1: Basic Population (Week 1)
- [ ] Script can discover and store 50+ markets from Gamma API
- [ ] Script can fetch and store historical price data for 20+ markets
- [ ] Database contains diverse market types (binary, multi-outcome, different categories)
- [ ] Data validation script passes for stored data

### Phase 2: Production Ready (Week 2)
- [ ] Automated market discovery (can run on schedule)
- [ ] Comprehensive backfill service with progress tracking
- [ ] Error handling and retry logic robust
- [ ] Data quality monitoring in place
- [ ] Documentation complete

### Phase 3: Stress Testing (Week 2)
- [ ] Database contains 100+ markets, 200+ outcomes
- [ ] 10,000+ OHLCV bars across multiple timeframes
- [ ] System can handle data queries efficiently
- [ ] Production tests pass with populated database

## Testing Strategy

1. **Unit Tests**: Test individual ingestion services
2. **Integration Tests**: Test full pipeline (API → Database)
3. **Data Quality Tests**: Validate stored data
4. **Performance Tests**: Measure ingestion speed, database query performance

## Dependencies

- PostgreSQL database (already set up via `scripts/setup_postgresql.sh`)
- Python environment with dependencies (`pip install -e .`)
- API access (Gamma API public, CLOB API may need credentials)

## Success Metrics

- **Database Population**: 100+ markets, 200+ outcomes, 10,000+ price bars
- **Data Diversity**: All market types represented
- **Data Quality**: 100% validation pass rate
- **Automation**: Can run market discovery and backfill on schedule
- **Performance**: Can ingest 1000+ price bars per minute

## Getting Started

1. **Review Existing Code**:
   ```bash
   # Read ingestion services
   cat src/polytrader/data/ingestion/market_discovery.py
   cat src/polytrader/data/ingestion/backfill.py
   cat scripts/fetch_historical_data.py
   
   # Review API clients
   cat src/polytrader/data/polymarket/gamma_client.py
   cat src/polytrader/data/polymarket/clob_client.py
   ```

2. **Test Database Connection**:
   ```bash
   python scripts/check_postgresql_health.py
   ```

3. **Run Existing Script** (to understand current state):
   ```bash
   python scripts/fetch_historical_data.py --market-id 239826 --interval 1h
   ```

4. **Start Building**:
   - Begin with market discovery automation
   - Then build historical backfill
   - Finally add data quality checks

## Questions to Answer

- What's the best strategy for discovering diverse markets? (category-based? volume-based?)
- How to handle rate limiting from APIs?
- What's the optimal batch size for database writes?
- How to resume interrupted backfills?
- What data quality checks are most important?

## Notes

- The system uses **paper trading mode** by default (see `PAPER_TRADING=true` in config)
- CLOB API may have geo-restrictions - this is okay, use historical data endpoint which is public
- Focus on **data quality over quantity** - better to have 50 well-validated markets than 500 with issues
- Consider **incremental updates** - don't re-fetch existing data unnecessarily

---

**Remember**: Your goal is to create a **robust, production-ready data pipeline** that populates the database with **diverse, high-quality data** for comprehensive system testing. Quality and automation are more important than speed.
