# Agent Prompt Template: Risk Control Requirements

## Copy-Paste This Into All Strategy Agent Prompts

Add this section immediately after the **Mission** section in every strategy agent prompt:

---

```markdown
## ⚠️ CRITICAL REQUIREMENT: Risk Controls

**ALL strategies MUST implement automated risk controls.**

Your strategy MUST override `get_risk_controls_for_signal()` to define:
- Stop-loss levels
- Take-profit targets  
- Trailing stops (if applicable)
- Time-based exits (if applicable)

See `docs/STRATEGY_RISK_CONTROL_GUIDE.md` for templates and examples.

**For [STRATEGY_TYPE] strategies, recommended risk profile:**
- Stop-loss: [X%] (rationale)
- Take-profit: [Y%] (rationale)
- Time exit: [Z hours/days] (rationale)
- Trailing: [Yes/No] (rationale)
```

---

## Strategy-Specific Risk Profiles

### Mean Reversion Strategies
```markdown
**For mean reversion strategies, recommended risk profile:**
- Stop-loss: -5% (tight - quick reversal expected)
- Take-profit: +15% (quick target at mean)
- Time exit: 24 hours (shouldn't take long)
- Trailing: No (fixed targets work better)
```

### Trend Following Strategies
```markdown
**For trend following strategies, recommended risk profile:**
- Stop-loss: -20% (wide - avoid noise)
- Take-profit: +100% (let it run)
- Time exit: None (hold the trend)
- Trailing: Yes, 10% (lock in gains)
```

### Sentiment/News Strategies
```markdown
**For sentiment strategies, recommended risk profile:**
- Stop-loss: -10% to -15% (sentiment corrections take time)
- Take-profit: +25% to +40% (sentiment swings can be large)
- Time exit: 2-7 days (moves resolve relatively quickly)
- Trailing: Optional (use if capturing momentum)
```

### Arbitrage Strategies
```markdown
**For arbitrage strategies, recommended risk profile:**
- Stop-loss: -1% to -2% (arb should be near risk-free)
- Take-profit: +3% to +5% (low margin, fast execution)
- Time exit: 5-30 minutes (arb windows close quickly)
- Trailing: No (not applicable)
```

### Value/Fundamental Strategies
```markdown
**For value strategies, recommended risk profile:**
- Stop-loss: -15% (only exit if thesis invalidated)
- Take-profit: +50% to +100% (wait for value realization)
- Time exit: None (hold to resolution)
- Trailing: Optional (can add after profitable)
```

### Scalping Strategies
```markdown
**For scalping strategies, recommended risk profile:**
- Stop-loss: -2% (very tight)
- Take-profit: +3% (quick profit)
- Time exit: 1 hour (very short hold)
- Trailing: No (too noisy)
```

### Market Making Strategies
```markdown
**For market making strategies, recommended risk profile:**
- Stop-loss: -5% (inventory risk)
- Take-profit: +2% to +3% (spread capture)
- Time exit: 4 hours (manage inventory)
- Trailing: No (not applicable)
```

### ML/Statistical Strategies
```markdown
**For ML strategies, recommended risk profile:**
- Stop-loss: -10% to -12% (model-dependent)
- Take-profit: +20% to +30% (model-dependent)
- Time exit: Based on prediction horizon
- Trailing: Yes if trend-following, No if mean-reverting
```

---

## Implementation Checklist for Agents

When building a new strategy, ensure:

- [ ] `get_risk_controls_for_signal()` method implemented
- [ ] Stop-loss defined (appropriate for strategy type)
- [ ] Take-profit defined (appropriate for strategy type)
- [ ] Time-based exit considered (add if needed)
- [ ] Trailing stop considered (add if trend-following)
- [ ] Risk profile documented in strategy docstring
- [ ] Metadata includes rationale for each control
- [ ] Unit tests include risk control verification
- [ ] Integration tests verify controls attach correctly

---

## Example Implementation (Copy-Paste Template)

Add this to the agent prompt's "Implementation" or "Deliverables" section:

