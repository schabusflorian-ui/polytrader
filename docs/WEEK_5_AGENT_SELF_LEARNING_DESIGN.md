# Week 5: Agent Self-Learning and Optimization

## Executive Summary

**Goal**: Transform agents from passive attribution tags into autonomous, self-optimizing traders that learn from their performance and adapt their strategies.

**Approach**: Wire together existing learning infrastructure (LearningManager, AdaptiveParameterOptimizer) with our new agent attribution system to create a complete self-learning loop.

---

## Current State (Week 4 Complete)

### What Works ✅
- ✅ Agent attribution (every trade tagged with agent_name)
- ✅ Performance tracking per agent
- ✅ Tournament ranking system
- ✅ Governance thresholds

### What's Missing ❌
- ❌ Agents don't learn from trade outcomes
- ❌ Agents use fixed parameters (no adaptation)
- ❌ Agents trade all markets (no specialization filtering)
- ❌ No feedback loop from live performance to strategy tuning

---

## Week 5 Goals

### 1. Self-Learning Loop ✅
**Capture trade outcomes → Update agent state → Trigger re-optimization when needed**

### 2. Parameter Self-Tuning ✅
**Agents automatically adjust strategy parameters based on performance**

### 3. Market Selection ✅
**Agents filter markets based on specialization and learned preferences**

### 4. Regime-Aware Adaptation ✅
**Agents adapt parameters based on detected market regime**

---

## Architecture: The Self-Learning Loop

```
┌─────────────────────────────────────────────────────────────┐
│                   SELF-LEARNING CYCLE                        │
└─────────────────────────────────────────────────────────────┘

1. TRADING:
   Agent generates signals → Orders executed → Positions created

2. OUTCOME CAPTURE:
   Position closes → TradeLifecycleManager records outcome
   - Win/Loss, P&L, holding time
   - Market characteristics (regime, liquidity, spread)
   - Signal strength vs actual outcome

3. ONLINE LEARNING (Immediate):
   LearningManager.on_trade_closed()
   - Update win rate (Bayesian)
   - Update Kelly fractions
   - Update strategy confidence
   - Persist state to DB

4. OFFLINE LEARNING (Triggered):
   When: 30 days OR 100 trades OR 30% performance drop
   - Re-run nested CV with expanded dataset
   - Walk-forward validation
   - Update optimal parameters
   - Hot-reload strategies (no downtime)

5. REGIME ADAPTATION (Continuous):
   RegimeClassifier detects regime change
   → Load regime-specific parameters
   → Switch strategy weights
   → Log transition

6. MARKET SELECTION (Pre-Trade):
   Filter markets by agent specialization
   - agent_01: High mispricing + low liquidity
   - agent_06: Tight spreads + high volume
   - agent_15: Orderbook imbalance signals

7. GOVERNANCE (Hourly):
   Check performance metrics
   → Pause if failing
   → Promote if succeeding
   → Trigger re-optimization if degrading
```

---

## Component Design

### Component 1: Trade Lifecycle Manager (Existing - Wire It)

**File**: `src/polytrader/execution/trade_lifecycle.py`

**Already implements**:
- `TradeLifecycleManager.on_position_closed()`
- Records trade outcomes
- Emits events for learning

**What we need to do**: Wire it to LearningManager

```python
# In TradingOrchestrator or execution service
lifecycle_manager = get_trade_lifecycle_manager()

# When position closes
closure = PositionClosure(
    agent_name="agent_06",
    strategy_name="orderflow_strategy",
    market_id="...",
    outcome_id="...",
    pnl=Decimal("125.50"),
    win=True,
    holding_time_hours=12.5,
    ...
)

# Trigger learning
learning_manager.on_trade_closed(
    agent_name=closure.agent_name,
    strategy_name=closure.strategy_name,
    closure=closure,
)
```

---

### Component 2: Learning Manager (Existing - Enable It)

**File**: `src/polytrader/agents/learning_manager.py`

**Already implements**:
- `on_trade_closed()` - Online learning
- `check_learning_status()` - Should we re-optimize?
- `trigger_offline_optimization()` - Start re-optimization
- `check_all_agents()` - Check all agents

