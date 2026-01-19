# Risk Controls for Future Strategy Agents - Quick Guide

## TL;DR for Strategy Developers

**Every strategy you build MUST define risk controls.**

Add this method to your strategy class:

```python
def get_risk_controls_for_signal(self, signal, position_id, entry_price):
    """Define risk controls for this strategy."""
    return [
        RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=-0.10,  # Adjust for your strategy type
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.utcnow(),
        ),
        # Add more controls as needed
    ]
```

---

## Choose Your Template (Copy-Paste)

### Mean Reversion → Tight Stops

```python
def get_risk_controls_for_signal(self, signal, position_id, entry_price):
    return [
        RiskControl(  # 5% stop
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=-0.05,
            ...
        ),
        RiskControl(  # 15% target
            control_type=RiskControlType.TAKE_PROFIT,
            trigger_pnl_pct=0.15,
            ...
        ),
        RiskControl(  # 24h exit
            control_type=RiskControlType.TIME_BASED_EXIT,
            time_based_exit_at=datetime.utcnow() + timedelta(hours=24),
            ...
        ),
    ]
```

### Trend Following → Wide Stops + Trailing

```python
def get_risk_controls_for_signal(self, signal, position_id, entry_price):
    return [
        RiskControl(  # 20% stop
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=-0.20,
            ...
        ),
        RiskControl(  # Trailing stop
            control_type=RiskControlType.TRAILING_STOP,
            trigger_price=entry_price * Decimal("0.90"),
            trailing_distance=entry_price * Decimal("0.10"),
            ...
        ),
        RiskControl(  # 100% target
            control_type=RiskControlType.TAKE_PROFIT,
            trigger_pnl_pct=1.0,
            ...
        ),
    ]
```

### Scalping → Very Tight

```python
def get_risk_controls_for_signal(self, signal, position_id, entry_price):
    return [
        RiskControl(  # 2% stop
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=-0.02,
            ...
        ),
        RiskControl(  # 3% target
            control_type=RiskControlType.TAKE_PROFIT,
            trigger_pnl_pct=0.03,
            ...
        ),
        RiskControl(  # 1h exit
            control_type=RiskControlType.TIME_BASED_EXIT,
            time_based_exit_at=datetime.utcnow() + timedelta(hours=1),
            ...
        ),
    ]
```

### Value → Patient

```python
def get_risk_controls_for_signal(self, signal, position_id, entry_price):
    return [
        RiskControl(  # 15% stop
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=-0.15,
            ...
        ),
        RiskControl(  # 50% target
            control_type=RiskControlType.TAKE_PROFIT,
            trigger_pnl_pct=0.50,
            ...
        ),
        # No time exit - hold to resolution
    ]
```

---

## Full Documentation

**For complete examples and advanced patterns:**
- `docs/STRATEGY_RISK_CONTROL_GUIDE.md` - Full implementation guide
- `docs/ALGO_TRADING_RISK_CONTROLS_GUIDE.md` - Algo trading integration
- `docs/AGENT_PROMPT_TEMPLATE_RISK_CONTROLS.md` - Agent prompt templates

---

## What Happens Automatically

When your strategy opens a position:

1. ✅ `get_risk_controls_for_signal()` called
2. ✅ Risk controls saved to database
3. ✅ Monitoring service picks them up (within 60s)
4. ✅ Continuous checking every 60 seconds
5. ✅ Auto-exit when triggers hit
6. ✅ Full audit trail maintained

**You don't need to do anything else!**

---

## Quick Reference

| Strategy Type | Stop | Profit | Time | Trailing |
|--------------|------|--------|------|----------|
| Mean Reversion | -5% | +15% | 24h | No |
| Trend Following | -20% | +100% | None | Yes |
| Scalping | -2% | +3% | 1h | No |
| Value | -15% | +50% | None | Optional |
| Arbitrage | -1% | +5% | 10min | No |
| Sentiment | -10-15% | +25-40% | 2-7d | Optional |

---

## If You Don't Implement This

**You get conservative defaults:**
- 10% stop-loss
- 20% take-profit
- No trailing, no time exits

**This is okay for:**
- Initial testing
- Conservative strategies
- When you're unsure

**This is NOT optimal for:**
- Strategy-specific optimization
- Production trading
- Competitive performance

---

## Testing Your Risk Controls

```python
def test_risk_controls():
    strategy = YourStrategy()
    signal = Signal(...)
    
    controls = strategy.get_risk_controls_for_signal(
        signal=signal,
        position_id="test",
        entry_price=Decimal("0.50")
    )
    
    assert len(controls) > 0, "Must have controls"
    assert any(c.control_type == RiskControlType.STOP_LOSS for c in controls)
    assert any(c.control_type == RiskControlType.TAKE_PROFIT for c in controls)
```

---

## Required Imports

```python
from polytrader.core.models import RiskControl
from polytrader.core.types import RiskControlType, RiskControlStatus
from datetime import datetime, timedelta
from decimal import Decimal
import uuid
```

---

## Metadata Best Practice

Always include metadata to explain your choices:

```python
RiskControl(
    ...
    metadata={
        "strategy": self.name,
        "strategy_version": self.version,
        "rationale": "tight_stop_for_mean_reversion",
        "risk_profile": "conservative",
    }
)
```

This helps with:
- Debugging
- Performance analysis
- Strategy optimization
- Understanding why trades exited

---

## Summary

✅ **DO THIS**: Override `get_risk_controls_for_signal()`  
✅ **MATCH**: Risk controls to your strategy type  
✅ **DOCUMENT**: Rationale in metadata  
✅ **TEST**: Unit tests for risk controls  

❌ **DON'T**: Use defaults for production  
❌ **DON'T**: Use same controls for all strategies  
❌ **DON'T**: Skip stop-losses  

**Your algo trading system is protected when you follow this pattern!** 🛡️
