# Factor Analysis Architecture - Engineering Decisions

**Date**: 2026-01-21  
**Perspective**: CTO/Head of Engineering  
**Status**: Architectural Decision Record (ADR)

---

## Context

Factor Analysis Framework (Agent 14) needs data pipeline integration. Existing infrastructure includes:
- 272k market metrics (liquidity, edge, momentum) in `market_metrics` table
- Whale tracking service running every 6 hours
- TaskScheduler in TradingOrchestrator (13+ scheduled tasks)
- 282k OHLCV bars for 15k markets
- 20k active markets with continuous data collection

**Question**: How to architect factor calculations for scale, maintainability, and performance?

---

## Decision 1: Data Source Strategy

### Analysis

**Option A: Use existing market_metrics table**
- ✅ Pro: 68% market coverage already, no duplication
- ✅ Pro: Single source of truth
- ❌ Con: Schema not optimized for factor analysis (missing whale/flow fields)
- ❌ Con: Tight coupling with metrics calculation

**Option B: Separate factor tables only**
- ✅ Pro: Clean separation of concerns
- ✅ Pro: Factor-specific schema (whale tracking, flow, correlations)
- ❌ Con: Data duplication (liquidity, volume already in metrics)
- ❌ Con: Sync complexity

**Option C: Hybrid approach (RECOMMENDED)**
- ✅ Pro: Leverage metrics for base factors (liquidity, volume, momentum, volatility)
- ✅ Pro: Specialized tables for complex factors (whale, flow, quality)
- ✅ Pro: No duplication of computational work
- ✅ Pro: Clean separation: simple metrics vs advanced factors

### Decision: **Hybrid Architecture**

```
market_metrics (existing)          factor_analysis (specialized)
├── liquidity_score         ─┐    ├── trader_profiles
├── edge                     │    ├── market_success_metrics  
├── momentum_score           ├──> ├── market_flow_metrics
├── volatility_score         │    ├── cross_market_correlations
├── value_ratio              │    ├── trader_market_activity
└── kelly_fraction          ─┘    └── whale_alerts

         FactorCalculator
              │
              ├── Basic factors: Read from market_metrics (JOIN)
              ├── Whale factors: Read from factor_analysis tables
              └── Output: market_factor_scores (composite + percentiles)
```

**Rationale**: 
- Don't recompute what exists (DRY principle)
- Specialized tables for specialized data (SRP)
- `market_factor_scores` becomes aggregation layer (CQRS pattern)

---

## Decision 2: Scheduling Strategy

### Analysis

**Option A: Add to TradingOrchestrator**
- ✅ Pro: Centralized scheduling, existing infrastructure
- ✅ Pro: Simple to implement
- ❌ Con: Tight coupling (factor calc failure affects trading)
- ❌ Con: Harder to scale independently
- ❌ Con: Already has 13+ tasks (complexity)

