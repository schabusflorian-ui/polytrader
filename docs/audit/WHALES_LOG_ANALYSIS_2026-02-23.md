# Whales service log analysis (Railway) — 2026-02-23

**Source:** Polytrader Whales service logs (Railway), ~15:22 UTC 2026-02-22 through ~08:00 UTC 2026-02-23.

---

## Critical: daily performance calculation fails at midnight UTC

- **When:** At **00:00:00 UTC** the service runs “Starting daily trader performance calculation…”, then immediately **“Performance calculation failed”**.
- **Error:**  
  `psycopg2.errors.UndefinedColumn: column "composite_rank" does not exist`  
  in table `trader_performance_history`.
- **Failing code:**  
  `scripts/analysis/calculate_trader_performance.py` (line ~254):  
  `SELECT total_pnl, win_rate, composite_rank FROM trader_performance_history WHERE ...`
- **Effect:**  
  - `whale_tracking_stats` shows `errors=1`, `performance_calculations=0` for the rest of the run.  
  - Whale collection and flow metrics keep succeeding; only the daily trader performance job is broken.

---

## Root cause

- The script expects a column **`composite_rank`** on **`trader_performance_history`**.
- The Railway DB schema for that table did **not** have `composite_rank` (table was created or last altered before this column was added).
- Schema repair on startup did not add this column (it was not in `SCHEMA_REPAIR_SQL`).

---

## Fix applied

- **Schema repair:** Added to `deployment/railway/bootstrap-database.py` in `SCHEMA_REPAIR_SQL`:  
  `ALTER TABLE trader_performance_history ADD COLUMN IF NOT EXISTS composite_rank INTEGER`  
  so the next Whale service restart (or any service that runs bootstrap repair) will add the column on Railway and the midnight performance job can succeed.

---

## Non‑critical (no action)

- **“Factor script not found (populate_agent04_factors); skipping factor generation”** (at :23 each hour): factor generation is intentionally skipped when the script is absent; `factor_generations=0` is expected. Not a failure.
- Whale collection (25 addresses, 900 s) and flow metrics (300 s) complete successfully throughout.

---

## References

- Failing script: `scripts/analysis/calculate_trader_performance.py` (SELECT/INSERT use `composite_rank`).
- Canonical table definition: `scripts/core/start/init_trader_tables.py` (`trader_performance_history` with `composite_rank INTEGER`).
- Railway bootstrap/repair: `deployment/railway/bootstrap-database.py` (`SCHEMA_REPAIR_SQL`).
