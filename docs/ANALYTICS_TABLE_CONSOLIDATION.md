# Analytics Table Consolidation Plan

## Overview

The codebase has accumulated multiple overlapping analytics tables that track similar metrics.
This document analyzes the redundancy and proposes a consolidation plan.

## Current State Analysis

### Market Metrics Tables

| Table | Migration | Purpose | Key Columns |
|-------|-----------|---------|-------------|
| `market_success_metrics` | 017 | Track market outcome success rates | market_id, success_count, failure_count, avg_duration |
| `market_metrics` | 016b | Real-time market metrics | market_id, liquidity, volume, spread, volatility |
| `market_flow_metrics` | 017 | Order flow analysis | market_id, buy_volume, sell_volume, net_flow |
| `market_quality_scores` | 009 | Quality scoring for intelligence | market_id, quality_score, liquidity_score |

**Overlap Analysis:**
- `market_success_metrics` and `market_metrics` both track market performance
- `market_quality_scores` duplicates liquidity metrics from `market_metrics`
- `market_flow_metrics` could be part of `market_metrics`

**Recommendation:** Consolidate into two tables:
1. `market_metrics` - Real-time/current metrics (liquidity, volume, spread, flow)
2. `market_analytics` - Historical/derived analytics (success rates, quality scores)

### Trader Analytics Tables

| Table | Migration | Purpose | Key Columns |
|-------|-----------|---------|-------------|
| `trader_profiles` | 017 | Basic trader information | trader_address, total_trades, win_rate |
| `trader_performance_history` | 018, 027b | Historical performance over time | trader_address, period_start, pnl, trades |
| `trader_performance_rankings` | 018 | Leaderboard rankings | trader_address, rank, score |
| `trader_composite_scores` | 018 | Composite scoring for signals | trader_address, composite_score, components |
| `trader_category_accuracy` | 018 | Per-category accuracy | trader_address, category, accuracy |
| `trader_market_activity` | 017 | Per-market activity | trader_address, market_id, activity |
| `credibility_scores` | 027 | Credibility for signal weighting | trader_address, credibility, confidence |

**Overlap Analysis:**
- `trader_profiles` and `credibility_scores` both track trader reputation
- `trader_composite_scores` and `credibility_scores` compute similar scores
- Multiple tables track win_rate/accuracy differently
- `trader_performance_history` appears in two migrations (018 and 027b)

**Recommendation:** Consolidate into three tables:
1. `traders` - Core trader data (address, first_seen, total_trades)
2. `trader_metrics` - Current metrics (win_rate, pnl, credibility, composite_score)
3. `trader_history` - Time-series history (daily/hourly snapshots)

### Strategy Metrics Tables

| Table | Migration | Purpose | Key Columns |
|-------|-----------|---------|-------------|
| `strategy_ic_metrics` | 025c | Information coefficient tracking | strategy_name, ic_score, decay_rate |
| `live_strategy_metrics` | 020 | Real-time strategy performance | strategy_name, latency, throughput |
| `strategy_performance` | 011 | Strategy P&L and stats | strategy_name, pnl, trades, win_rate |
| `strategy_health` | 011 | Strategy health/errors | strategy_name, status, error_count |

**Overlap Analysis:**
- Strategy metrics are relatively well-organized
- Some overlap between `strategy_performance` and `live_strategy_metrics`

**Recommendation:** Keep current structure, just ensure clear ownership.

---

## Proposed Consolidated Schema

### Market Tables (2 instead of 4)

```sql
-- Real-time market data
CREATE TABLE market_metrics (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL REFERENCES markets(id),
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Liquidity & Volume
    liquidity DECIMAL(18, 8),
    volume_24h DECIMAL(18, 8),
    volume_total DECIMAL(18, 8),
    
    -- Price & Spread
    best_bid DECIMAL(10, 4),
    best_ask DECIMAL(10, 4),
    spread_bps DECIMAL(10, 4),
    mid_price DECIMAL(10, 4),
    
    -- Order Flow
    buy_volume DECIMAL(18, 8),
    sell_volume DECIMAL(18, 8),
    net_flow DECIMAL(18, 8),
    
    -- Volatility
    volatility_1h DECIMAL(10, 6),
    volatility_24h DECIMAL(10, 6),
    
    UNIQUE(market_id, timestamp)
);

-- Derived analytics (computed periodically)
CREATE TABLE market_analytics (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL REFERENCES markets(id),
    computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Quality Scoring
    quality_score DECIMAL(5, 4),
    liquidity_score DECIMAL(5, 4),
    activity_score DECIMAL(5, 4),
    
    -- Success Metrics
    resolution_count INTEGER DEFAULT 0,
    correct_outcome_count INTEGER DEFAULT 0,
    success_rate DECIMAL(5, 4),
    
    -- Timing
    avg_resolution_hours DECIMAL(10, 2),
    
    UNIQUE(market_id)
);
```