**Option B: Separate FactorCalculationService**
- ✅ Pro: Independent scaling (can run on separate instance)
- ✅ Pro: Isolated failures (doesn't affect trading)
- ✅ Pro: Clean boundaries (microservice-ready)
- ✅ Pro: Easier to disable/enable
- ❌ Con: More infrastructure (separate process)

**Option C: Extend whale tracking service**
- ✅ Pro: Already runs factor calculations
- ✅ Pro: Natural fit (whale factors need whale data)
- ❌ Con: Name confusion (whale tracking ≠ all factors)
- ❌ Con: Wrong abstraction level

### Decision: **Separate FactorCalculationService** (microservice pattern)

```python
# New service: src/polytrader/analytics/factors/factor_calculation_service.py

class FactorCalculationService:
    """Independent service for periodic factor calculation."""
    
    def __init__(self, scheduler: TaskScheduler):
        self.scheduler = scheduler
        self.calculator = FactorCalculator()
    
    async def start(self):
        # Tiered calculations
        self.scheduler.add_job(self._calculate_high_value, interval=15*60)  # 15 min
        self.scheduler.add_job(self._calculate_all, interval=60*60)  # 1 hour
        self.scheduler.add_job(self._aggregate_categories, cron="0 * * * *")  # Top of hour
    
    async def _calculate_high_value(self):
        """Calculate factors for top 100 markets by volume."""
        
    async def _calculate_all(self):
        """Calculate factors for all active markets."""
        
    async def _aggregate_categories(self):
        """Aggregate factors at category level."""
```

**Rationale**:
- **Scalability**: Can run on dedicated instance if load increases
- **Reliability**: Factor calc failures don't crash trading loop
- **Deployability**: Can deploy factor updates independently
- **Observability**: Separate logs/metrics for factor calculations

---

## Decision 3: Whale Integration

### Analysis

**Option A: Use existing whale tracking as-is**
- ✅ Pro: Zero development time
- ❌ Con: Doesn't populate factor tables (returns None)
- ❌ Con: Missing flow metrics, success metrics

**Option B: Enhance existing whale tracking (RECOMMENDED)**
- ✅ Pro: Proven data collection (already runs every 6 hours)
- ✅ Pro: Leverage existing API integrations
- ✅ Pro: Incremental improvement (not rewrite)
- ✅ Pro: Maintains backward compatibility

**Option C: New pipeline**
- ❌ Con: Duplicate effort (already exists)
- ❌ Con: Risk of inconsistent data
- ❌ Con: More maintenance burden

### Decision: **Enhance Existing Whale Tracking**

Modify `scripts/start_whale_tracking.py` to populate factor tables:

```python
# Enhanced whale tracking flow
1. Collect whale positions (existing) → trader_profiles
2. Calculate flow metrics (NEW) → market_flow_metrics
3. Calculate success metrics (NEW) → market_success_metrics  
4. Detect whale alerts (NEW) → whale_alerts
5. Update trader activity (NEW) → trader_market_activity
```

**Rationale**:
- Reuse proven data collection code
- Natural data flow (positions → profiles → metrics)
- Single pipeline reduces sync issues

---

## Decision 4: Update Frequency (Tiered Strategy)

### Analysis

**Option A: Hourly for all**
- ❌ Con: Wasteful (most markets don't need frequent updates)
- ❌ Con: DB load (15k markets × hourly = high)

**Option B: Tiered by market value (RECOMMENDED)**
- ✅ Pro: Efficient (compute where it matters)
- ✅ Pro: Scalable (load scales with value, not count)
- ✅ Pro: Better UX (high-value markets always fresh)

**Option C: Event-driven**
- ✅ Pro: Most efficient
- ❌ Con: Complex (need event bus, state management)
- ❌ Con: Over-engineering for current scale

### Decision: **Tiered Update Strategy**

```
Tier 1: Top 100 markets by volume → Every 15 minutes
Tier 2: Top 1000 markets → Every hour  
Tier 3: All other active markets → Every 4 hours
Category aggregates → Every hour (top of hour)
Historical factors → Daily at 2 AM UTC
```

**Category-level aggregation**:
```sql
-- Materialize category factors hourly
INSERT INTO category_factor_aggregates
SELECT 
    category,
    AVG(smart_money_factor) as avg_smart_money,
    AVG(whale_activity_factor) as avg_whale_activity,
    COUNT(*) as market_count,
    NOW() as calculated_at
FROM market_factor_scores
WHERE updated_at > NOW() - INTERVAL '1 hour'
GROUP BY category;
```

**Rationale**:
- **Performance**: 100 markets × 15min = 9.6k calcs/day (manageable)
- **Freshness**: High-value markets stay current
- **Cost**: 80/20 rule (80% of value in 20% of markets)

---

## Decision 5: Microstructure Factors

### Analysis

**Current State**: 3 implemented but not integrated, 4 not implemented

**Decision**: **Integrate implemented, defer unimplemented**

Priority order:
1. **P1**: Integrate 3 existing methods (4 hours work)
2. **P2**: Implement missing 4 factors (2 days work) → Defer to Phase 2

**Rationale**: Quick win (integrate existing) before new development

---

## Decision 6: Data Pipeline Architecture

### Final Architecture (Layered)

```
┌─────────────────────────────────────────────────────────────┐
│ Layer 4: Consumption (Strategies, API)                      │
│ - TradePlanner.filter_by_factor_score()                     │
│ - SignalEngine.enrich_context()                             │
│ - API: GET /api/factors/market/{id}                         │
└─────────────────────────────────────────────────────────────┘
                              ↑
┌─────────────────────────────────────────────────────────────┐
│ Layer 3: Aggregation (FactorCalculator)                     │
│ - Reads: market_metrics (base) + factor_analysis (whale)    │
│ - Computes: Percentiles, composite scores                   │
│ - Writes: market_factor_scores (output)                     │
└─────────────────────────────────────────────────────────────┘
                              ↑
┌─────────────────────────────────────────────────────────────┐
│ Layer 2: Specialized Calculation                            │
│ - FactorCalculationService (tiered scheduling)              │
│ - Enhanced Whale Tracking (every 6 hours)                   │
│ - FlowTracker (calculates flow metrics)                     │
└─────────────────────────────────────────────────────────────┘
                              ↑
┌─────────────────────────────────────────────────────────────┐
│ Layer 1: Data Collection (Existing Infrastructure)          │
│ - Market Discovery (periodic)                               │
│ - OHLCV Collection (continuous)                             │
│ - Whale Position Collection (every 6 hours)                 │
│ - Market Metrics Calculation (existing)                     │
└─────────────────────────────────────────────────────────────┘
```

---

## Implementation Priority (Based on Architecture)

### Phase 1: Foundation (Week 1) - CRITICAL
**Goal**: Get basic factors working with existing data

1. **Day 1**: Modify FactorCalculator to read from market_metrics ✅
   - JOIN market_metrics for liquidity, volume, momentum, volatility
   - Remove duplicate calculations
   - Test with existing 272k metrics

2. **Day 2**: Create FactorCalculationService ✅
   - Separate service with TaskScheduler
   - Tiered calculation (15min/1hr/4hr)
   - Category aggregation

3. **Day 3**: Integrate microstructure factors ✅
   - Wire 3 implemented methods into calculate_factors()
   - Test with existing orderbook data
   - Deploy

### Phase 2: Whale Data Pipeline (Week 2) - HIGH
**Goal**: Populate whale tracking tables

4. **Day 4-5**: Enhance whale tracking service ✅
   - Modify start_whale_tracking.py
   - Populate: trader_profiles, trader_market_activity
   - Calculate: market_success_metrics

5. **Day 6-7**: Flow metrics pipeline ✅
   - Use FlowTracker to populate market_flow_metrics
   - Run every 5 minutes for high-value markets
   - Test whale factors return non-None

### Phase 3: Production Hardening (Week 3) - MEDIUM
**Goal**: Production-ready deployment

6. **Day 8-9**: Monitoring & alerting
   - Factor calculation metrics
   - Data staleness alerts
   - Performance dashboards

7. **Day 10**: Documentation & deployment
   - Update AGENT_DEPLOYMENT_TRACKER.md
   - Create runbook
   - Deploy to production

---

## Engineering Principles Applied

1. **Don't Repeat Yourself (DRY)**: Leverage existing market_metrics
2. **Single Responsibility (SRP)**: Separate service for factor calculations
3. **Separation of Concerns**: Data collection ≠ calculation ≠ consumption
4. **YAGNI**: Don't implement missing microstructure factors yet
5. **Progressive Enhancement**: Start simple (basic factors) → add complexity (whale factors)
6. **Fail-Safe Defaults**: Returns None if data unavailable (no crashes)
7. **Scalability**: Tiered updates (efficient resource usage)

---

## Risk Mitigation

| Risk | Mitigation |
|------|------------|
| Factor calc slows trading | Separate service (isolated failures) |
| Data quality issues | Validation + monitoring + alerts |
| Scale (15k markets) | Tiered updates (focus on high-value) |
| Pipeline failures | Graceful degradation (return None) |
| Schema changes | Versioning in market_factor_scores |

---

## Success Metrics

**Week 1 (Foundation)**:
- ✅ Basic factors use market_metrics (0 duplicate calcs)
- ✅ FactorCalculationService running independently
- ✅ 3 microstructure factors integrated
- ✅ Category aggregates calculated hourly

**Week 2 (Whale Pipeline)**:
- ✅ 1000+ trader profiles populated
- ✅ Flow metrics calculated for top 100 markets
- ✅ Whale factors return non-None values
- ✅ <5% None rate for Phase 2 factors

**Week 3 (Production)**:
- ✅ 0 trading loop interruptions from factors
- ✅ <100ms p99 for factor lookup
- ✅ 95% market coverage (factors calculated)
- ✅ Monitoring dashboards operational

---

## Architecture Decision: APPROVED

**Decision**: Hybrid data architecture + Separate calculation service + Enhanced whale tracking + Tiered updates

**Rationale**: Maximizes reuse, minimizes coupling, scales efficiently

**Next Step**: Execute implementation plan (10 days, 3 phases)

---

**Architect**: Claude (AI Agent, CTO perspective)  
**Date**: 2026-01-21  
**Status**: ✅ APPROVED FOR IMPLEMENTATION
