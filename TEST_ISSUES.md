# Test Issues Log

This document tracks issues found during testing of the Polytrader system.

## Test Run: 2026-01-16

### Critical Issues Found

#### ❌ Import Errors
1. **Missing Function**: `plot_rolling_metrics` not implemented in `backtest/reporting.py`
   - **Status**: FIXED - Commented out missing imports
   - **Location**: `src/polytrader/backtest/__init__.py`

2. **Syntax Error**: Unmatched parenthesis in `regime.py` line 210
   - **Status**: FIXED - Removed extra closing parenthesis
   - **Location**: `src/polytrader/backtest/regime.py`

3. **Indentation Error**: Unexpected indent in `kelly/engine.py` line 378
   - **Status**: FIXED - Corrected indentation
   - **Location**: `src/polytrader/risk/polymarket/kelly/engine.py`

5. **Circular Import**: Circular dependency between `probability_calibrator` and `integrated_strategy_evaluator`
   - **Status**: FIXED - Used lazy imports in `integrated_strategy_evaluator`
   - **Location**: 
     - `src/polytrader/risk/polymarket/probability_calibrator.py`
     - `src/polytrader/signals/polymarket/integrated_strategy_evaluator.py`

6. **Missing Import**: `dataclass` not imported in `constraint_enforcer.py`
   - **Status**: FIXED - Added import
   - **Location**: `src/polytrader/risk/polymarket/kelly/constraint_enforcer.py`

7. **Gamma API Price Parsing**: Error parsing outcome prices (string conversion issue)
   - **Status**: FIXED - Added robust parsing for JSON strings and lists
   - **Location**: `src/polytrader/data/polymarket/gamma_client.py`

8. **Historical Data Script**: Script expects Outcome object but gets dict
   - **Status**: FIXED - Updated to handle dict outcomes
   - **Location**: `scripts/fetch_historical_data.py`

9. **CLOB API Price History**: Requires `market` parameter (not just `tokenId`)
   - **Status**: PENDING - Need to add market parameter to `get_price_history`
   - **Location**: `src/polytrader/data/polymarket/clob_client.py`

10. **Missing Import in Test Script**: `MarketRepository` not imported
    - **Status**: PENDING - Need to add import
    - **Location**: `scripts/test_production.py` line 1015

11. **TradePlanner Attribute Error**: Missing `performance_tracker` attribute
    - **Status**: PENDING - Need to check TradePlanner implementation
    - **Location**: `src/polytrader/signals/polymarket/trade_planner.py`

4. **Indentation Error**: Missing indentation in `optimization.py` line 199
   - **Status**: FIXED - Corrected indentation in for loop
   - **Location**: `src/polytrader/backtest/optimization.py`

### Phase 1: API Connectivity

### Phase 1: API Connectivity

#### ✅ Gamma API Connection
- **Status**: PASS
- **Details**: Successfully retrieved markets from Gamma API

#### ❌ CLOB API Connection
- **Status**: FAIL
- **Issue**: All tested markets return "Invalid token id"
- **Details**: 
  - Tested 19 markets
  - 0 markets with valid orderbooks
  - 19 markets with invalid tokens
- **Root Cause**: Likely geo-restriction (Germany) or markets are inactive/resolved
- **Workaround**: Use paper trading mode (implemented)

#### ✅ Data API Connection
- **Status**: PASS
- **Details**: Successfully retrieved positions (0 positions returned, expected)

#### ✅ WebSocket Connection
- **Status**: PASS
- **Details**: 
  - Successfully connected
  - Made 10 subscriptions
  - 0 messages received (expected if markets aren't actively trading)

### Phase 2: Data Ingestion

#### ❌ Market Discovery
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Details**: Database server not running
- **Action Required**: Start PostgreSQL server

#### ❌ Orderbook Ingestion
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Action Required**: Start PostgreSQL server

#### ❌ Bulk Orderbook Ingestion
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Action Required**: Start PostgreSQL server

#### ❌ Real-time Ingestion
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Action Required**: Start PostgreSQL server

### Phase 3: Signal Generation

#### ❌ Market Filtering
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Action Required**: Start PostgreSQL server

#### ❌ Trend Signal Generation
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Action Required**: Start PostgreSQL server

#### ❌ Momentum Signal Generation
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Action Required**: Start PostgreSQL server

#### ❌ Arbitrage Detection
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Action Required**: Start PostgreSQL server

### Phase 4: Risk Management

#### ❌ Exposure Calculation
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Action Required**: Start PostgreSQL server

#### ❌ Position Sizing
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Action Required**: Start PostgreSQL server

#### ❌ Risk Validation
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Action Required**: Start PostgreSQL server

### Phase 5: Trade Execution

#### ❌ Trade Planning Workflow
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Action Required**: Start PostgreSQL server

#### ✅ Order State Machine
- **Status**: PASS
- **Details**: State transitions validated correctly

#### ❌ Paper Trading Execution
- **Status**: FAIL
- **Issue**: `NameError: name 'MarketRepository' is not defined`
- **Location**: `scripts/test_production.py`
- **Action Required**: Fix import in test script

### Phase 6: Resolution Monitoring

#### ❌ Market Resolution Detection
- **Status**: FAIL
- **Issue**: PostgreSQL connection refused
- **Action Required**: Start PostgreSQL server

#### ✅ Position Settlement
- **Status**: PASS
- **Details**: Settlement logic verified

---

## Summary

### Tests Passed: 5/20 (25%)
- Gamma API Connection
- Data API Connection
- WebSocket Connection
- Order State Machine
- Position Settlement

### Tests Failed: 15/20 (75%)
- **Database Issues**: 13 tests failed due to PostgreSQL not running
- **CLOB API Issues**: 1 test failed due to geo-restrictions/invalid tokens
- **Code Issues**: 1 test failed due to missing import

---

## Action Items

### High Priority
1. **Start PostgreSQL Server**: Required for most tests
2. **Fix Missing Import**: Fix `MarketRepository` import in test script
3. **Document Paper Trading**: Verify paper trading works correctly

### Medium Priority
1. **CLOB API Geo-Restrictions**: Document workaround (paper trading)
2. **Historical Data Fetching**: Test the new historical data script
3. **WebSocket Message Handling**: Verify message processing when markets are active

### Low Priority
1. **Test Coverage**: Increase test coverage for paper trading
2. **Error Handling**: Improve error messages for geo-restrictions
3. **Documentation**: Update docs with paper trading instructions

---

## Next Steps

1. Start PostgreSQL server
2. Fix missing import in test script
3. Re-run tests
4. Test paper trading functionality
5. Test historical data fetching
6. Document all findings
