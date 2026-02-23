# ARCHITECTURE.md — Polytrader System Design

> This document captures architectural decisions and system design. Update it as the system evolves.

---

## System Overview

**Polytrader** is a quantitative trading platform for professional traders.

```
┌─────────────────────────────────────────────────────────────────┐
│                         POLYTRADER                               │
├─────────────┬─────────────┬─────────────┬─────────────┬─────────┤
│    DATA     │   SIGNALS   │    RISK     │  EXECUTION  │   API   │
│  Ingestion  │   Alpha     │  Position   │   Order     │  REST/  │
│  Storage    │  Generation │  Sizing     │  Management │   WS    │
│  Replay     │  Indicators │  Limits     │  Broker     │         │
└─────────────┴─────────────┴─────────────┴─────────────┴─────────┘
        │             │             │             │
        └─────────────┴──────┬──────┴─────────────┘
                             │
                    ┌────────┴────────┐
                    │   CORE DOMAIN   │
                    │  Models, Types  │
                    │  Shared Logic   │
                    └─────────────────┘
```

---

## Decision Log

Record every significant architectural decision. Format:

```
### [DECISION-XXX] Title
**Date:** YYYY-MM-DD
**Status:** Proposed | Accepted | Deprecated | Superseded by DECISION-XXX
**Context:** What situation prompted this decision?
**Decision:** What did we decide?
**Rationale:** Why this approach over alternatives?
**Consequences:** What are the implications?
```

---

### [DECISION-001] Primary Database Selection

**Date:** 2024-01-16
**Status:** Accepted

**Context:** 
Need to store market data (OHLCV), trade history, positions, and system state.
High-frequency writes expected (1000s of orderbook snapshots per second).
Millions of rows in time-series tables.

**Options Considered:**
1. PostgreSQL — Battle-tested, excellent ecosystem, JSONB for flexibility
2. TimescaleDB — PostgreSQL extension optimized for time-series
3. QuestDB — Purpose-built for time-series, very fast ingestion
4. SQLite — Simple, no server, good for development

**Decision:** 
PostgreSQL with TimescaleDB extension (optional but recommended).

**Rationale:**
- PostgreSQL provides solid foundation with JSONB, excellent tooling, and reliability
- TimescaleDB adds automatic partitioning, compression, and continuous aggregates
- Can run without TimescaleDB (standard PostgreSQL) for development
- Migration scripts support both (003 for standard PostgreSQL, 004 for TimescaleDB)
- BRIN indexes and composite indexes optimize for high-frequency writes
- Compression reduces storage by ~90% for historical data

**Consequences:**
- Schema optimized with BRIN indexes for time-series data
- Composite indexes for common query patterns (market_id + outcome_id + timestamp)
- TimescaleDB optional but recommended for production
- Continuous aggregates available for hourly/daily rollups
- Compression policy automatically compresses data older than 7 days

---

### [DECISION-002] Async vs Sync Architecture

**Date:** 2024-01-20
**Status:** Accepted

**Context:**
Trading systems need to handle multiple concurrent data streams (market data, order updates, signals). The orchestration layer must coordinate I/O-bound operations (API calls, database queries) efficiently while maintaining responsiveness.

**Options Considered:**
1. **Sync + Threading** — Simple mental model, but Python GIL limits true parallelism for CPU-bound tasks
2. **AsyncIO** — Single-threaded concurrency, excellent for I/O-bound operations, simpler than multiprocessing
3. **Multiprocessing** — True parallelism, but complex IPC and overhead for I/O-bound tasks
4. **Hybrid** — AsyncIO for I/O, multiprocessing for CPU-bound (adds complexity)

**Decision:**
Use **AsyncIO (Option B)** as the primary concurrency model for the orchestration layer and I/O-bound operations.

**Rationale:**
- Most operations are I/O-bound: API calls (Polymarket Gamma/CLOB), database queries, WebSocket connections
- AsyncIO provides excellent concurrency for I/O without the complexity of multiprocessing
- Single-threaded event loop simplifies debugging and state management
- Can easily wrap sync operations with `asyncio.to_thread()` or `run_in_executor()` when needed
- Existing components (httpx, websockets) have excellent async support
- SQLAlchemy 2.0 supports async operations
- Can add multiprocessing later for CPU-intensive signal generation if needed (Option D)

