# F6 — Retention Policy Report

**Audit:** Railway 3rd Party Audit (Focused Agent F6)  
**Role:** Data retention and table growth audit  
**Date:** 2026-02-22  
**Plan reference:** [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) §4b, [RAILWAY_AUDIT_FOCUSED_AGENT_PROMPTS.md](RAILWAY_AUDIT_FOCUSED_AGENT_PROMPTS.md) F6  

**Contribution:** This report is written under [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §2: own file in `docs/audit/`; proposed issues below for consolidation into [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md). No merge to `main` until sponsor sign-off.

---

## 1. Executive summary

- **Is retention needed?** **Yes.** Without retention, `orderbook_snapshots` reaches ~1M rows in roughly **3–4 days** at current Railway config; `ohlcv_bars` and `market_context` grow to 1M in weeks to ~2 months. Storage, query performance, backup size, and cost all benefit from a defined retention policy.
- **Current state:** Retention is **not active on Railway** today. Migration `014_add_retention_policies.sql` only applies when **TimescaleDB** is present; Railway PostgreSQL typically does not have TimescaleDB, so the migration skips and no DB-level retention runs.
- **What is in place:** **Application-level retention** exists only for **market_context** (90-day cleanup, daily, from the paper-trading scheduler). The high-growth tables `orderbook_snapshots`, `ohlcv_bars`, and `trades` have **no application-level retention** and rely entirely on migration 014 when TimescaleDB is available.

---

## 2. Migration 014 and platform behavior

**File:** `migrations/014_add_retention_policies.sql`

- Retention is implemented only when **TimescaleDB** is present (`pg_extension` check). If TimescaleDB is not installed, the migration raises notices and returns without adding policies.
- **Railway:** The migration explicitly documents: *"This is expected on Railway PostgreSQL without TimescaleDB."* So on Railway, **retention policies are not active**.
- **Policies when active:**
  - `orderbook_snapshots`: 1 year
  - `ohlcv_bars`: 2 years
  - `trades`: 2 years

**Dependency:** Migration **004_timescaledb_hypertables.sql** must be run first (converts these tables to hypertables). Without TimescaleDB, 004 also skips; 014 then has no hypertables to attach retention to.

---

## 3. High-growth tables and when they hit ~1M rows

| Table | Estimated rows/day | ~1M rows in | Retention today |
|-------|--------------------|-------------|------------------|
| **orderbook_snapshots** | ~288k–576k | **~2–4 days** | None on Railway (014 inactive) |
| **ohlcv_bars** | ~10k–50k+ | **~3–8 weeks** | None on Railway |
| **trades** | 100s–1000s | **months–years** | None on Railway |
| **market_context** | ~10k–25k | **~1.5–3 months** | **90 days** (app-level, daily cleanup) |

**Assumptions:**

- **orderbook_snapshots:** Railway `orderbook-collection` runs `--mode snapshot --interval 60 --limit 200` (railway.toml). Up to 200 markets × 2 outcomes × 1 snapshot per 60s ⇒ ~400/min ⇒ ~576k/day; conservative 288k/day ⇒ ~3.5 days to 1M. Migrations README notes "1000s per second per market" for high-frequency scenarios; at current config it is still the fastest-growing table.
- **ohlcv_bars:** Migrations README: "1 per timeframe per market/outcome". Multiple timeframes (e.g. 1h, 4h, 1d) × active markets × 2 outcomes. Example: 500 markets × 2 outcomes × 24 (1h bars/day) ≈ 24k/day ⇒ ~42 days to 1M; with more timeframes or markets, sooner.
- **trades:** README: "100s-1000s per day" ⇒ 1M in ~3 years at 1k/day to ~3 months at 10k/day.
- **market_context:** Tier1 (100 markets every 15 min) + Tier2 (active markets every 60 min). Roughly 100×4×24 + N×24 per day; with N≈500 ⇒ ~21k/day ⇒ ~48 days to 1M. **Already capped by 90-day app retention** (see below).

---

## 4. Application-level retention in place

### 4.1 market_context (90 days)

- **Implementation:** `context_storage.cleanup_old_records(retention_days)` deletes from `market_context` where `calculated_at < cutoff` (cutoff = now − 90 days). Default `retention_days = 90`, overridable via `market_context_retention_days` in settings.
- **Call path:** `market_context_service.cleanup_old_records(90)` → `storage.cleanup_old_records(retention_days)`.
- **Scheduling:** Paper-trading service schedules `market_tasks.cleanup_market_context_task` daily (interval 86400 s). So **market_context** is the only high-growth table with active retention on Railway.

**Relevant code:**

- `src/polytrader/analytics/context/context_storage.py` (cleanup_old_records, DELETE FROM market_context)
- `src/polytrader/analytics/context/market_context_service.py` (cleanup_old_records)
- `src/polytrader/orchestration/scheduled_tasks/market_tasks.py` (cleanup_market_context_task, default 90 days)
- `src/polytrader/orchestration/trading_loop.py` (scheduler adds market_context_cleanup daily)

### 4.2 Other retention

- **Backup scripts:** `scripts/backup/backup_database.py` has `--retention-days` for **backup file** cleanup (e.g. `--cleanup --retention-days 7`). This does not affect table retention.
- **orderbook_snapshots, ohlcv_bars, trades:** No application-level retention in the codebase; only migration 014 when TimescaleDB is present.

---

## 5. Is retention needed?

**Yes.**

- **Storage:** Unbounded growth increases disk usage and can hit Railway or backup limits.
- **Query performance:** Large tables slow down scans and aggregations (e.g. factor calculation, backtest data loads) unless properly partitioned and pruned.
- **Backup size and cost:** Daily/weekly backups grow with DB size; retention keeps backups smaller and cheaper.
- **Operational risk:** Very large tables increase vacuum/analyze time and the impact of schema or index changes.

**Highest priority:** **orderbook_snapshots**, because it reaches 1M rows in a few days and has no retention on Railway today.

---

## 6. Downsides and risks

- **Loss of history:** Deleting or dropping old data reduces backtest range, audit trail, and compliance evidence. Mitigation: define retention by use case (e.g. 1 year for orderbook for research, 2 years for OHLCV/trades) and document.
- **One-off mistakes:** Wrong interval (e.g. days vs months), wrong table, or running retention in a way that locks tables for long. Mitigation: use parameterized policies, test on staging, and have a runbook.
- **Compliance/audit:** If regulators or internal policy require a minimum retention (e.g. 7 years for trades), deletion must respect that. Recommendation: document requirements before shortening retention.
- **Archive vs delete:** Pure delete is simple but irreversible. Archive-to-cold-storage (e.g. S3/GCS) before delete preserves history for rare use cases but adds pipeline and cost; consider only for trades or key audit tables if required.

---

## 7. Considerations

- **TimescaleDB vs plain Postgres:**  
  - **With TimescaleDB:** Migration 014 adds retention policies; 004 must have been run so tables are hypertables. This is the cleanest approach (automatic, time-based, no app code).  
  - **Without TimescaleDB (e.g. Railway default):** 014 does nothing. You must either enable TimescaleDB on Railway (if available) or implement **application-level retention** for the key tables.

- **Compliance/audit:** Confirm whether trades (or any table) have a minimum retention period. Align policy with that.

- **Runbook for changing retention:**  
  - TimescaleDB: `remove_retention_policy` / `add_retention_policy` (see comments in 014).  
  - App-level: change `retention_days` or equivalent and redeploy; consider feature flag or env var.

- **1M-row vs time-based:** Time-based (e.g. "keep 90 days") is usually better: it’s predictable and aligns with backtest/audit needs. A 1M-row cap can be used as a safety valve but may cut off history mid-period; prefer time-based as primary.

- **market_context:** Migration 041 comments suggest "Keep detailed context for 90 days, then aggregate" and "Implement via scheduled job or TimescaleDB policy." The **scheduled job is already implemented** (90-day cleanup). No change required for this table unless you want a different window or aggregation.

---

## 8. Recommendations

1. **Decide platform path**
   - **Option A:** Enable **TimescaleDB** on Railway (if supported). Run migration 004 then 014 so retention runs automatically for `orderbook_snapshots` (1y), `ohlcv_bars` (2y), `trades` (2y). Verify with `timescaledb_information.jobs` (see 014 comments).
   - **Option B:** If TimescaleDB is not available, implement **application-level retention** for at least **orderbook_snapshots** (highest growth). For example: a scheduled job (e.g. daily) that deletes rows older than 90 days or 1 year, with the same care as `market_context` (parameterized, logged, tested). Optionally add similar retention for `ohlcv_bars` and `trades` if growth or backup size becomes an issue.

2. **Prioritize orderbook_snapshots**
   - Without retention, this table reaches ~1M rows in a few days. Either enable 014 (TimescaleDB) or add an app-level job (e.g. "DELETE FROM orderbook_snapshots WHERE timestamp < now() - interval '90 days'") with appropriate indexes and batch size to avoid long locks.

3. **Document and runbook**
   - Document which tables have retention, the policy (time-based and/or row cap), and how to change it (TimescaleDB commands or app config/env).
   - Add a short runbook: how to verify retention is active (TimescaleDB jobs vs app task logs), how to temporarily disable or adjust, and whom to check with for compliance before shortening retention.

4. **Keep market_context as-is**
   - 90-day application-level retention is already in place and scheduled. No change unless you need a different window or aggregation.

5. **Monitor growth**
   - Periodically check row counts and table sizes (e.g. `pg_total_relation_size`, or queries in migrations README) for `orderbook_snapshots`, `ohlcv_bars`, `trades`, and `market_context`, so you can confirm retention is effective and adjust if needed.

---

## 9. References

- **Migrations:** [migrations/014_add_retention_policies.sql](../../migrations/014_add_retention_policies.sql), [migrations/004_timescaledb_hypertables.sql](../../migrations/004_timescaledb_hypertables.sql), [migrations/README.md](../../migrations/README.md)
- **Docs:** [POSTGRESQL_SETUP.md](../POSTGRESQL_SETUP.md)
- **App retention:** `analytics/context/context_storage.py`, `analytics/context/market_context_service.py`, `orchestration/scheduled_tasks/market_tasks.py`, `orchestration/trading_loop.py`
- **Deployment:** [railway.toml](../../railway.toml) (orderbook-collection: snapshot 60s, limit 200)

---

## 10. Proposed issues for Master Issue List

For consolidation into [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md). A consolidator will assign IDs, deduplicate, and add a Consolidation log row.

| Title | Area | Priority | Suggested test suite / verification |
|-------|------|----------|-------------------------------------|
| Retention not active on Railway — orderbook_snapshots reaches ~1M rows in days; migration 014 only runs with TimescaleDB | data, ops | P1 | Enable TimescaleDB and run 004+014, or add app-level retention job; verify with `timescaledb_information.jobs` or retention task logs |
| Document retention policy and runbook (which tables, time-based policy, how to change, compliance check) | docs, ops | P2 | Doc review; runbook in docs/ or README |
| Application-level retention for orderbook_snapshots if TimescaleDB not available on Railway | data | P1 | Add scheduled job (e.g. DELETE older than 90d/1y); unit or integration test for cleanup; manual run on staging |
