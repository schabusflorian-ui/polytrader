# Phase 2.2: Strategy-Specific Risk Controls - Analysis & Recommendations

**Date:** 2026-02-07
**Status:** 🔍 **ANALYSIS COMPLETE - Implementation Recommended**

---

## Executive Summary

Phase 2 roadmap recommends implementing strategy-specific risk controls to replace the one-size-fits-all defaults. Analysis reveals the system ALREADY HAS sophisticated risk control infrastructure through the **EdgeDecayModel**, but it's only used by 2 out of 41+ strategies.

**Current State:**
- ✅ EdgeDecayModel EXISTS with arbitrage-type-specific profiles
- ✅ Dynamic risk controls based on edge decay characteristics
- ⚠️ Only 2 strategies use it (statistical_arbitrage, triangular_arbitrage)
- ⚠️ Base strategy defaults are too wide (-10% stop, +20% TP)
- ⚠️ 39+ strategies not using profile-based risk controls

**Recommendation:** Extend EdgeDecayModel patterns to ALL strategy types, not just arbitrage strategies.

---

## Current Implementation Analysis

### ✅ What EXISTS and Works Well

#### 1. EdgeDecayModel (Sophisticated & Production-Ready)

**Location:** [src/polytrader/risk/polymarket/edge_decay_model.py](src/polytrader/risk/polymarket/edge_decay_model.py)

**Profiles Defined:**

| Arbitrage Type | Half-Life | Stop Loss | Take Profit | Time Exit | Urgency |
|---------------|-----------|-----------|-------------|-----------|---------|
| **Microstructure** | 1 min | 20% of edge | 80% of edge | 2 min | HIGH |
| **Statistical** | 7 min | 40% of edge | 120% of edge | 10 min | MEDIUM |
| **Correlation** | 8 hours | 60% of edge | 150% of edge | 48 hours | LOW |
| **Cross-Platform** | 5 min | 35% of edge | 100% of edge | 15 min | MEDIUM |
| **Triangular** | 2 hours | 55% of edge | 140% of edge | 24 hours | LOW |
| **Temporal** | 30 min | 45% of edge | 130% of edge | 1 hour | MEDIUM |

**Key Features:**
- Dynamic calculation based on actual entry edge
- Volatility-aware adjustments
- Time-based exits matching edge decay
- Minimum/maximum bounds for safety

**Example:**
```python
model = EdgeDecayModel()
controls = model.calculate_optimal_risk_controls(
    arbitrage_type="statistical",
    entry_edge=Decimal("0.025"),  # 2.5% edge detected
    market_volatility=Decimal("0.01"),
)
# Result:
# controls.stop_loss_pct = 1.0%  (40% of 2.5% edge)
# controls.take_profit_pct = 3.0%  (120% of 2.5% edge)
# controls.time_exit_at = now + 10 minutes
```

#### 2. Strategy-Specific Risk Controls (Partial Implementation)

**Strategies with Custom Controls:**

1. **statistical_arbitrage_strategy.py** - Uses EdgeDecayModel ✅
   - Arbitrage type: STATISTICAL
   - Stop: 40% of edge (typically 0.5-2%)
   - TP: 120% of edge (typically 1-4%)
   - Time exit: 10 minutes

2. **triangular_arbitrage_strategy.py** - Uses EdgeDecayModel ✅
   - Arbitrage type: TRIANGULAR
   - Stop: 55% of edge
   - TP: 140% of edge
   - Time exit: 24 hours

3. **orderflow_strategy.py** - Custom tight controls ✅
   - Stop: 1% (hard-coded)
   - TP: 1-3% (hard-coded)
   - Appropriate for microstructure/high-frequency

### ⚠️ What Needs Improvement

#### 1. Base Strategy Defaults Too Wide

**Location:** [src/polytrader/signals/polymarket/strategies/base_strategy.py](src/polytrader/signals/polymarket/strategies/base_strategy.py):500-520

**Current Defaults:**
```python
def get_risk_controls_for_signal(self, signal, position_id, entry_price):
    controls = []

    # Default stop-loss at -10%
    controls.append(RiskControl(
        trigger_pnl_pct=-0.10,  # ❌ TOO WIDE
        ...
    ))

    # Default take-profit at +20%
    controls.append(RiskControl(
        trigger_pnl_pct=0.20,  # ❌ TOO WIDE
        ...
    ))
```

**Problem:**
- Binary outcome markets have limited upside (~100% max)
- -10% stop gives back too much edge
- +20% TP often unreachable for mean-reversion strategies
- One-size-fits-all doesn't match strategy characteristics

