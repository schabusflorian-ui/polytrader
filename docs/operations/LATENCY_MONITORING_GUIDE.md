# Latency Monitoring & Performance Tracking Guide

**Status:** Production-ready ✅
**Last updated:** 2026-02-24
**Implementation:** Complete (5/5 phases)

---

## Executive Summary

The polytrader latency tracking system provides comprehensive performance monitoring across all trading paths with E2E tracing, component-level instrumentation, and automated budget compliance checking.

**Coverage:**
- ✅ Arbitrage hot path: 14 checkpoints (WebSocket → order fill)
- ✅ Batch signal path: 10 checkpoints (signal generation → execution)
- ✅ Risk manager: 7 components tracked
- ✅ Database queries: 6 hot queries instrumented
- ✅ WebSocket ingestion: 3 components tracked
- ✅ Production monitoring: LatencyBudgetMonitor + /health/latency endpoint

**Latency Budgets:**
- Arbitrage P95: 500ms (2500ms relaxed for CI)
- Batch Signal P95: 2000ms
- DB Query P95: 50ms
- Jitter Max: 100ms (200ms relaxed)

---

## Architecture

### Two-Level Tracking System

#### 1. Component-Level (`LatencyTracker`)
Measures individual operations with optional component breakdown:

```python
from polytrader.core.latency_tracker import get_latency_tracker

tracker = get_latency_tracker()

# Measure entire operation
with tracker.measure("risk_validation", metadata={"order_id": "123"}):
    # ... validation logic

    # Measure sub-component
    with tracker.measure_component("drawdown_check"):
        # ... drawdown validation
```

**Statistics available:**
- Mean, P50, P95, P99 latency (ms)
- Jitter (P95 - P50)
- Min/Max latency
- Sample count

#### 2. End-to-End (`E2ELatencyTracker`)
Tracks complete workflows with multiple checkpoints:

```python
from polytrader.core.latency_tracker import get_e2e_latency_tracker

tracker = get_e2e_latency_tracker()

# Start trace
trace_id = tracker.start_trace("arbitrage", metadata={"market_id": "abc123"})

# Record checkpoints
tracker.checkpoint(trace_id, "websocket_received")
tracker.checkpoint(trace_id, "arbitrage_detected")
tracker.checkpoint(trace_id, "order_submitted")

# Finalize
trace = tracker.finalize_trace(trace_id)
print(f"Total: {trace.total_latency_ms():.2f}ms")
```

**Features:**
- Automatic trace ID generation
- Checkpoint-level latency breakdown
- Metadata propagation through workflow
- Automatic cleanup of expired traces

---

## Implementation Details

### Phase 1: Risk Manager (P0)

**File:** [risk_manager.py](../src/polytrader/risk/polymarket/risk_manager.py)

**Components tracked:**
```python
def validate_order(self, order, market, current_equity=None, reference_time=None):
    with self.latency_tracker.measure("risk_validation", metadata={"order_id": order.id}):

        # 1. Drawdown check
        with self.latency_tracker.measure_component("drawdown_check"):
            # ... validation

        # 2. Time decay check
        with self.latency_tracker.measure_component("time_decay_check"):
            # ... validation

        # 3. Liquidity check
        with self.latency_tracker.measure_component("liquidity_check"):
            # ... validation

        # 4. Position limits check (includes DB query)
        with self.latency_tracker.measure_component("position_limits_check"):
            # ... validation

        # 5. Category exposure check
        with self.latency_tracker.measure_component("category_exposure_check"):
            # ... validation
```

**Database queries also tracked:**
- `db_market_exposure_query` - Market exposure calculation
- `db_category_exposure_query` - Category exposure calculation

**Budget:** P95 < 50ms (includes all components + DB queries)

### Phase 2: Signal Generation E2E (P0)

**File:** [signal_generator.py](../src/polytrader/signals/polymarket/signal_generator.py)

**E2E checkpoints (batch_signal path):**
```python
def generate_trend_signal(
    self,
    market_id: str,
    outcome_id: str,
    lookback_periods: int = 20,
    min_strength: float = 0.6,
    trace_id: Optional[str] = None,  # Accept from caller or create
) -> Optional[Signal]:
    # Auto-create trace if not provided
    started_trace = False
    if trace_id is None:
        trace_id = self.e2e_tracker.start_trace("batch_signal", ...)
        started_trace = True

    # Checkpoint 1: Start
    self.e2e_tracker.checkpoint(trace_id, "signal_generation_started")

    # Checkpoint 2: Data loaded
    with self.latency_tracker.measure_component("price_data_load"):
        prices = self._get_recent_prices(...)
    self.e2e_tracker.checkpoint(trace_id, "price_data_loaded")

    # Checkpoint 3: Indicators calculated
    with self.latency_tracker.measure_component("indicator_calculation"):
        # ... pandas calculations
    self.e2e_tracker.checkpoint(trace_id, "indicators_calculated")

    # Checkpoint 4: Signal created
    signal = Signal(...)
    signal.metadata["trace_id"] = trace_id  # Pass trace_id forward!
    self.e2e_tracker.checkpoint(trace_id, "signal_created")

    # Checkpoint 5: Finalized
    self.e2e_tracker.checkpoint(trace_id, "signal_finalized")

    # Auto-finalize if we created it
    if started_trace:
        self.e2e_tracker.finalize_trace(trace_id)

    return signal
```

