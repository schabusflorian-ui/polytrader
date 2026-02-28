# Execution Flow

> Last updated: 2026-02-28
> Source: Traced from codebase, not aspirational documentation.

## End-to-End Order Flow

```
Signal (from strategy/agent)
  │
  ▼
ExecutionValidator.validate(signal, fair_value, orderbook)
  ├── Fetch orderbook from DB (max 90s staleness)
  ├── Check: spread < 10%, price in [0.03, 0.97], market quality > 0.3
  ├── Walk orderbook to estimate slippage
  └── Verify: gross_edge - (half_spread + fee + slippage) ≥ 0.25% min net edge
  │
  ▼ (ValidationResult.is_valid == True → create Order object)
  │
PolymarketExecutionService.execute_order(order, market, orderbook)
  │
  ├── 1. RISK VALIDATION
  │     ├── AccountService.get_account("default") → current equity
  │     ├── RiskBudgetManager.check_budget_available(strategy, order, market)
  │     ├── RiskEnforcer.validate_order(order, market, equity)
  │     │     └── Position limits, exposure limits, drawdown check
  │     └── RiskEnforcer.validate_order_async(check_squeeze, check_concentration)
  │           ├── Squeeze detection (blocks orders against active squeezes)
  │           └── Concentration check (blocks extremely concentrated markets)
  │     On ANY failure → RiskLimitExceededError (fail-closed)
  │
  ├── 2. ADAPTIVE EXECUTION (arbitrage strategies only)
  │     ├── UrgencyClassifier.classify_urgency() → HIGH/MEDIUM/LOW
  │     ├── AdaptiveArbitrageExecutor.create_execution_plan()
  │     │     ├── HIGH:  AGGRESSIVE — 70% immediate market, 30% timed limits, 30s window
  │     │     ├── MEDIUM: TWAP — 40% immediate, 60% timed limits, 90s window
  │     │     └── LOW:   PASSIVE — 100% limit orders at better-than-mid, 180s window
  │     └── For each slice → _execute_single_order() (recursive, with _adaptive_slice flag)
  │
  ├── 3. SMART ROUTING
  │     SmartOrderRouter.route_order(order, market, orderbook)
  │     ├── estimate_market_impact() — depth utilization, slippage, impact in bps
  │     ├── _select_execution_strategy() — IMMEDIATE / TWAP / VWAP
  │     └── _split_order() if utilization > 20% or impact > 50bps
  │
  ├── 4a. PAPER TRADING PATH (settings.paper_trading == True)
  │     PaperExecutionService.execute_order(order, market, orderbook)
  │     ├── Pre-checks: bankruptcy halt, equity threshold, cash sufficiency
  │     ├── Orderbook staleness warning (> 5 min)
  │     ├── Liquidity availability check
  │     ├── Simulator.simulate_fill() — applies slippage (10bps) + fees (2.5%)
  │     ├── Save order + trade + position to DB (single transaction)
  │     ├── Create risk controls (TIME_BASED_EXIT if recommend_exit_time)
  │     └── Update account cash atomically
  │
  ├── 4b. LIVE TRADING PATH (settings.paper_trading == False)
  │     ├── Idempotency key from original order params
  │     ├── CLOBClient.place_order() with:
  │     │     ├── Rate limiter: token bucket (15 req/s, burst 30)
  │     │     ├── Retry: tenacity (3 attempts, 1-10s exponential backoff)
  │     │     └── Circuit breaker: 10 failures → 60s open
  │     ├── On success: save order to DB, record with ExecutionQualityTracker
  │     └── On failure + fallback_to_paper_on_error: re-validate risk → paper fill
  │
  ├── 5. POST-TRADE TRACKING
  │     ├── SlippageTracker.record_trade() — actual vs expected fill price
  │     ├── ExecutionQualityTracker.record_order_update()
  │     └── PositionLifecycleManager (open/update/close tracking)
  │
  └── 6. TRADE RECORDING (record_trade method)
        Within single DB session:
        ├── TradeRepository.create(trade)
        ├── PositionRepository.get(..., for_update=True) — row-level lock
        ├── Position update (weighted avg entry, quantity change, or close)
        ├── AccountService.update_cash() — atomic with position update
        └── TradeLifecycleManager — agent learning feedback
```

## Component Responsibilities

### PolymarketExecutionService (`execution_service.py`, 1387 lines)
Central orchestrator. Coordinates risk validation, smart routing, adaptive execution for arbitrage,
live CLOB API calls, paper trading fallback, slippage tracking, idempotency, and position lifecycle.
All trade recording (position update + cash update) happens in a single DB transaction with row-level locking.

### AdaptiveArbitrageExecutor (`adaptive_execution.py`, 424 lines)
Generates execution plans for arbitrage strategies based on urgency classification. Slices large orders
into timed sequences: aggressive portion (immediate market orders) + passive portion (scheduled limit orders).
Only activated for strategies in `ARBITRAGE_STRATEGIES` set.

### SmartOrderRouter (`smart_router.py`, 486 lines)
Analyzes orderbook depth to estimate market impact and route orders optimally. Splits large orders
that would consume >20% of book depth or cause >50bps impact. Supports IMMEDIATE, TWAP, and VWAP
strategies (VWAP is currently a TWAP placeholder — noted in code).

