# Agent 12 (IC Analysis & Strategy Selection) - Integration Gaps & Required Work

**Status**: ⚠️ 10% Integrated - Critical Work Needed  
**Production Ready**: NO  
**Estimated Work**: 2 weeks

---

## Critical Gaps Identified

### Gap 1: DynamicStrategySelector Not Used in Production (P0)

**Issue**: Two `StrategySelector` classes exist, wrong one is used

**Production Uses**:
```python
# In trade_planner.py line 162
from polytrader.signals.polymarket.strategy_selector import StrategySelector
self.strategy_selector = StrategySelector(self.strategy_registry)
```

**Agent 12 Built**:
```python
# In analytics/strategy_selector.py
class DynamicStrategySelector:  # Never imported or used!
```

**Impact**: All Agent 12 code is orphaned
**Fix Options**:
- Option A: Replace import in `trade_planner.py` to use `DynamicStrategySelector`
- Option B: Merge `DynamicStrategySelector` into existing `StrategySelector`
- Option C: Wire `DynamicStrategySelector` as separate service

**Recommended**: Option B (merge to avoid confusion)
**Effort**: 1 day

---

### Gap 2: No Signal-Outcome Data Pipeline (P0)

**Issue**: IC calculation requires signals + outcomes, but tracking doesn't exist

**What's Missing**:
1. Signal storage with full metadata
2. Outcome tracking when trades close
3. Signal-outcome pairing logic
4. Database queries to retrieve pairs

**Impact**: IC calculator has no data to work with
**Fix Required**:

**Step 1**: Verify signal storage
```python
# In signal_engine.py, ensure signals are stored with:
# - market_id, outcome_id
# - timestamp
# - strength (for IC correlation)
# - source (strategy name)
```

**Step 2**: Create outcome tracking
```python
# New file: src/polytrader/analytics/outcome_tracker.py

class OutcomeTracker:
    def record_trade_outcome(self, trade, original_signal):
        outcome = TradeOutcome(
            market_id=trade.market_id,
            signal_timestamp=original_signal.timestamp,
            entry_price=trade.entry_price,
            exit_price=trade.exit_price,
            return_pct=(trade.exit_price - trade.entry_price) / trade.entry_price,
            pnl=trade.pnl,
            exit_timestamp=trade.exit_timestamp,
            strategy_name=trade.strategy_name,
        )
        self.store.save(outcome)
```

**Step 3**: Wire into execution flow
```python
# In execution_service.py when trade closes
outcome_tracker.record_trade_outcome(trade, original_signal)
```

**Files to Create/Modify**:
- Create: [`src/polytrader/analytics/outcome_tracker.py`](src/polytrader/analytics/outcome_tracker.py)
- Create: [`src/polytrader/data/storage/outcome_store.py`](src/polytrader/data/storage/outcome_store.py)
- Modify: [`src/polytrader/execution/polymarket/execution_service.py`](src/polytrader/execution/polymarket/execution_service.py)
- Database: Add `trade_outcomes` table

**Effort**: 2-3 days

---

### Gap 3: No IC Computation Service (P0)

**Issue**: IC calculator exists but nothing calls it

**What's Missing**:
- Daily/hourly IC computation job
- Background service to run calculations
- Storage of IC metrics in database
- `ICMonitorService` is defined but never instantiated

**Impact**: Even with data, IC is never calculated
**Fix Required**:

```python
# New file: src/polytrader/orchestration/ic_computation_service.py

class ICComputationService:
    def __init__(self, database, ic_calculator, signal_store, outcome_store):
        self.database = database
        self.ic_calc = ic_calculator
        self.signal_store = signal_store
        self.outcome_store = outcome_store
    
    async def compute_all_strategy_ic(self):
        """Run daily IC computation for all strategies."""
        strategies = self.get_all_active_strategies()
        
        for strategy_name in strategies:
            signals = await self.signal_store.get_by_strategy(strategy_name, days=90)
            outcomes = await self.outcome_store.get_by_strategy(strategy_name, days=90)
            
            ic_analysis = self.ic_calc.calculate_ic(
                strategy_name=strategy_name,
                signals=signals,
                outcomes=outcomes,
            )
            
            # Store in database
            await self.store_ic_metrics(strategy_name, ic_analysis)
            
            # Check if strategy should be disabled
            if ic_analysis.ic < 0.03:
                logger.warning(f"Strategy {strategy_name} has low IC: {ic_analysis.ic:.3f}")
```

**Wire into trading loop**:
```python
# In trading_loop.py
self.ic_service = ICComputationService(...)

# Add to scheduler
scheduler.add_daily_task(
    self.ic_service.compute_all_strategy_ic,
    hour=2,  # 2 AM daily
)
```

**Files to Create/Modify**:
- Create: [`src/polytrader/orchestration/ic_computation_service.py`](src/polytrader/orchestration/ic_computation_service.py)
- Modify: [`src/polytrader/orchestration/trading_loop.py`](src/polytrader/orchestration/trading_loop.py)
- Create: Database queries for signal/outcome retrieval

**Effort**: 2 days

---

### Gap 4: Duplicate Class Names (P1)

**Issue**: Name collision causes confusion
- `TradeOutcome` in Agent 12 vs existing `TradeOutcome` in strategy framework
- `StrategySelector` in production vs `DynamicStrategySelector` in Agent 12