**Consequences:**
- Orchestration layer uses `async/await` throughout
- Database operations use async SQLAlchemy sessions
- API clients use async HTTP clients (httpx.AsyncClient)
- Task scheduling uses APScheduler with async support
- Sync components wrapped with `asyncio.to_thread()` when needed
- Main entry point uses `asyncio.run()` to start event loop
- Future: CPU-intensive signal generation can run in separate processes via `ProcessPoolExecutor`

---

### [DECISION-002b] Whale position snapshots: normalized schema

**Date:** 2026-01-21
**Status:** Accepted

**Context:**
Agent 04 and factor code need historical whale positions. Two schemas existed: (1) one row per whale per time with a JSON `positions` column (migration 018); (2) one row per position per time (migration 026 / init_trader_tables). The writer (WhalePositionMonitor) used the JSON schema; some readers (e.g. whale_alignment_calculator) expected normalized rows; others expected different column names.

**Decision:**
Use the **normalized schema** (one row per position per snapshot) as the single canonical form for `whale_position_snapshots`. Columns: `id`, `snapshot_timestamp`, `trader_address`, `market_id`, `outcome_id`, `shares`, `entry_price`, `current_price`, `position_value_usd`, `unrealized_pnl`, `trader_tier`, `market_title`, `outcome_title`, `created_at`, with `UNIQUE (snapshot_timestamp, trader_address, market_id, outcome_id)`.

**Rationale:**
- Matches init_trader_tables and migration 026; no second table or migration split.
- Fits whale_alignment_calculator and typical analytics (filter by market, outcome, tier).
- One writer change (expand API position list into rows in WhalePositionMonitor._save_snapshot); readers that expected JSON/aggregates are updated to query normalized rows (or aggregate in SQL/code).

**Consequences:**
- WhalePositionMonitor._save_snapshot inserts one row per position; _get_previous_snapshot reconstructs WhaleSnapshot by aggregating rows for that whale and latest snapshot_timestamp.
- All readers of whale_position_snapshots use the normalized columns (trader_address, market_id, outcome_id, position_value_usd, unrealized_pnl, trader_tier, etc.).

---

### [DECISION-003] Backtest Engine Design

**Date:** 2025-01-16
**Status:** Accepted

**Context:**
Need to simulate trading strategies on historical data accurately.

**Key Requirements:**
- No look-ahead bias
- Realistic fill simulation
- Reproducible results
- Fast iteration for research

**Options Considered:**
1. Event-driven — Process events chronologically, realistic but slower
2. Vectorized — Pandas/numpy operations, fast but less realistic
3. Hybrid — Vectorized signals, event-driven execution

**Decision:**
**Hybrid Architecture**: AsyncIO for I/O-bound operations, sync with ThreadPoolExecutor for CPU-bound operations.

**Rationale:**
- **Most operations are I/O-bound**: API calls (Gamma, CLOB, Data APIs), database queries, WebSocket streams
- **AsyncIO excels at I/O**: Can handle thousands of concurrent connections efficiently
- **Existing async code**: WebSocket client and real-time ingestion already use async
- **CPU-bound operations**: Signal generation and risk calculations can benefit from parallelization
- **Pragmatic approach**: Leverage existing async infrastructure, add threading where needed
- **SQLAlchemy compatibility**: Can use sync SQLAlchemy with async via `run_in_executor` or migrate to async SQLAlchemy later
- **FastAPI support**: FastAPI is async-native, fits well with async architecture

**Implementation Strategy:**
- **I/O Operations** (AsyncIO): API clients, WebSocket streams, database queries (via `run_in_executor`), network operations
- **CPU Operations** (ThreadPoolExecutor): Signal generation (already uses ThreadPoolExecutor), risk calculations, data processing
- **Orchestration** (AsyncIO): Main trading loop, task scheduling (APScheduler with async support), event handling

**Consequences:**
- **Positive**: Efficient concurrent I/O, better resource utilization, scalable to many markets, compatible with FastAPI
- **Considerations**: Need connection pooling, some components need async wrappers, ThreadPoolExecutor for CPU-bound (GIL limits parallelism but acceptable for current scale)
- **Migration Path**: Keep existing sync code, gradually migrate I/O to async, use `asyncio.to_thread()` for sync code in async context, consider async SQLAlchemy (`asyncpg`) for future

