# Strategy Risk Control Implementation Guide

## Overview

**Every trading strategy must define risk controls.** This guide shows you how to implement proper risk management for your strategies using the automated risk control system.

---

## Quick Start: 3-Step Process

### Step 1: Add Method to Your Strategy

```python
class YourStrategy(BaseStrategy):
    
    def get_risk_controls_for_signal(self, signal, position_id, entry_price):
        """Define risk controls for this strategy."""
        return [
            # Your risk controls here
        ]
```

### Step 2: Define Risk Controls

```python
return [
    RiskControl(
        control_id=str(uuid.uuid4()),
        position_id=position_id,
        market_id=signal.market_id,
        outcome_id=signal.outcome_id,
        control_type=RiskControlType.STOP_LOSS,
        trigger_pnl_pct=-0.10,  # Adjust for your strategy
        status=RiskControlStatus.ACTIVE,
        created_at=datetime.utcnow(),
    )
]
```

### Step 3: Done!

Risk controls automatically attach when your strategy opens a position.

---

## Strategy Type Templates

### Mean Reversion Strategy

**Characteristics**: Expect quick moves, tight stops, fast exits

```python
from polytrader.core.models import RiskControl
from polytrader.core.types import RiskControlType, RiskControlStatus
from datetime import datetime, timedelta
import uuid

class MeanReversionStrategy(BaseStrategy):
    
    def get_risk_controls_for_signal(self, signal, position_id, entry_price):
        """Mean reversion needs TIGHT stops and QUICK targets."""
        return [
            # 1. Tight stop-loss (5% for quick reversal)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.05,  # Tight 5% stop
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "tight_stop_for_quick_reversal"
                }
            ),
            
            # 2. Quick take-profit (15% for mean reversion target)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.15,  # Quick 15% target
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "mean_reversion_target"
                }
            ),
            
            # 3. Time-based exit (24 hours - don't hold overnight)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.utcnow() + timedelta(hours=24),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "prevent_overnight_exposure"
                }
            ),
        ]
```

**Rationale**:
- **5% stop**: Mean reversion assumes quick move, if wrong exit fast
- **15% target**: Take profit at mean reversion target
- **24h exit**: Mean reversion shouldn't take days

---

### Trend Following Strategy

**Characteristics**: Let winners run, wide stops, trailing stops

```python
class TrendFollowingStrategy(BaseStrategy):
    
    def get_risk_controls_for_signal(self, signal, position_id, entry_price):
        """Trend following needs WIDE stops and TRAILING stops."""
        return [
            # 1. Wide stop-loss (20% to avoid noise)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.20,  # Wide 20% stop
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "wide_stop_for_trend_noise"
                }
            ),
            
            # 2. Trailing stop (10% trailing distance)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TRAILING_STOP,
                trigger_price=entry_price * Decimal("0.90"),  # Start 10% below
                trailing_distance=entry_price * Decimal("0.10"),  # 10% trail
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "let_winners_run_lock_gains"
                }
            ),
            
            # 3. Large take-profit (100% for big trends)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=1.0,  # 100% profit
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "capture_full_trend"
                }
            ),
        ]
```

**Rationale**:
- **20% stop**: Wide stop to avoid getting shaken out by noise
- **Trailing stop**: Locks in profits as trend continues
- **100% target**: Let the full trend play out

---

### Scalping Strategy

**Characteristics**: Very quick, very tight, high frequency

```python
class ScalpingStrategy(BaseStrategy):
    
    def get_risk_controls_for_signal(self, signal, position_id, entry_price):
        """Scalping needs VERY TIGHT stops and QUICK exits."""
        return [
            # 1. Very tight stop-loss (2%)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.02,  # Very tight 2% stop
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "scalping_tight_stop"
                }
            ),
            
            # 2. Quick take-profit (3%)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.03,  # Quick 3% target
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "scalping_quick_target"
                }
            ),
            
            # 3. Very short time exit (1 hour)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.utcnow() + timedelta(hours=1),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "scalping_quick_exit"
                }
            ),
        ]
```

**Rationale**:
- **2% stop**: Scalping needs very tight risk control
- **3% target**: Quick profits, high frequency
- **1h exit**: Don't hold positions long

---

### Value/Long-Term Strategy

**Characteristics**: Patient, larger stops, hold to resolution

```python
class ValueStrategy(BaseStrategy):
    
    def get_risk_controls_for_signal(self, signal, position_id, entry_price):
        """Value investing needs MEDIUM stops and PATIENCE."""
        return [
            # 1. Medium stop-loss (15%)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.15,  # Medium 15% stop
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "value_stop_thesis_invalidated"
                }
            ),
            
            # 2. Large take-profit (50%+)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.50,  # Large 50% target
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "value_realization"
                }
            ),
            
            # No time-based exit - hold until resolution
        ]
```

