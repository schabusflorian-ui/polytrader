# Polytrader Railway Deployment — Implementation Plan

## Status: Issues Already Fixed (Commit 28f1f44)

| # | Fix | Files |
|---|-----|-------|
| 1 | Procfile runs migrations after bootstrap for all services | `Procfile` |
| 2 | Orderbook ingestion: extract ORM id before session closes | `orderbook_ingestion.py` |
| 3 | whale_position_monitor: whale_address → trader_address + per-row schema | `whale_position_monitor.py` |
| 4 | Intelligence collector: whale_address → trader_address | `collector.py` |
| 5 | Migration 045: add `api_last_updated` to trader_profiles + fix orderbook columns | `migrations/045_*` |
| 6 | Bootstrap: fix orderbook_snapshots column names to match ORM | `bootstrap-database.py` |

---

## Phase 1 — Unblock Data Collection (P0)

These must be fixed for OHLCV bars + orderbook snapshots to flow into the database.

### 1.1 Fix trading_loop.py missing imports
**Problem:** `create_resolution_service()` and `create_lifecycle_manager()` are called at line 294-295
but never imported. Will raise `NameError` at runtime. Wrapped in try/except so it won't crash the loop,
but resolution path service silently fails to initialize.

**File:** `src/polytrader/orchestration/trading_loop.py`
**Fix:** Add import:
```python
from polytrader.analytics.regime.integration import (
    ResolutionPathService,
    PositionLifecycleManager,
    create_resolution_service,
    create_lifecycle_manager,
)
```
**Effort:** 5 min

### 1.2 Fix value_hunter strategy registration
**Problem:** `value_hunter_registration_failed error=cannot import name 'EnhancedEdgeCalcu...'`
The import chain is correct in code. The actual class `EnhancedEdgeCalculator` exists at
`risk/polymarket/enhanced_edge_calculator.py:36`. This is likely a **runtime dependency issue**
during Docker build — a transitive import fails when the module is loaded.

**File:** `signals/polymarket/strategies/auto_register.py` (lines 403-408)
**Fix:**
- Add better error logging to show the full traceback (not just `str(e)`)
- Test the import chain locally: `python -c "from polytrader.signals.polymarket.strategies.register_value_hunter_strategies import register_value_hunter_strategies"`
- If a transitive dependency fails (e.g., scipy, numpy version issue), fix the dependency
**Effort:** 30 min investigation + fix

### 1.3 WebSocket reconnection task leak
**Problem:** `_reconnect()` in `websocket_client.py:536` creates `asyncio.create_task(self.listen())`
without storing the task reference. On repeated reconnections (~every 2 min per logs), orphaned
`listen()` tasks accumulate, causing duplicate message processing and resource leak.

**File:** `src/polytrader/data/polymarket/websocket_client.py`
**Fix:** Store task reference, cancel previous task before creating new one:
```python
if hasattr(self, '_listen_task') and self._listen_task and not self._listen_task.done():
    self._listen_task.cancel()
self._listen_task = asyncio.create_task(self.listen())
```
**Effort:** 15 min

### 1.4 Bootstrap ohlcv_bars: add CHECK constraints + fix UNIQUE
**Problem:** Bootstrap creates `ohlcv_bars` without the CHECK constraints and indexes defined
in the ORM model. The UNIQUE constraint is `(outcome_id, timestamp, timeframe)` but should
include `market_id` for Polymarket data. Missing constraints: `check_identifier`,
`check_ohlcv_positive_prices`, `check_ohlcv_consistency`, `check_ohlcv_volume`.

**File:** `deployment/railway/bootstrap-database.py`
**Fix:** Add constraints to the CREATE TABLE statement matching the ORM model.
Add a migration to add missing constraints to existing tables.
**Effort:** 30 min

---

## Phase 2 — Unblock Paper Trading (P1)

With data flowing, these are needed for the trading loop to generate signals and execute paper trades.

### 2.1 Wire IC computation to daily scheduler
**Problem:** IC computation service is initialized but never scheduled. Log says
`scheduled="TODO: Add to daily scheduler"` (trading_loop.py:458).
IC measures signal quality; without it, strategy weighting is blind.

**File:** `src/polytrader/orchestration/trading_loop.py`
**Fix:** Add IC computation to the scheduler in `_setup_scheduled_tasks()`:
```python
self.scheduler.add_periodic_task(
    task_id="ic_computation_daily",
    func=self._compute_ic_task,
    interval_seconds=86400,
)
```
**Effort:** 30 min

### 2.2 Implement realized P&L in risk attribution
**Problem:** `risk/polymarket/risk_attribution.py` — realized P&L not computed.
Without this, the portfolio view shows incomplete P&L and attribution is unreliable.

**File:** `src/polytrader/risk/polymarket/risk_attribution.py`
**Fix:** Implement realized P&L calculation from closed positions/trades table.
**Effort:** 2-3 hours

### 2.3 Signal store integration for resolution monitor
**Problem:** When a market resolves, the original signal isn't fetched for validation.
Can't measure signal quality or build a feedback loop.

**File:** `src/polytrader/execution/polymarket/resolution_monitor.py`
**Fix:** After resolution, look up the original signal from signal_repository and
record the outcome vs prediction.
**Effort:** 1-2 hours

### 2.4 OHLCV gap-fill for illiquid markets
**Problem:** No bars generated during quiet intervals → strategies see gaps.
Illiquid markets (common on Polymarket) can have 30+ min with no trades.

**File:** `scripts/core/start/start_unified_collection.py` (save_bars function)
**Fix:** When buffer is empty for a market at save time, create a snapshot bar
with last known close price and volume=0. Document that these are synthetic.
**Effort:** 1-2 hours

