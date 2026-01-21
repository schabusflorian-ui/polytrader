# Agent 10 & 12 - Live Monitoring Guide

**Status**: ✅ **DEPLOYED AND RUNNING**  
**Date**: January 21, 2026 19:30 UTC

---

## Quick Status Check

```bash
# Are services running?
ps aux | grep "trading_loop" | grep -v grep

# Check database migration
psql -d polytrader -c "SELECT COUNT(*) FROM trade_outcomes;"

# Check Agent initialization logs
grep -E "outcome_store_initialized|ic_calculator_initialized|outcome_tracker_initialized" \
  logs/trading_loop_agent_integration.log
```

---

## Agent 10: Edge Estimation Monitoring

### Real-Time Monitoring

```bash
# Terminal 1: Watch for edge estimates with real data
tail -f logs/trading_loop_agent_integration.log | \
  grep --color=always "enhanced_edge_estimate\|volatility_calculated\|bot_activity_detected"

# Terminal 2: Watch for Kelly adjustments based on edge confidence  
tail -f logs/trading_loop_agent_integration.log | \
  grep --color=always "kelly_reduced_for_edge_uncertainty"

# Terminal 3: Watch for outcome recording
tail -f logs/trading_loop_agent_integration.log | \
  grep --color=always "outcome_recorded_for_agents\|position_settled"
```

### What to Look For

**✅ Good Signs**:
- `volatility_calculated` with volatility > 0.0 (not hardcoded zero)
- `bot_activity_detected` with score between 0.0-1.0 (not hardcoded zero)
- `enhanced_edge_estimate` with confidence_score varying by market
- `kelly_reduced_for_edge_uncertainty` when confidence < 0.7
- `outcome_recorded_for_agents` when markets resolve

**❌ Bad Signs**:
- All volatility = 0.0 (calculator not working)
- All bot_activity = 0.0 (detector not working)
- No Kelly reductions (edge uncertainty not affecting sizing)
- No outcome recordings (learning loop not working)

---

## Agent 12: IC Analysis Monitoring

### Database Queries

```bash
# Check if outcomes are being stored
psql -d polytrader << 'EOF'
SELECT 
    strategy_name,
    COUNT(*) as num_outcomes,
    AVG(return_pct) as avg_return,
    MIN(exit_timestamp) as earliest,
    MAX(exit_timestamp) as latest
FROM trade_outcomes
GROUP BY strategy_name
ORDER BY num_outcomes DESC;
EOF

# Check IC metrics (after computation)
psql -d polytrader << 'EOF'
SELECT 
    strategy_name,
    ic,
    p_value,
    n_samples,
    sharpe_ratio,
    calculated_at
FROM strategy_ic_metrics
ORDER BY ic DESC;
EOF
```

### Manual IC Computation

Since daily scheduling isn't yet implemented, trigger manually:

```bash
python3 << 'EOF'
import asyncio
from polytrader.data.storage.database import get_database
from polytrader.data.storage.outcome_store import OutcomeStore
from polytrader.analytics.ic_calculator import ICCalculator
from polytrader.orchestration.ic_computation_service import ICComputationService

async def run_ic_computation():
    db = get_database()
    store = OutcomeStore(db)
    calc = ICCalculator(
        min_samples=80,
        strong_ic_threshold=0.08,
        weak_ic_threshold=0.03,
    )
    service = ICComputationService(db, calc, store)
    
    print("Running IC computation...")
    result = await service.compute_all_strategy_ic()
    
    print(f"\n✅ IC Computation Complete:")
    print(f"   Strategies computed: {result.get('strategies_computed', 0)}")
    print(f"   Strategies skipped: {result.get('strategies_skipped', 0)}")
    print(f"   Errors: {result.get('errors', 0)}")
    print(f"   Duration: {result.get('duration_seconds', 0):.1f}s")
    
    return result

asyncio.run(run_ic_computation())
EOF
```

### Watch for IC Logs