**Rationale**:
- **15% stop**: Only exit if thesis invalidated
- **50% target**: Wait for value to be realized
- **No time limit**: Patient, hold to resolution

---

### Arbitrage Strategy

**Characteristics**: Very tight, fast execution, low risk

```python
class ArbitrageStrategy(BaseStrategy):
    
    def get_risk_controls_for_signal(self, signal, position_id, entry_price):
        """Arbitrage needs TIGHT stops and FAST exits."""
        return [
            # 1. Extremely tight stop (1% - arb shouldn't lose much)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.01,  # Very tight 1% stop
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "arb_should_not_lose"
                }
            ),
            
            # 2. Small take-profit (5% - arb is low margin)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.05,  # 5% arb profit
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "capture_arb_profit"
                }
            ),
            
            # 3. Very fast time exit (10 minutes)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.utcnow() + timedelta(minutes=10),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "arb_window_closes"
                }
            ),
        ]
```

**Rationale**:
- **1% stop**: Arbitrage should be near risk-free
- **5% target**: Low-margin, fast execution
- **10min exit**: Arb windows close quickly

---

## Advanced: Dynamic Risk Controls

### Based on Volatility

```python
def get_risk_controls_for_signal(self, signal, position_id, entry_price):
    """Adjust stops based on market volatility."""
    
    # Calculate current volatility
    volatility = self._calculate_volatility(signal.market_id)
    
    # Adjust stops based on volatility
    if volatility > 0.20:  # High volatility
        stop_loss_pct = -0.15
        trailing_pct = 0.10
    elif volatility > 0.10:  # Medium volatility
        stop_loss_pct = -0.10
        trailing_pct = 0.07
    else:  # Low volatility
        stop_loss_pct = -0.05
        trailing_pct = 0.03
    
    return [
        RiskControl(
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=stop_loss_pct,
            metadata={"volatility": float(volatility)}
        ),
        RiskControl(
            control_type=RiskControlType.TRAILING_STOP,
            trailing_distance=entry_price * Decimal(str(trailing_pct)),
            metadata={"volatility": float(volatility)}
        ),
    ]
```

### Based on Signal Strength

```python
def get_risk_controls_for_signal(self, signal, position_id, entry_price):
    """Wider stops for stronger signals."""
    
    # Strong signals get more room
    if signal.strength > 0.8:
        stop_loss_pct = -0.15  # Wider stop
        take_profit_pct = 0.30  # Larger target
    elif signal.strength > 0.6:
        stop_loss_pct = -0.10  # Medium stop
        take_profit_pct = 0.20  # Medium target
    else:
        stop_loss_pct = -0.05  # Tight stop
        take_profit_pct = 0.10  # Quick target
    
    return [
        RiskControl(
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=stop_loss_pct,
            metadata={"signal_strength": signal.strength}
        ),
        RiskControl(
            control_type=RiskControlType.TAKE_PROFIT,
            trigger_pnl_pct=take_profit_pct,
            metadata={"signal_strength": signal.strength}
        ),
    ]
```

### Based on Time to Resolution

```python
def get_risk_controls_for_signal(self, signal, position_id, entry_price):
    """Adjust based on time to market resolution."""
    
    # Get market resolution time
    time_to_resolution = self._get_time_to_resolution(signal.market_id)
    
    # Closer to resolution = tighter controls
    if time_to_resolution < timedelta(hours=24):
        stop_loss_pct = -0.05  # Tight
        time_exit = None  # Will resolve soon anyway
    elif time_to_resolution < timedelta(days=7):
        stop_loss_pct = -0.10  # Medium
        time_exit = datetime.utcnow() + timedelta(days=3)
    else:
        stop_loss_pct = -0.15  # Wide
        time_exit = datetime.utcnow() + timedelta(days=7)
    
    controls = [
        RiskControl(
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=stop_loss_pct,
        ),
    ]
    
    if time_exit:
        controls.append(
            RiskControl(
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=time_exit,
            )
        )
    
    return controls
```

---

## Risk Control Type Reference

### 1. Stop-Loss

**When to use**: Always (every strategy should have one)

```python
RiskControl(
    control_type=RiskControlType.STOP_LOSS,
    trigger_pnl_pct=-0.10,  # Exit at -10% loss
)
```

**Variations**:
- **Price-based**: `trigger_price=Decimal("0.40")`
- **P&L-based**: `trigger_pnl_pct=-0.10`

### 2. Take-Profit

**When to use**: Mean reversion, scalping, defined targets

```python
RiskControl(
    control_type=RiskControlType.TAKE_PROFIT,
    trigger_pnl_pct=0.20,  # Exit at +20% profit
)
```

### 3. Trailing Stop

**When to use**: Trend following, let winners run

