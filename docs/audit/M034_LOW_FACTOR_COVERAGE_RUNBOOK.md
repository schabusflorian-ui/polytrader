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

### 3.2 low_factor_coverage (fresh_pct < 0.8)

**Meaning:** *Market coverage* is below the expected threshold for the current tier-aware window.

The health check uses **tier-aware coverage expectations**:

| Coverage Window | Condition | Expected Coverage | Log Level |
|-----------------|-----------|-------------------|-----------|
| `warmup` | No Tier 2 has completed yet | ~0.1% (Tier 1 only) | INFO (`factor_coverage_warmup`) |
| `post_tier2` | < 75 min since last Tier 2 completion | 80% | ERROR if below |
| `tier2_overdue` | > 75 min since last Tier 2 completion | 80% | ERROR (real problem) |

**This prevents false-positive ERRORs** between Tier 2 runs. During warmup (service startup), low coverage is expected and logged at INFO level. After Tier 2 completes, the health check expects 80%+ coverage.

**When you see `low_factor_coverage` ERROR:**

Check the `coverage_window` field:

- **`tier2_overdue`**: Tier 2 should have run again but hasn't completed. This is a real problem.
- **`post_tier2`**: Tier 2 completed recently but coverage is still below 80%. Check for individual market failures.

**Actions:**

1. **Confirm factor-calculation service is running** — check logs for `factor_calculation_service_started` and for `tier1_calculation_completed` / `tier2_calculation_completed`. If the service is not running or keeps crashing, fix the service (e.g. migrations, env, DB connectivity).
2. **If coverage_window=tier2_overdue** — Tier 2 is stuck or crashing. Look for `tier2_calculation_error`, `scheduled_job_failed` (job_id `factor_calc_tier2`). Check for DB connection issues, timeouts, or job scheduling problems.
3. **If coverage_window=post_tier2** — Tier 2 ran but many markets failed. Check `tier2_factor_calculation_failed` logs, `failed_count` in `factor_tier2_run`. Fix underlying cause (e.g. missing OHLCV/orderbook, DB errors).
4. **If you see factor_calculation_no_markets** — follow §3.1 (ensure data-collection/discovery have populated `markets`).
5. **DB and clock** — ensure Postgres and app use UTC for `score_date` and `NOW()`; if the health check uses a different clock than the writer, fresh_pct can be wrong.

### 3.3 factor_coverage_warmup (INFO log during startup)

**Meaning:** The service just started and no Tier 2 has completed yet. Low coverage is expected during this period (only Tier 1 markets are fresh).

**This is NOT an error.** No action needed. Once Tier 2 completes (~46 min), coverage will exceed 80% and the health check will log `factor_health_ok`.

### 3.4 Impact on signals

When fresh_pct is low or 0, the signal engine may receive no or stale factors; it continues without factors and logs `no_precomputed_factors_continuing_without`. Improving factor coverage (by ensuring data-collection and factor-calculation are healthy) directly improves signal quality.

---

## 4. Log keywords quick reference

| Log event | Service | Meaning |
|-----------|---------|--------|
| `factor_calculation_service_started` | factor-calculation | Scheduler and jobs registered; service is up. |
| `factor_calculation_no_markets` | factor-calculation | No open markets with outcomes; check data-collection/discovery. |
| `tier1_calculation_completed` / `tier2_calculation_completed` | factor-calculation | Tier job finished; check market_count, factors_calculated, failed_count. (INFO; visible when RAILWAY_LOG_LEVEL=INFO.) |
| `factor_tier1_run` / `factor_tier2_run` | factor-calculation | Tier run summary (WARNING); visible on Railway by default; market_count, factors_stored, duration_seconds. |
| `factor_health_ok` | factor-calculation | fresh_pct >= expected threshold; healthy. Includes `coverage_window` field. |
| `factor_coverage_warmup` | factor-calculation | Service startup; no Tier 2 yet; low coverage expected. (INFO; not an error.) |
| `low_factor_coverage` | factor-calculation | fresh_pct < expected threshold; see §3.2. Check `coverage_window` field (post_tier2, tier2_overdue). |
| `factor_health_check_no_data` | factor-calculation | No in-scope markets (open, liquidity >= 100); ensure data-collection has populated markets. |