#### 2. Strategies NOT Using Profile-Based Controls (39+)

**Identified Examples:**
- momentum_value_strategy.py - using default -10%/+20%
- mean_reversion_value_strategy.py - using default -10%/+20%
- time_decay_strategy.py - using default -10%/+20%
- whale_following_strategy.py - using default -10%/+20%
- sentiment_mean_reversion_strategy.py - using default -10%/+20%
- contrarian_strategy.py - hardcoded -10%/+20%
- bias_exploitation_strategy.py - hardcoded stop_loss_pct=0.10
- information_asymmetry_strategy.py - documented as -10% stop

**Impact:**
- Arbitrage strategies give back edge unnecessarily
- Momentum strategies miss profits (targets too far)
- Value strategies exit too soon (need wider stops)
- Tail strategies don't have custom event-driven exits

---

## Recommended Solution

### Phase 2.2.1: Create StrategyTypeRiskProfiles

Create a new risk profile system that extends EdgeDecayModel patterns to all strategy types.

**New File:** `src/polytrader/risk/polymarket/strategy_risk_profiles.py`

**Proposed Profiles:**

| Strategy Type | Stop Loss | Take Profit | Max Hold | Urgency | Use Cases |
|--------------|-----------|-------------|----------|---------|-----------|
| **Arbitrage (Microstructure)** | 20% of edge (min 0.3%) | 80% of edge | 5 min | HIGH | Orderflow, spread capture |
| **Arbitrage (Statistical)** | 40% of edge (min 1.0%) | 120% of edge | 15 min | MEDIUM | Probability sum deviation |
| **Arbitrage (Correlation)** | 60% of edge (min 2.5%) | 150% of edge | 48 hours | LOW | Cross-market correlation |
| **Momentum** | -7% | +15% | 7 days | MEDIUM | Trend following, momentum |
| **Mean Reversion** | -12% | +8% | 3 days | MEDIUM | Sentiment mean reversion |
| **Value** | -15% | Resolution | 30 days | LOW | Time decay, fundamentals |
| **Whale Following** | -8% | +12% | 5 days | MEDIUM | Copy trading, smart money |
| **Tail Risk** | Custom | Event-driven | Resolution | CUSTOM | Black swan, optionality |

**Key Design Principles:**
1. **Arbitrage:** Tight stops (edge-based), quick exits (decay-based)
2. **Momentum:** Moderate stops, ride trends, avoid false breakouts
3. **Mean Reversion:** Wider stops (allow drawdown), quick profits
4. **Value:** Widest stops (conviction-based), hold to resolution
5. **Tail:** Custom logic (not percentage-based)

### Phase 2.2.2: Implementation Plan

#### Step 1: Create StrategyRiskProfileModel (1-2 days)

```python
# src/polytrader/risk/polymarket/strategy_risk_profiles.py

from enum import Enum
from dataclasses import dataclass
from decimal import Decimal
from datetime import datetime, timedelta
from typing import Optional

class StrategyType(Enum):
    """Strategy types with different risk characteristics."""
    ARBITRAGE_MICROSTRUCTURE = "arbitrage_microstructure"
    ARBITRAGE_STATISTICAL = "arbitrage_statistical"
    ARBITRAGE_CORRELATION = "arbitrage_correlation"
    MOMENTUM = "momentum"
    MEAN_REVERSION = "mean_reversion"
    VALUE = "value"
    WHALE_FOLLOWING = "whale_following"
    TAIL_RISK = "tail_risk"
    CUSTOM = "custom"

@dataclass
class StrategyRiskProfile:
    """Risk profile for a strategy type."""

    strategy_type: StrategyType
    stop_loss_pct: Optional[Decimal]  # None for custom/event-driven
    take_profit_pct: Optional[Decimal]  # None for resolution-based
    max_hold_hours: Optional[int]  # None for open-ended
    urgency: str  # "HIGH", "MEDIUM", "LOW"
    description: str
    edge_based: bool = False  # True if stop/TP calculated from edge

class StrategyRiskProfileModel:
    """Model for strategy-type-specific risk controls."""

    PROFILES = {
        StrategyType.ARBITRAGE_MICROSTRUCTURE: StrategyRiskProfile(
            strategy_type=StrategyType.ARBITRAGE_MICROSTRUCTURE,
            stop_loss_pct=Decimal("0.003"),  # 0.3% or 20% of edge
            take_profit_pct=Decimal("0.015"),  # 1.5% or 80% of edge
            max_hold_hours=0.083,  # 5 minutes
            urgency="HIGH",
            description="Fast-decaying microstructure edges",
            edge_based=True,
        ),
        StrategyType.MOMENTUM: StrategyRiskProfile(
            strategy_type=StrategyType.MOMENTUM,
            stop_loss_pct=Decimal("0.07"),  # -7%
            take_profit_pct=Decimal("0.15"),  # +15%
            max_hold_hours=168,  # 7 days
            urgency="MEDIUM",
            description="Trend-following with momentum",
            edge_based=False,
        ),
        # ... more profiles ...
    }

    def get_risk_controls(
        self,
        strategy_type: StrategyType,
        entry_edge: Optional[Decimal] = None,
        signal_metadata: Optional[dict] = None,
    ) -> RiskControls:
        """Calculate risk controls for strategy type."""
        profile = self.PROFILES.get(strategy_type)
        if not profile:
            # Fall back to conservative defaults
            return self._get_conservative_defaults()

        if profile.edge_based and entry_edge:
            # Calculate from edge (like EdgeDecayModel)
            stop_loss = max(
                Decimal("0.003"),  # 0.3% minimum
                entry_edge * Decimal("0.20")  # 20% of edge
            )
            take_profit = entry_edge * Decimal("1.2")  # 120% of edge
        else:
            # Use fixed percentages
            stop_loss = profile.stop_loss_pct
            take_profit = profile.take_profit_pct

        time_exit = datetime.utcnow() + timedelta(hours=profile.max_hold_hours)

        return RiskControls(
            stop_loss_pct=stop_loss,
            take_profit_pct=take_profit,
            time_exit_at=time_exit,
            urgency=profile.urgency,
        )
```

