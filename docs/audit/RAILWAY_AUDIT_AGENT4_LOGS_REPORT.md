# Railway 3rd Party Audit — Agent 4: Logs and Log Management Report

**Agent:** 4 — Observability & logs  
**Date:** 2026-02-22  
**Plan reference:** [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) §3 Agent 4  
**Inputs used:** RAILWAY_LOG_ANALYSIS_RESULTS.md, RAILWAY_VALIDATION_FINDINGS.md, repo scan of `core/logging.py`, `safety/audit_logger.py`, execution/risk/orchestration log call sites.

---

## 1. Log architecture summary

### 1.1 Stack and configuration

| Component | Location | Behavior |
|-----------|----------|----------|
| **Structlog** | `src/polytrader/core/logging.py` | Single structlog setup for the app. Processors: `filter_by_level` (Railway), `merge_contextvars`, `add_timestamp`, `add_log_level`, `add_message_from_event`, logger name, stack info; JSON renderer in production, ConsoleRenderer in dev. |
| **Logger access** | `get_logger(name)` | Returns structlog BoundLogger. Used across execution, risk, orchestration, signals, data. |
| **Railway filter** | `filter_by_level()` in `logging.py` | When `RAILWAY_SERVICE_NAME` or `RAILWAY_ENVIRONMENT_NAME` or `RAILWAY_PROJECT_NAME` is set: **default minimum level = WARNING**. DEBUG and INFO are dropped unless `RAILWAY_LOG_LEVEL` is set to `INFO` or `DEBUG`. |
| **setup_logging()** | Called at app entrypoints | Forces WARNING on Railway when level would be DEBUG/INFO (unless `RAILWAY_LOG_LEVEL` is set). Valid levels: DEBUG, INFO, WARNING, ERROR, CRITICAL. |
| **Noise suppression** | `logging.py` | httpx, httpcore, websockets, urllib3, aiohttp, asyncio, apscheduler, sqlalchemy set to WARNING. |
| **Audit logger** | `src/polytrader/safety/audit_logger.py` | `AuditLogger` with structured methods: `log_signal_generated`, `log_trade_decision`, `log_order_submitted`, `log_order_filled`, `log_order_failed`, `log_safety_violation`, `log_kill_switch_*`, `log_circuit_breaker_*`, `log_compliance_violation`, etc. All use `get_logger(__name__)` and call `.info()`, `.warning()`, or `.error()`/`.critical()`. |

### 1.2 Where logging happens

- **Execution:** `execution_service.py`, `paper_execution.py`, `resolution_monitor.py`, `reconciliation_service.py`, `position_sync.py`, `order_reconciliation.py`, etc. — mix of INFO (order lifecycle, paper mode), WARNING (fallbacks, validation), ERROR (failures).
- **Risk:** `risk_enforcer.py`, `risk_manager.py`, `unified_risk_validator.py`, `max_drawdown_protector.py`, Kelly engine, etc. — DEBUG/INFO for flow, WARNING/ERROR for rejections and failures.
- **Orchestration:** `trading_loop.py`, `signal_pipeline.py`, `reconciliation_tasks.py`, `monitoring_tasks.py`, `market_tasks.py` — INFO for init/schedule/completion, DEBUG for per-run detail, WARNING/ERROR for failures.
- **Signals:** `signal_engine.py`, `trade_planner.py` — INFO (safety init, orders_planned/executed), WARNING (factor_enrichment_failed, trade_rejected_by_safety_controls), ERROR (safety_check_failed, order_execution_failed).
- **Data:** `websocket_client.py`, realtime_ingestion — INFO (websocket_connected, subscribed), WARNING (websocket_connection_closed), ERROR (connection_failed, listen_error).
- **Safety:** `audit_logger.py` provides the API; **call sites** for audit events exist only in `safety/__init__.py` as **docstring examples**. No production code path calls `get_audit_logger()` or `audit.log_*`.

### 1.3 Levels and visibility on Railway (default WARNING)

With default Railway behavior (no `RAILWAY_LOG_LEVEL`):

- **Visible:** WARNING, ERROR, CRITICAL.
- **Dropped:** DEBUG, INFO.

So the following are **not** visible by default:

- `safety_controls_initialized` (INFO)
- `pre_trade_safety_check_passed` (INFO)
- `order_recorded_for_rate_limiting` (INFO)
- `orders_planned` / `orders_executed` (INFO)
- `order_execution_completed` (INFO)
- `websocket_connected`, `websocket_subscribed` (INFO)
- Most initialization and heartbeat INFO logs in orchestration.

§2.6 events that **are** visible (WARNING/ERROR):

- `factor_enrichment_failed` (WARNING)
- `high_latency_detected` (WARNING)
- `get_tail_positions_failed` (WARNING)
- `invalid_market_id_format` (WARNING)
- `resolution_check_failed` (ERROR)
- `websocket_connection_closed` (WARNING)
- `trade_rejected_by_safety_controls` (WARNING)
- `safety_check_failed` (ERROR)

---

## 2. Gap analysis

### 2.1 Missing safety and trading events (critical)

| Gap | Detail | Source |
|-----|--------|--------|
| **No audit logger usage in production path** | `AuditLogger` (signal_generated, trade_decision, order_submitted, order_filled, order_failed, safety_violation, kill_switch_*, etc.) is **never called** from trading/execution code. Only docstring examples in `safety/__init__.py` reference it. | Repo grep: no `get_audit_logger()` or `audit.log_*` in orchestration, execution, or signal pipeline. |
| **Safety init invisible by default** | `safety_controls_initialized` and `safety_controls_initializing` are logged at INFO in `trade_planner.py`. With Railway default WARNING, they are dropped — matches RAILWAY_LOG_ANALYSIS (“no evidence of safety controls being initialized”). | trade_planner.py:695–706; logging.py filter_by_level. |
| **Pre-trade pass invisible** | `pre_trade_safety_check_passed` is INFO; dropped on Railway. Only `trade_rejected_by_safety_controls` (WARNING) is visible. | trade_planner.py:1849–1854. |
| **Order lifecycle mostly INFO** | Order submitted/completed and rate-limit recording are INFO in execution_service and trade_planner; dropped by default. | execution_service.py, trade_planner.py:1897–1901. |
| **No explicit “safety_controls_initialized” at WARNING** | To confirm safety is loaded without relying on INFO, at least one durable (WARNING or higher) log at init is needed. | — |

### 2.2 §2.6 log-derived issues — visibility check

| Issue | Event / location | Level | Visible with default WARNING? |
|-------|-------------------|--------|--------------------------------|
| factor_enrichment_failed | signal_engine.py | WARNING | Yes |
| high_latency_detected | latency_tracker.py | WARNING | Yes |
| get_tail_positions_failed | tail_position_monitor.py | WARNING | Yes |
| invalid_market_id_format | resolution_monitor.py | WARNING | Yes |
| resolution_check_failed | resolution_monitor.py | ERROR | Yes |
| websocket_connection_closed | websocket_client.py | WARNING | Yes |
| whale_demotion_check_failed | (Agent 5) | — | — |
| market_discovery timeout | scheduler/task cancellation | Depends on implementation | Should be ERROR/WARNING |
| Postgres "Connection reset by peer" | DB driver | Typically ERROR | Yes |

So §2.6 **operational failures** are visible. The main gap is **safety and audit trail** (init and positive “check passed” / “order submitted” events), which are INFO and dropped.

### 2.3 Over-logging and rate-limit risk

| Risk | Detail |
|------|--------|
| **500 logs/sec limit** | Documented in logging.py. High-frequency INFO (e.g. per-market discovery, per-signal, factor calculation) can exceed it; when exceeded, Railway drops logs and critical errors can be lost. |
| **Default WARNING mitigates volume** | Intentionally dropping INFO/DEBUG on Railway reduces rate-limit risk but hides normal safety and order lifecycle. |
| **Sampling available but not used everywhere** | `LogSampler`, `sampled_debug`, `sampled_warning`, `sampled_error` exist for high-frequency logs. Not consistently used on hot paths (e.g. per-market or per-order logs). |
| **SQLAlchemy** | Set to WARNING; query logs at INFO are already suppressed. |

### 2.4 Retention and export

- No in-repo configuration for Railway log retention or forwarding.
- Audit trail is designed to go to stdout (structlog → JSON); retention/search is whatever Railway provides. No documented export or long-term retention for compliance.

