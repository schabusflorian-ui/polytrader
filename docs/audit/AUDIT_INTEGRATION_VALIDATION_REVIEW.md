# Audit: integration testing & validation review

**Purpose:** Identify which done fixes still need integration/E2E or validation, and which items are concerning before sign-off or production. Use this alongside [AUDIT_FIX_VALIDATION.md](AUDIT_FIX_VALIDATION.md) and the sign-off queue.

---

## 1. Needs integration testing or validation

These fixes have **unit tests only** (or manual-only verification). At least one **integration or E2E/smoke** run is recommended before treating them as fully validated.

### High priority (execution / risk / money path)

| ID | Title | Current verification | Recommended validation |
|----|--------|----------------------|-------------------------|
| **M-002** | Execution Service fail-open risk validation | Unit: tests/unit/execution/ | Run **integration**: `pytest tests/integration/test_trade_execution_integration.py` or `test_trade_lifecycle.py`; confirm risk rejection path in a full flow. |
| **M-003** | Execution Service paper fallback on CLOB failure | Unit only | Same as M-002; confirm paper fallback is only used when configured and CLOB fails. |
| **M-006** | Smart Router market.midpoint fallback | Unit: test_smart_router.py (fallback “already in” code) | Run **integration** that places an order through the router (e.g. execution integration or paper trading); confirm no AttributeError and fallback path works. |
| **M-007** | Risk Manager adjusted_risk | Unit + comment (adjusted_risk “only in legacy branch”) | Run **integration**: `pytest tests/unit/risk/` and `tests/integration/test_risk_enforcement.py` or risk monitoring integration; confirm no undefined adjusted_risk in any code path. |
| **M-008** | Risk Manager time_to_close / 3600 | Unit: test_risk_manager.py | Same as M-007; confirm timedelta/float handling in a flow that uses time_to_close. |
| **M-013 / M-014** | Risk Manager position side & order mutation | **Tests only; “behavior already correct”** | Run **integration** that exercises Risk Manager in a full order flow (e.g. test_risk_enforcement / trade planning); confirm BUY/SELL and no mutation in validate_order. |
| **M-005** | Kelly Engine init block / NameError | Unit: test_kelly_engine_core.TestKellyInitBlockRegression | Run **integration**: `pytest tests/integration/risk/test_kelly_edge_cases.py` (if not skipped) or `test_kelly_engine.py` / `test_kelly_end_to_end.py`; confirm no NameError in real usage. |

### Medium priority (signals / data / API)

| ID | Title | Current verification | Recommended validation |
|----|--------|----------------------|-------------------------|
| **M-016** | high_latency — bulk upsert, tail flush, factor DTO | Unit: signal_engine / signal -v | **E2E/smoke:** One paper trading cycle; confirm no `high_latency_detected` (or lower latency). Optional: `tests/performance/test_e2e_latency.py` or `test_trading_cycle_performance.py` if they hit signal path. |
| **M-019** | market_discovery timeout (max_markets, batch_size) | **Manual:** run discovery; check scheduler logs | **Smoke:** Run discovery once (scheduler or script); confirm completion within timeout and no 300s hang. Document result or add to runbook. |
| **M-025** | Postgres session retry on OperationalError | **Manual:** run paper loop; check DB logs | **Smoke:** Run paper loop (or integration with DB); confirm no “Connection reset by peer” (or retry recovers). Document or add to runbook. |
| **M-035** | Intelligence API asyncio.to_thread | Unit: api or intelligence 52 passed | **Smoke:** One GET to an intelligence endpoint; confirm no blocking/timeout. Optional: `pytest tests/integration/test_intelligence_api.py` if it exists. |
| **M-049** | Orderbook /markets/active timestamp | Manual / pytest orderbook routes | **Smoke:** GET /orderbook/markets/active; confirm response shape and only recent markets (timestamp filter). Optional: `tests/integration/test_orderbook_integration.py`. |
| **M-041** | Intelligence discovery timeout | Unit: test_intelligence_discovery_timeout.py | **Smoke:** Trigger discovery (orchestrator); confirm it respects timeout and does not hang. |
| **M-017** | Stale subscriptions (pipeline_stale_threshold_seconds) | Unit + integration test_data_ingestion, test_pipeline_monitor | **Validation:** Confirm threshold is configurable and record_message (or equivalent) is wired in the running pipeline; one run with subscription health check. |
| **M-034** | low_factor_coverage runbook | Unit: test_factor_calculation_service; runbook in docs/audit | **Validation:** Follow runbook once (factor-calculation + data-collection); confirm factor health improves or document env-specific limits. |