#### Step 2: Update BaseStrategy to Use Profiles (1 day)

```python
# src/polytrader/signals/polymarket/strategies/base_strategy.py

from polytrader.risk.polymarket.strategy_risk_profiles import (
    StrategyRiskProfileModel,
    StrategyType,
)

class BaseStrategy:
    def __init__(self, ...):
        # Add strategy type and risk profile model
        self.strategy_type: StrategyType = StrategyType.CUSTOM  # Override in subclass
        self.risk_profile_model = StrategyRiskProfileModel()

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Get risk controls using strategy-type-specific profiles."""

        # Extract edge from signal metadata if available
        entry_edge = None
        if signal.metadata and "entry_edge" in signal.metadata:
            entry_edge = Decimal(str(signal.metadata["entry_edge"]))

        # Get profile-based controls
        controls_data = self.risk_profile_model.get_risk_controls(
            strategy_type=self.strategy_type,
            entry_edge=entry_edge,
            signal_metadata=signal.metadata,
        )

        # Convert to RiskControl objects
        controls = []

        if controls_data.stop_loss_pct:
            controls.append(RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-float(controls_data.stop_loss_pct),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "strategy_type": self.strategy_type.value,
                    "risk_profile": "strategy_specific",
                }
            ))

        if controls_data.take_profit_pct:
            controls.append(RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=float(controls_data.take_profit_pct),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
            ))

        if controls_data.time_exit_at:
            controls.append(RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=controls_data.time_exit_at,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
            ))

        return controls
```

#### Step 3: Update Individual Strategies (2-3 days)

For each of the 41 strategies, set the `strategy_type` in `__init__`:

```python
# Example: momentum_value_strategy.py
class MomentumValueStrategy(BaseStrategy):
    def __init__(self, ...):
        super().__init__(...)
        self.strategy_type = StrategyType.MOMENTUM  # ✅ Set type
```

**Strategy Type Mapping:**

| Strategy Name | Strategy Type |
|---------------|---------------|
| orderflow_strategy | ARBITRAGE_MICROSTRUCTURE |
| spread_capture_strategy | ARBITRAGE_MICROSTRUCTURE |
| statistical_arbitrage | ARBITRAGE_STATISTICAL |
| triangular_arbitrage | ARBITRAGE_STATISTICAL |
| correlation_arbitrage | ARBITRAGE_CORRELATION |
| momentum_value | MOMENTUM |
| time_decay | VALUE |
| mean_reversion_value | MEAN_REVERSION |
| sentiment_mean_reversion | MEAN_REVERSION |
| whale_following | WHALE_FOLLOWING |
| whale_following_enhanced | WHALE_FOLLOWING |
| tail_risk_taleb_style | TAIL_RISK |
| contrarian | MEAN_REVERSION |
| bias_exploitation | MOMENTUM |
| ... | ... |

#### Step 4: Backward Compatibility (1 day)

