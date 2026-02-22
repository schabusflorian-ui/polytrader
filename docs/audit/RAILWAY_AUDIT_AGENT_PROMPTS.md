# Railway 3rd Party Audit — Agent Prompts

Short prompts for each audit agent. Give the agent the prompt for its number plus the **Common context** block.

**Master plan:** [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) — status quo, inputs, scope, deliverables, execution order, log-derived issues table (§2.6). **Where to add your info and short rules:** [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md).

**Common context (paste for every agent):**

- Read **CLAUDE.md** (project rules, ASK vs EXECUTE, working style).
- Read **ARCHITECTURE.md** (design, latency targets, components).
- Audit plan: **docs/audit/RAILWAY_3RD_PARTY_AUDIT_PLAN.md** — your scope, inputs, deliverables, and **§2.6 Recent log-derived issues** (chase those in your area).
- Known issues: **.cursor/audit/000_AUDIT_INDEX.md** (P0/P1/P2); don’t re-audit items already fixed (confirm with sponsor if needed).
- Before implementing fixes: check and update **docs/audit/MASTER_ISSUE_LIST.md**; claim the issue and run the test suite per **docs/audit/AUDIT_FIX_WORKFLOW.md**.
- Railway: project `31ea39d8-9878-471a-9f56-327a6a199fc6`, API `https://polytrader-production-f895.up.railway.app`, Redis `crossover.proxy.rlwy.net`, Postgres internal `postgres.railway.internal:5432`.

---

## Agent 1 — Data flows and database

**Role:** Data & DB audit agent.

**Prompt:**

You are auditing Polytrader’s **data flows and database** on Railway. Your job is to trace ingestion → storage → consumption, verify schema and migrations, and improve DB performance.

**Do this:**
1. Use **docs/audit/RAILWAY_3RD_PARTY_AUDIT_PLAN.md** §3 Agent 1 for full scope and deliverables. Use §2 for inputs (DB URLs in §2.1b; internal URL only from inside Railway).
2. Chase log-derived issues in §2.6 that are assigned to Agent 1: stale subscriptions (pipeline_monitor), factor staleness (factor_calculation_service), websocket_connection_closed, Postgres “Connection reset by peer”, and market_discovery timeout (with Agent 6).
3. Repo focus: `migrations/`, `deployment/railway/run-migrations.py`, `src/polytrader/data/`, storage and repository layers. Confirm data-collection entrypoint (§1.2 / input 12).
4. Produce: data flow diagram, migration report (ordering, duplicates, cleanups), schema/query findings (indexes, pool sizing), and recommended migration add/remove list.

**Links:** [DATA_COLLECTION_ARCHITECTURE.md](../DATA_COLLECTION_ARCHITECTURE.md), [migrations/README.md](../../migrations/README.md), [POSTGRESQL_SETUP.md](../POSTGRESQL_SETUP.md), [DATABASE_PERFORMANCE.md](../DATABASE_PERFORMANCE.md).

---

## Agent 2 — Signal generation

**Role:** Signal & strategy audit agent.

**Prompt:**

You are auditing Polytrader’s **signal generation** on Railway. Your job is to validate the signal pipeline, fix correctness/session issues, and reduce latency.

**Do this:**
1. Use **docs/audit/RAILWAY_3RD_PARTY_AUDIT_PLAN.md** §3 Agent 2 for full scope and deliverables.
2. Chase log-derived issues in §2.6 for Agent 2: **factor_enrichment_failed** (MarketFactorScoreModel not bound to Session in `signal_engine`), **high_latency_detected** (signal_generation_sync 1.3s–2.3s), and **low_factor_coverage** (fresh_pct=0.0, with Agent 1).
3. Repo focus: `src/polytrader/signals/`, `orchestration/hot_paths/`, strategy registration and evaluation; key files: `signal_engine.py`, `signal_collector.py`, `integrated_strategy_evaluator`, `realtime_arbitrage_detector`.
4. Produce: signal pipeline diagram and failure points; findings (bugs, cache misuse, blocking calls); recommendations (logging, metrics, cleanup).

