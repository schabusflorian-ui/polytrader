# Backtest Shakedown Report

**Date:** 2026-02-02T18:27:22.486906
**Period:** 2026-01-24 to 2026-01-25

## Summary

- Strategies tested: 5
- Completed: 4
- Failed: 1
- Total runtime: 135.6s

## Timing Analysis

- Average backtest time: 27098ms
- Projected full run (40 strategies): 1083.9s

## Errors

### imbalance_reversion

```
Strategy init failed: Cannot create strategy instance 'imbalance_reversion': __init__() got an unexpected keyword argument 'extreme_imbalance_ratio'
Traceback (most recent call last):
  File "/Users/florianschabus/polytrader/src/polytrader/signals/polymarket/strategies/strategy_registry.py", line 266, in create_instance
    instance = metadata.strategy_class(**merged_config)
TypeError: __init__() got an unexpected keyword argument 'extreme_imbalance_ratio'

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/Users/florianschabus/polytrader/scripts/backtest/strategy_tournament.py", line 201, in run_single_strategy
    strategy = registry.create_instance(strategy_name)
  File "/Users/florianschabus/polytrader/src/polytrader/signals/polymarket/strategies/strategy_registry.py", line 277, in create_instance
    raise ValueError(f"Cannot create strategy instance '{name}': {e}")
ValueError: Cannot create strategy instance 'imbalance_reversion': __init__() got an unexpected keyword argument 'extreme_imbalance_ratio'

```

## Next Steps

- Fix 1 failing strategies
- Run quick tournament: `python scripts/backtest/strategy_tournament.py --quick`
