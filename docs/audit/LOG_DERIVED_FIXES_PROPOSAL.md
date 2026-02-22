# Log-Derived Issues — Fixes Applied and Proposals

**Date:** 2026-02-22  
**Scope:** Signals (Agent 2), Data (Agent 1), Cleanup (Agent 5) from [FOLLOW_UP_ITEMS.md](FOLLOW_UP_ITEMS.md) §3.

**Audit contribution:** This report lives in `docs/audit/` (no other agent’s report edited). New/updated issues are in [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md); fixes were implemented, then marked done with Changelog lines. Do not merge to `main` until the sponsor has signed off. See [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §2 for rules.

---

## 1. Fixes applied in this pass

### 1.1 factor_enrichment_failed (Session binding) — FIXED

**Cause:** `trade_planner` pre-loaded factors with `get_latest_market_factors_batch()` then `session.expunge()`, so `signal_engine._enrich_context` received detached ORM. Accessing attributes triggered "Instance &lt;MarketFactorScoreModel&gt; is not bound to a Session".

**Fix:** In `src/polytrader/signals/polymarket/trade_planner.py`, the factor pre-load now converts each ORM model to a plain `MarketFactors` dataclass **inside** the session (copying all attributes used by signal_engine), and stores that in `factor_cache`. No expunge; the cache passed to `generate_signals` is `dict[str, MarketFactors]`, so no detached ORM reaches the signal engine.

---

### 1.2 whale_demotion_check_failed (offset-naive vs offset-aware) — FIXED

**Cause:** `whale_activity_tracker.check_demotions()` does `now - last_ts`. `now` is UTC-aware; `last_activity_timestamp` loaded from DB can be naive (e.g. Postgres `timestamp without time zone` or driver returning naive Python datetime).

**Fix:** In `src/polytrader/analytics/factors/whale_activity_tracker.py`:
- Added module-level `_as_utc(dt)` that returns `None` for `None`, or normalizes naive datetime to UTC-aware.
- In `initialize_from_database()`, all timestamp fields from the DB are normalized when building `WhaleActivityState`: `last_activity_timestamp=_as_utc(row.last_activity_timestamp)`, same for `last_position_change_timestamp` and `last_tier_change`.
- Removed the duplicate local `_as_utc` inside `check_demotions()`; the module-level helper is used there as well.

---

### 1.3 factor_calculation_service health check (naive/aware) — FIXED

**Cause:** `_check_factor_health()` used `datetime.utcnow() - row.oldest_score` / `row.newest_score`. If the DB returns timezone-aware timestamps, mixing with naive `utcnow()` can cause "can't subtract offset-naive and offset-aware" in other code paths; also best practice is UTC-aware throughout.

**Fix:** In `src/polytrader/analytics/factors/factor_calculation_service.py`:
- Use `datetime.now(timezone.utc)` for age calculation.
- Normalize `row.oldest_score` and `row.newest_score` to UTC-aware when they are naive before subtracting.

---

## 2. Proposals (not implemented or file not editable)

### 2.1 Stale subscriptions (subscription_health_check, 96%+ stale)

**Location:** `src/polytrader/data/ingestion/pipeline_monitor.py` (HeartbeatMonitor), `realtime_ingestion.py`.

**Proposed actions:**
1. **Ensure every message updates the right subscription:** In `realtime_ingestion.py`, `record_message(stream_type, sub_id)` is called with a `sub_id` that must match how subscriptions are registered. Verify that each WebSocket message that should count as “activity” calls `monitor.record_message(stream_type, subscription_id)` with the **same** `subscription_id` used when registering (e.g. per market/outcome or per channel).
2. **Configurable stale threshold:** Add a config/env (e.g. `PIPELINE_STALE_THRESHOLD_SECONDS`, default 60). Polymarket streams can be slow; consider 120–180s for production so normal quiet periods don’t flag as stale.
3. **On reconnect:** After WebSocket reconnect and re-subscribe, call `heartbeat.record_message(subscription_id)` for each re-subscribed stream so they’re not immediately reported stale.

---

### 2.2 market_discovery 300s timeout

**Current state:** `config.py` has `market_discovery_timeout_seconds` default **600**. The scheduler in `trading_loop.py` uses `self.settings.market_discovery_timeout_seconds` for the market_discovery task. If logs still show 300s, either an older deploy or another task (e.g. resolution_monitoring uses 300).

**Proposal:** On Railway, set `MARKET_DISCOVERY_TIMEOUT_SECONDS=600` (or 900) so discovery has enough time. No code change required if config is already 600.

---

### 2.3 Postgres "Connection reset by peer"

**Current state:** `src/polytrader/data/storage/database.py` already sets `pool_pre_ping=True` and `pool_recycle` (default 600s, overridable via `DB_POOL_RECYCLE_SECONDS`).

**Proposal:** If resets persist:
- Lower recycle: set `DB_POOL_RECYCLE_SECONDS=300` so connections are recycled more often.
- Ensure all services use the **internal** Postgres URL (`postgres.railway.internal:5432`) from within Railway.
- Check Railway Postgres idle timeout; align `pool_recycle` below it.

---

### 2.4 low_factor_coverage (fresh_pct=0.0)

**Cause:** Factor health check considers factors “fresh” if `score_date > NOW() - INTERVAL '2 hours'`. If the factor-calculation service hasn’t run or DB has no recent rows, fresh_pct is 0.

**Proposal (operational + optional code):**
- Ensure the **factor-calculation** service is running and tier jobs complete (tier1 every 15 min, etc.).
- Ensure **data-collection** is feeding markets so factor jobs have input.
- Optional: In factor_calculation_service, log at WARNING (not ERROR) when fresh_pct is 0 and total > 0 so it’s visible without being noisy; keep ERROR for fresh_pct &lt; 0.8 when total is large.

---

### 2.5 websocket_connection_closed (log enrichment)

**Location:** `src/polytrader/data/polymarket/websocket_client.py`.

**Proposal:** When catching `websockets.exceptions.ConnectionClosed`, log close code and reason for easier diagnosis:

```python
except websockets.exceptions.ConnectionClosed as e:
    logger.warning(
        "websocket_connection_closed",
        code=getattr(e, "code", None),
        reason=getattr(e, "reason", None),
    )
```

Reconnection logic already exists; this only improves observability.

---

### 2.6 high_latency_detected (signal_generation_sync 1.3–2.3s)

**Proposal:** See Agent 6 report: reduce markets/strategies per cycle, keep factor cache warm (factor pre-load is now fixed above), add P95/P99 metric and alert at 2s. No single code change; tuning and metrics.

---

## 3. Summary

| Issue | Status |
|-------|--------|
| factor_enrichment_failed | **Fixed** — trade_planner passes plain MarketFactors |
| whale_demotion_check_failed | **Fixed** — normalize timestamps in whale_activity_tracker |
| factor_calculation_service health check datetime | **Fixed** — UTC-aware now + normalize DB timestamps |
| Stale subscriptions | **Proposal** — verify record_message wiring, configurable threshold, heartbeat on reconnect |
| market_discovery timeout | **Proposal** — set env MARKET_DISCOVERY_TIMEOUT_SECONDS=600 |
| Postgres connection reset | **Proposal** — pool_recycle, internal URL |
| low_factor_coverage | **Proposal** — ensure factor + data-collection services run |
| websocket_connection_closed | **Proposal** — log code/reason (file was not editable in this pass) |
| high_latency_detected | **Proposal** — see Agent 6 (tuning + metrics) |