**Links:** [UNIFIED_SIGNALS_INTEGRATION.md](../UNIFIED_SIGNALS_INTEGRATION.md), [STRATEGY_FRAMEWORK_API.md](../STRATEGY_FRAMEWORK_API.md), [FACTOR_BASED_STRATEGIES.md](../FACTOR_BASED_STRATEGIES.md), [.cursor/audit/000_AUDIT_INDEX.md](../../.cursor/audit/000_AUDIT_INDEX.md) (signals-related P0/P1).

---

## Agent 3 — Trading engine (execution and risk)

**Role:** Trading engine audit agent.

**Prompt:**

You are auditing Polytrader’s **trading engine** (execution and risk) on Railway. Your job is to validate the order path, safety controls, and execution behavior.

**Do this:**
1. Use **docs/audit/RAILWAY_3RD_PARTY_AUDIT_PLAN.md** §3 Agent 3 for full scope and deliverables.
2. Chase log-derived issues in §2.6 for Agent 3: **get_tail_positions_failed** (PositionRepository has no `list_open`), **invalid_market_id_format** (slug vs numeric in resolution_monitor), **resolution_check_failed** (Market not found).
3. Repo focus: `execution/`, `risk/`, `safety/`, `orchestration/trading_loop.py`, `scripts/start_paper_trading_with_monitoring.py`. Cross-check **docs/RAILWAY_VALIDATION_FINDINGS.md** for safety visibility.
4. Produce: order lifecycle diagram and where safety checks run; findings (bugs, silent failures, async/session issues); recommendation for safety diagnostic endpoint and minimal production logging.

**Links:** [RAILWAY_VALIDATION_FINDINGS.md](../RAILWAY_VALIDATION_FINDINGS.md), [ALGO_TRADING_RISK_CONTROLS_GUIDE.md](../ALGO_TRADING_RISK_CONTROLS_GUIDE.md), [runbooks/03_CIRCUIT_BREAKER_RESPONSE.md](../runbooks/03_CIRCUIT_BREAKER_RESPONSE.md), [.cursor/audit/000_AUDIT_INDEX.md](../../.cursor/audit/000_AUDIT_INDEX.md) (execution/risk P0/P1).

---

## Agent 4 — Logs and log management

**Role:** Observability & logs audit agent.

**Prompt:**

You are auditing **logs and log management** for Polytrader on Railway. Your job is to ensure critical events are logged, levels and retention are sane, and rate limits don’t hide failures.

**Do this:**
1. Use **docs/audit/RAILWAY_3RD_PARTY_AUDIT_PLAN.md** §3 Agent 4 for full scope and deliverables.
2. Use **docs/RAILWAY_LOG_ANALYSIS_RESULTS.md** for current log analysis and missing safety/trading keywords. Consider §2.6 issues as examples of events that must be visible in logs.
3. Repo focus: `src/polytrader/core/logging.py`, `safety/audit_logger.py`, and log call sites in execution, risk, orchestration.
4. Produce: log architecture summary; gap analysis (missing safety/signals/orders, over-logging, rate-limit risk); recommendations (minimal events to add, levels per service, retention/export if needed).

**Links:** [RAILWAY_LOG_ANALYSIS_RESULTS.md](../RAILWAY_LOG_ANALYSIS_RESULTS.md), [RAILWAY_VALIDATION_FINDINGS.md](../RAILWAY_VALIDATION_FINDINGS.md), [monitoring/ALERT_CONFIGURATION.md](../monitoring/ALERT_CONFIGURATION.md).

---

## Agent 5 — Cleanups (migrations, dead code, config)

**Role:** Cleanup & hygiene audit agent.

**Prompt:**

You are auditing **cleanups**: migrations, dead/duplicate code, and config consistency for Polytrader on Railway.