---

### [DECISION-004] Caching Strategy

**Date:** 2025-01-16
**Status:** Accepted

**Context:**
The system needs to cache frequently accessed data to improve performance and reduce load on external APIs and database. Current implementation uses in-memory caching in `SignalEngine` for market data. As the system scales horizontally (Phase 3 of scalability roadmap), shared caching becomes necessary.

**Options Considered:**
1. **In-Memory Caching** (current approach)
   - Simple, no external dependencies, fast access
   - Limited to single instance, lost on restart, memory constraints
   - Use cases: Single instance, development, small scale

2. **Redis Caching**
   - Shared across instances, persistent (optional), high performance, distributed
   - Additional infrastructure, network latency, operational complexity
   - Use cases: Multi-instance, production, horizontal scaling

3. **Hybrid Approach**
   - In-memory for single instance, Redis for multi-instance
   - More complex, need to manage two caches
   - Use cases: Transition period, different cache needs

**Decision:**
**Phased Approach**: Start with in-memory caching, migrate to Redis when scaling horizontally (Phase 3).

**Rationale:**
- **Current Scale**: Single instance setup (Phase 1) doesn't require Redis yet
- **Scalability Roadmap**: Horizontal scaling planned for Phase 3 (12-18 months)
- **Operational Simplicity**: Avoid unnecessary infrastructure complexity until needed
- **Migration Path**: Design caching abstraction layer to enable easy migration
- **Performance**: In-memory caching is sufficient for current needs and faster than Redis for single instance
- **Cost**: No additional infrastructure costs until needed

**Implementation Strategy:**
- **Phase 1 (Current)**: In-memory caching using `TTLCache` or similar
  - `SignalEngine` already uses in-memory cache for market data
  - API clients can use in-memory caching for responses
  - Database query results cached in-memory

- **Phase 2 (Future)**: Create caching abstraction layer
  - Abstract cache interface (`Cache` protocol/ABC)
  - Implementations: `InMemoryCache`, `RedisCache`
  - Components use abstraction, not concrete implementation

- **Phase 3 (When Scaling)**: Migrate to Redis
  - Add Redis dependency when horizontal scaling begins
  - Switch cache implementation to Redis
  - Maintain in-memory as fallback for development

**Consequences:**
- **Positive**:
  - Simple initial implementation
  - No additional infrastructure needed now
  - Easy migration path when needed
  - Abstraction layer enables flexibility

- **Considerations**:
  - Need to design cache abstraction early
  - Migration required when scaling horizontally
  - Redis adds operational complexity (monitoring, backup, etc.)
  - Network latency for Redis (minimal but present)

- **Dependencies**:
  - Current: None (in-memory only)
  - Future: `redis>=5.0.0` (when migrating to Phase 3)

- **Migration Path**:
  1. Create cache abstraction layer (`src/polytrader/core/cache.py`)
  2. Implement `InMemoryCache` (current behavior)
  3. Update components to use abstraction
  4. When scaling horizontally, implement `RedisCache`
  5. Switch configuration to use Redis

---

### [DECISION-005] Message Queue

**Date:** 2025-01-16
**Status:** Deferred

**Context:**
The Orchestration agent may choose to implement an event-driven architecture for component communication. A message queue could enable decoupled, asynchronous communication between components, event replay, and better scalability.

**Options Considered:**
1. **No Message Queue** (current approach)
   - Simple, no additional infrastructure, direct component calls
   - Tight coupling, harder to scale, no event replay
   - Use cases: Single instance, simple workflows, synchronous communication

2. **Redis Pub/Sub**
   - Simple, lightweight, already available if Redis chosen for caching
   - No message persistence, no guaranteed delivery, no event replay
   - Use cases: Simple event notifications, real-time updates, ephemeral events

3. **RabbitMQ**
   - Mature, reliable, supports complex routing, message persistence, guaranteed delivery
   - Additional infrastructure, operational complexity, learning curve
   - Use cases: Complex event routing, guaranteed delivery, durable messages

4. **Apache Kafka**
   - High throughput, event replay, distributed, scalable, event sourcing support
   - Complex, overkill for current needs, significant operational overhead
   - Use cases: High-volume event streams, event sourcing, event replay requirements

