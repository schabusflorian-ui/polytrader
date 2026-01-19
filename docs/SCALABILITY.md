# Scalability Design

This document outlines the scalability strategy for Polytrader, including horizontal scaling, database scaling, and performance optimization.

## Current Architecture

### Single Instance

**Current State**:
- Single application instance
- Single database instance
- All components in one process

**Limitations**:
- Vertical scaling only (more CPU/memory)
- Single point of failure
- Limited throughput

---

## Scaling Strategy

### Phase 1: Vertical Scaling (Current)

**Approach**: Increase resources on single instance

**Actions**:
- Increase CPU cores
- Increase memory
- Optimize database (connection pooling, indexes)
- Optimize code (parallel processing)

**Limitations**:
- Hardware limits
- Cost increases linearly
- Single point of failure

**Target Capacity**:
- 100+ markets
- 10+ strategies
- 1000+ signals/minute
- 100+ orders/minute

---

### Phase 2: Horizontal Scaling (Future)

**Approach**: Multiple application instances

**Architecture**:
```
                    ┌─────────────┐
                    │  Load       │
                    │  Balancer   │
                    └──────┬──────┘
                           │
        ┌──────────────────┼──────────────────┐
        │                  │                  │
   ┌────▼────┐       ┌────▼────┐       ┌────▼────┐
   │ Instance│       │ Instance│       │ Instance│
   │    1    │       │    2    │       │    3    │
   └────┬────┘       └────┬────┘       └────┬────┘
        │                  │                  │
        └──────────────────┼──────────────────┘
                           │
                    ┌──────▼──────┐
                    │  Database    │
                    │  (Primary)   │
                    └──────────────┘
```

**Components**:
- **Load Balancer**: Distribute requests across instances
- **Application Instances**: Stateless, can scale horizontally
- **Database**: Shared state (needs scaling strategy)

**Challenges**:
- **State Management**: Where to store state?
- **Database Bottleneck**: Single database becomes bottleneck
- **Coordination**: How to coordinate between instances?

---

## Database Scaling

### Option 1: Read Replicas

**Architecture**:
```
                    ┌─────────────┐
                    │  Primary    │
                    │  (Writes)   │
                    └──────┬──────┘
                           │
        ┌──────────────────┼──────────────────┐
        │                  │                  │
   ┌────▼────┐       ┌────▼────┐       ┌────▼────┐
   │ Replica │       │ Replica │       │ Replica │
   │    1    │       │    2    │       │    3    │
   │(Reads)  │       │(Reads)  │       │(Reads)  │
   └─────────┘       └─────────┘       └─────────┘
```

**Benefits**:
- Distribute read load
- Improve read performance
- High availability (failover)

**Implementation**:
- PostgreSQL streaming replication
- Application routes reads to replicas
- Writes go to primary

**Use Cases**:
- Read-heavy workloads (market data queries)
- Reporting and analytics
- Historical data access

---

### Option 2: Sharding

**Architecture**:
```
        ┌─────────────┐
        │  Shard 1    │
        │ (Markets    │
        │  0-1000)    │
        └─────────────┘
        
        ┌─────────────┐
        │  Shard 2    │
        │ (Markets    │
        │ 1001-2000)  │
        └─────────────┘
        
        ┌─────────────┐
        │  Shard 3    │
        │ (Markets    │
        │ 2001-3000)  │
        └─────────────┘
```

**Benefits**:
- Distribute write load
- Scale horizontally
- Isolate failures

**Challenges**:
- Complex sharding logic
- Cross-shard queries difficult
- Data migration complexity

**Use Cases**:
- Very high write volume
- Large datasets (millions of markets)
- Geographic distribution

---

### Option 3: TimescaleDB Partitioning

**Architecture**:
```
TimescaleDB Hypertable
├── Chunk 1 (2024-01)
├── Chunk 2 (2024-02)
├── Chunk 3 (2024-03)
└── ...
```

**Benefits**:
- Automatic partitioning by time
- Efficient queries on time ranges
- Easy data retention (drop old chunks)

**Implementation**:
- Already using TimescaleDB
- Automatic chunking
- Compression for old data

**Use Cases**:
- Time-series data (OHLCV bars, orderbook snapshots)
- Historical data retention
- Efficient time-range queries

---

## Caching Strategy

**Decision**: See [ARCHITECTURE.md](../ARCHITECTURE.md) DECISION-004

**Current Approach**: In-memory caching (Phase 1)
- Using in-memory cache for market data, API responses
- Simple, fast, no external dependencies
- Sufficient for single-instance deployment

**Future Approach**: Redis caching (Phase 3)
- Migrate to Redis when scaling horizontally
- Shared cache across instances
- Persistent caching for reliability

