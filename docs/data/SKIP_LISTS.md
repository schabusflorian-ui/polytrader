# Skip Lists & Intentional Workarounds Registry

This document is the **single source of truth** for all intentional skips, workarounds, and deferred processing in Polytrader. When debugging "why didn't X process?", check here first.

**Last updated**: 2024-02-23

---

## Quick Reference: Skip Log Events

Search Railway/local logs for these events to diagnose skipped items:

| Log Event | Component | Meaning |
|-----------|-----------|---------|
| `correlation_skipped_condition_id_markets` | CorrelationMonitor | Market has hex PK, not canonicalized |
| `heartbeat_skip_unresolved_market` | RealtimeIngestion | Wire condition_id not resolved to numeric |
| `orderbook_stream_skip_market_not_canonicalized` | OrderbookStreaming | Market has hex PK |
| `orderbook_stream_skip_market_not_found` | OrderbookStreaming | Market not in DB |
| `orderbook_stream_skip_outcome_not_found` | OrderbookStreaming | Outcome/token_id not in DB |
| `market_skipped_hex_id` | MarketFilter | Market ID is hex, not numeric |
| `execution_validation_rejected` | ExecutionValidator | Signal failed validation gate |
| `integrated_evaluator_skip` | IntegratedEvaluator | Market failed evaluation |
| `liquidity_check_skipped_backtest_mode` | RiskManager | Liquidity check skipped in backtest |

---

## 1. ID Resolution Skips

### 1.1 Correlation Monitor: Skip condition_id Markets