Ensure existing EdgeDecayModel usage continues to work:

```python
# statistical_arbitrage_strategy.py can keep using EdgeDecayModel directly
# OR switch to StrategyRiskProfileModel - both work

# Option 1: Keep EdgeDecayModel (no changes needed)
controls = self._edge_decay_model.calculate_optimal_risk_controls(...)

# Option 2: Switch to new model (remove EdgeDecayModel dependency)
self.strategy_type = StrategyType.ARBITRAGE_STATISTICAL
# Let BaseStrategy.get_risk_controls_for_signal() handle it
```

#### Step 5: Testing & Validation (2 days)

1. **Unit tests:** Verify each profile returns expected controls
2. **Integration tests:** Verify strategies get correct risk controls
3. **Backtest validation:** Compare old vs new controls on 90-day run
4. **Production test:** Monitor first 100 trades with new controls

---

## Expected Impact

### Immediate Benefits (Week 1-2)

1. **Arbitrage strategies:** Tighter stops → preserve more edge
   - Current: -10% stop gives back entire edge on 5% arbitrage
   - New: -2% stop (40% of 5% edge) preserves 8% edge on exit

2. **Momentum strategies:** Realistic targets → capture more profits
   - Current: +20% target rarely hit, exit at -10% instead
   - New: +15% target more achievable, -7% stop allows pullbacks

3. **Mean reversion strategies:** Appropriate drawdown tolerance
   - Current: -10% stop exits before mean reversion completes
   - New: -12% stop allows strategy to play out

4. **Value strategies:** Hold conviction positions
   - Current: +20% target exits valuable positions early
   - New: Hold to resolution, capture full value

### Long-Term Benefits (Month 1-3)

1. **Higher Sharpe ratios:** Profile-matched exits reduce noise trades
2. **Better win rates:** Appropriate stops reduce false stops
3. **Higher profit factors:** Edge preservation + target optimization
4. **Lower max drawdown:** Tail-specific controls for extreme events

### Measurable Success Criteria

**Before/After Metrics (90-day backtest):**
- Sharpe ratio: Target +20% improvement
- Profit factor: Target +15% improvement
- Max drawdown: Target -10% reduction
- Win rate: Target +5-10% improvement
- Average profit per trade: Target +25% improvement

---

## Deployment Plan

### Phase 2.2: Implement Strategy-Specific Risk Controls (Total: 5-7 days)

**Week 1:**
- **Day 1-2:** Create StrategyRiskProfileModel with all profiles
- **Day 3:** Update BaseStrategy to use profile model
- **Day 4-5:** Update 41 strategies with strategy_type assignments
- **Day 6:** Backward compatibility testing
- **Day 7:** Unit + integration tests

**Week 2:**
- **Day 8-9:** 90-day backtest validation (compare old vs new)
- **Day 10:** Deploy to Railway staging
- **Day 11-12:** Monitor 100 test trades on staging
- **Day 13:** Deploy to production
- **Day 14:** Monitor + document results

### Rollback Plan

If new controls show worse performance:
1. Revert `strategy_type` assignments → falls back to defaults
2. OR set `use_profile_based_controls = False` flag
3. EdgeDecayModel strategies unaffected (already using custom controls)

---

## Current Status

**Analysis:** ✅ COMPLETE
**Implementation:** ⏸️ PENDING (awaiting approval)
**Testing:** ⏸️ PENDING
**Deployment:** ⏸️ PENDING

**Recommendation:** Proceed with implementation. The infrastructure (EdgeDecayModel) proves this pattern works. Extending it to all strategy types is low-risk, high-reward.

---

## Related Documentation

- [Edge Decay Model](../src/polytrader/risk/polymarket/edge_decay_model.py) - Existing arbitrage-specific implementation
- [Base Strategy](../src/polytrader/signals/polymarket/strategies/base_strategy.py) - Current default controls
- [Phase 1 Plan](toasty-crunching-blossom.md) - Original roadmap recommending this work
- [ISSUE #13](toasty-crunching-blossom.md#🟡-issue-13-wide-risk-control-defaults-stop--10--tp-20) - Problem statement

---

## Next Steps

1. ✅ **Get approval** for Phase 2.2 implementation
2. Create `strategy_risk_profiles.py` with all profiles
3. Update `base_strategy.py` to use profile model
4. Assign `strategy_type` to all 41 strategies
5. Run 90-day backtest validation
6. Deploy to production

**Estimated Timeline:** 2 weeks (implementation + validation)
**Estimated Impact:** +20% Sharpe, +15% profit factor, -10% max drawdown
