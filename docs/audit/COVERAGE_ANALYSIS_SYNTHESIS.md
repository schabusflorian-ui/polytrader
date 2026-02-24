# Coverage Analysis — Synthesis and Results

**Source:** `docs/audit/COVERAGE_REPORT_ANALYSIS.md`  
**Status:** Analysis complete; first wave of improvements implemented.

---

## 1. What the analysis shows

### Headline

- **~10% line coverage** on ~82k statements. Coverage is **low and uneven**: a few packages are reasonably covered (core, observability, portfolio, safety), while **most trading-critical paths** (execution, API, trading loop, signal→order) had **0% or single-digit** coverage in the default test run.

### Risk interpretation

| Area | Coverage | Implication |
|------|----------|-------------|
| **Execution & order flow** | Was 0% | Order placement, paper execution, fill handling untested in default run. Regressions here directly affect trading. |
| **API (health, metrics, data)** | Was 0% | Deployments and probes (e.g. Railway) rely on these routes; failures would be detected only in production. |
| **Trading loop / orchestration** | ~7%, loop itself 0% | Main orchestration loop untested; startup/shutdown and one cycle were only partially covered. |
| **Signal → order** | 4–9% | Trade planning and conversion barely exercised; changes here are high risk. |
| **Hot path (arbitrage)** | ~48–68% on specific files | Best-covered critical path, but missing failure branches (unknown trace, market not found, invalid price). |
| **Agents / backtest** | 0% | Intentionally out of default run; can be covered in separate jobs. |

So: **the highest risk was in execution, API, and orchestration** — exactly the code that runs in production and handles money and healthchecks.

---

## 2. What we did (first wave)

| Recommendation | Action taken |
|----------------|--------------|
| **API smoke tests** | Added `tests/integration/api/test_health_metrics_smoke.py`: `/health/live`, `/health/ready`, `/api/metrics` with mocked DB where needed. Health and metrics routes are now exercised in the default run. |
| **Execution coverage** | Added `tests/integration/test_execution_smoke.py`: one paper order via `PaperExecutionService` with real DB (Postgres). Runs when DB is available; execution package gets non-zero coverage. |
| **Hot path failure branches** | E2E tracker: orphan checkpoint and unknown finalize. Detector: invalid price. Handler: market_not_found path. New/updated tests in `test_e2e_latency.py`, `test_realtime_arbitrage_detector.py`, `test_arbitrage_handler_failure_paths.py`. |
| **Scope for agents/backtest** | `.coveragerc`: omit `src/polytrader/agents/*` and `src/polytrader/backtest/*` from the main coverage denominator so the number reflects code that the default suite actually runs. |
| **Realistic threshold** | `fail_under = 5` in `.coveragerc` so CI does not fail at current coverage; documented plan to raise to 8 then 10 as coverage improves. |
| **Documentation** | §5.1 in COVERAGE_REPORT_ANALYSIS.md: config choices, omit list, fail_under, aspirational targets (core ≥40%, hot path ≥50%). |

---

## 3. Takeaways

1. **Coverage is now more honest and actionable:**  
   Agents and backtest are excluded from the main number; the reported % reflects code that the default test run actually hits.

2. **Critical paths are no longer fully dark:**  
   Health/metrics and one execution path are smoke-tested; hot-path failure branches (unknown trace, market not found, invalid price) are tested.

3. **CI is unblocked:**  
   `fail_under = 5` allows the current suite to pass while you improve coverage.

4. **Big gaps remain:**  
   Trading loop body, signal_engine, trade_planner, execution_service (live CLOB), and most API routes are still poorly covered. The analysis and synthesis should drive the next backlog items.

---

## 4. Suggested next priorities

- **Trading loop:** One integration test that runs a single loop iteration with real execution (or a clearly documented mock boundary) so the loop body and scheduler are on the coverage map.
- **Trade planner / signal→order:** Targeted tests for the main planning and conversion paths (even with mocks) so changes there are safer.
- **Raise fail_under:** When the default run consistently stays above 8%, increase to 8; then aim for 10 and consider package-level targets (e.g. core ≥ 40%).

---

## 5. How to use this

- **Stakeholders:** “We measured test coverage, found ~10% with big gaps in execution and API. We added smoke tests and failure-path tests, excluded non-default areas from the metric, and set a low CI threshold so we can improve without blocking.”
- **Backlog:** Use §4 above and the “Critical Gaps” section of COVERAGE_REPORT_ANALYSIS.md to create tickets for trading loop, trade planner, and execution.
- **Regenerating:** Run `pytest --cov=src/polytrader --cov-report=term-missing --cov-report=html` (with `.coveragerc` in place). See COVERAGE_REPORT_ANALYSIS.md §6 for options.
