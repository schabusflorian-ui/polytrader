# Unified Signals Integration Guide

## Overview

The Unified Signals system is a **hybrid, feature-flagged** multi-source signal fusion engine that runs **alongside** the existing signal infrastructure without replacing it. This document explains how it integrates with existing systems.

## Architecture

### Hybrid Approach

```
EXISTING SYSTEM (UNCHANGED)                    NEW SYSTEM (ADDITIVE)
├── SignalEngine                               ├── SignalCollector
├── SignalGenerator                            ├── SignalFusionEngine
├── SignalAggregator                           ├── UnifiedSignal
├── SignalToOrderPipeline                      └── SignalAdapter (compatibility layer)
└── IntegratedStrategyEvaluator                         ↓
                                                 AggregatedSignal (existing format)
                                                         ↓
                                                 SignalToOrderPipeline (existing)
```

## Feature Flag Control

The system is controlled by the `use_unified_signals` setting in `config.py`:

```python
from polytrader.core.config import get_settings

settings = get_settings()

if settings.use_unified_signals:
    # Use unified signals
    unified = await fusion_engine.generate_unified_signal(market_id, outcome_id)
    aggregated = unified.to_aggregated_signal()  # Convert to existing format
    order = signal_pipeline.process_signal(aggregated, ...)
else:
    # Use existing flow (unchanged)
    aggregated = signal_aggregator.aggregate(strategy_results, ...)
    order = signal_pipeline.process_signal(aggregated, ...)
```

## Configuration

### Environment Variables

```bash
# Feature flags
USE_UNIFIED_SIGNALS=false                           # Default: OFF
UNIFIED_SIGNALS_TRAINING_MODE=true                 # Reduce position sizes 50%
UNIFIED_SIGNALS_TIMEOUT_MS=750                     # Signal generation timeout
UNIFIED_SIGNALS_MIN_SOURCES=2                      # Minimum sources required
UNIFIED_SIGNALS_STALENESS_THRESHOLD_SECONDS=300    # Staleness threshold
```

### Settings

Located in `src/polytrader/core/config.py`:

```python
class Settings(BaseSettings):
    # Unified Signals Configuration
    use_unified_signals: bool = False
    unified_signals_training_mode: bool = True
    unified_signals_timeout_ms: int = 750
    unified_signals_min_sources: int = 2
    unified_signals_staleness_threshold_seconds: int = 300
```

## Integration Points

### 1. Signal Collection

The `SignalCollector` reuses existing analyzers:

- **Whale signals**: via `FactorCalculator`
- **Insider risk**: via `IntelligenceAnalyzer`
- **Orderbook**: via `OrderbookAnalyzer`
- **Market intelligence**: via `IntelligenceAnalyzer`
- **Strategy signals**: from existing `SignalEngine`
- **Price momentum**: from `PolymarketSignalGenerator`

### 2. Signal Fusion

The `SignalFusionEngine`:

- Collects signals in parallel (with circuit breakers)
- Applies regime-aware weights (disabled for first 30 days)
- Checks signal agreement
- Generates human-readable explanations
- Creates `UnifiedSignal` with rich metadata

### 3. Compatibility Layer

The `SignalAdapter`:

- Converts `UnifiedSignal` → `AggregatedSignal` (for existing pipeline)
- Converts `AggregatedSignal` → `UnifiedSignal` (for enrichment)
- Maintains backward compatibility

### 4. Signal-to-Order Pipeline

The existing `SignalToOrderPipeline` works unchanged:

```python
from polytrader.signals.polymarket.signal_to_order import SignalToOrderPipeline

# Works with both AggregatedSignal and UnifiedSignal (via adapter)
pipeline = SignalToOrderPipeline(...)

# Process signal (works with either format)
order = pipeline.process_signal(
    signal=aggregated_signal,  # Or: unified_signal.to_aggregated_signal()
    account_equity=equity,
    current_positions=positions,
    market=market,
    entry_price=price,
)
```

## Rollout Plan

### Week 1: Deploy with USE_UNIFIED_SIGNALS=False

- System runs normally (existing flow)
- Unified signals generated but NOT used for trading
- Logged to database for analysis
- Monitor latency, errors, data quality

### Week 2: Enable for 10% of markets

- `USE_UNIFIED_SIGNALS=True` for 10% of markets
- Compare performance vs existing system
- Monitor latency and errors
- Validate signal quality

### Week 3: Expand to 50%

- If Week 2 shows >= existing performance
- Continue monitoring
- Adjust weights if needed

### Week 4: Full deployment