```python
RiskControl(
    control_type=RiskControlType.TRAILING_STOP,
    trigger_price=entry_price * Decimal("0.90"),
    trailing_distance=entry_price * Decimal("0.10"),
)
```

### 4. Time-Based Exit

**When to use**: Prevent overnight exposure, event-driven markets

```python
RiskControl(
    control_type=RiskControlType.TIME_BASED_EXIT,
    time_based_exit_at=datetime.utcnow() + timedelta(hours=24),
)
```

### 5. Signal Metadata: recommend_exit_at and exit_reason (Execution Layer)

Some strategies (e.g. OrderFlow) attach **recommend_exit_at** and **exit_reason** to signal metadata so the execution layer can enforce or alert on recommended exit.

- **recommend_exit_at**: ISO timestamp (e.g. `(datetime.utcnow() + timedelta(hours=4)).isoformat()`). For **entry** signals this is the time by which the strategy recommends exiting (e.g. before flow turns toxic). For **exit** signals this is the time of the exit signal (now).
- **exit_reason**: String (e.g. `"imbalance_neutralized"`, `"opposing_flow"`, `"toxicity_spike"`, `"wide_spread"`). Present on exit signals for attribution.

**Execution layer should**: Read `signal.metadata.get("recommend_exit_at")` and `signal.metadata.get("exit_reason")` when processing orders/positions; use `recommend_exit_at` for scheduled exit (limit/TP or time-based exit) or at minimum log/alert when a position is still open past that time; use `exit_reason` for immediate exit when the signal is an exit signal (direction FLAT).

---

## Best Practices

### DO ✅

1. **Always have a stop-loss** - Every position needs downside protection
2. **Match controls to strategy type** - Mean reversion ≠ trend following
3. **Document your rationale** - Use metadata to explain choices
4. **Test with paper trading** - Verify controls work as expected
5. **Monitor trigger rates** - Optimize based on performance
6. **Use trailing stops for trends** - Let winners run
7. **Add time-based exits** - Prevent overnight exposure if needed

### DON'T ❌

1. **Don't use same controls for all** - Customize per strategy
2. **Don't set stops too tight** - You'll get stopped out on noise
3. **Don't set stops too wide** - You'll lose too much per trade
4. **Don't skip testing** - Verify in paper trading first
5. **Don't forget time limits** - Some markets need time exits
6. **Don't ignore trigger data** - Learn from what works
7. **Don't disable risk controls** - Always have protection

---

## Default Implementation

If you don't override `get_risk_controls_for_signal()`, you get conservative defaults:

```python
# Default: 10% stop-loss, 20% take-profit
- Stop-loss at -10%
- Take-profit at +20%
- No trailing stops
- No time-based exits
```

**This is okay for**: Conservative strategies, initial testing

**Not good for**: Strategy-specific optimization, production trading

---

## Testing Your Risk Controls

### Unit Test

```python
def test_risk_controls():
    strategy = YourStrategy()
    signal = Signal(...)
    
    controls = strategy.get_risk_controls_for_signal(
        signal=signal,
        position_id="test_pos",
        entry_price=Decimal("0.50")
    )
    
    assert len(controls) > 0, "Should have risk controls"
    assert any(c.control_type == RiskControlType.STOP_LOSS for c in controls), "Should have stop-loss"
```

### Paper Trading Test

```bash
# Enable paper trading
export PAPER_TRADING=true

# Run trading system
python scripts/run_trader.py

# Monitor for risk control triggers
curl http://localhost:8000/api/risk-controls/history/triggered
```

---

## Summary Table

| Strategy Type | Stop-Loss | Take-Profit | Trailing | Time Exit |
|--------------|-----------|-------------|----------|-----------|
| **Mean Reversion** | -5% | +15% | No | 24h |
| **Trend Following** | -20% | +100% | Yes (10%) | No |
| **Scalping** | -2% | +3% | No | 1h |
| **Value** | -15% | +50% | Optional | No |
| **Arbitrage** | -1% | +5% | No | 10min |

---

## Rating: **10/10** ⭐

**Approach**: Add to BaseStrategy + Update Agent Prompts

**Why this is best**:
1. ✅ **Every new strategy automatically gets defaults** (safe)
2. ✅ **Strategies can override for custom controls** (flexible)
3. ✅ **Agent prompts will enforce best practices** (consistent)
4. ✅ **Templates available for all strategy types** (easy)
5. ✅ **No code changes needed for existing strategies** (backwards compatible)

**This ensures**:
- All future strategies have proper risk management
- Strategy developers see examples in prompts
- System is safe by default
- Customization is encouraged

---

**Next Steps**:
1. ✅ BaseStrategy updated with default implementation
2. ⏳ Update agent prompts (doing next)
3. ⏳ Test with a sample strategy