```bash
# Watch IC computation logs
tail -f logs/trading_loop_agent_integration.log | \
  grep --color=always "ic_computation\|low_ic_detected\|strategy_filtered_by_ic"
```

---

## Performance Metrics

### Baseline (Before Agents)

Measure your current performance to compare:

```bash
psql -d polytrader << 'EOF'
SELECT 
    COUNT(*) as total_trades,
    AVG(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as win_rate,
    AVG(pnl) as avg_pnl,
    STDDEV(pnl) as pnl_std,
    (AVG(pnl) / NULLIF(STDDEV(pnl), 0)) * SQRT(COUNT(*)) as sharpe_approx
FROM trades
WHERE timestamp > NOW() - INTERVAL '7 days';
EOF
```

### After Agent Integration

Check after 7 days:

```bash
psql -d polytrader << 'EOF'
-- Performance by week
SELECT 
    DATE_TRUNC('week', timestamp) as week,
    COUNT(*) as trades,
    AVG(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as win_rate,
    SUM(pnl) as total_pnl,
    (AVG(pnl) / NULLIF(STDDEV(pnl), 0)) * SQRT(COUNT(*)) as sharpe_approx
FROM trades
GROUP BY DATE_TRUNC('week', timestamp)
ORDER BY week DESC
LIMIT 4;
EOF
```

---

## Health Checks

### Every Hour

```bash
#!/bin/bash
# Save as scripts/check_agents_hourly.sh

echo "=== Agent Health Check $(date) ==="

# Check services running
echo -e "\n1. Services:"
ps aux | grep "trading_loop" | grep -v grep || echo "❌ Trading loop not running"

# Check recent outcomes
echo -e "\n2. Recent outcomes (last hour):"
psql -d polytrader -t -c "SELECT COUNT(*) FROM trade_outcomes WHERE created_at > NOW() - INTERVAL '1 hour';"

# Check for errors
echo -e "\n3. Recent errors:"
tail -100 logs/trading_loop_agent_integration.log | grep -i error | tail -5

# Check IC data
echo -e "\n4. IC metrics available:"
psql -d polytrader -t -c "SELECT COUNT(*) FROM strategy_ic_metrics;"

echo -e "\n✅ Health check complete\n"
```

### Every Day

```bash
#!/bin/bash
# Save as scripts/check_agents_daily.sh

echo "=== Daily Agent Report $(date) ==="

# Outcomes per strategy
echo -e "\n1. Outcomes by strategy (last 24h):"
psql -d polytrader << 'EOF'
SELECT 
    strategy_name,
    COUNT(*) as outcomes,
    AVG(return_pct) * 100 as avg_return_pct
FROM trade_outcomes
WHERE exit_timestamp > NOW() - INTERVAL '24 hours'
GROUP BY strategy_name;
EOF

# IC metrics
echo -e "\n2. Current IC metrics:"
psql -d polytrader << 'EOF'
SELECT 
    strategy_name,
    ROUND(ic::numeric, 4) as ic,
    n_samples,
    CASE 
        WHEN ic > 0.08 THEN '✅ Strong'
        WHEN ic > 0.03 THEN '⚠️  Weak'
        ELSE '❌ Poor'
    END as status
FROM strategy_ic_metrics
ORDER BY ic DESC;
EOF

# Run IC computation
echo -e "\n3. Running IC computation..."
python3 -c "
import asyncio
from polytrader.data.storage.database import get_database
from polytrader.data.storage.outcome_store import OutcomeStore  
from polytrader.analytics.ic_calculator import ICCalculator
from polytrader.orchestration.ic_computation_service import ICComputationService

async def run():
    db = get_database()
    store = OutcomeStore(db)
    calc = ICCalculator(min_samples=80, strong_ic_threshold=0.08, weak_ic_threshold=0.03)
    service = ICComputationService(db, calc, store)
    result = await service.compute_all_strategy_ic()
    print(f'✅ Computed IC for {result.get(\"strategies_computed\", 0)} strategies')

asyncio.run(run())
"

echo -e "\n✅ Daily report complete\n"
```

