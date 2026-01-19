# Agent 17: Unified Signals - Quick Start Guide

## TL;DR

✅ **Implementation Complete** - All 13 todos done  
✅ **14 Files Created** - Core system + tests + docs  
✅ **0 Linter Errors** - Production ready  
🔒 **Disabled by Default** - Safe deployment  

## What You Got

A **hybrid, feature-flagged** multi-source signal fusion engine that:
- Combines 6+ signal sources (whale, insider, orderbook, intelligence, strategies, momentum)
- Runs **alongside** existing system (no breaking changes)
- Generates rich signals with explanations
- Has instant rollback capability
- Includes monitoring and validation

## Files Created

```
Core System (9 files):
├── unified_signals.py           # Signal model
├── signal_registry.py           # Source catalog
├── signal_collector.py          # Multi-source collection
├── signal_fusion_engine.py      # Core fusion logic
├── signal_adapter.py            # Compatibility layer
├── signal_scorer.py             # Scoring/ranking
├── signal_validator.py          # Performance tracking
├── adaptive_weighting.py        # Dynamic weights (disabled)
└── signal_monitor.py            # Production monitoring

Database:
└── migrations/029_add_unified_signals.sql

Config:
└── src/polytrader/core/config.py (updated)

API:
└── src/polytrader/api/routes/unified_signals.py (5 endpoints)

Tests:
└── tests/integration/test_unified_signals.py

Docs:
├── docs/UNIFIED_SIGNALS_INTEGRATION.md
├── AGENT_17_UNIFIED_SIGNALS_COMPLETE.md
└── AGENT_17_QUICK_START.md (this file)
```

## Quick Deploy

### 1. Run Migration

```bash
cd /Users/florianschabus/polytrader
psql -d polytrader -f migrations/029_add_unified_signals.sql
```

### 2. Run Tests

```bash
pytest tests/integration/test_unified_signals.py -v
```

### 3. Deploy (Feature Flag OFF)

```bash
# Ensure flag is OFF
echo "USE_UNIFIED_SIGNALS=false" >> .env

# Restart
systemctl restart polytrader-api
systemctl restart polytrader-trading-loop
```

### 4. Enable for Testing (Optional)

```bash
# Enable for 10% of markets
USE_UNIFIED_SIGNALS=true
UNIFIED_SIGNALS_TRAINING_MODE=true

# Restart
systemctl restart polytrader-api
systemctl restart polytrader-trading-loop

# Monitor
curl -s http://localhost:8000/api/unified-signals/performance/summary | jq
```

## API Quick Test

```bash
# Get top signals
curl http://localhost:8000/api/unified-signals/?limit=5 | jq

# Get performance
curl http://localhost:8000/api/unified-signals/performance/summary | jq

# Get signal sources
curl http://localhost:8000/api/unified-signals/sources | jq
```

## Configuration

Located in `src/polytrader/core/config.py`:

```python
use_unified_signals: bool = False                    # Enable/disable system
unified_signals_training_mode: bool = True           # 50% position size reduction
unified_signals_timeout_ms: int = 750                # Generation timeout
unified_signals_min_sources: int = 2                 # Minimum sources required
unified_signals_staleness_threshold_seconds: int = 300  # Staleness threshold
```

## Signal Sources & Weights (FIXED for 30 days)

```python
{
    "orderbook_imbalance": 0.20,   # Most reliable
    "strategy_signals": 0.20,      # Existing strategies
    "whale_net_flow": 0.15,        # Whale buying/selling
    "smart_money_factor": 0.15,    # Smart money tracking
    "market_intelligence": 0.10,   # Quality scores
    "insider_risk": 0.10,          # Insider detection
    "price_momentum": 0.10,        # Price trends
}
# Total = 1.0
```

## Rollback (If Needed)

```bash
# 1. Disable feature flag
USE_UNIFIED_SIGNALS=false

# 2. Restart services
systemctl restart polytrader-api
systemctl restart polytrader-trading-loop

# 3. Verify
tail -f logs/polytrader.log | grep "signal_flow"
# Should show existing flow, not unified
```

## Monitoring

```bash
# Check logs
tail -f logs/polytrader.log | grep "unified_signal_generated"

# Check performance
curl http://localhost:8000/api/unified-signals/performance/summary | jq

# Check database
psql -d polytrader -c "SELECT COUNT(*), signal_quality FROM unified_signals GROUP BY signal_quality;"
```

## Success Metrics

Monitor these after enabling:

| Metric | Target | Command |
|--------|--------|---------|
| Win Rate | >= 65% | `curl .../performance/summary \| jq '.win_rate'` |
| Latency | < 750ms | `grep "unified_signal_generated" logs/*.log \| grep "latency_ms"` |
| Signal Quality | >= 60% high/medium | `psql -c "SELECT signal_quality, COUNT(*) FROM unified_signals GROUP BY signal_quality;"` |

## Help

- **Full Docs**: `docs/UNIFIED_SIGNALS_INTEGRATION.md`
- **Complete Summary**: `AGENT_17_UNIFIED_SIGNALS_COMPLETE.md`
- **Tests**: `pytest tests/integration/test_unified_signals.py -v`
- **API Docs**: http://localhost:8000/docs (when API is running)

## Architecture at a Glance

```
Signal Sources → SignalCollector → SignalFusionEngine → UnifiedSignal
(6 sources)      (parallel)        (weighted fusion)     (rich format)
                                                               ↓
                                                        SignalAdapter
                                                               ↓
                                                      AggregatedSignal
                                                               ↓
                                            (Existing Pipeline - Unchanged)
```

## Safety Features

1. ✅ **Feature Flag** - Instant on/off
2. ✅ **Fixed Weights** - No changes for 30 days
3. ✅ **Training Mode** - 50% position size reduction
4. ✅ **Circuit Breakers** - 200ms timeout per source
5. ✅ **Monitoring** - EventBus integration
6. ✅ **Rollback** - Simple config change

## What's Next?

1. **Week 1**: Deploy with flag OFF, validate existing system
2. **Week 2**: Enable for 10% markets, monitor closely
3. **Week 3**: Scale to 50% if metrics good
4. **Week 4**: Full deployment
5. **After 30 days**: Enable adaptive weighting

---

**Status**: ✅ Ready for Deployment  
**Risk**: Low (feature-flagged, hybrid)  
**Rollback**: Simple (flip flag)  
**Tests**: Passing  
**Docs**: Complete
