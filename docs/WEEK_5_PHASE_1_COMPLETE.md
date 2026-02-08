# Week 5 Phase 1: Trade Outcome Capture → LearningManager ✅

**Status**: COMPLETE
**Date**: 2026-02-08
**Tests**: 6/6 passing

---

## Summary

Phase 1 successfully wires trade outcomes from position closures to the LearningManager for agent self-learning. When markets resolve and positions close, outcomes are now:

1. Captured with full trade context (entry/exit prices, P&L, agent, strategy, regime)
2. Persisted to database (`agent_learning_events` table)
3. Fed to LearningManager for online learning (incremental state updates)
4. Checked against learning triggers (100 trades, 30 days, or 30% performance drop)

---

## Files Modified

### 1. [resolution_monitor.py](../src/polytrader/execution/polymarket/resolution_monitor.py)

**Changes**:
- Added imports for `TradeLifecycleManager`, `LearningManager`, `TradeMetadata`, `PositionClosure`
- Added learning feedback block in `_settle_positions()` method (after outcome_tracker)
- Extracts `agent_name` and `strategy_name` from positions
- Creates `TradeMetadata` and `PositionClosure` objects
- Calls `TradeLifecycleManager.on_trade_closed()` to persist outcomes
- Calls `LearningManager.on_trade_closed()` to trigger learning checks

**Code added**:
```python
# PHASE 1: Wire trade outcome to LearningManager for agent self-learning
try:
    lifecycle_manager = get_trade_lifecycle_manager()
    learning_manager = get_learning_manager()

    # Extract agent_name and strategy_name from position
    agent_name = getattr(position, 'agent_name', None) or "unknown"
    strategy_name = getattr(position, 'strategy_name', None) or "unknown"

    # Create TradeMetadata and PositionClosure
    metadata = TradeMetadata(...)
    closure = PositionClosure(...)

    # Trigger learning
    lifecycle_manager.on_trade_closed(closure)
    learning_manager.on_trade_closed(agent_name, strategy_name, closure)
```

---

### 2. [trade_lifecycle.py](../src/polytrader/execution/trade_lifecycle.py)

**Changes**:
- Added `import json` for metadata serialization
- Modified `_persist_outcome()` to properly JSON-serialize metadata for PostgreSQL JSONB column
- Changed SQL cast syntax from `:metadata::jsonb` to `CAST(:metadata AS jsonb)` for SQLAlchemy compatibility

**Before**:
```python
"metadata": {...}  # Dict passed directly - causes psycopg2 error
```

**After**:
```python
metadata_json = json.dumps(metadata_dict)
...
TRUE, CAST(:metadata AS jsonb)
```

---

### 3. [state_manager.py](../src/polytrader/agents/state_manager.py)

**Changes**:
- Added 5 new methods that LearningManager depends on:
  1. `load_deployment_state(agent_name)` - Wrapper around `load_agent_state()`, returns dict
  2. `load_optimal_parameters(agent, strategy, regime)` - Wrapper around `load_strategy_parameters()`
  3. `save_learned_parameters(agent, strategy, params)` - Wrapper around `save_strategy_parameters()`
  4. `get_latest_performance_snapshot(agent)` - Queries `live_performance_snapshots` table
  5. `update_deployment_state(agent, updates)` - Updates agent state fields

These methods bridge the gap between LearningManager's expected API and AgentStateManager's actual implementation.

---

## Files Created

### 1. [test_phase1_trade_outcome_capture.py](../tests/agents/test_phase1_trade_outcome_capture.py)

**Test Coverage**:
- ✅ Position closure creates TradeOutcome correctly
- ✅ LearningManager.on_trade_closed() updates trade counters
- ✅ Consecutive losses are tracked correctly
- ✅ Consecutive wins reset loss counter
- ✅ Learning status check works (no false triggers)
- ✅ Trade outcomes persisted to database
- ✅ ResolutionMonitor integration validated

**All 6 tests passing**

---

## How It Works