---

## Troubleshooting

### Problem: No Volatility/Bot Activity in Logs

**Check**:
```bash
grep "volatility_calculated\|bot_activity_detected" logs/trading_loop_agent_integration.log | tail -10
```

**If empty**: Edge estimation not running. Check Kelly is enabled:
```bash
grep "USE_KELLY_BET_SIZING" logs/trading_loop_agent_integration.log
```

**Fix**: Ensure Kelly enabled in environment or code.

### Problem: No Outcomes Being Recorded

**Check**:
```bash
psql -d polytrader -c "SELECT COUNT(*) FROM trade_outcomes;"
```

**If zero**: Markets aren't resolving or outcome tracker isn't wired.

**Debug**:
```bash
# Check if markets are resolving
grep "market_resolved\|position_settled" logs/trading_loop_agent_integration.log | tail -10

# Check outcome tracker initialization
grep "outcome_tracker_initialized" logs/trading_loop_agent_integration.log
```

### Problem: IC Computation Fails

**Check logs**:
```bash
grep "ic_computation\|ic_analysis_failed" logs/trading_loop_agent_integration.log | tail -20
```

**Common issues**:
- Not enough samples (need min 80)
- Signals/outcomes not matching
- Database connection issues

**Manual test**:
```python
from polytrader.data.storage.outcome_store import OutcomeStore
from polytrader.data.storage.database import get_database

store = OutcomeStore(get_database())
strategies = store.get_strategy_names(days=90, min_outcomes=10)
print(f"Strategies with data: {strategies}")
```

---

## Success Criteria (1 Week Test)

### Agent 10 Checklist
- [ ] Volatility calculated from real data (not 0.0)
- [ ] Bot activity detected from orderbook (not 0.0)
- [ ] Kelly fraction adjusted when confidence < 0.7
- [ ] Outcomes recorded when positions settle
- [ ] Edge estimates vary by market condition
- [ ] Performance improved: +0.05-0.10 Sharpe

### Agent 12 Checklist
- [ ] Trade outcomes stored in database
- [ ] IC computed for strategies with sufficient data
- [ ] Strategies with IC < 0.03 identified
- [ ] IC metrics updated regularly (manual or automated)
- [ ] Capital allocation based on IC visible in logs
- [ ] Performance improved: +0.10-0.15 Sharpe

---

## Next Steps

### Immediate (24 hours)
1. Monitor initialization logs for errors
2. Wait for first market resolution to test outcome recording
3. Verify volatility/bot activity not hardcoded 0.0
4. Trigger manual IC computation after 10+ outcomes

### Short Term (1 week)
1. Collect sufficient trade outcomes (target: 50+ per strategy)
2. Run IC computation daily manually
3. Monitor for low IC warnings
4. Compare performance to baseline

### Medium Term (2-4 weeks)
1. Implement daily IC scheduling (add to periodic tasks)
2. Tune IC thresholds based on empirical results
3. Enable category-specific thresholds if beneficial
4. Measure actual vs expected performance improvements

---

## Support Commands

```bash
# Quick status
./scripts/check_agents_hourly.sh

# Full report
./scripts/check_agents_daily.sh

# Restart services
pkill -f trading_loop && \
  nohup python3 -m polytrader.orchestration.trading_loop > logs/trading_loop.log 2>&1 &

# Check database
psql -d polytrader -c "\dt" | grep -E "trade_outcomes|strategy_ic_metrics"

# Tail all Agent logs
tail -f logs/trading_loop_agent_integration.log | \
  grep -E "Agent|outcome|ic_|edge|kelly|volatility|bot_activity"
```

---

## Status: ✅ DEPLOYED - MONITORING ACTIVE

Agents 10 & 12 are deployed and running. Monitor for 24-48 hours to verify all components working correctly, then begin performance comparison after 1 week of data collection.
