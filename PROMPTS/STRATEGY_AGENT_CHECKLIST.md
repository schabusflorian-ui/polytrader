# Strategy Development Agent - Completion Checklist

Use this checklist to ensure your strategy is complete and ready for deployment.

## Pre-Implementation

- [ ] Strategy description reviewed and understood
- [ ] Data requirements identified
- [ ] Dependencies identified and documented
- [ ] Strategy type determined (stateless vs stateful)
- [ ] Key parameters defined

## Implementation

### Code Quality
- [ ] Strategy class extends `BaseStrategy`
- [ ] `name` property returns unique strategy name
- [ ] `version` property returns version string
- [ ] `analyze()` method implemented
- [ ] `is_stateful` property set correctly
- [ ] If stateful: `update_state()` and `reset_state()` implemented
- [ ] All parameters have default values
- [ ] Type hints included for all methods
- [ ] Docstrings for all methods and classes

### Functionality
- [ ] Strategy logic implemented correctly
- [ ] Handles missing data gracefully (returns empty signals)
- [ ] Handles insufficient data (checks data length)
- [ ] Error handling comprehensive (try/except where needed)
- [ ] Logging included for important events
- [ ] Returns valid `StrategyResult` in all cases
- [ ] Confidence scores calculated appropriately (0.0 to 1.0)
- [ ] Signals generated only when conditions are met

### Data Usage
- [ ] Uses available data sources correctly
- [ ] Checks data availability before using
- [ ] Handles optional data (external_data) gracefully
- [ ] Uses pre-computed indicators when available
- [ ] Imports extended indicators if needed
- [ ] Uses helper utilities for cross-outcome analysis (if applicable)

## Registration

- [ ] Strategy registered in `StrategyRegistry`
- [ ] Auto-registration works (if using auto-register)
- [ ] Default configuration provided
- [ ] Description provided
- [ ] Tags provided (for categorization)
- [ ] Strategy discoverable via `registry.get_all_strategies()`
- [ ] Strategy instantiable via `registry.create_instance()`

## Testing

- [ ] Unit tests created in `tests/unit/test_[strategy_name].py`
- [ ] Tests cover basic functionality
- [ ] Tests cover edge cases (no data, insufficient data)
- [ ] Tests cover error conditions
- [ ] Tests use sample data fixtures
- [ ] All tests passing
- [ ] Strategy passes `StrategyValidator.validate()`
- [ ] Performance benchmarked (< 100ms target)

## Integration

- [ ] Works with `SignalEngine` (tested)
- [ ] Compatible with `SignalAggregator`
- [ ] Works with `SignalToOrderPipeline`
- [ ] Integrates with `PolymarketRiskManager`
- [ ] If stateful: State persistence works with `StrategyStateManager`

## Documentation

- [ ] Strategy class has comprehensive docstring
- [ ] All parameters documented
- [ ] Usage examples provided
- [ ] Strategy logic explained
- [ ] Known limitations documented
- [ ] Performance characteristics documented

## Dependencies

- [ ] `REQUIREMENTS.md` created in strategy directory
- [ ] All data requirements listed
- [ ] External dependencies flagged
- [ ] Framework enhancements flagged (if any)
- [ ] Dependencies prioritized (High/Medium/Low)
- [ ] Blocking dependencies identified
- [ ] Dependencies communicated to relevant agents

## Code Review

- [ ] Code follows project conventions (see `CONVENTIONS.md`)
- [ ] No hardcoded values (use parameters)
- [ ] No TODO comments (complete implementation)
- [ ] No print statements (use logger)
- [ ] Imports organized correctly
- [ ] No unused imports
- [ ] Code is readable and well-structured

## Deployment Readiness

- [ ] Strategy works in backtesting
- [ ] Strategy works in paper trading (if tested)
- [ ] Performance metrics acceptable
- [ ] No critical errors in logs
- [ ] Strategy health monitoring works
- [ ] Strategy performance tracking works

## Final Verification

- [ ] Strategy discoverable: `registry.get_all_strategies()` includes it
- [ ] Strategy instantiable: `registry.create_instance(name)` works
- [ ] Strategy executable: `strategy.analyze()` works with sample data
- [ ] Strategy validatable: `StrategyValidator.validate()` passes
- [ ] Strategy testable: Unit tests pass
- [ ] Strategy documentable: Documentation complete

## Handoff

When complete, provide:
1. Strategy implementation file
2. Unit test file
3. Documentation
4. REQUIREMENTS.md (if dependencies exist)
5. Brief summary of strategy and status

---

## Quick Reference

### File Locations
- Strategy: `src/polytrader/signals/polymarket/strategies/[strategy_name]/`
- Tests: `tests/unit/test_[strategy_name].py`
- Requirements: `src/polytrader/signals/polymarket/strategies/[strategy_name]/REQUIREMENTS.md`

### Key Imports
```python
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
```

### Registration
```python
from polytrader.signals.polymarket.strategies.auto_register import register_strategy_from_class

register_strategy_from_class(
    registry=registry,
    strategy_class=YourStrategy,
    default_config={"param1": 10},
    description="Your description",
    tags=["tag1", "tag2"],
)
```
