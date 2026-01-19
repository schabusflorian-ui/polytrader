# Next Steps for Kelly Engine Integration

## ✅ Completed
- All 11 expert panel suggestions implemented
- All components created and wired up
- Config fields added
- No linter errors

## 🔴 High Priority - Critical Integration

### 1. Bet Settlement Integration
**Status**: Not integrated  
**Location**: `src/polytrader/execution/polymarket/resolution_monitor.py`

**Action Required**:
- Add optional `kelly_engine` parameter to `ResolutionMonitor.__init__()`
- Call `kelly_engine.update_bet_settlement()` in `_settle_positions()` method
- Pass closing price, profitability, and final return to Kelly engine
- This enables CLV tracking, correlation updates, and regime detection

**Code Location**: Line 90-137 in `resolution_monitor.py`

### 2. Signal-to-Order Pipeline Integration
**Status**: Partially integrated  
**Location**: `src/polytrader/signals/polymarket/signal_to_order.py`

**Action Required**:
- Verify `bet_sizing_engine` is being called directly (not just through integrated evaluator)
- Ensure orderbook data flows from request to Kelly engine
- Add orderbook snapshot to `BetSizingRequest` if not already present
- Verify `OrderbookAwareSizer` recommendations are used

**Code Location**: Line 99-178 in `signal_to_order.py`

### 3. Orderbook Data Flow
**Status**: Needs verification  
**Location**: Multiple files

**Action Required**:
- Ensure `OrderbookSnapshot` is passed in `BetSizingRequest`
- Verify `LiquidityAnalyzer` receives orderbook data
- Test that `OrderbookAwareSizer` gets orderbook for optimal entry calculation

## 🟡 Medium Priority - Testing & Validation

### 4. Run Existing Tests
**Status**: Not run  
**Location**: `tests/unit/test_kelly_*.py`, `tests/integration/test_kelly_*.py`

**Action Required**:
```bash
# Run all Kelly tests
pytest tests/unit/test_kelly_*.py -v
pytest tests/integration/test_kelly_*.py -v

# Run specific component tests
pytest tests/unit/test_kelly_engine.py -v
pytest tests/integration/test_kelly_engine.py -v
```

**Expected**: All tests should pass. Fix any failures.

### 5. Integration Test for Full Flow
**Status**: Needs creation  
**Location**: `tests/integration/test_kelly_full_flow.py` (new file)

**Action Required**:
- Create test that exercises: Signal → Kelly Sizing → Order → Execution → Settlement
- Verify metrics are recorded
- Verify CLV tracking updates
- Verify correlation matrix updates
- Verify regime detection works

### 6. Backtest Integration Verification
**Status**: Partially integrated  
**Location**: `src/polytrader/backtest/engine.py`

**Action Required**:
- Verify Kelly engine is properly initialized in backtests
- Test that Kelly sizing works in historical simulation
- Compare Kelly vs fixed sizing performance
- Verify metrics export works in backtests

## 🟢 Low Priority - Enhancement & Monitoring

### 7. Metrics Export & Monitoring
**Status**: Implemented but not exposed  
**Location**: `src/polytrader/risk/polymarket/kelly/kelly_metrics.py`

**Action Required**:
- Add API endpoint to export metrics (Prometheus/JSON)
- Create monitoring dashboard queries
- Set up alerts for high tail risk, low CLV, etc.
- Add metrics to main application metrics endpoint

### 8. Configuration Management
**Status**: Basic config exists  
**Location**: `src/polytrader/risk/polymarket/kelly/config.py`

**Action Required**:
- Add config to main `Settings` class (if not already done)
- Add environment variable support for all Kelly parameters
- Create config validation on startup
- Document all config parameters

### 9. Documentation
**Status**: Needs update  
**Location**: `docs/KELLY_BET_SIZING.md` (if exists)

**Action Required**:
- Document all new components
- Add usage examples
- Document configuration options
- Add troubleshooting guide
- Document metrics and observability

### 10. Performance Optimization
**Status**: Not optimized  
**Location**: `src/polytrader/risk/polymarket/kelly/engine.py`

**Action Required**:
- Profile Kelly engine performance
- Optimize correlation matrix calculations
- Cache expensive computations
- Add performance metrics

## 📋 Recommended Order of Execution

1. **Start with #1 (Bet Settlement)** - Critical for learning loop
2. **Then #2 (Signal-to-Order)** - Ensures proper data flow
3. **Then #4 (Run Tests)** - Verify everything works
4. **Then #5 (Integration Test)** - End-to-end validation
5. **Then #7 (Metrics Export)** - Observability
6. **Finally #8-10** - Polish and optimization

## 🔍 Quick Verification Checklist

Before moving to production:
- [ ] Bet settlements update Kelly engine
- [ ] Orderbook data flows to Kelly engine
- [ ] All unit tests pass
- [ ] Integration tests pass
- [ ] Metrics are being recorded
- [ ] CLV tracking works
- [ ] Correlation updates work
- [ ] Regime detection works
- [ ] Backtests work with Kelly
- [ ] Configuration is documented

## 🚀 Getting Started

To start with bet settlement integration:

1. Open `src/polytrader/execution/polymarket/resolution_monitor.py`
2. Add `kelly_engine` parameter to `__init__`
3. In `_settle_positions()`, after calculating P&L:
   ```python
   if self.kelly_engine:
       bet_id = f"{market_id}_{outcome_id}"
       closing_price = Decimal("1.0") if outcome.is_winning else Decimal("0.0")
       was_profitable = outcome.is_winning and position.entry_price < closing_price
       final_return = float((closing_price - position.entry_price) / position.entry_price)
       self.kelly_engine.update_bet_settlement(
           bet_id=bet_id,
           closing_price=closing_price,
           was_profitable=was_profitable,
           final_return=final_return,
       )
   ```

4. Update `TradePlanner` to pass Kelly engine to ResolutionMonitor
