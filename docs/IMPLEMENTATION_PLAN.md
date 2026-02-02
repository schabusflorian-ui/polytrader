# Implementation Plan: Addressing Outstanding TODOs

Generated: 2026-02-02

## Executive Summary

After thorough investigation, **8 real gaps** were identified that need implementation, plus **3 test-only fixes**. The TODOs are not just placeholders—they represent missing functionality that affects trading accuracy and system validation.

**Total Estimated Effort:** 3-4 days

---

## Phase 1: Critical Fixes (Day 1)

These block core functionality and should be addressed first.

### 1.1 Signal Store Integration
**Priority:** CRITICAL | **Effort:** 2-3 hours

**Location:** `src/polytrader/execution/polymarket/resolution_monitor.py` line 307

**Problem:** Resolution monitor can't retrieve original signals for resolved trades, blocking IC analysis.

**Solution:**
```python
def _get_original_signal(
    self,
    market_id: str,
    outcome_id: str,
    trade_timestamp: datetime,
    tolerance_seconds: int = 3600
) -> Optional[Signal]:
    """Retrieve original signal for a trade."""
    with self.database.session() as session:
        signal_repo = SignalRepository(session)
        since = trade_timestamp - timedelta(seconds=tolerance_seconds)
        signals = signal_repo.get_recent(market_id=market_id, outcome_id=outcome_id, since=since, limit=10)
        # Find closest signal before trade
        for signal_model in signals:
            if signal_model.timestamp <= trade_timestamp:
                return self._convert_to_signal(signal_model)
    return None
```

**Files to modify:**
- `src/polytrader/execution/polymarket/resolution_monitor.py`

---

### 1.2 IC Computation Implementation
**Priority:** CRITICAL | **Effort:** 3-4 hours

**Location:** `src/polytrader/orchestration/ic_computation_service.py` line 253

**Problem:** `_get_signals_for_outcomes()` is a stub, so IC computation fails.

**Solution:**
```python
async def _get_signals_for_outcomes(self, outcomes: list) -> list[Signal]:
    """Get signals corresponding to outcomes."""
    signals = []
    with self.database.session() as session:
        signal_repo = SignalRepository(session)
        for outcome in outcomes:
            signals_for_market = signal_repo.get_recent(
                market_id=outcome.market_id,
                since=outcome.signal_timestamp - timedelta(hours=1),
                limit=100
            )
            # Match by timestamp proximity
            for sig in signals_for_market:
                if abs((sig.timestamp - outcome.signal_timestamp).total_seconds()) < 60:
                    signals.append(self._convert_signal_model(sig))
                    break
    return signals
```

**Files to modify:**
- `src/polytrader/orchestration/ic_computation_service.py`

---

### 1.3 Risk Attribution Realized P&L
**Priority:** HIGH | **Effort:** 4-5 hours

**Location:** `src/polytrader/risk/polymarket/risk_attribution.py` lines 289, 351

**Problem:** Realized P&L is set to 0 everywhere, making attribution reports incomplete.

**Solution:**
1. Track entry/exit price pairs from trades
2. Calculate: `realized_pnl = (exit_price - entry_price) * quantity - fees`
3. Aggregate by strategy and category

```python
def _calculate_realized_pnl(
    self,
    trades: list[Trade],
    positions: list[Position]
) -> Decimal:
    """Calculate realized P&L from closed positions."""
    realized_pnl = Decimal("0")
    
    # Group trades by position (market_id + outcome_id)
    for position in positions:
        if position.quantity == 0:  # Closed position
            position_trades = [t for t in trades 
                             if t.market_id == position.market_id 
                             and t.outcome_id == position.outcome_id]
            
            # Calculate from entry/exit
            entry_trades = [t for t in position_trades if t.side == OrderSide.BUY]
            exit_trades = [t for t in position_trades if t.side == OrderSide.SELL]
            
            avg_entry = sum(t.price * t.quantity for t in entry_trades) / sum(t.quantity for t in entry_trades)
            avg_exit = sum(t.price * t.quantity for t in exit_trades) / sum(t.quantity for t in exit_trades)
            
            realized_pnl += (avg_exit - avg_entry) * position.original_quantity
    
    return realized_pnl
```

