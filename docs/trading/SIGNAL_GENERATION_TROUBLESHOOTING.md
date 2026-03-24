# Signal Generation Troubleshooting

This doc helps diagnose why paper trading (or the full pipeline) produces **no signals** or **fewer than expected**. We've had recurring issues in this area; the paper trading script now prints a **Signal generation health** block each cycle to spot them.

---

## What the health block shows (each cycle)

After every cycle you'll see:

```
📋 Signal generation health:
   Markets: 100 total | 95 with outcomes | 5 without outcomes
   Strategy calls: 280 | results: 0 with signals | 280 empty | 0 None
   ℹ️  All results had empty signals (strategies ran but found no opportunities)
```

- **Markets with/without outcomes** — Strategies require `market_data.all_outcomes` (list of Outcome objects). If the Gamma API returns markets without `outcomes` / `clobTokenIds`, we can't set `all_outcomes` and strategies return empty immediately.
- **Strategy calls** — Number of `strategy.analyze(market, market_data, context)` invocations.
- **results: X with signals | Y empty | Z None** — How many results had at least one non-NEUTRAL signal, had `signals=[]`, or were `None`.
- **Exceptions** — Any exception in the loop (with up to 5 sample messages).

---

## Past issues and how to interpret them

### 1. **Missing `all_outcomes`** (strategies return empty immediately)

- **Symptom:** `markets_without_outcomes` > 0, or many markets but strategies never see outcomes.
- **Cause:** Paper trading (or data pipeline) built `MarketData` without setting `market_data.all_outcomes`. Strategies check `if not market_data.all_outcomes` and return `signals=[]`.
- **Fix:** Ensure we set `market_data.all_outcomes` from the market's `outcomes` / `clobTokenIds` / prices (see deploy script: outcome_objects from mock_market.outcomes).

### 2. **Wrong result attribute** (`result.signal` vs `result.signals`)

- **Symptom:** Strategies *do* return signals but the orchestrator never counts or displays them.
- **Cause:** Code expected `result.signal` (singular). `StrategyResult` only has `result.signals` (list).
- **Fix:** Use `result.signals` and iterate; count only non-NEUTRAL directions.

### 3. **Gamma API shape** (events vs markets, nested outcomes)

- **Symptom:** `markets_total` > 0 but `markets_with_outcomes` = 0.
- **Cause:** API returns events (or a different structure) where `outcomes` / `clobTokenIds` live under a nested `markets` array or different keys.
- **Fix:** Align parsing in the deploy script (and any data loader) with the actual API response; log a sample `market_dict` if unsure.

### 4. **Exceptions inside strategy.analyze**

- **Symptom:** `exceptions` > 0 and sample messages in the health block.
- **Cause:** Bug in a strategy, or missing data (e.g. attribute on market_data), or DB/network in a strategy.
- **Fix:** Use the logged strategy name and market_id; run with `--debug-signals` or `SIG_GEN_DEBUG=1` for more context. Fix the strategy or data shape.

### 5. **`'PaperTradingOrchestrator' object has no attribute 'db'` (340 exceptions, 0 strategy calls)**

- **Symptom:** Every cycle reports 340 exceptions, 0 strategy calls, sample message `'PaperTradingOrchestrator' object has no attribute` (truncated).
- **Cause:** The deploy script used `self.db` (undefined) and passed it to `OHLCVBarRepository`; the orchestrator only has `self.database`. Also, `OHLCVBarRepository` expects a SQLAlchemy `Session`, not a `Database`, and the method is `get_recent`, not `get_recent_bars`.
- **Fix:** Use `self.database` and open a session: `with self.database.session() as session:` then `OHLCVBarRepository(session)` and `ohlcv_repo.get_recent(...)`.

### 6. **All results empty (no exceptions, outcomes present)**

- **Symptom:** `result_with_signals` = 0, `result_empty_signals` = strategy_invocations, `markets_with_outcomes` > 0.
- **Cause:** Strategies are running and have outcomes but their logic (thresholds, filters, OHLCV, whale data, etc.) finds no opportunities.
- **Next step:** Run with `--debug-signals`; check strategy thresholds and optional data (OHLCV, whale_activity). Consider temporarily relaxing a strategy's filters to confirm it *can* emit signals.

---

## Verbose logging

- **CLI:** `python scripts/core/deploy/deploy_all_agents_paper_trading.py --debug-signals`
- **Env:** `SIG_GEN_DEBUG=1` (or `true` / `yes`)

This logs every strategy call: `strategy`, `market_id`, `signal_count`, `had_all_outcomes`. Use it to see which (strategy, market) pairs get outcomes but still return 0 signals.

---

## Quick checklist when signals are zero

1. Check **Signal generation health**: `markets_with_outcomes` vs `markets_total`.
2. If many markets have no outcomes → fix API parsing / `all_outcomes` population.
3. If `exceptions` > 0 → fix the reported strategy/market or data.
4. If all results are empty but outcomes exist → run with `--debug-signals`, then inspect strategy logic and optional data (OHLCV, whale, etc.).