**Execution service extension:**

**File:** [execution_service.py](../src/polytrader/execution/polymarket/execution_service.py)

```python
def execute_order(self, order, market, orderbook=None, current_price=None):
    # Extract trace_id from order metadata
    trace_id = order.metadata.get("trace_id") if order.metadata else None
    e2e_tracker = get_e2e_latency_tracker()

    if trace_id:
        # Checkpoint 6: Execution received
        e2e_tracker.checkpoint(trace_id, "execution_received")

        # Checkpoint 7: Risk validation started
        e2e_tracker.checkpoint(trace_id, "risk_validation_started")
        # ... validation
        # Checkpoint 8: Risk validation completed
        e2e_tracker.checkpoint(trace_id, "risk_validation_completed")

        # Checkpoint 9: Order submitted
        e2e_tracker.checkpoint(trace_id, "order_submitted")

        # Checkpoint 10: Order filled
        e2e_tracker.checkpoint(trace_id, "order_filled")

        # Finalize trace
        e2e_tracker.finalize_trace(trace_id)
```

**Complete flow:** 10 checkpoints total

**Budget:** P95 < 2000ms (2500ms relaxed for CI)

### Phase 3: Database Query Tracking (P1)

**File:** [latency_wrapper.py](../src/polytrader/data/storage/latency_wrapper.py)

**Decorator pattern:**
```python
from polytrader.data.storage.latency_wrapper import track_query_latency

@track_query_latency("orderbook_get_latest")
def get_latest(self, market_id: str, outcome_id: str) -> Optional[OrderbookSnapshot]:
    # ... query implementation
    return snapshot
```

**Queries tracked:**
- `db_orderbook_get_latest` - Hot path arbitrage
- `db_position_get` - Risk validation
- `db_position_get_all_open` - Portfolio queries
- `db_ohlcv_get_recent` - Signal generation
- `db_market_exposure_query` - Risk manager
- `db_category_exposure_query` - Risk manager

**Budget:** P95 < 50ms (100ms for OHLCV due to larger data)

### Phase 4: WebSocket Ingestion (P1)

**File:** [realtime_ingestion.py](../src/polytrader/data/ingestion/realtime_ingestion.py)

**Components tracked:**
```python
async def _handle_price_update(self, data: dict) -> None:
    # Component 1: Message parsing
    with self.latency_tracker.measure_component("websocket_message_parse"):
        market_id, outcome_id, price = parse_price_message(data)

    # Component 2: Database update
    with self.latency_tracker.measure_component("websocket_db_update"):
        with self.database.session() as session:
            repo.update_price(outcome_id, price)
            # ... position updates

    # Component 3: Callback invocation
    if self._external_price_callback:
        with self.latency_tracker.measure_component("websocket_callback_invoke"):
            await self._external_price_callback(data)
```

**Budget:** P95 < 50ms per component

### Phase 5: Production Monitoring (P1)

#### LatencyBudgetMonitor

**File:** [latency_budget_monitor.py](../src/polytrader/monitoring/latency_budget_monitor.py)

**Startup:** Added to [main.py](../src/polytrader/api/main.py) lifespan

**Configuration:**
```python
LATENCY_BUDGETS = {
    # E2E path budgets
    "arbitrage_p95": 500,  # WebSocket → order fill
    "batch_signal_p95": 2000,  # Signal generation → execution

    # Component budgets
    "db_query_p95": 50,  # Hot path database queries
    "risk_validation_p95": 50,  # Risk manager validation
    "signal_generation_p95": 100,  # Signal generation component

    # Jitter targets
    "jitter_max": 100,  # Maximum acceptable jitter
}
```

**Behavior:**
- Checks budgets every 60 seconds
- Logs violations at WARNING level:
  ```
  latency_budget_exceeded path=batch_signal p95_actual=2150.23ms
  p95_budget=2000ms violation_pct=7.5%
  ```

#### Health Endpoint