```markdown
### Risk Control Implementation

Your strategy MUST include:

```python
def get_risk_controls_for_signal(
    self,
    signal: Signal,
    position_id: str,
    entry_price: Decimal,
) -> list[RiskControl]:
    """Define risk controls for [STRATEGY_NAME].
    
    [STRATEGY_TYPE] characteristics:
    - [Characteristic 1]
    - [Characteristic 2]
    - [Characteristic 3]
    
    Risk profile:
    - Stop-loss: [X%] - [Rationale]
    - Take-profit: [Y%] - [Rationale]
    - Time exit: [Z] - [Rationale]
    """
    controls = []
    
    # Stop-loss
    controls.append(RiskControl(
        control_id=str(uuid.uuid4()),
        position_id=position_id,
        market_id=signal.market_id,
        outcome_id=signal.outcome_id,
        control_type=RiskControlType.STOP_LOSS,
        trigger_pnl_pct=[X],  # e.g., -0.10 for 10%
        status=RiskControlStatus.ACTIVE,
        created_at=datetime.utcnow(),
        metadata={
            "strategy": self.name,
            "rationale": "[WHY_THIS_STOP_LEVEL]"
        }
    ))
    
    # Take-profit
    controls.append(RiskControl(
        control_id=str(uuid.uuid4()),
        position_id=position_id,
        market_id=signal.market_id,
        outcome_id=signal.outcome_id,
        control_type=RiskControlType.TAKE_PROFIT,
        trigger_pnl_pct=[Y],  # e.g., 0.20 for 20%
        status=RiskControlStatus.ACTIVE,
        created_at=datetime.utcnow(),
        metadata={
            "strategy": self.name,
            "rationale": "[WHY_THIS_TARGET_LEVEL]"
        }
    ))
    
    # [OPTIONAL] Time-based exit
    if [CONDITION_FOR_TIME_EXIT]:
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.TIME_BASED_EXIT,
            time_based_exit_at=datetime.utcnow() + timedelta([DURATION]),
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.utcnow(),
            metadata={
                "strategy": self.name,
                "rationale": "[WHY_TIME_EXIT]"
            }
        ))
    
    # [OPTIONAL] Trailing stop
    if [CONDITION_FOR_TRAILING]:
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.TRAILING_STOP,
            trigger_price=entry_price * Decimal("[INITIAL_TRIGGER]"),
            trailing_distance=entry_price * Decimal("[TRAIL_DISTANCE]"),
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.utcnow(),
            metadata={
                "strategy": self.name,
                "rationale": "[WHY_TRAILING]"
            }
        ))
    
    return controls
```
```

---

## Testing Requirements

Add this to the "Testing" section:

```markdown
### Risk Control Tests

```python
def test_risk_controls():
    """Verify strategy defines appropriate risk controls."""
    strategy = YourStrategy()
    
    # Create test signal
    signal = Signal(
        market_id="test_market",
        outcome_id="test_outcome",
        direction=SignalDirection.LONG,
        strength=0.8,
        confidence=0.7,
        source=strategy.name,
    )
    
    # Get risk controls
    controls = strategy.get_risk_controls_for_signal(
        signal=signal,
        position_id="test_position",
        entry_price=Decimal("0.50")
    )
    
    # Verify controls exist
    assert len(controls) > 0, "Strategy must define risk controls"
    
    # Verify stop-loss exists
    stop_losses = [c for c in controls if c.control_type == RiskControlType.STOP_LOSS]
    assert len(stop_losses) > 0, "Strategy must have stop-loss"
    
    # Verify take-profit exists
    take_profits = [c for c in controls if c.control_type == RiskControlType.TAKE_PROFIT]
    assert len(take_profits) > 0, "Strategy must have take-profit"
    
    # Verify stop-loss is reasonable (not too tight, not too wide)
    stop_loss = stop_losses[0]
    assert -0.30 < stop_loss.trigger_pnl_pct < -0.01, "Stop-loss should be reasonable"
    
    # Verify take-profit is reasonable
    take_profit = take_profits[0]
    assert 0.05 < take_profit.trigger_pnl_pct < 2.0, "Take-profit should be reasonable"
    
    # Verify metadata exists
    assert stop_loss.metadata is not None, "Controls should have metadata"
    assert "strategy" in stop_loss.metadata, "Metadata should include strategy name"
    assert "rationale" in stop_loss.metadata, "Metadata should include rationale"
```
```

---

## Documentation Requirements

Add this to the strategy class docstring:

```python
class YourStrategy(BaseStrategy):
    """[STRATEGY_NAME] - [BRIEF_DESCRIPTION].
    
    Strategy Type: [TYPE]
    
    Risk Profile:
    - Stop-loss: [X%] - [Rationale]
    - Take-profit: [Y%] - [Rationale]
    - Time exit: [Z] - [Rationale]
    - Trailing: [Yes/No] - [Rationale]
    
    Characteristics:
    - [Key characteristic 1]
    - [Key characteristic 2]
    - [Key characteristic 3]
    
    Risk Management Philosophy:
    [Explain why these risk controls are appropriate for this strategy type]
    """
```

---

## Quick Reference: When to Use Each Control Type

| Control Type | When to Use | Example Strategies |
|-------------|-------------|-------------------|
| **Stop-Loss** | Always (every strategy) | All strategies |
| **Take-Profit** | Defined targets | Mean reversion, scalping, value |
| **Trailing Stop** | Let winners run | Trend following, momentum |
| **Time-Based Exit** | Prevent exposure | Event-driven, overnight risk |

---

## Summary for Agent Developers

**When you build a strategy, you MUST:**

1. ✅ Implement `get_risk_controls_for_signal()`
2. ✅ Define stop-loss (always required)
3. ✅ Define take-profit (usually required)
4. ✅ Consider time exits (if applicable)
5. ✅ Consider trailing stops (if trend-following)
6. ✅ Document rationale in metadata
7. ✅ Add unit tests for risk controls
8. ✅ Update strategy docstring with risk profile

**If you don't:**
- Strategy gets conservative defaults (10% stop, 20% profit)
- Not optimal for your strategy type
- Reduces performance potential

**Resources:**
- Full guide: `docs/STRATEGY_RISK_CONTROL_GUIDE.md`
- Templates: All strategy types covered
- Base class: `BaseStrategy.get_risk_controls_for_signal()` has default implementation