- `USE_UNIFIED_SIGNALS=True` for all markets
- Keep existing code (don't delete)
- Feature flag remains for easy rollback

## Database Schema

### unified_signals Table

```sql
CREATE TABLE unified_signals (
    signal_id UUID PRIMARY KEY,
    market_id TEXT NOT NULL,
    outcome_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    direction TEXT NOT NULL,
    strength FLOAT NOT NULL,
    confidence FLOAT NOT NULL,
    contributing_signals JSONB NOT NULL,
    signal_weights JSONB NOT NULL,
    signal_age FLOAT,
    is_stale BOOLEAN,
    expected_edge FLOAT,
    risk_score FLOAT,
    time_horizon TEXT,
    primary_reason TEXT,
    supporting_reasons TEXT[],
    contrary_signals TEXT[],
    signal_quality TEXT,
    recommended_position_size FLOAT,
    expires_at TIMESTAMPTZ,
    metadata JSONB
);
```

### signal_outcomes Table

```sql
CREATE TABLE signal_outcomes (
    id UUID PRIMARY KEY,
    signal_id UUID REFERENCES unified_signals(signal_id),
    trade_id UUID,
    executed_at TIMESTAMPTZ,
    closed_at TIMESTAMPTZ,
    realized_pnl NUMERIC,
    actual_edge FLOAT,
    was_profitable BOOLEAN,
    created_at TIMESTAMPTZ NOT NULL
);
```

## API Endpoints

### Get Top Signals

```bash
GET /api/unified-signals/?limit=10&quality=high
```

### Get Signal Details

```bash
GET /api/unified-signals/{signal_id}
```

### Get Market Signals

```bash
GET /api/unified-signals/market/{market_id}
```

### Get Performance

```bash
GET /api/unified-signals/performance/summary?lookback_days=30
```

### Get Signal Sources

```bash
GET /api/unified-signals/sources
```

## Monitoring

### EventBus Integration

The system emits events to the existing EventBus:

- `SIGNAL_GENERATED`: When unified signal is created
- `SIGNAL_OUTCOME_RECORDED`: When trade outcome is recorded
- `ALERT_GENERATED`: When signal quality degrades

### Quality Checks

The `SignalMonitor` tracks:

- Win rate (last 50 signals)
- Average PnL
- Average realized edge
- Signal quality degradation

Alerts if win rate < 55%.

## Performance Considerations

### Latency Target

- **Target**: 750ms per signal
- **Parallel collection**: All sources collected simultaneously
- **Circuit breakers**: 200ms timeout per source
- **Async DB writes**: Don't block signal generation

### Caching

- Signal components cached (5-minute TTL)
- Market data cached (via existing cache system)
- Intelligence data cached (via existing cache system)

### Database Growth

- ~28,800 signals/day (100 markets × 288 cycles/day)
- Consider partitioning after 30 days
- Set retention policy (e.g., 90 days)

## Troubleshooting

### Issue: Signals not generating

**Check:**
1. `use_unified_signals` is `True`
2. At least 2 signal sources available
3. No timeout errors in logs
4. Database tables created

**Fix:**
```bash
# Check logs
tail -f logs/unified_signals.log | grep "unified_signal_generated\|signal_generation_failed"

# Check database
psql -d polytrader -c "SELECT COUNT(*) FROM unified_signals WHERE created_at > NOW() - INTERVAL '1 hour';"
```

### Issue: Low agreement scores

**Check:**
1. Signal sources are returning valid data
2. Weights are properly configured
3. No stale signals (> 300s)

**Fix:**
```python
# Check signal source status
from polytrader.signals.polymarket.signal_registry import SignalRegistry
sources = SignalRegistry.get_enabled_sources()
for source_id, source in sources.items():
    print(f"{source_id}: weight={source.weight}, reliability={source.reliability}")
```

### Issue: High latency

**Check:**
1. Signal collection timeouts
2. Database write performance
3. Circuit breaker logs

**Fix:**
```bash
# Check latency distribution
psql -d polytrader -c "
SELECT 
    AVG((metadata->>'latency_ms')::float) as avg_latency,
    MAX((metadata->>'latency_ms')::float) as max_latency
FROM unified_signals
WHERE created_at > NOW() - INTERVAL '1 hour';
"
```

## Rollback Procedure

If issues occur, rollback is simple:

### 1. Disable via Feature Flag

```bash
# Set in environment or config
USE_UNIFIED_SIGNALS=false
```

### 2. Restart Services

```bash
# Restart API and trading loop
systemctl restart polytrader-api
systemctl restart polytrader-trading-loop
```

### 3. Verify Rollback

```bash
# Check logs
tail -f logs/polytrader.log | grep "signal_flow"

# Should see existing flow, not unified flow
```

## Adaptive Weighting (DISABLED for 30 days)

The `AdaptiveWeightingEngine` is **disabled by default** for the first 30 days:

- Fixed weights ensure stability
- 30 days of data collected for validation
- After validation, can enable adaptive weighting

To enable after 30 days:

```python
from polytrader.signals.polymarket.adaptive_weighting import AdaptiveWeightingEngine

# Enable adaptive weighting
engine.enable()

# Update weights based on performance
updated_weights = await engine.update_weights(performance_window_days=30)
```

## Success Metrics

Track these metrics to validate the system:

- ✅ Unified signal win rate >= existing system win rate (target: 65%)
- ✅ Signal generation latency < 750ms
- ✅ False positive rate < 25%
- ✅ Sharpe ratio >= existing system Sharpe
- ✅ IC tracked per signal source
- ✅ No regressions in existing system
- ✅ Clean rollback capability

## Support

For issues or questions:

1. Check logs: `logs/unified_signals.log`
2. Check API: `GET /api/unified-signals/performance/summary`
3. Check database: `SELECT COUNT(*) FROM unified_signals;`
4. Review this guide
5. Contact platform team
