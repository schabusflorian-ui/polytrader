# Railway 3rd Party Audit — Agent 5 Cleanup Report

**Agent:** Cleanup & hygiene  
**Date:** 2026-02-22  
**Plan:** [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) §3 Agent 5  
**Links:** [migrations/README.md](../../migrations/README.md), [.cursor/audit/000_AUDIT_INDEX.md](../../.cursor/audit/000_AUDIT_INDEX.md), [CODE_ORGANIZATION.md](../CODE_ORGANIZATION.md)

---

## 1. Log-derived issue fixed: whale_demotion_check_failed

**Issue (§2.6):** `whale_demotion_check_failed`: "can't subtract offset-naive and offset-aware datetimes" in `analytics.factors.whale_monitoring_service` (called from `WhaleActivityTracker.check_demotions()`).

**Root cause:** In `src/polytrader/analytics/factors/whale_activity_tracker.py`, `now = datetime.utcnow()` is offset-naive while `state.last_activity_timestamp` loaded from PostgreSQL can be offset-aware, causing subtraction to raise.

**Fix applied:**
- Use `datetime.now(timezone.utc)` everywhere instead of `datetime.utcnow()`.
- Before subtracting, normalize timestamps with a small helper `_as_utc(dt)` that leaves aware datetimes unchanged and assigns `timezone.utc` to naive ones (treating them as UTC).
- All default_factory / assignment timestamps in this file are now UTC-aware.

**Files changed:** `src/polytrader/analytics/factors/whale_activity_tracker.py`

---

## 2. Data-collection entrypoint (input 12)

**Finding:** `railway.toml` referenced `scripts/core/start/start_data_collection.py`, which **does not exist** in the repo. Only `scripts/start_data_collection.sh` (cross-platform collector) and `scripts/core/start/start_unified_collection.py` (Polymarket OHLCV/orderbook/discovery) exist. The deployment script `deployment/railway/start-data-collection.sh` already runs bootstrap, migrations, then `start_unified_collection.py` with tiered orderbook config.

**Fix applied:**
- **railway.toml** data-collection service:
  - `startCommand` changed from `python scripts/core/start/start_data_collection.py` to `bash deployment/railway/start-data-collection.sh`.
  - `watchPatterns` updated to reference `start_unified_collection.py` and `start-data-collection.sh` instead of the non-existent script.
  - Comment added documenting that the canonical entry is `start_unified_collection.py` via `start-data-collection.sh`.

---

## 3. Migration cleanup list (keep / merge / archive / remove)

### 3.1 Summary

| Category | Count | Action |
|----------|--------|--------|
| **Keep (production)** | All non-SQLite, non-duplicate | Run on Railway as-is |
| **Skip by run-migrations** | SQLite-only, TimescaleDB-only (no fallback) | Already skipped; keep files for local/sqlite dev |
| **Duplicate / variant** | 040 (2), 026 (4) | Keep both 040; document 026 variants |
| **Obsolete to archive** | None recommended without DB applied list | Defer until Agent 1 provides applied list |

### 3.2 Naming and ordering

- **Convention:** Migrations use numeric prefix (e.g. `001_`, `006b_`, `025c_`). README recommends timestamp-based for new: `YYYYMMDD_NNN_description.sql`.
- **Ordering:** `deployment/railway/run-migrations.py` sorts by numeric prefix then suffix; ordering is deterministic. Letter suffixes (e.g. `006b`, `014b`, `025c`) are intentional for ordering.
- **Total files:** 85 `.sql` files in `migrations/`.

### 3.3 Duplicates and variants

| Files | Notes | Recommendation |
|-------|--------|----------------|
| `040_insider_detection_v2.sql`, `040_insider_detection_v2_no_timescale.sql` | TimescaleDB vs non-TimescaleDB variant. run-migrations runs both; _no_timescale records dependency on 040_insider_detection_v2.sql. | **Keep both.** Document in migrations/README which env runs which. |
| `026_add_cross_platform_tables.sql`, `026_add_cross_platform_tables_pg.sql`, `026_add_cross_platform_tables_sqlite.sql` | PG vs SQLite variants; `026_add_cross_platform_tables.sql` may be generic or legacy. | **Keep.** run-migrations skips SQLite; PG variant runs on Railway. No change without schema review. |
| `025_add_alternative_data_tables.sql`, `025_add_alternative_data_tables_sqlite.sql` | Same pattern. | **Keep.** |

### 3.4 SQLite-only (skipped on Railway)

- run-migrations skips any filename containing `sqlite` and SQL containing `randomblob`, `autoincrement` (without `serial`).
- These are kept for local/SQLite development. **No remove** recommended.

### 3.5 Recommended migration add/remove list (for Agent 1 handoff)

- **Add:** None recommended by Agent 5; index/schema additions are Agent 1 scope.
- **Remove/archive:** None without list of applied migrations and confirmation that a file is unused on any environment.
- **Merge:** Do not merge 040 or 026 variants; they serve different backends.

---

## 4. Dead / duplicate code list (paths and actions)

### 4.1 RegimeDetector (per audit index and 009_regime_detector_duplicates.md)