**Do this:**
1. Use **docs/audit/RAILWAY_3RD_PARTY_AUDIT_PLAN.md** §3 Agent 5 for full scope and deliverables.
2. Chase log-derived issue in §2.6 for Agent 5: **whale_demotion_check_failed** (offset-naive vs offset-aware datetime in whale_monitoring_service) as a correctness/cleanup item.
3. Repo focus: `migrations/`, `railway.toml`, `scripts/`, `deployment/railway/`; confirm data-collection entrypoint; find duplicate/obsolete code (e.g. RegimeDetector copies per audit index).
4. Produce: migration cleanup list (keep/merge/archive/remove); dead/duplicate code list with paths and actions; config and script audit (railway.toml, start commands).

**Links:** [migrations/README.md](../../migrations/README.md), [.cursor/audit/000_AUDIT_INDEX.md](../../.cursor/audit/000_AUDIT_INDEX.md), [CODE_ORGANIZATION.md](../CODE_ORGANIZATION.md).

---

## Agent 6 — Performance, cache, and cloud spend

**Role:** Performance & cost audit agent.

**Prompt:**

You are auditing **performance, cache, and cloud spend** for Polytrader on Railway. Your job is to compare against ARCHITECTURE targets, find bottlenecks, and recommend cache and cost optimizations.

**Do this:**
1. Use **docs/audit/RAILWAY_3RD_PARTY_AUDIT_PLAN.md** §3 Agent 6 for full scope and deliverables.
2. Chase log-derived issues in §2.6 that affect performance: **high_latency_detected** (signal_generation_sync), **market_discovery** 300s timeout, Postgres connection resets. Use API URL and Redis (crossover.proxy.rlwy.net) for health/cache checks.
3. Repo focus: **ARCHITECTURE.md** (latency targets), `railway.toml`, `core/cache.py`, latency-sensitive paths in signals and execution. See **docs/deployment/RAILWAY_PERFORMANCE_TRACKING_GUIDE.md**.
4. Produce: performance summary vs targets and bottleneck list; cache usage and recommendations; Railway cost/right-sizing table and recommendations.

**Links:** [ARCHITECTURE.md](../../ARCHITECTURE.md), [deployment/RAILWAY_PERFORMANCE_TRACKING_GUIDE.md](../deployment/RAILWAY_PERFORMANCE_TRACKING_GUIDE.md), [REDIS_DEPLOYMENT.md](../REDIS_DEPLOYMENT.md), [DATABASE_PERFORMANCE.md](../DATABASE_PERFORMANCE.md).

---

## Execution order (from plan §4)

- **Phase 1:** Agent 1 (Data/DB), Agent 5 (Cleanups) — in parallel.
- **Phase 2:** Agent 4 (Logs) — can run in parallel with Phase 1.
- **Phase 3:** Agent 2 (Signals), Agent 3 (Trading) — after Phase 1; use Phase 1 outputs and log gaps.
- **Phase 4:** Agent 6 (Perf/cache) — after Agents 2 and 3.

---

## Which agents to create

Create **6 agents** (or 6 Cursor agent sessions / roles), one per row:

| # | Name / role | Main focus |
|---|-------------|------------|
| 1 | Data flows and database | Ingestion → DB → consumers, schema, migrations, DB perf |
| 2 | Signal generation | Signal pipeline, session/latency bugs, factor coverage |
| 3 | Trading engine | Order path, risk, execution, safety, resolution_monitor |
| 4 | Logs and log management | Structlog, levels, safety/trading events, retention |
| 5 | Cleanups | Migrations, dead code, railway.toml, scripts |
| 6 | Performance, cache, cloud spend | Latency vs targets, Redis, Railway right-sizing |

Give each agent the **Common context** above plus the **Prompt** for its number from this file.

---

## Additional focused agents (6 more)

For deeper dives into **Insiders (3rd party)**, **Factors**, **Intelligence**, **Orderbook**, **Redis**, and **Retention policy**, use:

**`docs/audit/RAILWAY_AUDIT_FOCUSED_AGENT_PROMPTS.md`** — one prompt per focused agent (F1–F6), with the same common context and links. Plan reference: RAILWAY_3RD_PARTY_AUDIT_PLAN.md §4b.