### Lower priority (docs / tests / deployment)

| ID | Title | Current verification | Recommended validation |
|----|--------|----------------------|-------------------------|
| **M-038** | Data-collection entrypoint (railway.toml) | Manual deploy | **Deploy:** Deploy data-collection service on Railway; confirm start command and no wrong path. |
| **M-040** | Intelligence cache not shared | Docs only (INTELLIGENCE_SERVICE.md, INTELLIGENCE_API.md) | None (documentation fix). Optional: manual health check that cold vs warm behavior is as documented. |

---

## 2. Concerning items

These need extra attention before or at sign-off: “tests only” / “already correct” fixes, manual-only verification, or open issues that affect production behavior.

### “Tests only” or “behavior already correct”

| ID | Concern | Action |
|----|--------|--------|
| **M-006** | Smart Router: fix is “fallback already in smart_router”; only tests were added. | Confirm in code that `order.price or Decimal("0.5")` (or equivalent) is on the path that would have raised AttributeError; run one integration that hits the router. |
| **M-009** | Risk Enforcer: “logic already correct, tests added.” | Integration already run (test_risk_enforcement 339 passed). Optional: run test_drawdown_protection or test_drawdown_position_closure to stress drawdown path. |
| **M-010** | Risk Enforcer: “block-on-exception already in code, test added.” | Same as M-009; integration gives confidence. |
| **M-013 / M-014** | Risk Manager: “Tests only; behavior already correct per 008.” | No production code change; risk is that 008 was wrong. Run integration that exercises Risk Manager (position side, validate_order) in a full flow; consider one manual check of BUY/SELL and order mutation. |
| **M-007** | Risk Manager: “comment” + regression tests; adjusted_risk “only in legacy branch.” | Ensure no code path in main uses undefined adjusted_risk; grep + integration run. |

### Manual-only verification (easy to skip)

| ID | Concern | Action |
|----|--------|--------|
| **M-019** | Verification is “manual: run discovery; check scheduler logs.” | At least one documented run (who, when, outcome); add to runbook or Changelog. |
| **M-025** | Verification is “manual: run paper loop; check DB logs.” | Same: one documented run; if possible, run integration that uses DB under load. |
| **M-049** | “Manual / pytest orderbook routes.” | Run prescribed pytest; one manual GET to /markets/active; document. |

### Execution / risk (real-money impact)

| ID | Concern | Action |
|----|--------|--------|
| **M-002** | Fail-open → fail-closed: must not allow orders when risk check fails. | Integration test that explicitly triggers risk limit and confirms order rejected (no fail-open). |
| **M-003** | Paper fallback: must not silently switch to paper in production. | Confirm env/config to disallow paper fallback in production (see M-028); integration that simulates CLOB failure and checks behavior. |
| **M-028** | **Still open.** Paper fallback not yet explicit/configurable for production. | Implement and test; then integration + env check so production never falls back to paper unintentionally. |

### Open / unresolved

| ID | Concern | Action |
|----|--------|--------|
| **M-043** | Intelligence analyzer/collector session scope (DetachedInstance risk). **Still open.** | Can cause runtime errors when entities are used outside session; fix or defer with documented risk. |
| **M-051** | Log retention/export for compliance. **Open.** | Design/ops decision; no runtime risk but compliance gap until decided and documented. |

---

## 3. Summary

| Category | Count | Next step |
|----------|--------|-----------|
| **Needs integration/E2E or smoke** | 15+ (M-002, M-003, M-005–M-008, M-013, M-014, M-016, M-019, M-025, M-035, M-049, M-041, M-017, M-034, M-038) | Run recommended validation per table above; document or add to runbook. |
| **Concerning (“tests only” / “already correct”)** | 5 (M-006, M-009, M-010, M-013, M-014, M-007) | Confirm code path + integration; M-009/M-010 already have integration. |
| **Manual-only verification** | 3 (M-019, M-025, M-049) | One documented run each; add to runbook. |
| **Execution/risk (real-money)** | M-002, M-003, M-028 | Integration for M-002/M-003; implement M-028 and test. |
| **Open and concerning** | M-043 (DetachedInstance), M-028 (paper fallback) | Fix or document risk; implement M-028. |

**Suggested order before sign-off:**  
1) Run integration/smoke for M-002, M-003, M-006, M-007, M-008, M-013, M-014, M-005.  
2) Run smoke for M-016, M-019, M-025, M-035, M-049; document.  
3) Then proceed with sign-off queue; for “tests only” items, note in Changelog that integration was run (and which suite).
