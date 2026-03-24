# Strategy Registry API for Backtesting

## Overview

The Strategy Registry provides a unified interface for discovering, registering, and instantiating trading strategies. This is essential for CLI and batch execution where strategies must be dynamically discovered and loaded.

## Requirements Met

✅ **Register all strategies in StrategyRegistry**  
✅ **Provide strategy metadata (name, version, parameters)**  
✅ **Ensure strategies implement BaseStrategy interface**  
✅ **Backtest Engine Integration**

## Core Components

### 1. StrategyRegistry

The main registry for strategy management.

#### Key Methods

**`get_all_strategies() -> list[StrategyMetadata]`**
- Returns all registered strategies with full metadata
- Used by backtest engine to discover available strategies
- Each metadata includes: name, version, parameters, description, tags

**`create_instance(name: str, config: dict | None = None) -> BaseStrategy`**
- Creates a strategy instance from registry
- Merges provided config with defaults
- Used by backtest engine to instantiate strategies

**`register(strategy_class, default_config, description, tags, name)`**
- Registers a strategy class with metadata
- Extracts name and version from strategy instance
- Stores default configuration parameters

**`list_all() -> list[str]`**
- Returns list of strategy names (for backward compatibility)

**`get_strategy_info(name: str) -> dict | None`**
- Returns complete strategy information including:
  - name
  - version
  - description
  - tags
  - parameters (default config)
  - is_stateful flag

### 2. BaseStrategy Interface

All strategies must implement:

```python
class BaseStrategy(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        """Unique strategy identifier."""
        pass
    
    @property
    @abstractmethod
    def version(self) -> str:
        """Strategy version for tracking."""
        pass
    
    @abstractmethod
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Main strategy execution method."""
        pass
```

### 3. Auto-Registration

The `auto_register` module provides utilities for automatic strategy discovery:

**`auto_register_strategies(registry, module_path)`**
- Scans a Python module for BaseStrategy subclasses
- Automatically extracts metadata (name, version, parameters)
- Registers all found strategies

**`get_default_registry() -> StrategyRegistry`**
- Returns a registry with all example strategies pre-registered
- Recommended for CLI and batch execution

## Usage Examples

### CLI/Batch Execution

```python
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.backtest.engine import BacktestEngine

# Get registry with all strategies registered
registry = get_default_registry()

# List all available strategies
strategies = registry.get_all_strategies()
for strategy_meta in strategies:
    print(f"{strategy_meta.name} v{strategy_meta.version}")
    print(f"  Parameters: {strategy_meta.get_parameters()}")

# Create strategy instance for backtesting
strategy = registry.create_instance("trend_following", config={"short_period": 10})

# Run backtest
engine = BacktestEngine()
result = engine.run_backtest(
    strategies=[strategy],
    start_date=datetime(2024, 1, 1),
    end_date=datetime(2024, 12, 31),
    initial_capital=Decimal("10000"),
)
```

### Manual Registration

```python
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.examples.trend_strategy import TrendFollowingStrategy

registry = StrategyRegistry()

# Register with metadata
registry.register(
    strategy_class=TrendFollowingStrategy,
    default_config={"short_period": 5, "long_period": 20},
    description="Trend following using MA crossover",
    tags=["trend", "momentum"],
)

# Get strategy info
info = registry.get_strategy_info("trend_following")
print(info)
# {
#     "name": "trend_following",
#     "version": "1.0.0",
#     "description": "Trend following using MA crossover",
#     "tags": ["trend", "momentum"],
#     "parameters": {"short_period": 5, "long_period": 20},
#     "is_stateful": False
# }
```

### Backtest Engine Integration

The backtest engine uses strategies directly:

```python
# Strategies are passed as list[BaseStrategy]
strategies = [
    registry.create_instance("trend_following"),
    registry.create_instance("mean_reversion"),
]

engine = BacktestEngine()
result = engine.run_backtest(
    strategies=strategies,
    start_date=start_date,
    end_date=end_date,
    initial_capital=initial_capital,
)
```

## Strategy Metadata

Each registered strategy includes:

- **name**: Unique identifier (from `strategy.name`)
- **version**: Version string (from `strategy.version`)
- **description**: Human-readable description
- **tags**: Categorization tags
- **parameters**: Default configuration parameters
- **is_stateful**: Whether strategy maintains state

## Integration Points

### BacktestCLI

The CLI automatically registers all strategies on initialization:

```python
cli = BacktestCLI()
# All strategies are already registered via get_default_registry()

# List strategies
strategies = cli.list_strategies()

# Get strategy info
info = cli.get_strategy_info("trend_following")

# Get all strategies with metadata
all_strategies = cli.get_all_strategies()
```

### API Routes

The API routes use the registry for strategy discovery:

```python
from polytrader.api.routes.strategies import get_registry

registry = get_registry()
strategies = registry.get_all_strategies()
```

## Verification

To verify strategies are properly registered:

```python
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

registry = get_default_registry()

# Check all strategies implement BaseStrategy
for strategy_meta in registry.get_all_strategies():
    assert issubclass(strategy_meta.strategy_class, BaseStrategy)
    assert hasattr(strategy_meta.strategy_class(), 'name')
    assert hasattr(strategy_meta.strategy_class(), 'version')
    assert hasattr(strategy_meta.strategy_class(), 'analyze')
    print(f"✅ {strategy_meta.name} v{strategy_meta.version}")
```

## Summary

All requirements are met:

1. ✅ **Register all strategies**: Auto-registration via `get_default_registry()`
2. ✅ **Strategy metadata**: Name, version, parameters via `StrategyMetadata`
3. ✅ **BaseStrategy interface**: Enforced via abstract methods
4. ✅ **Backtest Engine uses**:
   - ✅ `StrategyRegistry.get_all_strategies()` - Returns all strategies with metadata
   - ✅ `StrategyRegistry.create_instance()` - Creates strategy instances
   - ✅ `BaseStrategy.analyze()` - Strategy execution method

The system is ready for CLI and batch execution!