### 2.5 OHLCV bar timestamp alignment
**Problem:** Bar timestamps use first-tick time, not interval start. This makes
backtesting inconsistent — a bar at 14:03:17 instead of 14:00:00.

**File:** `scripts/core/start/start_unified_collection.py` (save_bars function)
**Fix:** Round bar timestamp down to interval boundary:
```python
bar_start = timestamps[0].replace(second=0, microsecond=0)
bar_start = bar_start - timedelta(minutes=bar_start.minute % 5)
```
**Effort:** 30 min

---

## Phase 3 — Trading Quality & Correctness (P2)

These improve trading decisions and risk management accuracy.

### 3.1 Portfolio variance in HRP trade planner
**Problem:** `hrp_trade_planner.py` — variance not calculated, HRP may not reflect actual risk.
Price history not loaded from DB; Kelly sizing may use stale data.

**Files:** `src/polytrader/signals/polymarket/hrp_trade_planner.py`
**Fix:** Load recent OHLCV bars for position markets, compute return covariance matrix,
feed into HRP allocation.
**Effort:** 3-4 hours

### 3.2 Strategy performance time-windowed decay
**Problem:** `strategy_performance.py` — time-windowed performance not implemented.
Strategies that worked 2 weeks ago but are now failing continue to get full weight.

**File:** `src/polytrader/signals/polymarket/strategy_performance.py`
**Fix:** Implement exponential decay weighting for recent vs older trade outcomes.
**Effort:** 2-3 hours

### 3.3 Whale following — missing market data
**Problem:** `whale_following_enhanced.py` — current exposure, correlation, volatility,
time-to-resolution not calculated; position sizing may be wrong.

**File:** `src/polytrader/signals/polymarket/strategies/whale_following_enhanced.py`
**Fix:** Wire in OHLCV data for volatility, orderbook data for exposure, market
end_date for time-to-resolution.
**Effort:** 3-4 hours

### 3.4 Leaderboard verifier — P&L placeholder
**Problem:** Verified P&L is a placeholder; leaderboard may show unverified data,
affecting whale/trader tier calculations.

**File:** `src/polytrader/analytics/factors/leaderboard_verifier.py`
**Fix:** Implement actual P&L verification from trade history.
**Effort:** 2-3 hours

### 3.5 Kelly optimizer TODOs
**Problem:** Multiple placeholders:
- Historical win rate hardcoded to 0.5 (line 596)
- Regime multiplier not applied during backtest (line 717)
- Correlation threshold hardcoded (line 812)

**File:** `src/polytrader/backtest/kelly_optimizer.py`
**Fix:** Wire in StrategyPerformanceTracker for win rate, RegimeDetector for multiplier.
**Effort:** 3-4 hours

---

## Phase 4 — API & Observability (P3)

### 4.1 Enable backtest router
**Problem:** Commented out in `api/main.py`: `# TODO: Requires BacktestResultModel`
**Fix:** Define BacktestResultModel, uncomment router.
**Effort:** 1-2 hours

### 4.2 Enable risk controls router
**Problem:** Commented out: `# TODO: Requires RiskControlRepository implementation`
**Fix:** Implement RiskControlRepository, uncomment router.
**Effort:** 2-3 hours

### 4.3 Wire observability metrics
**Problem:** `observability_metrics_unavailable` — OpenTelemetry exporters not configured.
**Fix:** Configure OTLP exporter env vars for Railway, or disable gracefully.
**Effort:** 1 hour

### 4.4 Align bootstrap vs migration schemas
**Problem:** Bootstrap and migration 017+ can produce different schemas for
trader_profiles (trade_count vs total_trades) and other tables.
**Fix:** Audit all bootstrap CREATE TABLE statements against their corresponding
migration files and ORM models. Ensure bootstrap matches migration 001 + ORM.
**Effort:** 2-3 hours

---

## Phase 5 — Backtest & Advanced (P3+)

### 5.1 Trading loop audit items
**Problem:** `.cursor/audit/003_trading_loop_findings.md` has P0-P3 items:
- async/sync DB session mixing
- double session in OHLCV health check
- hardcoded values that should be configurable
- circuit breaker for consecutive errors
- type annotations and null checks

**Fix:** Work through audit findings one by one.
**Effort:** 4-6 hours total

### 5.2 OHLCV upsert pattern
**Problem:** Real-time bar writes don't use upsert; backfill does. Can cause
duplicate key violations when both run or on restart.

**File:** `scripts/core/start/start_unified_collection.py`, `data/storage/repositories/ohlcv_repository.py`
**Fix:** Use INSERT ... ON CONFLICT UPDATE for all bar writes.
**Effort:** 1-2 hours

---

## Recommended Execution Order

```
Week 1: Phase 1 (P0) — Unblock data collection
  Day 1: 1.1 (imports) + 1.2 (value_hunter) + 1.3 (WebSocket)
  Day 2: 1.4 (bootstrap constraints) + verify data flowing

Week 2: Phase 2 (P1) — Unblock paper trading
  Day 1: 2.1 (IC scheduler) + 2.5 (timestamp alignment)
  Day 2: 2.4 (gap-fill) + 2.3 (signal store)
  Day 3: 2.2 (realized P&L)

Week 3-4: Phase 3 (P2) — Trading quality
  3.1 through 3.5 in order of impact

Ongoing: Phase 4-5 (P3) — Polish
  As bandwidth allows
```

## Dependencies Between Phases

```
Phase 1 ──→ Phase 2 ──→ Phase 3
  │                        │
  │ data must flow         │ quality improvements
  │ before trading         │ need trading data
  │                        │
  └──→ Phase 4 (independent, can parallel)
```
