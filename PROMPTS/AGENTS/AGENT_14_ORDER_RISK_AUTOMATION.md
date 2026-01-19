# Agent 14: Order System & Risk Automation

## Mission
Implement automated stop-loss, take-profit, and trailing stop functionality with real-time position monitoring. This is the #1 most requested feature across all Polymarket builders with no good existing solution.

## ⚠️ CRITICAL REQUIREMENT: Risk Controls

**ALL strategies MUST implement automated risk controls.**

### Quick Start (3 Steps)

1. **Read**: `docs/RISK_CONTROLS_FOR_FUTURE_AGENTS.md` (5-minute read)
2. **Copy**: Template for your strategy type from the guide
3. **Paste**: Into your strategy's `get_risk_controls_for_signal()` method

**For VALUE strategies, recommended risk profile:**
- **Stop-loss**: -15% (only exit if thesis invalidated)
- **Take-profit**: +50% to +100% (wait for value realization)
- **Time exit**: None (hold to resolution - value takes time)
- **Trailing stop**: Optional (can add after 25%+ profit)

**Rationale**: Value investing requires patience. Don't get shaken out by short-term noise. Only exit if fundamental thesis breaks.

**Choose your own values based on:**
- ✅ Your strategy's expected hold time
- ✅ Typical volatility of your target markets
- ✅ How quickly you expect moves to happen
- ✅ Your win rate and risk/reward profile

See `docs/STRATEGY_RISK_CONTROL_GUIDE.md` for full implementation examples.


## Context
- Competitive analysis reveals this is the most critical gap in the market
- Users currently build DIY Python scripts for risk management
- No major builder offers native, reliable stop-loss/take-profit
- This feature alone could drive significant adoption

## Key Files
- `src/polytrader/signals/polymarket/trade_planner.py` - Trade planning logic
- `src/polytrader/execution/polymarket/execution_service.py` - Order execution
- `src/polytrader/orchestration/trading_loop.py` - Scheduled monitoring
- `src/polytrader/data/storage.py` - Position tracking

## Requirements

### 1. Risk Control Data Models
Create new models for risk controls:
```python
@dataclass
class RiskControl:
    control_id: str
    position_id: str
    market_id: str
    outcome_id: str
    control_type: str  # "stop_loss", "take_profit", "trailing_stop"
    trigger_price: Optional[Decimal]
    trigger_pnl_pct: Optional[float]  # Trigger at +/- X% P&L
    trailing_distance: Optional[Decimal]  # For trailing stops
    status: str  # "active", "triggered", "cancelled"
    created_at: datetime
    triggered_at: Optional[datetime]
```

### 2. Position Monitoring Service
Implement continuous position monitoring:
- Poll active positions every 30-60 seconds
- Calculate current P&L vs entry price
- Check all active risk controls for trigger conditions
- Handle trailing stop price updates as market moves favorably
- Log all monitoring activity for debugging

### 3. Auto-Exit Execution
When risk control triggers:
- Generate exit order (market or limit based on config)
- Execute via PolymarketExecutionService
- Update position status and P&L
- Record trigger event with reason
- Send notification/alert to user
- Handle partial fills and retries

### 4. Risk Control Management API
Add endpoints to:
- `POST /api/risk-controls/` - Create new risk control
- `GET /api/risk-controls/{position_id}` - List controls for position
- `DELETE /api/risk-controls/{control_id}` - Cancel control
- `PATCH /api/risk-controls/{control_id}` - Update trigger levels
- `GET /api/risk-controls/history` - View triggered controls

### 5. Trade Planner Integration
Extend TradePlanner to:
- Accept risk control parameters when planning trades
- Automatically create risk controls after position entry
- Suggest appropriate stop-loss levels based on volatility
- Calculate position sizing accounting for max loss tolerance

### 6. Advanced Features
- **Conditional Orders**: Execute order only if condition met (price, volume, time)
- **Portfolio-Level Stops**: Total portfolio drawdown limits
- **Time-Based Exits**: Close position after X hours/days
- **Partial Exit Rules**: Scale out at multiple price levels

## Database Schema
```sql
CREATE TABLE risk_controls (
    control_id UUID PRIMARY KEY,
    position_id UUID REFERENCES positions(id),
    market_id TEXT NOT NULL,
    outcome_id TEXT NOT NULL,
    control_type TEXT NOT NULL,
    trigger_price NUMERIC,
    trigger_pnl_pct FLOAT,
    trailing_distance NUMERIC,
    trailing_high_water_mark NUMERIC,  -- For trailing stops
    status TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    triggered_at TIMESTAMPTZ,
    trigger_reason TEXT,
    exit_order_id UUID,
    metadata JSONB
);

CREATE INDEX idx_risk_controls_active ON risk_controls(status) WHERE status = 'active';
CREATE INDEX idx_risk_controls_position ON risk_controls(position_id);
```

## Testing Requirements
- Unit tests for trigger condition detection
- Integration tests for full stop-loss flow
- Test trailing stop updates as price moves
- Test concurrent position monitoring
- Test partial fills and error handling
- Load test monitoring at scale (100+ positions)

## Configuration
Add settings to `src/polytrader/core/config.py`:
```python
# Risk management
risk_monitoring_interval_seconds: int = 60
stop_loss_default_pct: float = 0.10  # 10% loss
take_profit_default_pct: float = 0.20  # 20% gain
max_slippage_on_exit: float = 0.02  # 2% max slippage
enable_portfolio_stops: bool = True
portfolio_max_drawdown_pct: float = 0.15  # 15% total
```

## Success Metrics
- Risk controls execute within 60 seconds of trigger
- 99%+ execution success rate
- Support 1000+ concurrent monitored positions
- Zero missed triggers (comprehensive logging)

## Priority
**P0 - Critical** - This is the single most impactful feature we can build based on competitive analysis.

## Risks & Mitigations
- **Risk**: Missed triggers due to monitoring lag → **Mitigation**: Redundant monitoring, alerting on delays
- **Risk**: Execution failures during volatile markets → **Mitigation**: Retry logic, fallback to market orders
- **Risk**: User confusion about trigger logic → **Mitigation**: Clear documentation, trigger simulation
