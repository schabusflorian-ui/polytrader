# Railway Audit — Follow-up Root-Cause Fixes

**Date:** 2026-02-22  
**Scope:** Log-derived issues (§2.6) and compatibility/performance. Per CLAUDE.md: EXECUTE for obvious bugs with clear solutions.

---

## 1. Resolution monitor — slug support and “Market not found”

**Issues:** `invalid_market_id_format` (slug rejected), `resolution_check_failed` (Market not found when ID was slug/condition_id).

**Root cause:** Only DB slug lookup was used; slugs not yet in DB were rejected. When effective_id came from slug (e.g. condition_id), `get_market(effective_id)` could fail if Gamma expects numeric ID.

**Changes (execution/polymarket/resolution_monitor.py):**
- When `_resolve_to_numeric_market_id` returns None and `market_id` looks like a slug (contains `-`, not `0x`), call `gamma_client.get_market_by_slug(market_id)`.
- If slug data is returned, parse once and use that market for status/DB/settlement; set `effective_id` from parsed `market.id` or response `conditionId`/`condition_id`.
- Use slug-fetched market directly (no second `get_market` call) to avoid “Market not found” when ID format differs.

**Compatibility:** Callers can pass numeric ID or slug; condition_id-only paths unchanged.

---

## 2. Signal engine — factor_enrichment_failed (Session binding)

**Issue:** `factor_enrichment_failed`: "Instance &lt;MarketFactorScoreModel ...&gt; is not bound to a Session".

**Root cause:** `factor_override` could be a detached ORM model (session already closed). Accessing attributes then triggered lazy load and the “not bound to a Session” error.

**Changes (signals/polymarket/signal_engine.py):**
- When `factor_override` is present, wrap attribute extraction in try/except.
- On any exception (e.g. detached instance), set `factor_scores = None` and fall back to the existing DB query path in a new session.
- Use `datetime.now(timezone.utc)` and normalize `factor_score_date` to UTC-aware for age_minutes so naive/aware mix does not cause errors.

**Performance:** Fallback adds one DB query only when override is detached; normal path unchanged.

---

## 3. Tail position monitor — UTC-aware datetimes

**Issue:** Same class of bug as whale_demotion_check_failed: mixing offset-naive and offset-aware datetimes (e.g. `end_date` from DB vs `datetime.utcnow()`).

**Changes (orchestration/tail_position_monitor.py):**
- Replaced all `datetime.utcnow()` with `datetime.now(timezone.utc)` (and `default_factory` equivalent).
- Before `(end_date - now)`, normalize `end_date` to UTC-aware if it is naive.
- Fix `entry_date=... or datetime.now(timezone.utc)` to call the function: `datetime.now(timezone.utc)()`.

**Compatibility:** Behavior unchanged; avoids future “can’t subtract offset-naive and offset-aware” in this module.

---

## 4. Market discovery timeout

**Status:** No code change.

**Finding:** `market_discovery_timeout_seconds` already exists in config (default 600) and is used in `trading_loop.py` for the market_discovery task. If logs still show 300s timeout, set `MARKET_DISCOVERY_TIMEOUT_SECONDS=600` (or higher) in Railway.

---

## 5. Summary table

| Area              | Fix type        | File(s) |
|-------------------|-----------------|--------|
| Resolution slug   | Slug + Gamma fallback | resolution_monitor.py |
| Factor enrichment | Detached fallback + UTC | signal_engine.py |
| Tail position     | UTC-aware datetimes   | tail_position_monitor.py |
| Market discovery  | Config already 600s   | (none) |

---

## 6. Not changed in this pass

- **PositionRepository list_open:** tail_position_monitor already uses `get_all_active_positions()`; no change.
- **Trading loop async/sync:** Only `with self.database.session()` found at line 575 (sync); no `async with` on sync manager in current code.
- **Execution/Kelly/Risk P0s:** Not re-audited; see 000_AUDIT_INDEX.md and confirm with sponsor which are fixed (input 13).

---

## 7. Audit contribution rules (AGENT_AUDIT_CONTRIBUTION.md §2)

- **Report:** This report is in `docs/audit/RAILWAY_AUDIT_FOLLOWUP_FIXES.md`. Agent 5 report: `docs/audit/RAILWAY_AUDIT_AGENT5_CLEANUP_REPORT.md`. No other agent’s report was edited.
- **Issues:** Proposed/updated in [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md): new row M-038 (data-collection entrypoint); M-027 set to done (resolution slug path). Other fixes map to existing done rows (M-018, M-015, M-022); Fix PR/commit to be set when sponsor opens PR.
- **Fixes:** Implemented as above; test suite run (tail_position_monitor, whale_monitoring_service, ResolutionMonitor integration, SignalEngine attribution, resolution slug path smoke). Master Issue List updated: status done, Fix PR/commit placeholder; one Changelog line added per contribution rules.
- **Sign-off:** Do **not** merge to `main` until the sponsor has signed off (Changelog line in MASTER_ISSUE_LIST or PR approval per [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §3).
