# Monitoring Assessment — What We Have vs. What We Need

*Date: 2026-02-28*

## Recommendation: Do NOT Add Prometheus/Grafana

Railway metrics + structlog (JSON) + Slack alerts are sufficient for polytrader's
observability needs. Adding Prometheus/Grafana would cost ~$10-15/mo for a new
Railway service, add operational burden, and duplicate capabilities we already have.

---

## What Railway Provides Out-of-Box

- CPU utilization per service (dashboard + alerts)
- Memory usage per service (dashboard + alerts)
- Network I/O per service
- Log aggregation with search (JSON-structured logs)
- Deploy history and rollback
- Service health checks (HTTP endpoint monitoring)

## What Structlog + Railway Logs Already Capture

All logs are JSON-structured in production (`JSONRenderer`), searchable in
Railway's log viewer. High-frequency events use `LogSampler` (1% sampling)
to stay under Railway's 500 logs/sec limit.

### Signal Pipeline
- `signal_generation_started` / `signal_generation_completed` — batch metrics
- `signal_gen_latency` — per-strategy latency (sampled, new)
- `signal_gen_slow` — per-strategy latency > 500ms (WARNING, new)
- `signal_fusion_completed` — unified signal generation
- `signal_rejection` — filtered signals with reason

### Execution
- `execution_quality_hourly` — fill rate, rejection rate, time to fill (new)
- `slippage_hourly` — avg/p95 slippage in bps (new)
- `high_slippage_detected` — per-trade slippage > threshold (WARNING)
- `order_submitted` / `order_filled` / `order_rejected` — lifecycle

### Risk & Drawdown
- `drawdown_protection_active` — WARNING when in warning/breach state
- `drawdown_snapshot` — periodic drawdown % during normal operation (new)
- `risk_block` — risk rule violations
- `circuit_breaker_opened` / `circuit_breaker_closed` — service failures

### Factor IC & Recalibration
- `factor_ic_drift_detected` — WARNING when IC degrades > threshold
- `factor_ic_stable` — INFO for stable factors
- `recalibration_ic_check_changes` — weight optimization events
- `recalibration_factor_retirement` — WARNING for auto-retired factors

### Edge Tracking
- `bet_outcome_recorded` — estimated edge vs realized edge per trade (INFO)

### Infrastructure
- `service_memory_snapshot` — RSS memory in MB (new, every health check)
- `ohlcv_collection_healthy` / `ohlcv_collection_stalled` — data collection
- `circuit_breaker_restored_open` — persistent breaker state after restart (new)

---

## Existing Monitoring Services

| Service | File | What It Monitors | Interval |
|---------|------|-----------------|----------|
| CriticalPathMonitor | `monitoring/critical_path_monitor.py` | API, signal gen, execution, position sync health | 60s |
| SLOTracker | `monitoring/slo_tracker.py` | 4 SLOs: signal 99.5%, exec 98%, sync 99.9%, API 95%<1s | 30d window |
| LatencyBudgetMonitor | `monitoring/latency_budget_monitor.py` | P95 latency vs budgets (e2e: 500ms arb, 2s batch) | 60s |
| DataStalenessMonitor | `monitoring/data_staleness_monitor.py` | Market data freshness, kill switch on systemic staleness | 30s |
| DatabaseMonitor | `monitoring/db_monitor.py` | Slow queries, connections, table sizes | On-demand |
| MarketRegimeMonitor | `observability/market_regime_monitor.py` | Regime distribution and transitions | Per-cycle |
| AlertManager | `observability/alerts.py` | Persistent alerts with severity/component filtering | Continuous |
| AlertDeliveryService | `monitoring/alert_delivery.py` | Slack/Email/PagerDuty with dedup + rate limiting | 30s |

---

## Gaps That Mattered (Now Closed)

### 1. Per-Strategy Signal Latency — CLOSED
Added `signal_gen_latency` (sampled DEBUG) and `signal_gen_slow` (WARNING > 500ms)
to `signal_engine.py`. Enables identifying slow strategies without Grafana.

### 2. Periodic Drawdown Logging — CLOSED
Added `drawdown_snapshot` (INFO) to every 30s drawdown check cycle.
Previously only logged when circuit breaker tripped.

### 3. Execution Fill Rate & Slippage Aggregation — CLOSED
Added `execution_quality_hourly` and `slippage_hourly` (hourly scheduled task).
Uses existing `ExecutionQualityTracker` and `SlippageTracker` metrics.

### 4. Service Memory Monitoring — CLOSED
Added `service_memory_snapshot` to health check task (every 30s).
Uses stdlib `resource.getrusage()` — no new dependencies.

### 5. IC Degradation Alerting — CLOSED
Wired `ICMonitor.check_ic_drift()` → `AlertManager.create_alert()` → Slack.
Fires WARNING alert for degraded factors, CRITICAL for auto-retired factors.

### 6. Circuit Breaker State Persistence — CLOSED
`CircuitBreakerManager` now saves/loads OPEN states to `logs/circuit_breaker_state.json`.
Prevents retry storms after Railway service restarts.

---

## Whale Signal Pipeline Status

**FULLY WIRED — no changes needed.**

Data flow:
1. `WhalePositionMonitor` polls Subgraph every 60s → WhaleAlert callbacks
2. `FactorCalculationService` computes `whale_activity_factor` + `smart_money_factor`
   (Tier 1: every 15min for top 100 markets, Tier 2: every 60min for all)
3. `SignalCollector._collect_whale_signals()` reads precomputed factors (50ms)
   or calculates on-demand (1500ms, circuit-breaker protected)
4. `SignalFusionEngine` applies weights: whale_net_flow=0.14, smart_money_factor=0.14
5. `UnifiedSignal` → `TradePlanner`

---

## IC → Strategy Weights Status

**ALREADY CONNECTED through YAML config pipeline.**

Flow:
1. `RecalibrationOrchestrator.run_hourly_ic_check()` detects IC drift (hourly)
2. `FactorWeightOptimizer.optimize_weights()` calculates IC-proportional weights
3. `save_weights_to_config()` writes to `config/factor_analysis.yaml`
4. `FactorCalculator._load_factor_weights()` reads from YAML on each invocation

`dry_run` is currently `False` — weights are live-updated.

`DynamicFactorWeighter` now supports IC blending (30% IC, 70% regime) for future
integration into the composite scoring path. Currently standalone — the main
production path uses `FactorCalculator` directly.

---

## Ephemeral State Assessment

| State Store | Impact | Persist? | Rationale |
|---|---|---|---|
| Circuit Breaker states | HIGH | **Yes (file)** | Prevents retry storms. Now persisted to `logs/circuit_breaker_state.json`. |
| Portfolio State Machine | CRITICAL | No | Positions reconstructable from DB. State transitions are metadata. |
| Pipeline Write Buffer | HIGH | No | Max ~50 pending writes. Re-ingested on next 60s poll. |
| Factor Service Cache | HIGH | No | Recomputes every 15min. System handles missing factors. |
| Whale Monitor positions | HIGH | No | Reloads from Subgraph on startup (~60s). |
| Stable Regime Provider | MEDIUM | No | Resets to UNKNOWN, confirmed within 15min. |
| Intelligence/Token/Exploitability Caches | MEDIUM | No | TTL-bounded, DB fallback. |
| Sentiment history | MEDIUM | No | Velocity resets; recovers in a few cycles. |
| Collector/Analyzer stats | LOW | No | Just counters, observational. |

**Design principle:** Only persist what's genuinely lost and can't be recomputed.
Circuit breaker state is the only item that meets this criterion and has meaningful
impact on system behavior.