| Location | Status | Action |
|----------|--------|--------|
| `signals/polymarket/regime_detector.py` | **Canonical** | **KEEP** — Single source of truth. |
| `risk/polymarket/dynamic_limits.py` | Uses canonical RegimeDetector (import from signals) | **KEEP** — Already consolidated per 012_portfolio_risk_findings. |
| `backtest/regime_detector.py` | Separate implementation; used by `campaign_runner.py`, backtest scripts, tests | **CONSOLIDATE LATER** — Audit 009 recommended delete; codebase still imports it. Prefer: enhance signals RegimeDetector for backtest use, then migrate campaign_runner and delete backtest version. |
| `risk/polymarket/kelly/regime_detector.py` | Exists? | Grep shows kelly/engine.py imports `from polytrader.signals.polymarket.regime_detector import RegimeDetector` — no separate kelly/regime_detector.py in repo. **N/A.** |
| `analytics/factors/regime_detector.py` | **MarketRegimeDetector** (different class name) | **KEEP** — Factor-focused; not a duplicate of RegimeDetector. |

**Action list:**
- **Short term:** No file deletion. Document that backtest/regime_detector.py is the remaining duplicate to consolidate (see 009, 024).
- **Later:** Implement Phase 2–4 of 009_regime_detector_duplicates.md (enhance signals version, update backtest/campaign_runner, then remove backtest/regime_detector.py).

### 4.2 Scripts and entrypoints

| Path | Used in production? | Action |
|------|----------------------|--------|
| `scripts/core/start/start_data_collection.py` | **Does not exist** | N/A — railway.toml fixed to use start-data-collection.sh. |
| `scripts/start_data_collection.sh` | Referenced by check_collector_status.sh; cross-platform collector | **KEEP** — Dev/cross-platform use. |
| `scripts/core/start/start_unified_collection.py` | Yes (via start-data-collection.sh) | **KEEP** — Primary Polymarket data collection. |
| `deployment/railway/start-data-collection.sh` | Yes (railway.toml after fix) | **KEEP** — Canonical data-collection entry on Railway. |
| `deployment/railway/start-whale-monitoring.sh` | Yes (whale-monitoring service) | **KEEP** — Runs migrations then start_whale_monitoring_service.py. |
| `deployment/railway/start-whales.sh` | Yes (polytrader-whales service) | **KEEP** — Bootstrap + start_whale_tracking.py. |

### 4.3 Unused / obsolete scripts (candidates for later cleanup)

- Scripts under `scripts/railway/`, `scripts/utils/`, `scripts/backtest/` are mixed dev/ops; no removal recommended without owner confirmation.
- `scripts/test_websocket_filtering.py` is untracked (per plan §1.1); treat as dev/test, not production.

---

## 5. Config and script audit (railway.toml and start commands)

### 5.1 railway.toml corrections applied

| Service | Before | After |
|---------|--------|--------|
| **data-collection** | startCommand: `python scripts/core/start/start_data_collection.py` (file missing) | startCommand: `bash deployment/railway/start-data-collection.sh`; watchPatterns updated. |

### 5.2 Start commands verified (all other services)

| Service | startCommand | Verified |
|---------|--------------|----------|
| api | run-migrations + uvicorn :8080 | OK |
| paper-trading | start_paper_trading_with_monitoring.py | OK |
| factor-calculation | run-migrations + start_factor_calculation_service.py | OK |
| orderbook-collection | start_orderbook_collection.py --mode snapshot ... | OK |
| insider-detection | run-insider-detection.py | OK |
| polytrader-whales | run-migrations + start-whales.sh | OK |
| whale-monitoring | start-whale-monitoring.sh | OK |
| polytrader-intelligence | start_intelligence_service.py | OK |
| backup-daily / backup-weekly | scheduled_backup.sh | OK |
| backtest | run_research_railway.py | OK (replicas=0) |
| data-collection | start-data-collection.sh | **Fixed** (was broken path) |

### 5.3 Env vars (consistency)

- CACHE_TYPE, REDIS*: Documented in railway.toml comments; no mismatch found.
- DATABASE_URL: Used by all services that need DB; internal URL from §2.1b for inside Railway.
- No config changes recommended beyond the data-collection fix above.

---

## 6. Summary and handoff

- **Whale datetime bug:** Fixed in `whale_activity_tracker.py` (UTC-aware timestamps and normalized subtraction).
- **Data-collection entrypoint:** Corrected in railway.toml to use `bash deployment/railway/start-data-collection.sh`.
- **Migrations:** No removals recommended without applied list; 040/026 variants kept; SQLite-only files kept for dev.
- **Dead/duplicate code:** RegimeDetector — backtest version remains; consolidation deferred to 009 plan. No script deletions.
- **Config/script audit:** Only data-collection start command corrected; other services verified.

**Deliverables produced:**
1. Migration cleanup list: keep all; document 040/026 variants and SQLite skip behavior.
2. Dead/duplicate code list: RegimeDetector consolidation path and script usage table.
3. Config and script audit: railway.toml data-collection fix and start-command verification table.
