# Audit executive summary (Step B)

**Purpose:** One-page view for stakeholders: current state, top risks, and top improvements. Source: [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) after Step A consolidation.

---

## Current state

- **P0 open:** 4 issues (Kelly engine, Smart Router, Risk Manager x2, async/sync mixing).
- **P1 open:** 9 issues (Risk Enforcer x2, Trading Loop tests, Edge Calculator, Risk Manager x2, stale subscriptions, low_factor_coverage, paper fallback, ML orderbook).
- **P2 open:** 8 issues (signal latency scope, websocket logging, pre-existing tests, log retention, Intelligence cache/timeout/enrichment/session scope).
- **Done awaiting sign-off:** 5 (M-016, M-019, M-025, M-035, M-049) — see [AUDIT_SIGNOFF_QUEUE.md](AUDIT_SIGNOFF_QUEUE.md).
- **Done and merged / verified on main:** 30+ (M-001–M-004, M-015, M-018, M-020, M-022–M-024, M-026, M-027, M-029, M-036–M-038, M-047, M-048, M-050, etc.).

---

## Top 10 risks

1. **M-005 — Kelly Engine:** Undefined variables (effective_entry_price, current_regime, etc.); risk of wrong position sizing.
2. **M-006 — Smart Router:** market.midpoint AttributeError; execution can fail at order placement.
3. **M-007 / M-008 — Risk Manager:** undefined adjusted_risk; time_to_close/3600 TypeError (timedelta division); risk checks may be wrong or crash.
4. **M-021 — Async/sync mixing:** 17+ P0 usages (e.g. async with db.session()); can cause TypeError or blocking in API/scripts.
5. **M-009 / M-010 — Risk Enforcer:** position calculation ignores order side (SELL bug); drawdown check failures silently ignored.
6. **M-012 — Edge Calculator:** Missing instance variables; edge/risk calculations may be incorrect.
7. **M-013 / M-014 — Risk Manager:** position calculation ignores order side; order mutation in validate_order.
8. **M-017 — Stale subscriptions:** subscription_health_check 96%+; data freshness and strategy decisions at risk.
9. **M-034 — low_factor_coverage:** fresh_pct=0.0; signals may use stale or missing factors.
10. **M-028 — Paper fallback:** Execution service paper fallback not explicit/configurable in production; risk of unintended paper trading.

---

## Top 5 improvements

1. **Sign off and merge the 5 in the queue** — M-016 (latency), M-019 (discovery timeout), M-025 (Postgres retry), M-035 (Intelligence API async), M-049 (orderbook timestamp). Owner: sponsor; use [AUDIT_SIGNOFF_QUEUE.md](AUDIT_SIGNOFF_QUEUE.md).
2. **Fix P0 risk/execution (M-005, M-006, M-007, M-008)** — Kelly, Smart Router, Risk Manager so position sizing and execution are correct. Owner: TBD.
3. **Fix async/sync (M-021)** — Resolve remaining async-with-sync-session and blocking calls in API/scripts. Owner: TBD.
4. **Fix Risk Enforcer and Edge Calculator (M-009, M-010, M-012)** — Position side and drawdown handling; edge calculator instance variables. Owner: TBD.
5. **Harden data/signals (M-017, M-034)** — Stale subscriptions and low_factor_coverage; ensure factor-calculation and data-collection are healthy and configurable. Owner: TBD.

---

## Where to look

- **Full list and status:** [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md)
- **Sign-off process:** [AUDIT_SIGNOFF_QUEUE.md](AUDIT_SIGNOFF_QUEUE.md), [AUDIT_FIX_VALIDATION.md](AUDIT_FIX_VALIDATION.md)
- **What to fix next (order):** [AUDIT_PRIORITIZED_BACKLOG.md](AUDIT_PRIORITIZED_BACKLOG.md)
- **Fix workflow:** [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md)
