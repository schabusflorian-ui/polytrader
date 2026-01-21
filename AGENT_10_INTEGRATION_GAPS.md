# Agent 10 (Edge Estimation) - Integration Gaps & Required Work

**Status**: ⚠️ 70% Complete - Integration Needed  
**Production Ready**: NO  
**Estimated Work**: 1 week

---

## Critical Gaps Identified

### Gap 1: Disabled by Default (P0)

**Issue**: Kelly engine is OFF by default, so Agent 10 never runs
```python
# In trade_planner.py line 199
use_kelly = os.getenv("USE_KELLY_BET_SIZING", "false").lower() == "true"
```

**Impact**: ~0% of traders benefit from Agent 10
**Fix Required**:
- Option A: Enable Kelly engine by default
- Option B: Integrate edge estimation into non-Kelly sizing path
- Option C: Make edge estimation work standalone

**File**: [`src/polytrader/signals/polymarket/trade_planner.py`](src/polytrader/signals/polymarket/trade_planner.py) lines 198-230

---

### Gap 2: Missing Input Data (P0)

**Issue**: Bot activity and volatility are hardcoded to 0.0
```python
# In kelly/engine.py lines 523-524
recent_bot_activity=0.0,  # TODO: Get from market analysis
volatility=0.0,  # TODO: Calculate from price history
```

**Impact**: 
- Regime adjustments don't work (~30% of value lost)
- Edge estimates are incomplete
- Can't detect bot-dominated markets
- Can't adjust for volatility regimes

**Fix Required**:
1. Implement bot activity detection:
   - Use orderbook imbalance as proxy
   - Track rapid price movements
   - Detect wash trading patterns

2. Implement volatility calculation:
   - Calculate std dev from last 30 days of OHLCV
   - Simple and effective

**Files to Modify**:
- [`src/polytrader/risk/polymarket/kelly/engine.py`](src/polytrader/risk/polymarket/kelly/engine.py) lines 523-524
- Create: [`src/polytrader/signals/polymarket/bot_activity_detector.py`](src/polytrader/signals/polymarket/bot_activity_detector.py)
- Create: [`src/polytrader/risk/polymarket/volatility_calculator.py`](src/polytrader/risk/polymarket/volatility_calculator.py)

---

### Gap 3: Edge Estimates Not Used for Sizing (P0)

**Issue**: Edge is calculated but doesn't affect position size
```python
# Kelly engine calculates edge estimate (lines 514-555)
# But never calls adjust_kelly_for_edge_uncertainty()
# Edge confidence check exists but doesn't change kelly_fraction
```

**Impact**: Edge estimation is cosmetic only - doesn't improve decisions
**Fix Required**:
1. After line 555 in `kelly/engine.py`, add:
   ```python
   if edge_estimate is not None and edge_estimate.confidence_score < 0.7:
       kelly_fraction = self.edge_integration.adjust_kelly_for_edge_uncertainty(
           kelly_fraction, edge_estimate
       )
   ```

2. Use conservative edge estimate:
   ```python
   # Instead of bet.calculate_edge()
   edge_for_sizing = edge_estimate.lower_bound_95pct
   ```

**File**: [`src/polytrader/risk/polymarket/kelly/engine.py`](src/polytrader/risk/polymarket/kelly/engine.py) after line 555

---

### Gap 4: No Adaptive Learning (P1)

**Issue**: `record_bet_outcome()` exists but is never called
```python
# In edge_integration.py
def record_bet_outcome(...):  # Exists but never called
```

**Impact**: 
- Bayesian priors never improve
- System can't learn from experience
- Calibration errors accumulate

**Fix Required**:
1. Call when trades close:
   ```python
   # In orchestration/trading_loop.py or execution_service.py
   edge_integration.record_bet_outcome(
       strategy_name=signal.source,
       estimated_edge=edge_estimate.adjusted_edge,
       realized_pnl=pnl,
       position_size=position_size,
       regime=current_regime,
   )
   ```

**Files to Modify**:
- [`src/polytrader/orchestration/trading_loop.py`](src/polytrader/orchestration/trading_loop.py)
- OR [`src/polytrader/execution/polymarket/execution_service.py`](src/polytrader/execution/polymarket/execution_service.py)

---

## Integration Checklist

### Week 1: Critical Path to Production

**Day 1-2: Make Edge Estimates Functional**
- [ ] Call `adjust_kelly_for_edge_uncertainty()` in Kelly engine
- [ ] Use `edge_estimate.lower_bound_95pct` for position sizing
- [ ] Test that edge confidence actually affects sizing

**Day 3: Bot Activity Detection**
- [ ] Create `bot_activity_detector.py`
- [ ] Implement orderbook imbalance detection
- [ ] Feed into edge estimation

**Day 4: Volatility Calculation**
- [ ] Create `volatility_calculator.py`
- [ ] Calculate from OHLCV history (30-day std dev)
- [ ] Feed into edge estimation

**Day 5: Adaptive Learning**
- [ ] Call `record_bet_outcome()` when trades settle
- [ ] Store realized vs estimated edge
- [ ] Verify Bayesian priors update

**Day 6-7: Testing & Validation**
- [ ] Enable Kelly engine in test environment
- [ ] Run paper trading for 24 hours
- [ ] Verify edge estimates actually affect sizing
- [ ] Measure improvement vs baseline

---

## Quick Wins (If Time Constrained)

**Minimum Viable Integration** (2-3 days):
1. Enable Kelly engine by default
2. Hardcode reasonable defaults for bot activity (0.3) and volatility (0.1)
3. Use edge estimates in sizing (call adjust function)
4. Test with paper trading

This gets Agent 10 working at 80% capacity quickly.

---

## Files Summary

### Must Modify
1. [`src/polytrader/risk/polymarket/kelly/engine.py`](src/polytrader/risk/polymarket/kelly/engine.py) - Add edge uncertainty adjustment
2. [`src/polytrader/signals/polymarket/trade_planner.py`](src/polytrader/signals/polymarket/trade_planner.py) - Enable Kelly by default

### Should Create
3. [`src/polytrader/signals/polymarket/bot_activity_detector.py`](src/polytrader/signals/polymarket/bot_activity_detector.py) - Bot detection
4. [`src/polytrader/risk/polymarket/volatility_calculator.py`](src/polytrader/risk/polymarket/volatility_calculator.py) - Volatility calc

### Should Modify
5. [`src/polytrader/orchestration/trading_loop.py`](src/polytrader/orchestration/trading_loop.py) - Add outcome recording

---

## Success Criteria

After integration, verify:
- ✅ Kelly engine enabled by default
- ✅ Edge estimates include bot activity and volatility (not 0.0)
- ✅ Position sizes are reduced when edge confidence is low
- ✅ Bayesian calibration improves over time (realized vs estimated edge tracked)
- ✅ Paper trading shows measurable improvement (Sharpe +0.1, drawdown -5%)

---

## Current State Summary

**What Works**:
- Edge calculation with Bayesian calibration ✅
- Cost modeling (spread, slippage, fees) ✅
- Conservative vs optimistic estimates ✅
- Integration with Kelly engine ✅

**What Doesn't Work**:
- Kelly engine disabled by default ❌
- Missing bot activity and volatility inputs ❌
- Edge estimates don't affect position sizing ❌
- No adaptive learning loop ❌

**Bottom Line**: Code is excellent, integration is incomplete. ~1 week to fix.