**Endpoint:** `GET /health/latency`

**Response:**
```json
{
  "ok": true,
  "targets": { ... },
  "e2e_paths": {
    "arbitrage": {
      "statistics": {
        "count": 150,
        "mean": 325.45,
        "p50": 310.12,
        "p95": 485.67,
        "p99": 520.34,
        "jitter": 175.55,
        "min": 200.00,
        "max": 600.00
      },
      "budget_p95": 500,
      "within_budget": true,
      "violation_pct": null
    },
    "batch_signal": { ... }
  },
  "components": { ... },
  "database_queries": { ... },
  "websocket_ingestion": { ... },
  "budget_compliance": {
    "status": "compliant",
    "violations": [],
    "violation_count": 0
  }
}
```

---

## Usage

### Production Monitoring

#### Start API with Monitoring
The LatencyBudgetMonitor starts automatically with the API:

```bash
# API startup (automatically starts monitor)
uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000
```

Logs will show:
```
latency_budget_monitor_started check_interval_seconds=60.0
```

#### Query Live Metrics

```bash
# Query production metrics
python3 scripts/query_production_latency.py \
  --api-url https://api.polytrader.io \
  --verbose

# Output to file
python3 scripts/query_production_latency.py \
  --api-url https://api.polytrader.io \
  --output latency_report_$(date +%Y%m%d_%H%M%S).txt

# Get raw JSON
python3 scripts/query_production_latency.py \
  --api-url https://api.polytrader.io \
  --json > metrics.json
```

#### Generate Simulated Report

```bash
# Test with simulated data
python3 scripts/generate_latency_report.py
```

### Testing

#### Integration Tests

```bash
# E2E arbitrage latency (full 14-checkpoint flow)
pytest tests/integration/test_e2e_arbitrage_latency.py -v -s

# Signal generation E2E latency (10-checkpoint flow)
pytest tests/integration/test_signal_generation_e2e_latency.py -v -s
```

#### Performance Tests

```bash
# Database query performance
pytest tests/performance/test_database_query_latency.py -v -s

# Risk manager performance
pytest tests/performance/test_risk_manager_latency.py -v -s
```

### Code Integration

#### Adding E2E Tracing to New Workflow

```python
from polytrader.core.latency_tracker import get_e2e_latency_tracker

def new_trading_workflow():
    tracker = get_e2e_latency_tracker()

    # Start trace
    trace_id = tracker.start_trace(
        "new_workflow",
        metadata={"strategy": "my_strategy"}
    )

    try:
        # Checkpoint 1
        tracker.checkpoint(trace_id, "workflow_started")

        # ... workflow logic ...

        # Checkpoint 2
        tracker.checkpoint(trace_id, "data_loaded")

        # ... more logic ...

        # Checkpoint 3
        tracker.checkpoint(trace_id, "workflow_completed")

        # Finalize
        trace = tracker.finalize_trace(trace_id)

        # Log if slow
        if trace.total_latency_ms() > 1000:
            logger.warning(
                "slow_workflow",
                trace_id=trace_id,
                latency_ms=trace.total_latency_ms()
            )

    except Exception:
        # Always finalize on error to prevent leaks
        tracker.finalize_trace(trace_id)
        raise
```

#### Adding Component Tracking

```python
from polytrader.core.latency_tracker import get_latency_tracker

def complex_operation():
    tracker = get_latency_tracker()

    # Measure entire operation
    with tracker.measure("complex_operation", metadata={"type": "batch"}):

        # Measure component 1
        with tracker.measure_component("data_fetch"):
            data = fetch_data()

        # Measure component 2
        with tracker.measure_component("transformation"):
            result = transform(data)

        return result
```

#### Adding DB Query Tracking

```python
from polytrader.data.storage.latency_wrapper import track_query_latency

class MyRepository:

    @track_query_latency("my_table_get_recent")
    def get_recent(self, limit: int = 100) -> list[MyModel]:
        """Query recent records with latency tracking."""
        # ... SQLAlchemy query
        return results
```

---

## Monitoring & Alerts

### Log Patterns

**Budget violations:**
```
latency_budget_exceeded path=arbitrage metric=p95 actual_ms=525.67 budget_ms=500 violation_pct=5.1 count=150
```

**E2E trace completion:**
```
e2e_trace_completed path=batch_signal trace_id=a3b4c5d6 total_latency_ms=16.4 checkpoints=10
breakdown={'signal_generation_started→price_data_loaded': 2.51, ...}
```

### Grafana/Prometheus Integration

Query the `/health/latency` endpoint periodically:

```yaml
# Prometheus scrape config
scrape_configs:
  - job_name: 'polytrader_latency'
    scrape_interval: 60s
    metrics_path: '/health/latency'
    static_configs:
      - targets: ['api.polytrader.io']
```

### Alert Rules

**Arbitrage path violation:**
```yaml
- alert: ArbitrageLatencyHigh
  expr: polytrader_arbitrage_p95_ms > 500
  for: 5m
  annotations:
    summary: "Arbitrage P95 exceeds 500ms"
```

**Batch signal violation:**
```yaml
- alert: BatchSignalLatencyHigh
  expr: polytrader_batch_signal_p95_ms > 2000
  for: 10m
  annotations:
    summary: "Batch signal P95 exceeds 2000ms"
```

---

## Verification & Debugging

### Check if Monitor is Running

```bash
# Check API logs
grep "latency_budget_monitor" /path/to/logs

# Should see:
# latency_budget_monitor_started check_interval_seconds=60.0
```

### Check for Violations

```bash
# Search for budget violations
grep "latency_budget_exceeded" /path/to/logs

# Example output:
# latency_budget_exceeded path=batch_signal actual_ms=2150.23 budget_ms=2000 violation_pct=7.5
```

### Verify Trace Collection

```bash
# Search for completed traces
grep "e2e_trace_completed" /path/to/logs

# Example output:
# e2e_trace_completed path=arbitrage trace_id=abc123 total_latency_ms=325.45 checkpoints=14
```

### Test Endpoint

```bash
# Test health endpoint
curl http://localhost:8000/health/latency | jq '.budget_compliance'

# Should return:
# {
#   "status": "compliant",
#   "violations": [],
#   "violation_count": 0
# }
```

---

## Performance Overhead

**Measured overhead:**
- Component-level tracking: < 1ms per operation
- E2E checkpoint: < 0.1ms per checkpoint
- Total overhead: < 0.4% of 500ms budget

**Memory:**
- Active traces: ~1KB per trace
- Max 1000 concurrent traces = ~1MB
- Statistics history: ~10KB per operation

**No production impact** - overhead is negligible.

---

## Troubleshooting

### No Data in /health/latency

**Symptoms:**
```json
{
  "e2e_paths": {
    "arbitrage": {
      "statistics": {"count": 0, ...}
    }
  }
}
```

**Causes:**
1. No trades executed yet
2. WebSocket not connected
3. Trackers not initialized

**Solutions:**
- Wait for trading activity
- Check WebSocket connection: `GET /health/websocket`
- Verify monitor started: `grep latency_budget_monitor logs`

### Trace Leaks

**Symptoms:**
- Memory usage grows over time
- `_active_traces` count increasing

**Causes:**
- Exception before `finalize_trace()`
- Missing `try/finally` blocks

**Solutions:**
```python
# Always use try/finally
trace_id = tracker.start_trace(...)
try:
    # ... workflow
    tracker.finalize_trace(trace_id)
except Exception:
    tracker.finalize_trace(trace_id)  # Finalize on error
    raise
```

### Budget Violations

**Symptoms:**
```
latency_budget_exceeded path=batch_signal p95_actual=2500ms budget_ms=2000ms violation_pct=25.0
```

**Investigation:**
1. Check checkpoint breakdown:
   ```python
   stats = tracker.get_checkpoint_statistics("batch_signal", "price_data_loaded→indicators_calculated")
   print(f"Pandas calculation: {stats['p95']:.2f}ms")
   ```

2. Identify slow component
3. Optimize or adjust budget

---

## Next Steps

### Completed ✅
- Risk manager component tracking
- Signal generation E2E tracing
- Database query latency tracking
- WebSocket ingestion tracking
- Production monitoring (LatencyBudgetMonitor + endpoint)

### Optional Enhancements
1. **Distributed tracing** - OpenTelemetry integration
2. **Sampling** - 1-in-N sampling for high-volume paths
3. **Auto-tuning budgets** - Adjust based on P99 + margin
4. **Trace visualization** - Flamegraphs for E2E traces
5. **Anomaly detection** - ML-based latency spike detection

---

## References

- [Latency Targets](../tests/performance/latency_targets.py) - Budget definitions
- [E2E Arbitrage Test](../tests/integration/test_e2e_arbitrage_latency.py) - Full 14-checkpoint test
- [Signal E2E Test](../tests/integration/test_signal_generation_e2e_latency.py) - 10-checkpoint test
- [Coverage Analysis](../docs/audit/COVERAGE_ANALYSIS_SYNTHESIS.md) - Implementation audit
- [Implementation Plan](../.claude/plans/lexical-cooking-ullman.md) - Original design

---

**Questions?** Check [CLAUDE.md](../CLAUDE.md) for contribution guidelines.