**Files to modify:**
- `src/polytrader/risk/polymarket/risk_attribution.py`

---

## Phase 2: High Priority Fixes (Day 2)

These affect data quality and optimization accuracy.

### 2.1 Price History Integration
**Priority:** HIGH | **Effort:** 2-3 hours

**Location:** `src/polytrader/portfolio/hrp_trade_planner.py` line 380

**Problem:** Price history not loaded from database, affecting volatility estimation.

**Solution:**
```python
def _get_price_history(
    self,
    market_ids: list[str],
    lookback_days: int = 30
) -> dict[str, list[tuple[datetime, float]]]:
    """Get price history for markets."""
    price_history = {}
    with self.database.session() as session:
        bar_repo = OHLCVBarRepository(session)
        cutoff = datetime.utcnow() - timedelta(days=lookback_days)
        
        for market_id in market_ids:
            bars = bar_repo.get_recent(market_id=market_id, timeframe="1h", since=cutoff, limit=1000)
            price_history[market_id] = [(bar.timestamp, float(bar.close)) for bar in bars]
    
    return price_history
```

**Files to modify:**
- `src/polytrader/portfolio/hrp_trade_planner.py`

---

### 2.2 Portfolio Variance Calculation
**Priority:** MEDIUM-HIGH | **Effort:** 3-4 hours

**Location:** `src/polytrader/portfolio/hrp_trade_planner.py` lines 184, 267

**Problem:** Variance-based rebalancing disabled because variance isn't calculated.

**Solution:**
```python
def _calculate_portfolio_variance(
    self,
    positions: list[Position],
    price_history: dict[str, list[tuple[datetime, float]]]
) -> Optional[float]:
    """Calculate portfolio variance from position returns."""
    if not positions or not price_history:
        return None
    
    # Calculate weighted returns
    portfolio_weights = {}
    total_value = sum(abs(p.quantity * p.current_price) for p in positions)
    
    for p in positions:
        weight = abs(p.quantity * p.current_price) / total_value
        portfolio_weights[p.market_id] = weight
    
    # Calculate portfolio returns (simplified)
    returns = []
    for market_id, history in price_history.items():
        if market_id in portfolio_weights and len(history) > 1:
            prices = [h[1] for h in history]
            market_returns = [(prices[i] - prices[i-1]) / prices[i-1] 
                            for i in range(1, len(prices))]
            weighted_returns = [r * portfolio_weights[market_id] for r in market_returns]
            returns.extend(weighted_returns)
    
    if len(returns) < 10:
        return None
    
    return float(np.var(returns))
```

**Files to modify:**
- `src/polytrader/portfolio/hrp_trade_planner.py`

---

## Phase 3: Quick Wins (Day 2-3)

These integrate existing services with minimal new code.

### 3.1 Whale Following Strategy Integration
**Priority:** MEDIUM | **Effort:** 2-3 hours (total for all)

**Location:** `src/polytrader/signals/polymarket/strategies/whale_following_enhanced.py`

| TODO | Solution | Effort |
|------|----------|--------|
| `current_exposure` (line 411) | Use `RiskEnforcer._calculate_portfolio_exposure()` | 15 min |
| `market_correlation` (line 420) | Use `CorrelationEstimator.estimate_correlation_matrix()` | 30 min |
| `market_liquidity` (line 440) | Use `market.liquidity` directly | 5 min |
| `market_volatility` (line 442) | Use `VolatilityCalculator.calculate_volatility()` | 30 min |
| `time_to_resolution_days` (line 451) | Calculate from `market.end_date` | 5 min |

**Implementation:**
- Inject `RiskEnforcer` and `VolatilityCalculator` into strategy constructor
- Replace hardcoded values with service calls
- Add fallbacks for missing data

---

### 3.2 Time-Windowed Performance Analysis
**Priority:** LOW | **Effort:** 1-2 hours

**Location:** `src/polytrader/signals/polymarket/strategy_performance.py` line 328

**Solution:** Filter `_outcomes` by timestamp for recent vs baseline windows.

