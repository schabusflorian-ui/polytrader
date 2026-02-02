# TODO Tracking Document

Generated: 2026-02-02

This document tracks all TODO/FIXME items in the codebase, categorized by priority and module.

## Summary

| Priority | Count | Status |
|----------|-------|--------|
| Critical | 3 | Needs attention |
| High | 8 | Should address soon |
| Medium | 20 | Can defer |
| Low | 12 | Nice to have |

---

## Critical Priority (Affects Trading)

### Risk Attribution - Missing P&L Tracking
- **File:** `src/polytrader/risk/polymarket/risk_attribution.py`
- **Lines:** 289, 351
- **Issue:** Realized P&L tracking not implemented
- **Impact:** Risk attribution may be inaccurate
- **Action:** Implement proper realized P&L calculation from trades

### Whale Following - Missing Market Data
- **File:** `src/polytrader/signals/polymarket/strategies/whale_following_enhanced.py`
- **Lines:** 411, 420, 440-451
- **Issue:** Current exposure, market correlation, volatility, and time-to-resolution not calculated
- **Impact:** Position sizing may be incorrect
- **Action:** Integrate with market data and position tracking systems

### Leaderboard Verifier - P&L Verification
- **File:** `src/polytrader/analytics/factors/leaderboard_verifier.py`
- **Lines:** 186-187
- **Issue:** Verified P&L calculation placeholder
- **Impact:** Leaderboard may show unverified data
- **Action:** Implement P&L calculation from resolved trades

---

## High Priority (Data Quality)

### Portfolio Variance Calculation
- **File:** `src/polytrader/portfolio/hrp_trade_planner.py`
- **Lines:** 184, 267
- **Issue:** Portfolio variance not calculated
- **Impact:** HRP allocation may not account for actual portfolio risk
- **Action:** Calculate variance from position returns

### Price History Integration
- **File:** `src/polytrader/portfolio/hrp_trade_planner.py`
- **Line:** 380
- **Issue:** Price history not loaded from database
- **Impact:** Kelly sizing may use stale data
- **Action:** Integrate with OHLCV repository

### Signal Store Integration
- **File:** `src/polytrader/execution/polymarket/resolution_monitor.py`
- **Line:** 307
- **Issue:** Original signal not fetched for resolution tracking
- **Impact:** Cannot validate signal quality post-resolution
- **Action:** Implement signal lookup by trade

### IC Computation Implementation
- **File:** `src/polytrader/orchestration/ic_computation_service.py`
- **Line:** 253
- **Issue:** IC computation not implemented
- **Impact:** Information coefficient tracking not working
- **Action:** Implement based on signal storage schema

### Strategy Performance Time-Windowed Analysis
- **File:** `src/polytrader/signals/polymarket/strategy_performance.py`
- **Line:** 328
- **Issue:** Time-windowed performance analysis not implemented
- **Impact:** Performance decay not detected
- **Action:** Implement rolling window performance metrics

---

## Medium Priority (Feature Completion)

### Backtest Kelly Optimizer
- **File:** `src/polytrader/backtest/kelly_optimizer.py`
- **Lines:** 595, 717, 738, 747-748, 793, 809, 812
- **Issues:**
  - Historical win rate not loaded from StrategyPerformanceTracker
  - Regime multiplier not applied during backtest
  - Placeholder values for avg_return, regime detection accuracy
  - Correlation optimization threshold hardcoded
- **Action:** Complete backtest optimization features

### Agent 01 Data Adapter
- **File:** `src/polytrader/agents/agent_01/data_adapter.py`
- **Line:** 69
- **Issue:** Markets with OHLCV not implemented
- **Action:** Implement if OHLCV filtering is needed

### Trading Loop IC Scheduler
- **File:** `src/polytrader/orchestration/trading_loop.py`
- **Line:** 355
- **Issue:** IC computation not scheduled
- **Action:** Add to daily scheduler

### Resolution Handler
- **File:** `src/polytrader/analytics/factors/__init__.py`
- **Lines:** 61, 106
- **Issue:** ResolutionHandler needs FactorOutcomeValidator
- **Action:** Implement FactorOutcomeValidator first

### Whale Following - Market Metadata
- **File:** `src/polytrader/signals/polymarket/strategies/whale_following_enhanced.py`
- **Line:** 336
- **Issue:** Market category not retrieved from metadata
- **Action:** Add market metadata lookup

### Signal Registry Validation Period
- **File:** `src/polytrader/signals/polymarket/signal_registry.py`
- **Line:** 257
- **Issue:** Dynamic weights disabled during validation period
- **Action:** Enable after 30-day validation completes

---

## Low Priority (API/UI Features)

### API Routes - Missing Implementations
- **File:** `src/polytrader/api/main.py`
- **Lines:** 14, 31, 192, 199
- **Issues:**
  - backtest router requires BacktestResultModel
  - risk_controls router requires RiskControlRepository
- **Action:** Complete model and repository implementations

### Risk Controls Repository
- **File:** `src/polytrader/api/routes/risk_controls.py`
- **Line:** 20
- **Issue:** RiskControlRepository needs proper split
- **Action:** Refactor repository

### Backtest Model
- **File:** `src/polytrader/api/routes/backtest.py`
- **Line:** 18
- **Issue:** BacktestResultModel not created
- **Action:** Create model (migration 036 exists)

### Cross-Platform Arbitrage
- **File:** `src/polytrader/signals/polymarket/strategies/cross_platform_arbitrage_strategy.py`
- **Line:** 153
- **Issue:** Requires external data integration
- **Action:** Implement when cross-platform data available

### Correlation Arbitrage
- **File:** `src/polytrader/signals/polymarket/strategies/correlation_arbitrage_strategy.py`
- **Line:** 143
- **Issue:** Requires cross-market analysis
- **Action:** Implement when correlation data available

---

## Data Dependency (Waiting on External Data)

### Dispute Data (Polymarket API)
- **Files:**
  - `src/polytrader/analytics/factors/success_tracker.py` (line 397)
  - `src/polytrader/analytics/factors/quality_tracker.py` (lines 131, 364)
- **Issue:** No API support for dispute data
- **Status:** Blocked on Polymarket API
- **Action:** Implement when dispute data becomes available

### Sentiment History
- **File:** `src/polytrader/analytics/factors/sentiment_features.py`
- **Line:** 399
- **Issue:** Trade history needed for sentiment features
- **Action:** Implement when sufficient trade history collected

### Wash Trading Detection
- **File:** `src/polytrader/analytics/factors/quality_tracker.py`
- **Line:** 196
- **Issue:** Needs sophisticated analysis
- **Status:** Research required
- **Action:** Design detection algorithm

---

## Maintenance Notes

### How to Update This Document

1. Run grep to find new TODOs:
   ```bash
   grep -rn "TODO\|FIXME" src/polytrader --include="*.py"
   ```

2. Categorize by impact on trading, data quality, or features

3. Update status when addressed

### Completion Criteria

- **Critical:** Must be addressed before live trading
- **High:** Should be addressed before scaling up
- **Medium:** Can be deferred based on priorities
- **Low:** Nice to have, implement when convenient