**What we need to do**:
1. Deploy it (create instance in TradingOrchestrator)
2. Call `on_trade_closed()` when positions close
3. Run hourly check: `learning_manager.check_all_agents()`

**Learning Triggers** (already configured):
```python
LearningTriggerConfig:
    min_days_since_optimization: 30
    max_days_since_optimization: 90
    min_new_trades: 100
    max_new_trades: 500
    performance_degradation_pct: 30.0
    consecutive_losses_trigger: 10
```

---

### Component 3: Adaptive Parameter Optimizer (Existing - Integrate)

**File**: `src/polytrader/signals/polymarket/strategies/adaptive_parameters.py`

**Already implements**:
- `RegimeClassifier` - Detects market regimes
- `RegimeParameters` - Parameters per regime
- `AdaptiveParameterOptimizer` - Manages parameter switching

**Regimes detected**:
- HIGH_VOLATILITY
- LOW_VOLATILITY
- TRENDING_UP/DOWN
- MEAN_REVERTING
- QUIET
- CHOPPY

**What we need to do**: Wire to agents

```python
# In agent state or strategy
optimizer = AdaptiveParameterOptimizer()
regime = optimizer.classify_regime(market_data)

# Load regime-specific parameters
params = agent.get_parameters_for_regime(regime)

# Use params in strategy
strategy.update_parameters(params)
```

---

### Component 4: Agent Market Selector (NEW)

**File**: `src/polytrader/agents/market_selector.py` (create)

**Purpose**: Filter markets based on agent specialization

**Logic**:
```python
class AgentMarketSelector:
    """Filter markets for agent based on specialization."""

    SPECIALIZATION_CRITERIA = {
        "agent_01": {  # Value-based
            "min_mispricing_score": 0.15,
            "max_liquidity": Decimal("50000"),  # Prefer illiquid
            "categories": ["politics", "crypto", "sports"],
        },
        "agent_06": {  # Market-making
            "min_liquidity": Decimal("100000"),
            "max_spread_bps": 50,  # Tight spreads
            "min_volume_24h": Decimal("10000"),
        },
        "agent_15": {  # Microstructure
            "min_orderbook_depth": 5,
            "min_imbalance_signal": 0.20,
        },
    }

    def filter_markets(
        self,
        agent_name: str,
        all_markets: list[Market],
        market_data: dict[str, MarketData],
    ) -> list[Market]:
        """Return markets suitable for this agent."""
        criteria = self.SPECIALIZATION_CRITERIA.get(agent_name)
        if not criteria:
            return all_markets  # No filtering

        filtered = []
        for market in all_markets:
            if self._meets_criteria(market, market_data[market.id], criteria):
                filtered.append(market)

        return filtered
```

---

### Component 5: Agent State Persistence (Existing - Extend)

**File**: `src/polytrader/agents/state_manager.py`

**Already implements**:
- `save_deployment_state()`
- `load_deployment_state()`
- `save_strategy_parameters()`
- `load_strategy_parameters()`

**What we need to add**:
```python
# Save learned parameters per regime
state_manager.save_strategy_parameters(
    agent_name="agent_06",
    strategy_name="orderflow_strategy",
    regime="HIGH_VOLATILITY",
    parameters={
        "min_imbalance": 0.15,
        "min_confidence": 0.75,
        ...
    },
    validation_sharpe=1.45,
    source="nested_cv",
)

# Load parameters for current regime
params = state_manager.load_strategy_parameters(
    agent_name="agent_06",
    strategy_name="orderflow_strategy",
    regime=current_regime,
)
```

---

## Implementation Plan

### Phase 1: Wire Trade Outcome Capture (2-3 hours)

**Goal**: Capture trade outcomes and trigger learning

**Tasks**:
1. Modify position closing logic to emit outcomes
2. Wire TradeLifecycleManager to LearningManager
3. Test online learning (state updates after trades)

**Files**:
- `src/polytrader/orchestration/trading_loop.py` (MODIFY)
- `src/polytrader/execution/trade_lifecycle.py` (VERIFY)