```python
def get_edge_decay_rate(self, strategy_name: str, recent_days: int = 30, baseline_days: int = 90) -> Optional[float]:
    now = datetime.utcnow()
    recent_cutoff = now - timedelta(days=recent_days)
    baseline_cutoff = now - timedelta(days=baseline_days)
    
    recent = [o for _, o, ts in self._outcomes if o.strategy_name == strategy_name and ts >= recent_cutoff]
    baseline = [o for _, o, ts in self._outcomes if o.strategy_name == strategy_name and baseline_cutoff <= ts < recent_cutoff]
    
    if len(recent) < 10 or len(baseline) < 10:
        return None
    
    recent_wr = sum(1 for o in recent if o.was_profitable) / len(recent)
    baseline_wr = sum(1 for o in baseline if o.was_profitable) / len(baseline)
    
    return baseline_wr - recent_wr  # Positive = degrading
```

---

### 3.3 Leaderboard P&L Verification
**Priority:** LOW | **Effort:** 2-3 hours

**Location:** `src/polytrader/analytics/factors/leaderboard_verifier.py` lines 186-187

**Solution:** Calculate verified P&L from resolved trades.

---

## Phase 4: Test Fixes (Day 3)

All test-only fixes, no production code changes.

### 4.1 Model Schema Mismatch
**Effort:** 30 minutes

**Problem:** Tests pass `created_at` to `PositionModel` but field doesn't exist.

**Files:**
- `tests/unit/test_position_sync.py`
- `tests/unit/test_position_price_update.py`

**Fix:** Remove `created_at=datetime.utcnow()` from all `PositionModel()` instantiations.

---

### 4.2 Async/Await Mock Issues
**Effort:** 2-3 hours

**Problem:** Tests mock `session.execute()` without proper async handling.

**Files:**
- `tests/unit/analytics/factors/test_crowding_detector.py`
- `tests/unit/analytics/factors/test_sentiment_divergence.py`
- `tests/unit/analytics/factors/test_smart_money_momentum.py`

**Fix pattern:**
```python
# Before (incorrect)
mock_session.execute.return_value = mock_result

# After (correct)
mock_session.execute = AsyncMock(return_value=mock_result)
mock_result.fetchall = AsyncMock(return_value=[...])
```

---

### 4.3 Database Connection (Test Infrastructure)
**Effort:** 1-2 hours

**Problem:** Tests try to connect to `polytrader_test` database role that doesn't exist.

**Files:**
- `tests/unit/test_account_service.py`
- Test fixtures in `tests/conftest.py`

**Options:**
1. Create `polytrader_test` role in PostgreSQL
2. Use SQLite in-memory for unit tests (recommended)
3. Mock database operations entirely

---

## Implementation Schedule

| Day | Phase | Tasks | Hours |
|-----|-------|-------|-------|
| 1 | Critical | Signal Store, IC Computation, Risk Attribution | 8-10 |
| 2 | High Priority | Price History, Portfolio Variance, Whale Following | 6-8 |
| 3 | Quick Wins + Tests | Time-Windowed, Leaderboard, Test Fixes | 6-8 |

**Total: ~20-26 hours (3 days)**

---

## Validation Checklist

After implementation, verify:

- [ ] IC computation runs without errors
- [ ] Resolution monitor retrieves original signals
- [ ] Risk attribution reports show non-zero realized P&L
- [ ] HRP optimization uses actual price history
- [ ] Portfolio variance triggers rebalancing when appropriate
- [ ] Whale following uses live exposure/volatility data
- [ ] Unit tests pass (target: >95% pass rate)
- [ ] No new deprecation warnings

---

## Risk Assessment

| Risk | Mitigation |
|------|------------|
| IC computation data may be sparse initially | Add minimum sample size checks |
| P&L calculation may have edge cases | Add comprehensive unit tests |
| Price history may be missing for some markets | Use fallback volatility estimates |
| Test database setup may vary by environment | Document setup requirements |

---

## Not Addressed (Intentionally Deferred)

1. **Analytics table consolidation** - Documented but requires migration planning
2. **Backtest Kelly optimizer TODOs** - Lower priority, feature enhancement
3. **Agent 01 data adapter** - Only needed if OHLCV filtering required
