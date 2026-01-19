# Risk Controls Section (Add to All Strategy Agent Prompts)

## Copy this section and add after "Mission" in every strategy agent prompt

---

## ⚠️ CRITICAL REQUIREMENT: Risk Controls

**ALL strategies MUST implement automated risk controls.**

### Quick Start (3 Steps)

1. **Read**: `docs/RISK_CONTROLS_FOR_FUTURE_AGENTS.md` (5-minute read)
2. **Copy**: Template for your strategy type from the guide
3. **Paste**: Into your strategy's `get_risk_controls_for_signal()` method

### Your Strategy Must Define

```python
def get_risk_controls_for_signal(
    self,
    signal: Signal,
    position_id: str,
    entry_price: Decimal,
) -> list[RiskControl]:
    """Define risk controls for [YOUR_STRATEGY_NAME].
    
    Override this method to define strategy-appropriate risk management.
    Choose values that match your strategy's characteristics.
    """
    return [
        RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=-0.XX,  # CHOOSE: Adjust for your strategy
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.utcnow(),
            metadata={
                "strategy": self.name,
                "rationale": "YOUR_REASONING_HERE"
            }
        ),
        RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.TAKE_PROFIT,
            trigger_pnl_pct=0.YY,  # CHOOSE: Adjust for your strategy
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.utcnow(),
            metadata={
                "strategy": self.name,
                "rationale": "YOUR_REASONING_HERE"
            }
        ),
        # OPTIONAL: Add time-based exit if needed
        # OPTIONAL: Add trailing stop if trend-following
    ]
```

### Choose Your Risk Profile

**Select values appropriate for your strategy type:**

| Strategy Type | Stop-Loss | Take-Profit | Time Exit | Trailing Stop |
|--------------|-----------|-------------|-----------|---------------|
| Mean Reversion | -5% | +15% | 24h | No |
| Trend Following | -20% | +100% | None | Yes (10%) |
| Scalping | -2% | +3% | 1h | No |
| Value | -15% | +50% | None | Optional |
| Arbitrage | -1% | +5% | 10min | No |
| Sentiment | -10% to -15% | +25% to +40% | 2-7 days | Optional |
| Market Making | -5% | +3% | 4h | No |
| ML/Statistical | -10% to -12% | +20% to +30% | Model-dependent | Model-dependent |

**Don't blindly copy values - adjust based on:**
- ✅ Your strategy's expected hold time
- ✅ Typical volatility of your target markets
- ✅ How quickly you expect moves to happen
- ✅ Your win rate and risk/reward profile

### Required Imports

```python
from polytrader.core.models import RiskControl
from polytrader.core.types import RiskControlType, RiskControlStatus
from datetime import datetime, timedelta
from decimal import Decimal
import uuid
```

### Testing Requirement

```python
def test_risk_controls():
    """Verify strategy defines risk controls."""
    strategy = YourStrategy()
    signal = Signal(...)
    
    controls = strategy.get_risk_controls_for_signal(
        signal=signal,
        position_id="test",
        entry_price=Decimal("0.50")
    )
    
    # Verify controls exist and are reasonable
    assert len(controls) > 0
    assert any(c.control_type == RiskControlType.STOP_LOSS for c in controls)
    assert any(c.control_type == RiskControlType.TAKE_PROFIT for c in controls)
```

### Documentation Requirement

Add risk profile to your strategy docstring:

```python
class YourStrategy(BaseStrategy):
    """[Strategy Name] - [Brief description].
    
    Risk Profile:
    - Stop-loss: X% - [Your reasoning]
    - Take-profit: Y% - [Your reasoning]  
    - Time exit: Z - [Your reasoning]
    - Trailing: Yes/No - [Your reasoning]
    
    Rationale:
    [Explain why these risk controls match your strategy type]
    """
```

### What Happens Automatically

Once you implement this method:
1. ✅ Risk controls auto-attach when your strategy opens positions
2. ✅ System monitors 24/7 (every 60 seconds)
3. ✅ Auto-exits when triggers hit
4. ✅ Full audit trail maintained
5. ✅ No further action needed from you

### Resources

- **Quick Reference**: `docs/RISK_CONTROLS_FOR_FUTURE_AGENTS.md`
- **Full Guide**: `docs/STRATEGY_RISK_CONTROL_GUIDE.md`
- **Templates**: All strategy types covered with copy-paste examples
- **Integration**: `docs/ALGO_TRADING_RISK_CONTROLS_GUIDE.md`

**Remember**: Choose values that make sense for YOUR strategy type. Don't use defaults in production!

---
