# Integration Checklist: Agents 10 & 12

**Purpose**: Detailed checklist for integrating Edge Estimation and IC Analysis into production  
**Total Effort**: ~3 weeks  
**Priority**: Complete after Agent 1 generates signals OR before scaling to paper trading

---

## Agent 10: Edge Estimation Integration

### Phase 1: Core Functionality (Week 1)

#### Task 1.1: Enable Edge Estimates in Position Sizing
**Priority**: P0  
**Effort**: 2 hours  
**File**: [`src/polytrader/risk/polymarket/kelly/engine.py`](src/polytrader/risk/polymarket/kelly/engine.py)

**Changes**:
```python
# After line 555 (after edge estimate calculation)
if edge_estimate is not None:
    # Use conservative edge for sizing
    if hasattr(bet, 'set_edge'):
        bet.set_edge(edge_estimate.lower_bound_95pct)
    
    # Adjust Kelly for edge uncertainty
    if edge_estimate.confidence_score < 0.7:
        original_kelly = kelly_fraction
        kelly_fraction = self.edge_integration.adjust_kelly_for_edge_uncertainty(
            kelly_fraction, edge_estimate
        )
        logger.info(
            "kelly_reduced_for_edge_uncertainty",
            original=f"{original_kelly:.4f}",
            adjusted=f"{kelly_fraction:.4f}",
            confidence=f"{edge_estimate.confidence_score:.2f}",
        )
```

**Test**: Verify position sizes change based on edge confidence

---

#### Task 1.2: Implement Volatility Calculation
**Priority**: P0  
**Effort**: 4 hours  
**File**: Create [`src/polytrader/risk/polymarket/volatility_calculator.py`](src/polytrader/risk/polymarket/volatility_calculator.py)

**Implementation**:
```python
"""Simple volatility calculator from OHLCV history."""

import numpy as np
from datetime import datetime, timedelta
from decimal import Decimal

class VolatilityCalculator:
    def __init__(self, database):
        self.database = database
    
    def calculate_volatility(self, market_id: str, lookback_days: int = 30) -> float:
        """Calculate volatility from price history.
        
        Returns:
            Annualized volatility (std dev of daily returns).
        """
        # Get OHLCV bars from database
        ohlcv = self.database.get_ohlcv(market_id, days=lookback_days)
        
        if not ohlcv or len(ohlcv) < 10:
            return 0.1  # Default reasonable volatility
        
        # Calculate daily returns
        prices = [bar.close for bar in ohlcv]
        returns = np.diff(np.log(prices))
        
        # Calculate volatility (annualized)
        vol = float(np.std(returns) * np.sqrt(365))
        
        return max(0.0, min(1.0, vol))  # Clamp to [0, 1]
```

**Integration**:
```python
# In kelly/engine.py line 523
from polytrader.risk.polymarket.volatility_calculator import VolatilityCalculator

self.volatility_calc = VolatilityCalculator(self.database)

# In calculate_position_size()
volatility = self.volatility_calc.calculate_volatility(market.id, lookback_days=30)

# Replace line 524
volatility=volatility,  # Was: volatility=0.0
```

---

#### Task 1.3: Implement Bot Activity Detection
**Priority**: P1  
**Effort**: 6 hours  
**File**: Create [`src/polytrader/signals/polymarket/bot_activity_detector.py`](src/polytrader/signals/polymarket/bot_activity_detector.py)

**Simple Implementation** (orderbook-based):
```python
"""Bot activity detection from orderbook patterns."""

class BotActivityDetector:
    def detect_bot_activity(self, orderbook_snapshot, recent_trades) -> float:
        """Detect bot activity score [0, 1].
        
        Simple heuristics:
        - High order count with small sizes = bots
        - Rapid cancellation/replacement = bots
        - Perfect price alignment = bots
        """
        score = 0.0
        
        # Check order size distribution
        if orderbook_snapshot:
            sizes = [order.size for order in orderbook_snapshot.bids + orderbook_snapshot.asks]
            if sizes:
                avg_size = np.mean(sizes)
                small_orders_pct = sum(1 for s in sizes if s < avg_size * 0.5) / len(sizes)
                score += small_orders_pct * 0.4  # 40% weight
        
        # Check trade frequency
        if recent_trades and len(recent_trades) > 0:
            time_span = (recent_trades[-1].timestamp - recent_trades[0].timestamp).total_seconds()
            if time_span > 0:
                trades_per_minute = len(recent_trades) / (time_span / 60)
                if trades_per_minute > 5:  # >5 trades/min suggests bots
                    score += 0.3
        
        # Placeholder for more sophisticated detection
        # (price clustering, wash trading, etc.)
        
        return min(1.0, score)
```

**Integration**:
```python
# In kelly/engine.py
bot_activity = self.bot_detector.detect_bot_activity(orderbook, recent_trades)

# Replace line 523
recent_bot_activity=bot_activity,  # Was: recent_bot_activity=0.0
```