**Decision:**
**Defer Decision**: Wait for Orchestration agent to complete and determine if event-driven architecture is needed.

**Rationale:**
- **Orchestration Dependency**: Message queue need depends on orchestration design choice
- **Current State**: No event-driven architecture implemented yet
- **Uncertainty**: May not need message queue if orchestration uses direct calls or simple event bus
- **Avoid Premature Optimization**: Don't add infrastructure until requirements are clear
- **Flexibility**: Can add message queue later if needed without major refactoring

**Future Decision Criteria:**
When Orchestration agent completes, evaluate:
- Does orchestration use event-driven architecture?
- What is the event volume and throughput?
- Is message persistence required?
- Is event replay needed?
- What is the operational complexity tolerance?

**If Message Queue Needed:**
- **Recommendation**: Start with Redis Pub/Sub if Redis already chosen for caching
- **Alternative**: RabbitMQ if guaranteed delivery and persistence required
- **Avoid**: Kafka (too complex for current needs)

**Consequences:**
- **Positive**:
  - No premature infrastructure decisions
  - Can make informed decision after orchestration design
  - Avoid unnecessary complexity

- **Considerations**:
  - May need to refactor if message queue added later
  - Event-driven architecture design should consider future message queue integration
  - Orchestration agent should design with message queue possibility in mind

- **Dependencies**:
  - Current: None
  - Future: Depends on decision (Redis pub/sub, RabbitMQ, or none)

---

### [DECISION-006] Market identity: slug vs ID and canonical source of truth

**Date:** 2026-02-22
**Status:** Accepted

**Context:**
Polymarket exposes the same logical market under two identifier schemes: a long hex (e.g. condition_id) and a shorter numeric id (e.g. Gamma API id). Gamma also exposes the same market via two endpoints: `/events` (returns `event_id`) and `/markets` (returns `id`), so the same slug can appear with two different numeric IDs. Discovery uses both endpoints; ingestion may receive the same slug with different IDs. Logs show `market_slug_exists_different_id` when the repository finds an existing row with the same slug but a different `id`.

**Decision:**
- **Same slug, two IDs is expected.** We prefer `id` (from `/markets`) over `event_id` in `GammaClient.parse_market()` so the same slug consistently yields the same PK when the API returns both. The market repository handles relisted markets and slug/ID conflicts (see `market_repository.get_or_create` / `upsert`): one row per slug, existing id stays the PK. When the incoming id differs, it is stored in **`market_aliases`** so `get(alternate_id)` returns the same market (scalable resolution layer).
- **Canonical source of truth** for market identity is the **repository**: resolve markets via `get(market_id)` (which resolves aliases), or by slug with `get_by_slug`. Do not mix id types across signals, execution, and analytics.

**Rationale:**
- Prevents inconsistent references (e.g. signals keyed by condition_id, execution by numeric id) and data-integrity issues.
- The repository already detects slug/ID conflicts and updates or reconciles; the remaining risk is inconsistent resolution elsewhere in the stack.

**Consequences:**
- Document this in architecture and audits. Ensure signals, execution, and analytics always resolve market via the repository (by slug or by the same id type), not mixed.

---

## Data Flow

### Market Data Pipeline

```
[External Source] → [Ingestion] → [Normalization] → [Storage] → [Distribution]
                                                          ↓
                                                    [Signals]
                                                          ↓
                                                    [Risk Check]
                                                          ↓
                                                    [Execution]
```

### Order Lifecycle

```
[Signal] → [Order Created] → [Risk Approved] → [Sent to Broker]
                                                      ↓
[Filled] ← [Partially Filled] ← [Acknowledged] ← [Accepted]
    ↓
[Position Updated] → [P&L Calculated]
```

---

## Component Boundaries

### Data Layer
- **Owns:** Market data, OHLCV storage, data quality
- **Exposes:** Clean, normalized price data
- **Does NOT:** Make trading decisions, know about positions

### Signals Layer
- **Owns:** Alpha generation, indicator calculation
- **Exposes:** Trading signals with confidence/strength
- **Does NOT:** Execute trades, manage risk

### Risk Layer
- **Owns:** Position limits, exposure management, drawdown controls
- **Exposes:** Approved order sizes, risk metrics
- **Does NOT:** Generate signals, route orders

