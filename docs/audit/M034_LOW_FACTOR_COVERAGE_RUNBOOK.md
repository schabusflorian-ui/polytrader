# M-034: low_factor_coverage (fresh_pct=0.0) — Runbook

**Purpose:** How to ensure factor-calculation and data-collection are running, and what to do when `low_factor_coverage` or `factor_calculation_no_markets` appears.

**Related:** [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) M-034, [F2_FACTORS_AUDIT_REPORT.md](F2_FACTORS_AUDIT_REPORT.md), [FULL_TRADING_CAPABILITY_AND_FOLLOWUP.md](FULL_TRADING_CAPABILITY_AND_FOLLOWUP.md).

---

## 1. Services and start commands

| Service | Start command | Notes |
|---------|----------------|-------|
| **factor-calculation** | `python deployment/railway/run-migrations.py && python scripts/core/start/start_factor_calculation_service.py` | Railway: see `railway.toml` service `factor-calculation`. Tier1 every 15 min, Tier2 every 60 min, health check scheduled. |
| **data-collection** | `bash deployment/railway/start-data-collection.sh` | Runs bootstrap → migrations → `python scripts/core/start/start_unified_collection.py` with tiered orderbook. Populates `markets`, outcomes, OHLCV, orderbook. |

**Dependency:** factor-calculation reads **open** markets with outcomes from the DB and writes to `market_factor_scores`. If data-collection (or paper-trading’s market discovery) has not populated `markets`, factor-calculation will have no markets to compute and fresh_pct stays 0.

---

## 2. How to verify both services are running

### Railway

- **Dashboard:** In the Railway project, confirm both services **data-collection** and **factor-calculation** exist and are running (not crashed or stopped).
- **Logs — data-collection:** Look for successful bootstrap and migrations, then startup of unified collection (e.g. “Step 3/3: Starting data collection”, and no immediate exit).
- **Logs — factor-calculation:** Look for:
  - `factor_calculation_service_started` — confirms scheduler and jobs are registered.
  - `tier1_calculation_started` / `tier1_calculation_completed` (and tier2) — confirms jobs are running.
  - `factor_health_ok` (fresh_pct >= 0.8) — healthy; or `low_factor_coverage` (fresh_pct < 0.8) — needs action.
  - **Railway:** On Railway, INFO is dropped by default (WARNING only). You will still see `factor_tier1_run` / `factor_tier2_run` (WARNING, one per run) and `low_factor_coverage` (ERROR). Set **RAILWAY_LOG_LEVEL=INFO** for the factor-calculation service to see full Tier 1/2 completion and `factor_health_ok` (this service is low volume).

### Local / other environments

- Ensure the same start commands are used (or equivalent entrypoints). data-collection must run before or in parallel with factor-calculation so that `markets` has rows with status='open' and outcomes.

---

## 3. What to do when you see low_factor_coverage or factor_calculation_no_markets

### 3.1 factor_calculation_no_markets (tier1 or tier2)

**Meaning:** Factor-calculation ran but found no open markets with outcomes in the DB.

**Actions:**

1. **Check data-collection** is running and has completed at least one discovery/ingestion cycle so that `markets` (and outcomes) are populated.
2. **Check market discovery** (e.g. paper-trading’s scheduler or data-collection’s discovery) — if discovery never ran or failed, `markets` may be empty.
3. **Check DB:** Verify `markets` has rows with `status = 'open'` and that outcomes exist (e.g. `SELECT COUNT(*) FROM markets WHERE status = 'open'` and that outcomes are linked). Fix data-collection or discovery so that markets are populated; then factor-calculation will get a non-empty list on the next tier run.

### 3.2 low_factor_coverage (fresh_pct=0.0 or < 0.8)

**Meaning:** *Market coverage* is below 80%: the fraction of in-scope markets that have at least one factor row with `score_date` in the last 2 hours. In-scope = markets with `status='open'` and `liquidity >= 100` (same as Tier 2). Total = count of in-scope markets; fresh = count of those markets with a recent factor row. When Tier 2 has run successfully, fresh_pct should reach 80%+; if it stays low, Tier 1/2 may be failing or not keeping up.

**Actions:**

1. **Confirm factor-calculation service is running** — check logs for `factor_calculation_service_started` and for `tier1_calculation_completed` / `tier2_calculation_completed`. If the service is not running or keeps crashing, fix the service (e.g. migrations, env, DB connectivity).
2. **If you see factor_calculation_no_markets** — follow §3.1 (ensure data-collection/discovery have populated `markets`).
3. **Check for tier job failures** — look for `tier1_calculation_error`, `tier2_calculation_error`, `scheduled_job_failed` (job_id `factor_calc_tier1` or `factor_calc_tier2`). Fix underlying cause (e.g. missing OHLCV/orderbook, DB errors, timeout).
4. **DB and clock** — ensure Postgres and app use UTC for `score_date` and `NOW()`; if the health check uses a different clock than the writer, fresh_pct can be wrong.

### 3.3 Impact on signals

When fresh_pct is low or 0, the signal engine may receive no or stale factors; it continues without factors and logs `no_precomputed_factors_continuing_without`. Improving factor coverage (by ensuring data-collection and factor-calculation are healthy) directly improves signal quality.

---

## 4. Log keywords quick reference

| Log event | Service | Meaning |
|-----------|---------|--------|
| `factor_calculation_service_started` | factor-calculation | Scheduler and jobs registered; service is up. |
| `factor_calculation_no_markets` | factor-calculation | No open markets with outcomes; check data-collection/discovery. |
| `tier1_calculation_completed` / `tier2_calculation_completed` | factor-calculation | Tier job finished; check market_count, factors_calculated, failed_count. (INFO; visible when RAILWAY_LOG_LEVEL=INFO.) |
| `factor_tier1_run` / `factor_tier2_run` | factor-calculation | Tier run summary (WARNING); visible on Railway by default; market_count, factors_stored, duration_seconds. |
| `factor_health_ok` | factor-calculation | fresh_pct >= 0.8; healthy. |
| `low_factor_coverage` | factor-calculation | fresh_pct < 0.8; see §3.2. |
| `factor_health_check_no_data` | factor-calculation | No in-scope markets (open, liquidity >= 100); ensure data-collection has populated markets. |