**Implementation**:
```python
# Phase 1: In-memory (current)
from cachetools import TTLCache

cache = TTLCache(maxsize=1000, ttl=60)

@cache.memoize()
def get_market(self, market_id: str):
    return self._fetch_market(market_id)

# Phase 3: Redis (future)
# Will use cache abstraction layer
from polytrader.core.cache import get_cache

cache = get_cache()  # Returns InMemoryCache or RedisCache based on config
market = cache.get(f"market:{market_id}", default_factory=lambda: self._fetch_market(market_id))
```

---

## Load Balancing

### Strategy: Round-Robin with Health Checks

**Configuration**:
- **Algorithm**: Round-robin
- **Health Checks**: Every 10 seconds
- **Sticky Sessions**: Not needed (stateless)

**Implementation**:
- Nginx, HAProxy, or cloud load balancer
- Health check endpoint: `/health`
- Remove unhealthy instances

---

## State Management

### Stateless Design

**Principle**: Application instances should be stateless

**State Storage**:
- **Database**: Persistent state (markets, orders, positions)
- **Cache**: Temporary state (market data, session data)
- **Message Queue**: Event state (if using events)

**Benefits**:
- Easy horizontal scaling
- No state synchronization needed
- Simple failover

---

## Message Queue

**Decision**: See [ARCHITECTURE.md](../ARCHITECTURE.md) DECISION-005

**Status**: Deferred until Orchestration agent completes

**Rationale**: Message queue need depends on orchestration design. If orchestration uses event-driven architecture, message queue may be needed. Otherwise, direct calls or simple event bus may suffice.

**Future Options** (if needed):
- **Redis Pub/Sub**: Simple, lightweight, if Redis already chosen for caching
- **RabbitMQ**: If guaranteed delivery and persistence required
- **Kafka**: Avoid (too complex for current needs)

**Use Cases** (if implemented):
- Market data distribution
- Order processing
- Event notifications
- Component decoupling

---

## Scaling Roadmap

### Phase 1: Current (Single Instance)
- ✅ Optimize database (indexes, connection pooling)
- ✅ Optimize code (parallel processing, caching)
- ✅ Monitor performance

**Target**: 100+ markets, 1000+ signals/minute

---

### Phase 2: Read Replicas (6-12 months)
- Add read replicas
- Route reads to replicas
- Monitor replication lag

**Target**: 500+ markets, 5000+ signals/minute

---

### Phase 3: Horizontal Scaling (12-18 months)
- Multiple application instances
- Load balancer
- Redis caching
- Stateless design

**Target**: 1000+ markets, 10,000+ signals/minute

---

### Phase 4: Advanced Scaling (18+ months)
- Database sharding (if needed)
- Message queue (if needed)
- Geographic distribution

**Target**: 10,000+ markets, 100,000+ signals/minute

---

## Performance Targets

| Metric | Phase 1 | Phase 2 | Phase 3 | Phase 4 |
|--------|---------|---------|---------|---------|
| **Markets** | 100 | 500 | 1,000 | 10,000 |
| **Signals/min** | 1,000 | 5,000 | 10,000 | 100,000 |
| **Orders/min** | 100 | 500 | 1,000 | 10,000 |
| **Database QPS** | 1,000 | 5,000 | 10,000 | 100,000 |
| **API Calls/min** | 10,000 | 50,000 | 100,000 | 1,000,000 |

---

## Monitoring & Alerting

### Key Metrics

1. **Application Metrics**:
   - Request latency
   - Error rates
   - Throughput
   - Resource usage

2. **Database Metrics**:
   - Query latency
   - Connection pool usage
   - Replication lag
   - Disk I/O

3. **Infrastructure Metrics**:
   - CPU usage
   - Memory usage
   - Network I/O
   - Disk usage

### Alerting Thresholds

- **High Latency**: >500ms for 5 minutes
- **High Error Rate**: >5% for 5 minutes
- **Database Connection Pool**: >80% utilization
- **Replication Lag**: >10 seconds
- **CPU Usage**: >80% for 10 minutes

---

## Recommendations

### Immediate (Phase 1)

1. **Optimize Current Architecture**
   - Database indexes
   - Connection pooling
   - Code optimization
   - Caching

2. **Monitor Performance**
   - Set up monitoring
   - Track key metrics
   - Identify bottlenecks

### Future (Phase 2+)

3. **Add Read Replicas**
   - Distribute read load
   - Improve performance
   - High availability

4. **Horizontal Scaling**
   - Multiple instances
   - Load balancer
   - Redis caching

5. **Advanced Scaling**
   - Database sharding (if needed)
   - Message queue (if needed)

---

*Last updated: 2025-01-16*
