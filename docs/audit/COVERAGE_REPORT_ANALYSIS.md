# Test Coverage Report Analysis

**Generated from:** `pytest` run with `--cov=src/polytrader` (default test suite)  
**Total:** 82,706 statements, 74,226 missed → **~10% line coverage**

---

## 1. Executive Summary

- **Overall coverage is low (10%)** and uneven. Large parts of the codebase (agents, api, backtest, execution, monitoring, ml, strategy) have **0%** coverage from the current test run.
- **Best-covered areas** (by package): `core` (~36%), `observability` (~37%), `portfolio` (~30%), `safety` (~29%). These are where tests and/or import paths already exercise code.
- **~384 files** have **0%** coverage; a large share of total statements (~53k+) sit in fully uncovered files.
- **Critical for trading:** Execution, risk, signals, and orchestration are either 0% or single-digit covered; the hot path (arbitrage handler, latency tracker) is partially covered (~48–68% on specific files) but most of the surrounding stack is not.

---

## 2. Coverage by Top-Level Package

| Package         | Approx. coverage | Notes |
|-----------------|-----------------|--------|
| **core**        | ~36%            | Config, models, exceptions, circuit_breaker, latency_tracker, retry, types used by tests. |
| **observability** | ~37%          | Metrics, trading_metrics; middleware/tracing less covered. |
| **portfolio**    | ~30%            | Models, strategy_context, theta_decay; optimizer/rebalancing low. |
| **safety**      | ~29%            | Config, audit_logger, drawdown_monitor; many safety_* routes untouched. |
| **risk**        | ~17%            | Edge models, bet_sizing, kelly config; risk_manager, enforcer, kelly engine largely 0%. |
| **data**        | ~16%            | Storage (models, DB, repos), ingestion, polymarket clients partially hit. |
| **signals**     | ~9%             | realtime_arbitrage_detector, market_filter, strategy_context; signal_engine, trade_planner, strategies mostly 0%. |
| **analytics**   | ~9%             | Factor calculator, some factor/IC code; whale/insider/bias stacks 0%. |
| **orchestration** | ~7%           | events, arbitrage_handler; trading_loop, lifecycle, scheduler largely 0%. |
| **agents**      | 0%              | No tests in default run hitting agent code. |
| **api**         | 0%              | No API route tests in default run (or not run). |
| **backtest**    | 0%              | Backtest engine/runner not exercised. |
| **execution**   | 0%              | Execution service, paper execution, CLOB path not exercised. |
| **intelligence** | 0%             | Intelligence API/collector not exercised. |
| **ml**          | 0%              | ML/orderbook features not exercised. |
| **monitoring**  | 0%              | Alert delivery, critical path monitor not exercised. |
| **strategy**    | 0%              | Strategy/arbitrage_signals not exercised. |

---

## 3. Well-Covered Files (≥50% and non-trivial)

- **core:** `config.py` (66%), `circuit_breaker.py` (59%), `exceptions.py` (79%), `models.py` (65%), `models_polymarket.py` (74%), `types.py` (73%), `latency_tracker.py` (48%).
- **data/storage:** `models.py` (95%), `database.py` (62%), `backtest_models.py`, `factor_models.py`, `ic_models.py`, `trader_models.py` (100%).
- **observability:** `metrics.py` (52%), `trading_metrics.py` (58%).
- **orchestration/hot_paths:** `arbitrage_handler.py` (57%).
- **risk:** `bet_sizing_interface.py` (97%), `edge_estimation_models.py` (85%), `safety/config.py` (90%), `strategy_context.py` (95%), `strategy_result.py` (76%).
- **signals:** `realtime_arbitrage_detector.py` (68%), `base_strategy.py` (51%), `market_data.py` (100%).

These are the modules where the current test suite (unit + integration + performance) actually runs a meaningful share of the code.

---

## 4. Critical Gaps (Trading & Reliability)

- **Execution path:** `execution_service`, `paper_execution`, `position_sync`, `order_reconciliation` → 0%. Order placement and fill handling are not covered by tests in this run.
- **Trading loop:** `trading_loop.py` → 0%. The main orchestrator loop is untested.
- **API layer:** All `api/routes/*` → 0%. Health, data, risk, strategies, etc. are not hit by the default suite.
- **Signal → order:** `signal_engine`, `trade_planner`, `signal_to_order` → 4–9%. Core planning and conversion are barely covered.
- **Agents:** Full agent stack (autonomous_agent, competition, backtest_runner, etc.) → 0%.
- **Backtest:** Engine, simulator, campaign_runner → 0%. No backtest coverage in this run.

---

## 5. Recommendations

1. **Run (or add) API tests** so that `api/routes` gets at least smoke coverage (health, data, metrics).
2. **Target execution and trading loop** with integration tests (paper execution + one full loop cycle) so execution and orchestration coverage is non-zero.
3. **Keep raising coverage on hot path:** arbitrage_handler, latency_tracker, realtime_arbitrage_detector are already partially covered; add tests for the missing branches and failure paths.
4. **Decide scope for agents/backtest:** If agents and backtest are run only in separate jobs or locally, consider excluding them from the main coverage denominator or adding a dedicated coverage run so the report reflects reality.
5. **Set a realistic threshold:** With 10% overall, a strict fail-under threshold would block CI. Prefer package- or directory-level thresholds (e.g. `core` ≥ 40%, `execution` ≥ 20% once tests exist) rather than a single global 10% target.

### 5.1 Coverage configuration (implemented)

- **Config file:** `.coveragerc` in the repo root.
- **Omit from denominator:** `src/polytrader/agents/*` and `src/polytrader/backtest/*` are omitted from the main coverage run so the reported percentage reflects production code that is exercised by the default test suite. Agents and backtest can be covered in separate runs or CI jobs if desired.
- **Global fail-under:** `fail_under = 5` so CI does not fail at current overall coverage; increase (e.g. to 8, then 10) as coverage improves.
- **Aspirational targets (not enforced):** `core` ≥ 40%, `observability` ≥ 35%, hot path (`arbitrage_handler`, `latency_tracker`, `realtime_arbitrage_detector`) ≥ 50%. These can be added as package-level limits in `.coveragerc` or a dedicated coverage job once baselines are met.

---

## 6. How to Regenerate

```bash
pytest --cov=src/polytrader --cov-report=term-missing --cov-report=html
# Optional: exclude slow/optional tests
# pytest -m "not performance and not slow" --cov=src/polytrader --cov-report=term-missing
```

Open `htmlcov/index.html` for a file-by-file view. This analysis can be re-run after adding tests or changing the default test selection.