### Trader Tables (3 instead of 7)

```sql
-- Core trader data
CREATE TABLE traders (
    id SERIAL PRIMARY KEY,
    trader_address VARCHAR(255) NOT NULL UNIQUE,
    first_seen TIMESTAMPTZ DEFAULT NOW(),
    last_seen TIMESTAMPTZ DEFAULT NOW(),
    total_trades INTEGER DEFAULT 0,
    total_volume DECIMAL(18, 8) DEFAULT 0,
    is_whale BOOLEAN DEFAULT FALSE,
    is_verified BOOLEAN DEFAULT FALSE
);

-- Current trader metrics (updated frequently)
CREATE TABLE trader_metrics (
    id SERIAL PRIMARY KEY,
    trader_address VARCHAR(255) NOT NULL REFERENCES traders(trader_address),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    
    -- Performance
    win_rate DECIMAL(5, 4),
    total_pnl DECIMAL(18, 8),
    avg_position_size DECIMAL(18, 8),
    
    -- Credibility (for signal weighting)
    credibility_score DECIMAL(5, 4),
    confidence_interval DECIMAL(5, 4),
    
    -- Composite Scores
    composite_score DECIMAL(5, 4),
    insider_score DECIMAL(5, 4),
    
    -- Rankings
    global_rank INTEGER,
    category_rank JSONB,  -- {category: rank}
    
    -- Category Accuracy
    category_accuracy JSONB,  -- {category: accuracy}
    
    UNIQUE(trader_address)
);

-- Time-series history (for trend analysis)
CREATE TABLE trader_history (
    id SERIAL PRIMARY KEY,
    trader_address VARCHAR(255) NOT NULL REFERENCES traders(trader_address),
    period_start TIMESTAMPTZ NOT NULL,
    period_end TIMESTAMPTZ NOT NULL,
    period_type VARCHAR(20) NOT NULL,  -- 'hourly', 'daily', 'weekly'
    
    -- Period Metrics
    trades_count INTEGER DEFAULT 0,
    pnl DECIMAL(18, 8) DEFAULT 0,
    volume DECIMAL(18, 8) DEFAULT 0,
    win_rate DECIMAL(5, 4),
    
    UNIQUE(trader_address, period_start, period_type)
);
```

---

## Migration Strategy

### Phase 1: Create New Tables (Non-Breaking)
1. Create new consolidated tables alongside existing ones
2. Add triggers/procedures to sync data to new tables
3. Update new code to write to both old and new tables

### Phase 2: Migrate Read Queries
1. Update repositories to read from new tables
2. Keep old tables as fallback
3. Monitor for issues

### Phase 3: Deprecate Old Tables
1. Add deprecation warnings when accessing old tables
2. Stop writing to old tables
3. Document migration for any external integrations

### Phase 4: Drop Old Tables
1. Create backup of old table data
2. Drop deprecated tables
3. Remove sync triggers

---

## Implementation Priority

| Priority | Table Group | Effort | Impact |
|----------|-------------|--------|--------|
| High | Trader tables | Medium | Simplifies whale tracking, credibility |
| Medium | Market metrics | Low | Reduces query complexity |
| Low | Strategy metrics | Low | Already well-organized |

---

## Notes

- The `_sqlite` migration variants should be kept for testing
- TimescaleDB hypertables should be preserved for time-series tables
- JSONB columns (e.g., `category_accuracy`) provide flexibility for new categories
- Consider adding proper foreign key constraints during consolidation

---

## Next Steps

1. Review this plan with the team
2. Create detailed migration scripts
3. Set up dual-write period for testing
4. Plan deployment window for schema changes