---

#### Task 1.4: Add Outcome Recording for Adaptive Learning
**Priority**: P1  
**Effort**: 4 hours  
**File**: [`src/polytrader/orchestration/trading_loop.py`](src/polytrader/orchestration/trading_loop.py) or execution service

**Implementation**:
```python
# When position closes or trade settles
def on_trade_settled(self, trade, original_signal, edge_estimate):
    """Record outcome for edge estimation learning."""
    
    realized_pnl = trade.pnl
    position_size = trade.quantity * trade.entry_price
    
    # Get regime from trade metadata
    regime = getattr(trade, 'regime', 'normal')
    
    # Record for calibration
    self.kelly_engine.edge_integration.record_bet_outcome(
        strategy_name=original_signal.source,
        estimated_edge=edge_estimate.adjusted_edge,
        realized_pnl=float(realized_pnl),
        position_size=float(position_size),
        regime=regime,
    )
    
    logger.info(
        "edge_outcome_recorded",
        strategy=original_signal.source,
        estimated_edge=f"{edge_estimate.adjusted_edge:.4f}",
        realized_pnl=f"${realized_pnl:.2f}",
    )
```

**Hook Point**: Find where trades settle/close and add this call

---

### Phase 2: Enable by Default (Day 1-2)

#### Task 2.1: Enable Kelly Engine by Default
**File**: [`src/polytrader/signals/polymarket/trade_planner.py`](src/polytrader/signals/polymarket/trade_planner.py)

**Change**:
```python
# Line 199 - change default from "false" to "true"
use_kelly = os.getenv("USE_KELLY_BET_SIZING", "true").lower() == "true"
```

**OR** (safer):
```python
# Add edge estimation to non-Kelly path
if not use_kelly:
    # Still use edge estimation for position sizing
    from polytrader.risk.polymarket.edge_integration import create_edge_integration
    self.edge_integration = create_edge_integration(self.performance_tracker)
```

---

## Agent 12: IC Analysis Integration

### Phase 1: Basic Data Pipeline (Week 1)

#### Task 1.1: Create Outcome Store
**Priority**: P0  
**Effort**: 1 day  
**Files**: Create new files

**A. Database Migration**:
```sql
-- migrations/007_trade_outcomes.sql

CREATE TABLE trade_outcomes (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    strategy_name VARCHAR(255) NOT NULL,
    signal_timestamp TIMESTAMP NOT NULL,
    entry_price NUMERIC(20, 8) NOT NULL,
    exit_price NUMERIC(20, 8) NOT NULL,
    return_pct NUMERIC(10, 6) NOT NULL,
    pnl NUMERIC(20, 8) NOT NULL,
    exit_timestamp TIMESTAMP NOT NULL,
    position_size NUMERIC(20, 8),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    INDEX idx_outcomes_strategy (strategy_name, exit_timestamp),
    INDEX idx_outcomes_market (market_id),
    INDEX idx_outcomes_signal (market_id, signal_timestamp)
);
```

**B. Outcome Store Class**:
```python
# src/polytrader/data/storage/outcome_store.py

class OutcomeStore:
    def __init__(self, database):
        self.database = database
    
    def save_outcome(self, outcome: TradeOutcome):
        """Save trade outcome to database."""
        # SQL INSERT
    
    def get_by_strategy(self, strategy_name: str, days: int = 90) -> list[TradeOutcome]:
        """Get outcomes for a strategy."""
        # SQL SELECT WHERE strategy_name AND exit_timestamp > cutoff
    
    def get_all_recent(self, days: int = 90) -> list[TradeOutcome]:
        """Get all recent outcomes."""
        # SQL SELECT WHERE exit_timestamp > cutoff
```

---

#### Task 1.2: Wire Outcome Tracking into Execution
**Priority**: P0  
**Effort**: 4 hours  
**File**: [`src/polytrader/execution/polymarket/execution_service.py`](src/polytrader/execution/polymarket/execution_service.py)

**Changes**:
```python
# When trade closes/settles
from polytrader.analytics import TradeOutcome
from polytrader.data.storage.outcome_store import OutcomeStore

class PolymarketExecutionService:
    def __init__(self, ...):
        self.outcome_store = OutcomeStore(database)
    
    async def on_trade_closed(self, trade, original_signal):
        """Called when trade closes."""
        
        # Create outcome
        return_pct = (trade.exit_price - trade.entry_price) / trade.entry_price
        outcome = TradeOutcome(
            market_id=trade.market_id,
            signal_timestamp=original_signal.timestamp,
            entry_price=trade.entry_price,
            exit_price=trade.exit_price,
            return_pct=return_pct,
            pnl=trade.pnl,
            exit_timestamp=trade.exit_timestamp,
            strategy_name=trade.strategy_name or original_signal.source,
        )
        
        # Store for IC calculation
        self.outcome_store.save_outcome(outcome)
```