---

## 3. Recommendations

### 3.1 Minimal events to add (and levels)

1. **Safety initialization (durable)**  
   In `trade_planner.py` (or wherever `SafetyControls` is first created), add **one** WARNING-level log when safety controls are initialized, e.g.  
   `logger.warning("safety_controls_initialized", config=..., kill_switch_active=...)`  
   so that with default Railway WARNING, “safety is loaded” is visible without setting RAILWAY_LOG_LEVEL.

2. **Wire audit logger into trading path**  
   - In `trade_planner.execute_planned_trades` (or equivalent): after a successful pre-trade check and before execution, call `get_audit_logger().log_trade_decision(..., decision="execute", ...)` and on rejection `log_trade_decision(..., decision="reject", ...)`.  
   - On order submit (execution_service or trade_planner): call `get_audit_logger().log_order_submitted(...)`.  
   - On fill/failure: call `log_order_filled` / `log_order_failed`.  
   - Use **WARNING** for rejections and failures so they are always visible; keep INFO for “execute”/“submitted” if RAILWAY_LOG_LEVEL=INFO is set, or add a single WARNING “order_submitted” per order if you want it visible at default level (with care for rate limits).

3. **Signal pipeline**  
   Optionally log one WARNING (or sampled INFO) when the signal pipeline produces orders, e.g. `orders_planned` with count, so “signals are firing” is visible without full INFO.

4. **market_discovery timeout**  
   Ensure task cancellation / timeout for market_discovery is logged at ERROR (or WARNING) with operation name and duration so it appears in §2.6-style analysis.

### 3.2 Levels per service (suggested)

| Service | Suggested default on Railway | Rationale |
|---------|------------------------------|-----------|
| **paper-trading** | WARNING | Keep safety and rejections visible; avoid INFO storm from loop. |
| **api** | WARNING | Health and errors sufficient; optional INFO for debugging. |
| **data-collection** | WARNING | websocket_connection_closed and errors visible; reduce volume. |
| **factor-calculation** | WARNING | Avoid factor-calculation INFO volume. |
| **insider-detection, whale*, intelligence** | WARNING | Consistency; raise to INFO only for short debugging. |

Document in deployment/runbook: “Set `RAILWAY_LOG_LEVEL=INFO` only for short-lived debugging; expect rate limiting on high-throughput services.”

### 3.3 Rate-limit and sampling

- Keep **default Railway filter at WARNING** for production.
- On hot paths (per-market, per-order, per-signal), use **sampled logs** (`LogSampler`, `sampled_debug`, `sampled_warning`, `sampled_error`) so that high-frequency events don’t burst over 500/sec.
- Add a short note in `docs/` or runbook: 500 logs/sec limit, and that INFO/DEBUG are dropped by default to avoid it.

### 3.4 Retention and export (if needed for compliance)

- If compliance requires long-term audit trail: either (a) forward logs to a durable sink (e.g. external logging service) and document retention, or (b) persist audit events to DB via a dedicated table and treat logs as operational only. Not implemented today; recommend deciding in a separate design step.

---

## 4. Summary table

| Item | Status | Action |
|------|--------|--------|
| Log architecture | Documented | — |
| Structlog + Railway filter | In place | Keep; document RAILWAY_LOG_LEVEL in runbook. |
| Safety init visible | Gap | Add one WARNING at safety init. |
| Audit logger used in path | Gap | Wire get_audit_logger() in trade_planner/execution. |
| §2.6 failure events | Visible | No change for level. |
| Rate-limit risk | Mitigated by WARNING default | Use sampling on hot paths if enabling INFO. |
| Levels per service | Not codified | Document WARNING default per service. |
| Retention/export | Not configured | Decide and document if compliance required. |

---

**Deliverables completed:** Log architecture summary (§1), gap analysis (§2), recommendations (§3).  
**Links:** [RAILWAY_LOG_ANALYSIS_RESULTS.md](../RAILWAY_LOG_ANALYSIS_RESULTS.md), [RAILWAY_VALIDATION_FINDINGS.md](../RAILWAY_VALIDATION_FINDINGS.md), [ALERT_CONFIGURATION.md](../monitoring/ALERT_CONFIGURATION.md).