### Execution Layer
- **Owns:** Order routing, fill management, broker communication
- **Exposes:** Order status, execution reports
- **Does NOT:** Decide what to trade, calculate position sizes

---

## External Dependencies

| Dependency | Purpose | Criticality | Fallback |
|------------|---------|-------------|----------|
| [Broker API] | Order execution | Critical | [TBD] |
| [Data Provider] | Market data | Critical | [TBD] |
| [Database] | State storage | Critical | [TBD] |

---

## Performance Requirements

### Latency Targets

| Metric | Target | Rationale |
|--------|--------|-----------|
| Arbitrage E2E (WebSocket → Order) | P95 < 500ms, P99 < 1s | Opportunities close in 1-5s; must execute before price adjusts |
| Batch Signal Generation | P95 < 2s | Non-latency-critical path; aligns with Prometheus alert threshold |
| Database Query | P95 < 50ms | Cumulative impact on E2E arbitrage path |
| Jitter (stddev) | < 100ms | Execution consistency more important than raw speed |
| Trading Loop Cycle | Every 10s | Orchestration overhead; acceptable for non-arbitrage flows |

### Component Latency Budget (Arbitrage Path)

The 500ms E2E budget is allocated across components:

| Component | Budget | Notes |
|-----------|--------|-------|
| WebSocket receive → Detection | < 50ms | Parse message, check deviation threshold |
| Detection → Signal creation | < 50ms | Pure computation, create ArbitrageOpportunity |
| Signal → Risk validation | < 100ms | Position limits, exposure checks, equity lookup |
| Risk validation → Order creation | < 50ms | Build order from signal |
| Order → CLOB API submission | < 100ms | Queue + network to Polymarket |
| CLOB API round-trip | ~150-250ms | External, uncontrollable |

### External Latency Budget

Based on real-world measurements (2026-02-20):

| Component | Typical Latency | P95 | Notes |
|-----------|-----------------|-----|-------|
| CLOB API round-trip | 150-250ms | ~200ms | Rate limit: 15 req/s, burst: 30 |
| CLOB Orderbook | 100-120ms | ~200ms | Critical path for order execution |
| WebSocket updates (RTDS) | 10-50ms | ~100ms | Regional variation, public endpoint |
| Gamma API | 80-150ms | ~300ms | Rate limit: 10 req/s, burst: 20 |

Reserve **200-250ms** budget for external network in E2E calculations.

**Headroom analysis:** With ~25ms internal processing and ~200ms external, total E2E is ~225ms. This leaves ~275ms headroom before the 500ms target.

### Throughput Targets

| Metric | Target | Rationale |
|--------|--------|-----------|
| Data ingestion | 1000 events/second | WebSocket message handling capacity |
| Backtest speed | 1 year/minute | Historical simulation throughput |

---

## Security Considerations

- API keys stored in environment variables or secrets manager, never in code
- All external communication over TLS
- Broker API credentials have minimum required permissions
- Audit log for all trading decisions
- Rate limiting on API endpoints

---

## Current System Components

The system has evolved beyond the original core modules. Current components:

| Module | Purpose |
|--------|---------|
| `agents/` | Multi-agent trading system (20+ specialized agents for market analysis, signals, risk) |
| `orchestration/` | Trading loop coordination, system lifecycle management |
| `analytics/` | Factor calculation, market regime detection, performance analysis |
| `portfolio/` | HRP optimization, position management, rebalancing |
| `ml/` | Machine learning models for signal generation |
| `observability/` | Metrics collection, distributed tracing, monitoring |
| `safety/` | Circuit breakers, kill switches, emergency risk controls |
| `monitoring/` | Alerting rules, dashboards, health checks |

---

## Future Considerations

Things we've explicitly deferred but should revisit:

- [ ] Multi-asset class support
- [ ] Distributed deployment
- [x] Real-time risk dashboard (implemented in `api/routes/`)
- [ ] Strategy marketplace
- [x] ML-based signals (implemented in `ml/`)

---

## Glossary

| Term | Definition |
|------|------------|
| Alpha | Excess return above benchmark |
| Drawdown | Peak-to-trough decline in portfolio value |
| Fill | Executed portion of an order |
| Slippage | Difference between expected and actual execution price |
| OHLCV | Open, High, Low, Close, Volume — standard price bar format |

---

*Last updated: 2026-02-20*