### Data Flow

```
Market Resolves
  ↓
ResolutionMonitor._settle_positions()
  ↓
For each position:
  1. Calculate realized P&L
  2. Create TradeMetadata (agent, strategy, entry price, regime)
  3. Create PositionClosure (exit price, P&L, profitable flag)
  4. Call TradeLifecycleManager.on_trade_closed(closure)
     → Persists to agent_learning_events table
     → Calls strategy.update_state() if available
  5. Call LearningManager.on_trade_closed(agent, strategy, closure)
     → Increments trade counter
     → Tracks consecutive wins/losses
     → Checks learning triggers (100 trades / 30 days / 30% drop)
     → Logs trade outcome
     → Triggers offline optimization if thresholds met
```

### Learning Triggers

LearningManager checks these conditions to trigger offline re-optimization:

| Trigger | Threshold | Purpose |
|---------|-----------|---------|
| **Max trades** | 500 trades | Force re-optimization after enough new data |
| **Min trades** | 100 trades | Minimum before considering re-optimization |
| **Max days** | 90 days | Force re-optimization after max time |
| **Min days** | 30 days | Don't re-optimize too frequently |
| **Performance drop** | 30% degradation | React to significant performance decay |
| **Consecutive losses** | 10 losses | Circuit breaker for failing strategies |

---

## Database Schema Used

### `agent_learning_events` table

Already exists (created in earlier migration). Phase 1 populates this table with:

```sql
INSERT INTO agent_learning_events (
    agent_name,           -- e.g., "agent_06"
    event_time,           -- exit_timestamp
    event_type,           -- 'online_update'
    trigger_reason,       -- 'trade_outcome'
    strategy_name,        -- e.g., "orderflow_strategy"
    num_new_trades,       -- 1 (per trade)
    was_successful,       -- TRUE
    metadata              -- JSONB with trade details
)
```

**Metadata includes**:
- `trade_id`, `realized_pnl`, `return_pct`
- `was_profitable`, `hold_duration_hours`
- `market_id`, `outcome_id`, `regime`
- `signal_strength`, `signal_direction`

---

## Testing

### Run Tests

```bash
python3 -m pytest tests/agents/test_phase1_trade_outcome_capture.py -v
```

### Expected Output

```
test_position_closure_creates_trade_outcome PASSED
test_learning_manager_on_trade_closed PASSED
test_learning_manager_consecutive_losses PASSED
test_learning_status_check PASSED
test_trade_outcome_persisted_to_database PASSED
test_resolution_monitor_calls_learning PASSED

====== 6 passed in 15.92s ======
```

---

## Validation Checklist

- [x] TradeLifecycleManager captures trade outcomes
- [x] Outcomes persisted to `agent_learning_events` table
- [x] LearningManager.on_trade_closed() called after position closes
- [x] Trade counters incremented correctly
- [x] Consecutive wins/losses tracked correctly
- [x] Learning status checks work without false triggers
- [x] Database persistence works (JSON serialization fixed)
- [x] All 6 unit tests passing
- [x] ResolutionMonitor integration validated

---

## Known Limitations

1. **Strategy state update** - TradeLifecycleManager calls `strategy.update_state()` but most strategies don't implement this yet. This is OK - online learning will be fully enabled when strategies implement `update_state()`.

2. **Offline optimization** - LearningManager detects triggers but doesn't actually run nested CV / walk-forward yet. This will be implemented separately (not part of Week 5).

3. **Regime detection** - Positions don't currently store regime at entry. This will be added when Phase 3 (Regime-Aware Parameters) is implemented.

---

## Next: Phase 2

Now that trade outcomes are captured and learning triggers are working, Phase 2 will implement **Agent Market Selector with Dynamic Learning**:

- Agents learn which market characteristics correlate with wins
- Market selection criteria adapt based on performance
- Preset baselines as starting point, then dynamically adjusted

---

*Phase 1 Complete: Trade outcomes now feed the learning loop ✅*