**Impact**: Maintenance confusion, import errors possible
**Fix Required**:
1. Rename Agent 12's `DynamicStrategySelector` → `ICStrategySelector`
2. Use Agent 12's `TradeOutcome` or unify with existing one

**Effort**: 2 hours

---

### Gap 5: No FDR Correction Being Applied (P1)

**Issue**: `use_fdr_correction` parameter exists but production doesn't pass it
```python
# In analytics/strategy_selector.py
def update_all_strategies(self, ..., use_fdr_correction=True):
    # FDR correction code exists
    if use_fdr_correction:
        ic_analyses = self._apply_fdr_correction(ic_analyses)
    # But production code doesn't call update_all_strategies!
```

**Impact**: FDR correction never runs (false positive reduction not happening)
**Fix Required**: Wire into production call site

**Effort**: 1 hour

---

### Gap 6: Category-Specific Thresholds Not Wired (P2)

**Issue**: Category config exists but not passed to evaluation
```python
# In strategy_selector.py line 447
market_category = "default"  # Hardcoded!
```

**Impact**: Missing 5-10% performance improvement
**Fix Required**:
1. Pass market category from signals
2. Enable `use_category_specific=True` in config
3. Test with different categories

**Effort**: 4 hours

---

## Integration Checklist - Priority Order

### Week 1: Wire Up Basic IC Analysis

**Day 1-2: Fix StrategySelector**
- [ ] Merge `DynamicStrategySelector` features into production `StrategySelector`
- [ ] OR replace production class with Agent 12 version
- [ ] Initialize IC calculator in `TradePlanner`
- [ ] Test that IC filtering activates

**Day 3-4: Signal-Outcome Tracking**
- [ ] Verify signal persistence includes metadata
- [ ] Create `OutcomeTracker` service
- [ ] Wire into trade close events
- [ ] Create database table for outcomes

**Day 5: IC Computation Service**
- [ ] Create `ICComputationService`
- [ ] Add to trading orchestrator
- [ ] Schedule daily execution
- [ ] Test IC metrics are computed and stored

### Week 2: Enhancements & Validation

**Day 6-7: FDR and ICIR**
- [ ] Wire FDR correction into production calls
- [ ] Calculate ICIR from rolling IC
- [ ] Use in strategy selection

**Day 8-9: Category-Specific**
- [ ] Pass market category through evaluation chain
- [ ] Enable category-specific thresholds
- [ ] Validate per-category behavior

**Day 10: Testing & Validation**
- [ ] End-to-end test with paper trading
- [ ] Verify IC filtering works
- [ ] Measure actual performance improvement
- [ ] Remove features that don't help

---

## Quick Win Path (3-4 Days)

**Goal**: Get basic IC filtering working

**Day 1**:
1. Initialize IC calculator in `TradePlanner`
2. Use existing `StrategySelector` with IC
3. Mock IC data for testing

**Day 2**:
4. Create simple outcome tracking (trade close → store return)
5. Link outcomes to signals
6. Test IC calculation with real data

**Day 3**:
7. Create daily IC computation job
8. Store results
9. Verify strategy filtering works

**Day 4**:
10. Test with paper trading
11. Measure if it actually helps
12. Keep or discard based on results

---

## Files Requiring Changes

### Must Create (4 files)
1. `src/polytrader/analytics/outcome_tracker.py` - Track trade outcomes
2. `src/polytrader/data/storage/outcome_store.py` - Store outcomes in DB
3. `src/polytrader/orchestration/ic_computation_service.py` - Daily IC job
4. Database migration for `trade_outcomes` table

### Must Modify (3 files)
1. `src/polytrader/signals/polymarket/trade_planner.py` - Initialize IC calculator
2. `src/polytrader/execution/polymarket/execution_service.py` - Track outcomes
3. `src/polytrader/orchestration/trading_loop.py` - Add IC service

### Should Merge (2 classes)
1. Merge `DynamicStrategySelector` → existing `StrategySelector`
2. Unify `TradeOutcome` models (or rename to avoid collision)

---

## Success Criteria

After integration, Agent 12 should:
- ✅ IC computed automatically (daily)
- ✅ Strategies auto-disabled when IC < 0.03
- ✅ Capital allocated by IC × Sharpe
- ✅ FDR correction reduces false positives
- ✅ Shows measurable improvement: +0.10-0.15 Sharpe from better selection

---

## Current Functionality Summary

| Feature | Status | Usable |
|---------|--------|--------|
| IC Calculator | ✅ Implemented | ❌ Not wired up |
| FDR Correction | ✅ Implemented | ❌ Not called |
| ICIR | ✅ Implemented | ❌ Not calculated |
| Mutual Information | ✅ Implemented | ❌ Not used |
| Category-Specific | ✅ Implemented | ❌ Not enabled |
| Weight Allocator | ✅ Implemented | ❌ Not wired up |
| Decay Weighting | ✅ Implemented | ❌ Not used |
| Strategy Selector | ✅ Implemented | ❌ Wrong class in production |

**Bottom Line**: 8 features implemented, 0 features integrated. ~2 weeks to fix.

---

## Realistic Assessment

**What We Have**: Excellent IC analysis library that could run standalone
**What We Need**: Data pipeline + integration with trading system
**Complexity**: Medium (mostly wiring, not new algorithms)
**Risk**: Low (can deploy behind feature flag)
**Value If Fixed**: High (+0.10-0.20 Sharpe from better strategy selection)

**Recommended Priority**: Medium-High (fix after Agent 1 generates signals to test with)