**Location**: [correlation_monitor.py:195-244](src/polytrader/risk/polymarket/kelly/correlation_monitor.py#L195-L244)

**What**: Skips markets where `market.id` starts with `0x` (hex condition_id as PK)

**Why**: Market model constructor rejects condition_id strings; correlation calculation would fail

**Log Event**: `correlation_skipped_condition_id_markets`

**When to Remove**: When all markets are canonicalized (run `scripts/canonicalize_hex_markets.py`)

**Config Override**: None - fix data instead

```python
if m.id and str(m.id).strip().lower().startswith("0x"):
    skipped_condition_id += 1
    continue
```

---

### 1.2 Realtime Ingestion: Skip Unresolved Heartbeats

**Location**: [realtime_ingestion.py:152-172](src/polytrader/data/ingestion/realtime_ingestion.py#L152-L172)

**What**: Skips heartbeat recording when wire market_id (condition_id) cannot be resolved to numeric DB id

**Why**: Subscription IDs are registered with numeric IDs; if wire ID doesn't resolve, heartbeat would create phantom subscription

**Log Event**: `heartbeat_skip_unresolved_market` (DEBUG), `heartbeat_skipped_unresolved_market` (INFO, throttled)

**When to Remove**: Never - this is correct defensive behavior

**Config Override**: None - run canonicalization to reduce skips

```python
if normalized_mid is None and market_id.startswith("0x"):
    self._heartbeat_skip_count += 1
    logger.debug("heartbeat_skip_unresolved_market", wire_id=market_id)
```

---

### 1.3 Orderbook Streaming: Skip Non-Canonicalized Markets

**Location**: [orderbook_streaming.py:481-486](src/polytrader/data/ingestion/orderbook_streaming.py#L481-L486)

**What**: Skips orderbook snapshot storage when market PK is still hex

**Why**: FK constraint requires numeric market_id; hex would cause constraint violation

**Log Events**:
- `orderbook_stream_skip_market_not_found`
- `orderbook_stream_skip_market_not_canonicalized`
- `orderbook_stream_skip_outcome_not_found`

**When to Remove**: Never - correct FK enforcement

**Config Override**: None

```python
if str(market.id).strip().lower().startswith("0x"):
    logger.info("orderbook_stream_skip_market_not_canonicalized", ...)
    return
```

---

### 1.4 Market Filter: Skip Hex ID Markets

**Location**: [market_filter.py:134-169](src/polytrader/signals/polymarket/market_filter.py#L134-L169)

**What**: Skips markets with hex IDs during signal generation

**Why**: Downstream components (signals, execution) expect numeric IDs

**Log Events**:
- `market_skipped_hex_id`
- `market_skipped_hex_id_canonical_still_hex`
- `market_skipped_hex_id_no_canonical_row`
- `market_skipped_id_not_numeric`

**When to Remove**: Never - defensive filtering

**Config Override**: None

---

### 1.5 Market Repository: Skip condition_id in Bulk Create

**Location**: [market_repository.py:1099-1113](src/polytrader/data/storage/repositories/market_repository.py#L1099-L1113)

**What**: Skips orderbook snapshots with condition_id as market_id during bulk insert

**Why**: Prevents FK violations at DB layer

**Log Event**: `orderbook_bulk_create_skip_condition_id`

**When to Remove**: Never - DB integrity protection

---

## 2. Execution Validation Skips (ExecutionValidator)

**Location**: [execution_validator.py:700-800](src/polytrader/execution/execution_validator.py#L700-L800)

### 2.1 Orderbook Stale

**What**: Rejects if orderbook snapshot age > `max_orderbook_age_seconds`

**Default**: 180 seconds (3 minutes)

**Log Event**: `orderbook_stale` (DEBUG)

**Config Override**: None currently - hardcoded in TradePlanner init

---

### 2.2 Spread Too Wide

**What**: Rejects if `spread_cost_pct > max_spread_pct`

**Default**: 10.0%

**Log Event**: `execution_validation_rejected` with `rejection_reason="spread_too_wide"`

**Config Override**:
```bash
EXECUTION_VALIDATOR_MAX_SPREAD_PCT=20.0  # Relax for paper trading
```

---

### 2.3 Price Too Low / Too High

**What**: Rejects if execution price outside `[min_execution_price, max_execution_price]`

**Default**: [0.03, 0.97]

**Log Event**: `execution_validation_rejected` with `rejection_reason="price_too_low"` or `"price_too_high"`

**Config Override**:
```bash
EXECUTION_VALIDATOR_MIN_EXECUTION_PRICE=0.02
EXECUTION_VALIDATOR_MAX_EXECUTION_PRICE=0.98
```

---

### 2.4 Market Quality Too Low

**What**: Rejects if `quality.overall_score < min_market_quality`

**Default**: 0.3

**Log Event**: `market_quality_too_low` (DEBUG)

**Config Override**: None currently

---

### 2.5 Insufficient Liquidity Depth

**What**: Rejects if `total_depth / order_size < min_liquidity_ratio`

**Default**: 1.0 (need 1x liquidity vs order)

**Log Event**: `insufficient_liquidity_depth` (DEBUG)

**Config Override**: None currently

---

### 2.6 Slippage Too High

**What**: Rejects if `slippage_pct > max_slippage_pct`

**Default**: 5.0%

**Log Event**: Logged within slippage check

**Config Override**: None currently

---

### 2.7 Insufficient Net Edge

**What**: Rejects if `net_edge_pct < min_net_edge_pct`

**Default**: 1.5%

**Log Event**: `insufficient_net_edge` (DEBUG)

**Config Override**:
```bash
EXECUTION_VALIDATOR_MIN_NET_EDGE_PCT=1.0
```

---

## 3. Entry Timing Skips (Agent 08)

**Location**: [trading_loop.py:222-246](src/polytrader/orchestration/trading_loop.py#L222-L246), [entry_timing_optimizer.py](src/polytrader/signals/polymarket/entry_timing_optimizer.py)

### 3.1 Paper Trading Disables Entry Timing

**What**: In paper mode, can completely disable entry timing optimizer

**Why**: Paper trading needs more signals to validate execution path

**Config Override**:
```bash
PAPER_DISABLE_ENTRY_TIMING_OPTIMIZER=true  # Disable WAIT/SKIP entirely for paper
```

---

### 3.2 Signal Deferred (WAIT)

**What**: Signals with strength in [0.7, 0.85) get WAIT instead of ENTER

**Why**: Agent 08 temporal optimization - wait for better entry

**Config Override**:
```bash
AGENT_08_STRONG_SIGNAL_EARLY_ENTER=0.7  # Lower threshold to reduce WAITs
```

---

### 3.3 Weak Signal Near Expiry (SKIP)

**What**: Signals with strength < 0.3 and near expiry get SKIP

**Default**: `weak_signal_threshold=0.3`, `near_expiry_hours=2.0`

**Config Override**:
```bash
AGENT_08_WEAK_SIGNAL_THRESHOLD=0.2
AGENT_08_NEAR_EXPIRY_HOURS=1.0
```

---

## 4. Risk Manager Skips

**Location**: [risk_manager.py](src/polytrader/risk/polymarket/risk_manager.py)

### 4.1 Liquidity Check Skipped in Backtest

**What**: Skips liquidity validation when `backtest_mode=True`

**Why**: Historical liquidity data is unreliable

**Log Event**: `liquidity_check_skipped_backtest_mode`, `liquidity_check_skipped_backtest`

**When to Remove**: Never - intentional backtest behavior

---

### 4.2 Position Size Check Skipped

**What**: Skips max position size check if `max_position_size` not configured

**Location**: Line 238

**Why**: Optional constraint

---

## 5. Signal Pipeline Skips

**Location**: [trade_planner.py:1152-1160](src/polytrader/signals/polymarket/trade_planner.py#L1152-L1160)

### 5.1 Skip Counters (Diagnostic)

The trade planner tracks these skip reasons:

| Counter | Meaning |
|---------|---------|
| `no_strategies_selected` | No strategies matched market |
| `no_strategies_match_preferences` | Strategies filtered by preferences |
| `no_signals_generated` | Strategies returned no signals |
| `signals_below_threshold` | Signal strength < `min_signal_strength` |
| `signals_rejected` | ExecutionValidator rejected |
| `signals_processed` | Successfully processed |

Access via `TradePlanner._last_plan_trades_skip_counters` for diagnostics.

---

### 5.2 Integrated Evaluator Skip

**Location**: [integrated_strategy_evaluator.py:449-476](src/polytrader/signals/polymarket/integrated_strategy_evaluator.py#L449-L476)

**What**: Returns SKIP for markets that fail integrated evaluation

**Log Event**: `integrated_evaluator_skip`

**Reasons**: Missing market data, below confidence threshold, failed edge calculation

---

## 6. Analytics Skips

### 6.1 Fresh Wallet Alerts: Skip Old/Invalid

**Location**: [fresh_wallet_signal_converter.py:220-232](src/polytrader/analytics/fresh_wallet_signal_converter.py#L220-L232)

**What**: Skips alerts that are too old or have missing/invalid market_id

---

### 6.2 Tier Performance: SKIP_MARKET Recommendation

**Location**: [tier_performance.py:387-419](src/polytrader/analytics/factors/tier_performance.py#L387-L419)

**What**: Recommends SKIP_MARKET when whales historically lose

**Recommendations**: `SKIP_MARKET`, `SKIP_OR_REDUCE_SIZE`, `SKIP_MARKET_OR_REDUCE_BY_75%`

---

## 7. Account Service Skips

### 7.1 Stale Price Skip in Equity Calculation

**Location**: [account_service.py:365-369](src/polytrader/core/account_service.py#L365-L369)

**What**: Skips positions with stale prices when calculating account equity

**Log Event**: `position_price_stale_skipping_equity`

**Why**: Stale prices would distort equity calculation

---

## Configuration Quick Reference

```bash
# ExecutionValidator thresholds (relax for paper)
EXECUTION_VALIDATOR_MAX_SPREAD_PCT=20.0
EXECUTION_VALIDATOR_MIN_EXECUTION_PRICE=0.02
EXECUTION_VALIDATOR_MAX_EXECUTION_PRICE=0.98
EXECUTION_VALIDATOR_MIN_NET_EDGE_PCT=1.0

# Entry Timing (Agent 08)
USE_ENTRY_TIMING_OPTIMIZER=true
PAPER_DISABLE_ENTRY_TIMING_OPTIMIZER=true  # Paper only
AGENT_08_STRONG_SIGNAL_EARLY_ENTER=0.7
AGENT_08_WEAK_SIGNAL_THRESHOLD=0.2
AGENT_08_NEAR_EXPIRY_HOURS=1.0

# Pipeline monitoring
PIPELINE_STALE_THRESHOLD_SECONDS=60
```

---

## Debugging Workflow

1. **Check logs** for skip events (see Quick Reference table above)
2. **Identify component** from log event name
3. **Find section** in this document
4. **Check config override** if available
5. **If data issue**: Run canonicalization or backfill

### Common Issues

| Symptom | Likely Cause | Fix |
|---------|--------------|-----|
| 100% stale subscriptions | Markets not canonicalized | Run `scripts/canonicalize_hex_markets.py` |
| All signals rejected | ExecutionValidator thresholds too strict | Relax via env vars |
| No trades in paper | Entry timing WAIT/SKIP | Set `PAPER_DISABLE_ENTRY_TIMING_OPTIMIZER=true` |
| Missing orderbook data | Market not canonicalized | Run canonicalization |

---

## Adding New Skips

When adding a new intentional skip:

1. **Add log event** with descriptive name (e.g., `component_skip_reason`)
2. **Document here** in appropriate section
3. **Include**: location, reason, when to remove, config override
4. **Consider metrics**: Should this be tracked in observability?