**Validation**:
```python
# After closing position
assert agent_state.win_rate_updated == True
assert agent_state.total_trades_incremented == True
```

---

### Phase 2: Implement Agent Market Selector (2-3 hours)

**Goal**: Agents only trade markets matching their specialization

**Tasks**:
1. Create `AgentMarketSelector` class
2. Define specialization criteria per agent
3. Integrate with TradePlanner (filter markets before signal generation)

**Files**:
- `src/polytrader/agents/market_selector.py` (NEW)
- `src/polytrader/signals/polymarket/trade_planner.py` (MODIFY)
- `tests/agents/test_market_selector.py` (NEW)

**Validation**:
```python
selector = AgentMarketSelector()
markets = selector.filter_markets("agent_01", all_markets, market_data)

# agent_01 should only get low-liquidity value opportunities
assert all(m.liquidity < 50000 for m in markets)
```

---

### Phase 3: Enable Regime-Aware Parameters (2-3 hours)

**Goal**: Agents adapt parameters based on market regime

**Tasks**:
1. Integrate RegimeClassifier into agent workflow
2. Store regime-specific parameters in DB
3. Load correct parameters based on current regime
4. Log regime transitions

**Files**:
- `src/polytrader/agents/regime_aware_agent.py` (NEW)
- `migrations/053_add_regime_parameters.sql` (NEW)
- `tests/agents/test_regime_adaptation.py` (NEW)

**Database Schema**:
```sql
-- Extend agent_strategy_parameters table
ALTER TABLE agent_strategy_parameters
ADD COLUMN regime TEXT;  -- NULL = default, or specific regime

CREATE INDEX idx_agent_strategy_params_regime
ON agent_strategy_parameters(agent_name, strategy_name, regime);
```

---

### Phase 4: Deploy Learning Automation (2 hours)

**Goal**: Learning checks run automatically

**Tasks**:
1. Create hourly learning check script
2. Deploy as cron job
3. Log learning triggers and optimizations
4. Alert when re-optimization starts

**Files**:
- `scripts/learning/run_learning_checks.py` (NEW)
- Cron: `0 * * * * python scripts/learning/run_learning_checks.py`

**Logic**:
```python
def main():
    learning_manager = LearningManager()

    # Check all agents
    statuses = learning_manager.check_all_agents()

    for status in statuses:
        if status.should_trigger_optimization:
            logger.warning(
                "triggering_offline_optimization",
                agent=status.agent_name,
                strategy=status.strategy_name,
                reasons=status.trigger_reasons,
            )
            learning_manager.trigger_offline_optimization(
                agent_name=status.agent_name,
                strategy_name=status.strategy_name,
            )
```

---

### Phase 5: Testing & Validation (2-3 hours)

**Goal**: Verify self-learning loop works end-to-end

**Tests**:
1. Unit tests for market selector
2. Integration tests for learning triggers
3. End-to-end test: trade → outcome → learning update
4. Regime adaptation test

**Validation**:
- [ ] Trade outcome captured
- [ ] Agent state updated (online learning)
- [ ] Learning check triggered
- [ ] Re-optimization started (offline learning)
- [ ] Parameters updated and persisted
- [ ] Regime switch triggers parameter change

---

## Data Flow: Complete Self-Learning Loop