### PaperExecutionService (`paper_execution.py`, 726 lines)
Simulates order execution using `Simulator` from the backtest module. Includes bankruptcy protection
(halts at 10% of initial capital), cash sufficiency validation, orderbook staleness checks, and CLV
(Closing Line Value) tracking for edge validation. Default slippage: 10bps, fee: 2.5%.

### SlippageTracker (`slippage_tracker.py`, 420 lines)
In-memory tracker (up to 10,000 measurements) recording actual vs expected fill prices.
Sign convention: **positive bps = worse than expected**, regardless of side.
BUY: `(actual - expected) / expected * 10000`, SELL: `-(actual - expected) / expected * 10000`.
Provides adaptive position sizing (reduces size when slippage exceeds target).

### ExecutionQualityTracker (`execution_quality.py`, 461 lines)
Tracks fill rate, time-to-fill, partial fill rate, and rejection counts. Groups metrics by market
and order size bucket (small <100, medium <1K, large <10K, xlarge 10K+). Global singleton.

### OrderReconciliationService (`order_reconciliation.py`, 472 lines)
Compares local DB order state with broker API state. Handles: status changes, fill quantity updates,
orphan order detection (exists on broker but not locally), and fill quantity anomalies (local > broker).
Orphan orders that are still OPEN are automatically cancelled to prevent mystery positions.

### ExecutionValidator (`execution_validator.py`, 902 lines)
Pre-order-creation gate. Validates signals against real orderbook conditions before an Order object
is created. Checks: orderbook availability/staleness, spread, extreme prices, market quality score
(weighted: 35% liquidity + 30% spread + 20% depth + 15% freshness), liquidity depth, slippage
estimate (walks the book), and minimum net edge (0.25% after costs).

## Key Configuration Knobs

| Parameter | Default | Location |
|-----------|---------|----------|
| `BacktestConfig.slippage_bps` | 20 | `backtest/engine.py` |
| `PaperExecutionService.slippage_bps` | 10 | `execution/polymarket/paper_execution.py` |
| `PaperExecutionService.fee_rate` | 2.5% | `execution/polymarket/paper_execution.py` |
| `SmartOrderRouter.min_split_size` | $1,000 | `execution/polymarket/smart_router.py` |
| `SmartOrderRouter.max_orderbook_utilization` | 20% | `execution/polymarket/smart_router.py` |
| `SmartOrderRouter.base_slippage_bps` | 10 + utilization*100 | `execution/polymarket/smart_router.py` |
| `CircuitBreaker.failure_threshold` | 10 | `core/circuit_breaker.py` |
| `CircuitBreaker.timeout_seconds` | 60 | `core/circuit_breaker.py` |
| `RetryConfig.max_attempts` | 3 | `core/retry.py` |
| `RetryConfig.min_wait` / `max_wait` | 1.0s / 10.0s | `core/retry.py` |
| `RateLimiter (CLOB)` | 15 req/s, burst 30 | `data/polymarket/clob_client.py` |
| `SlippageTracker.target_slippage_bps` | 20.0 | `execution/polymarket/slippage_tracker.py` |
| `SlippageTracker.max_history` | 10,000 | `execution/polymarket/slippage_tracker.py` |
| `MarketImpactTracker.decay_half_life` | 30 min | `backtest/simulator.py` |

## Partial Fill Lifecycle

```
PENDING → SUBMITTED → PARTIALLY_FILLED ──→ FILLED (complete)
                           │
                           ├──→ PARTIALLY_FILLED (more fills arrive)
                           ├──→ CANCELLED (user/system cancel)
                           └──→ REJECTED (broker rejection)
```

- `OrderReconciliationService` polls broker for fill quantity updates
- Fill quantity anomaly (local > broker) is logged as CRITICAL, not auto-corrected
- No automatic cancel-and-resubmit for residual quantities (adaptive executor handles slicing upstream)

## Paper vs Live Path Differences

| Aspect | Paper | Live |
|--------|-------|------|
| Fill simulation | `Simulator.simulate_fill()` with configurable slippage | Actual CLOB API fill |
| Slippage | Flat 10bps or orderbook-based | Real market slippage |
| Fees | 2.5% simulated | Actual exchange fees |
| Bankruptcy protection | Yes (10% threshold halt) | N/A (broker manages) |
| CLV tracking | Yes (records entry, awaits closing) | Yes |
| Idempotency | No (paper fills are local) | Yes (idempotency keys) |
| Risk controls | TIME_BASED_EXIT from metadata | Same |
| Reconciliation | Skipped | Every 5 minutes via `BrokerReconciliationService` |

## CLOB API Resilience Stack

```
Request
  │
  ▼
Rate Limiter (token bucket: 15 req/s, burst 30)
  │
  ▼
Circuit Breaker
  ├── CLOSED: pass through
  ├── OPEN: reject immediately (CircuitBreakerOpenError)
  └── HALF_OPEN: allow test request
  │
  ▼
Retry (tenacity: 3 attempts)
  ├── HTTP 429: 5-30s backoff (does NOT increment circuit breaker)
  └── Other errors: 1-10s exponential backoff with ±20% jitter
  │
  ▼
CLOB API Call
  └── Phantom order detection on timeout
```

## Background Services

- **PositionMonitoringService**: Async loop checking stop-loss, take-profit, trailing stop, and time-based exit controls against current prices.
- **BrokerReconciliationService**: Every 5 minutes, compares DB positions with broker. Triggers kill switch on ANY discrepancy >0.1%. Skipped in paper mode.
- **OrderReconciliationService**: Reconciles pending/submitted/partially-filled orders with broker state.
