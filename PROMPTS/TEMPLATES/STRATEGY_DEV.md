# Strategy Development Template
> Develop a new trading strategy: design, implement, register, test, backtest, evaluate.

## Pre-Load These Files

1. `src/polytrader/signals/polymarket/strategies/base_strategy.py` -- interface to implement
2. `src/polytrader/signals/polymarket/strategies/strategy_result.py` -- return type from `analyze()`
3. `src/polytrader/signals/polymarket/strategies/market_data.py` -- input data container
4. `src/polytrader/signals/polymarket/strategies/strategy_registry.py` -- registration system
5. `docs/ref/GOTCHAS.md` -- read G-001 through G-005 (backtesting data traps)
6. `docs/BIAS_PREVENTION_GUIDE.md` -- mandatory for any backtesting work
7. `PROMPTS/STRATEGY_AGENT_QUICK_REFERENCE.md` -- imports, patterns, code templates

## Gotchas for This Task

- **G-001**: `market.liquidity` is CURRENT, not historical. Resolved markets = 0. Never use in backtest filters.
- **G-002**: Use `volume_total` for ranking/filtering -- it's cumulative and survives resolution.
- **G-003**: `outcome.price` in DB is static. For backtesting, update from OHLCV bar close prices.
- **G-004**: Empty `bar_ts_index` causes fallback to ALL markets at every timestamp.
- **G-005**: Prefetched outcomes are shared instances -- mutation is OK for price updates.
- **G-040**: `min_confidence` default is 0.5, research_runner overrides to 0.05. Set explicitly outside research.

## Decision Gates

| ASK before proceeding | EXECUTE autonomously |
|-----------------------|---------------------|
| Strategy concept and approach (before coding) | Implementing approved design |
| Parameter ranges and risk profile | Writing unit tests |
| New data dependencies or external APIs | Running backtests |
| Novel position sizing or exit rules | Registration in StrategyRegistry |

## Workflow

1. **Design**: document strategy name, alpha hypothesis, target market conditions, risk profile.
2. **Implement**: create class extending `BaseStrategy` in `src/polytrader/signals/polymarket/strategies/`.
   - Implement: `name`, `version`, `analyze(market, market_data, context) -> StrategyResult`
   - Handle missing/insufficient data gracefully (return empty StrategyResult)
   - Use `Decimal` for all money/price calculations
3. **Register**: call `registry.register()` with `strategy_class`, `default_config`, `description`, `tags`.
4. **Unit test**: create `tests/unit/test_[name].py`:
   - Happy path with sufficient data
   - No data available
   - Insufficient data (too few bars)
   - Edge cases (extreme prices, zero volume)
5. **Backtest**: run walk-forward research:
   ```
   python scripts/research/run_strategy_research.py --strategy [name]
   ```
6. **Evaluate**: check results against thresholds:
   - `overfitting_score < 1.5` (train/test ratio)
   - Minimum 50 trades in OOS period
   - `oos_sharpe > 0.3` for deployability
   - No look-ahead bias detected

## Verification Checklist

- [ ] Strategy extends `BaseStrategy` and implements `analyze()`
- [ ] `analyze()` returns `StrategyResult` in ALL code paths (including error/no-data)
- [ ] Uses `Decimal` for money, not `float`
- [ ] Handles missing data without crashing
- [ ] Registered in `StrategyRegistry` with config + tags
- [ ] Unit tests pass: `pytest tests/unit/test_[name].py -v`
- [ ] No `market.liquidity` in backtest filters (G-001)
- [ ] No look-ahead bias (only uses data available at decision time)
- [ ] No `print()` statements (use `logger`)

## Anti-Patterns

- **DO NOT** use `market.liquidity` for backtest filtering (G-001: always 0 for resolved markets)
- **DO NOT** hardcode parameters -- use config dict for tunable values
- **DO NOT** skip bias checks in backtesting
- **DO NOT** use `float` for money or prices -- use `Decimal`
- **DO NOT** assume data exists -- always check `market_data.ohlcv` is not None/empty