```
┌─────────────────────────────────────────────────────────────────┐
│                     WEEK 5 DATA FLOW                             │
└─────────────────────────────────────────────────────────────────┘

PRE-TRADE (Market Selection):
    TradingOrchestrator.run()
    ↓
    AgentMarketSelector.filter_markets("agent_06", all_markets)
    - Check liquidity > 100k
    - Check spread < 50bps
    - Return matching markets
    ↓
    [Filtered markets for agent_06: 25 markets]

SIGNAL GENERATION (Regime-Aware):
    RegimeClassifier.classify(market_data)
    - Detects: HIGH_VOLATILITY
    ↓
    Load regime-specific parameters
    params = agent.get_parameters("orderflow", "HIGH_VOLATILITY")
    - min_imbalance: 0.20 (vs 0.15 in QUIET)
    - min_confidence: 0.80 (vs 0.70 in QUIET)
    ↓
    Strategy.analyze(market, params)
    ↓
    Signal generated with agent_name

ORDER EXECUTION:
    Order created (metadata: agent_name, strategy_name, regime)
    ↓
    Position opened

POSITION CLOSURE:
    Position closes (win/loss, P&L calculated)
    ↓
    TradeLifecycleManager.on_position_closed(closure)
    ↓
    LearningManager.on_trade_closed(agent, strategy, closure)

ONLINE LEARNING (Immediate):
    Update agent state:
    - win_rate: 65.2% → 65.3%
    - total_trades: 127 → 128
    - consecutive_wins/losses updated
    - Kelly fraction adjusted
    ↓
    Persist to agent_deployment_state table

OFFLINE LEARNING (Triggered):
    LearningManager.check_learning_status("agent_06", "orderflow")
    - 100 new trades since last optimization ✓
    - 30% performance drop ✗
    - 30 days elapsed ✗
    ↓
    Trigger: YES (min_new_trades threshold met)
    ↓
    Run nested CV with expanded dataset (historical + recent)
    ↓
    Walk-forward validation
    ↓
    New optimal parameters found:
    - HIGH_VOLATILITY: {min_imbalance: 0.18, ...}
    - QUIET: {min_imbalance: 0.12, ...}
    ↓
    Save to agent_strategy_parameters table
    ↓
    Hot-reload strategy (no downtime)

GOVERNANCE CHECK (Hourly):
    Check agent performance
    - Sharpe: 1.32 (good)
    - Consecutive losses: 0
    - Drawdown: 5%
    ↓
    No action needed (continue trading)
```

---

## Safety Mechanisms

### 1. Learning Safeguards
- **Minimum trade count**: Need 30 trades before parameters change
- **Walk-forward validation**: All parameters validated before deployment
- **Parameter stability**: Track stability score across CV folds
- **Rollback capability**: Keep previous parameters (version history)

### 2. Regime Switching Safeguards
- **Smoothing**: Require 3 consecutive regime detections before switch
- **Confidence threshold**: Only switch if classification confidence > 0.8
- **Fallback parameters**: Always have default parameters if regime unknown

### 3. Market Selection Safeguards
- **Min markets**: If filtering leaves < 10 markets, relax criteria
- **Fallback**: If no markets match, use top 20 by volume
- **Logging**: Log all filter decisions for analysis

---

## Success Metrics

### After Phase 2 (Market Selection)
- ✅ agent_01 only trades low-liquidity markets
- ✅ agent_06 only trades high-volume markets
- ✅ Agents generate signals on 50-70% of markets (not all)

### After Phase 3 (Regime Adaptation)
- ✅ Regime detected correctly (validated against manual classification)
- ✅ Parameters switch when regime changes
- ✅ Transitions logged to database

### After Phase 4 (Learning Loop)
- ✅ Trade outcomes captured 100%
- ✅ Agent state updated after each trade
- ✅ Re-optimization triggered when thresholds met
- ✅ Parameters hot-reloaded without downtime

### After Phase 5 (Full Self-Learning)
- ✅ Agents improve Sharpe ratio over time (vs static baseline)
- ✅ Agents adapt to regime changes automatically
- ✅ Agents learn from mistakes (update parameters after losses)

---

## Timeline

| Phase | Duration | Deliverables |
|-------|----------|--------------|
| Phase 1 | 2-3 hours | Trade outcome capture → Learning |
| Phase 2 | 2-3 hours | Agent market selector |
| Phase 3 | 2-3 hours | Regime-aware parameters |
| Phase 4 | 2 hours | Learning automation (cron) |
| Phase 5 | 2-3 hours | Testing & validation |
| **Total** | **10-14 hours** | **Fully self-learning agents** |

---

## Next Steps

1. Review this design document
2. Implement Phase 1 (trade outcome capture)
3. Implement Phase 2 (market selection)
4. Implement Phase 3 (regime adaptation)
5. Deploy and validate in paper trading

---

*Design document ready for implementation. Proceed with Phase 1?*