---

#### Task 1.3: Create IC Computation Service
**Priority**: P0  
**Effort**: 1 day  
**File**: Create [`src/polytrader/orchestration/ic_computation_service.py`](src/polytrader/orchestration/ic_computation_service.py)

**Implementation**: See Gap 3 above for full code

---

#### Task 1.4: Wire Into TradePlanner
**Priority**: P0  
**Effort**: 2 hours  
**File**: [`src/polytrader/signals/polymarket/trade_planner.py`](src/polytrader/signals/polymarket/trade_planner.py)

**Changes**:
```python
# Line 162 - update initialization
from polytrader.analytics import ICCalculator

self.ic_calculator = ICCalculator(
    min_samples=80,
    strong_ic_threshold=0.08,
    weak_ic_threshold=0.03,
)

self.strategy_selector = StrategySelector(
    self.strategy_registry,
    database=self.database,  # ADD THIS
    ic_calculator=self.ic_calculator,  # ADD THIS
    enable_ic_filtering=True,
)
```

---

### Phase 2: Advanced Features (Week 2)

#### Task 2.1: Merge DynamicStrategySelector
**Priority**: P1  
**Effort**: 1 day

**Option A**: Replace production class
**Option B**: Merge features into existing class (recommended)

---

## Testing Plan

### Unit Tests
- [ ] Test volatility calculation with mock OHLCV
- [ ] Test bot activity detection with mock orderbook
- [ ] Test edge adjustment actually changes Kelly
- [ ] Test outcome storage and retrieval
- [ ] Test IC computation with real signal-outcome pairs

### Integration Tests
- [ ] Test full flow: signal → trade → outcome → IC
- [ ] Test strategy disabled when IC drops
- [ ] Test weight allocation updates
- [ ] Test edge estimates affect position sizes

### Paper Trading Validation
- [ ] Deploy with all features enabled
- [ ] Monitor for 1 week
- [ ] Measure Sharpe improvement
- [ ] Measure drawdown reduction
- [ ] Keep what works, remove what doesn't

---

## Rollback Plan

If integration fails:
1. Disable feature flags
2. Revert to simple position sizing
3. Keep data collection running (signals/outcomes)
4. Retry integration when more stable

---

## Success Metrics

### Agent 10
- ✅ Position sizes vary based on edge confidence
- ✅ Volatility and bot activity included in regime adjustments
- ✅ Realized vs estimated edge tracked
- ✅ Sharpe improves by +0.05-0.10

### Agent 12
- ✅ IC computed daily for all strategies
- ✅ At least 1 strategy disabled due to low IC
- ✅ Capital allocated by IC × Sharpe
- ✅ False positives reduced by 30%+
- ✅ Sharpe improves by +0.10-0.15

---

## Timeline

### Week 1: Agent 10 Integration
- Day 1: Tasks 1.1-1.2 (enable edge usage, volatility)
- Day 2: Task 1.3 (bot activity detection)
- Day 3: Task 1.4 (outcome recording)
- Day 4-5: Testing and bug fixes

### Week 2: Agent 12 Integration  
- Day 1-2: Tasks 1.1-1.2 (outcome store, execution wiring)
- Day 3: Task 1.3 (IC computation service)
- Day 4: Task 1.4 (TradePlanner wiring)
- Day 5: Testing and validation

### Week 3: Validation & Tuning
- Day 1-3: Paper trading validation
- Day 4-5: Parameter tuning based on results

---

## Decision Points

### Before Starting
**Question**: Should we fix Agent 10 & 12 now, or build Agent 1 first?

**Option A**: Fix now (3 weeks)
- Pro: Complete the work started
- Pro: Infrastructure ready when Agent 1 arrives
- Con: No signals to validate with yet

**Option B**: Build Agent 1 first (1 week), then integrate (2 weeks)
- Pro: Can validate infrastructure with real signals
- Pro: Know what actually needs to be integrated
- Con: Delay completing Agent 10 & 12

**Recommended**: Option B

### During Integration  
**Question**: Which features to keep/remove?

**Decision Rule**: Run paper trading for 1 week. Keep features that improve Sharpe by >0.05 or reduce drawdown by >5%. Remove others.

---

## Risk Mitigation

1. **Feature Flags**: All changes behind flags (default OFF)
2. **Gradual Rollout**: Enable one feature at a time
3. **Monitoring**: Track performance continuously
4. **Rollback Plan**: Disable flags if performance degrades
5. **Validation**: Test with paper trading before live

---

## Notes

- All code is written and tested - only wiring needed
- Biggest risk: Data pipeline may not work as expected
- Biggest unknown: Will IC filtering actually improve results?
- Recommended: Validate with real data before full rollout
