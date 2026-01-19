# Strategy Framework API Reference

Complete API reference for the Polytrader strategy framework.

## Table of Contents

1. [Base Strategy Interface](#base-strategy-interface)
2. [Strategy Registry](#strategy-registry)
3. [Signal Engine](#signal-engine)
4. [Market Conditions](#market-conditions)
5. [Strategy Selector](#strategy-selector)
6. [Signal Aggregator](#signal-aggregator)
7. [Signal-to-Order Pipeline](#signal-to-order-pipeline)
8. [Performance Tracker](#performance-tracker)
9. [Configuration](#configuration)

## Base Strategy Interface

### `BaseStrategy`

Abstract base class for all trading strategies.

**Location**: `src/polytrader/signals/polymarket/strategies/base_strategy.py`

#### Properties

```python
@property
def name(self) -> str:
    """Unique strategy identifier."""
    
@property
def version(self) -> str:
    """Strategy version for tracking."""
    
@property
def is_stateful(self) -> bool:
    """Whether strategy maintains internal state. Default: False."""
```

#### Methods

```python
@abstractmethod
def analyze(
    self,
    market: Market,
    market_data: MarketData,
    context: StrategyContext,
) -> StrategyResult:
    """Analyze market and generate strategy result.
    
    Args:
        market: Market to analyze.
        market_data: Market data (OHLCV, orderbook, etc.).
        context: Strategy context (account, positions, risk limits).
    
    Returns:
        StrategyResult with signals, confidence, and metadata.
    """

def update_state(
    self,
    result: StrategyResult,
    outcome: TradeOutcome,
) -> None:
    """Update internal state based on trade outcome.
    
    Only called for stateful strategies.
    
    Args:
        result: Original strategy result.
        outcome: Trade outcome (profit/loss).
    """

def reset_state(self) -> None:
    """Reset strategy state.
    
    Only used for stateful strategies.
    """
```

## Strategy Registry

### `StrategyRegistry`

Manages strategy registration, discovery, and instantiation.

**Location**: `src/polytrader/signals/polymarket/strategies/strategy_registry.py`

#### Methods

```python
def register(
    self,
    strategy_class: Type[BaseStrategy],
    tags: Optional[list[str]] = None,
    config: Optional[dict] = None,
) -> None:
    """Register a strategy class.
    
    Args:
        strategy_class: Strategy class to register.
        tags: Optional tags for categorization.
        config: Optional default configuration.
    """

def get(self, name: str) -> Optional[Type[BaseStrategy]]:
    """Get registered strategy class by name.
    
    Args:
        name: Strategy name.
    
    Returns:
        Strategy class or None if not found.
    """

def list_available(
    self,
    market_conditions: Optional[MarketConditions] = None,
) -> list[str]:
    """List available strategy names.
    
    Args:
        market_conditions: Optional market conditions for filtering.
    
    Returns:
        List of strategy names.
    """

def create_instance(
    self,
    name: str,
    config: Optional[dict] = None,
) -> BaseStrategy:
    """Create strategy instance.
    
    Args:
        name: Strategy name.
        config: Optional configuration overrides.
    
    Returns:
        Strategy instance.
    
    Raises:
        StrategyNotFoundError: If strategy not found.
    """
```

#### Example

```python
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.examples import TrendFollowingStrategy

registry = StrategyRegistry()
registry.register(TrendFollowingStrategy, tags=["trend", "technical"])

strategy = registry.create_instance("trend_following", config={"short_period": 5})
```

## Signal Engine

### `SignalEngine`

High-performance engine for parallel signal generation.

**Location**: `src/polytrader/signals/polymarket/signal_engine.py`

#### Initialization

```python
def __init__(
    self,
    database: Database,
    max_workers: int = 10,
    enable_caching: bool = True,
    cache_ttl_seconds: int = 60,
):
    """Initialize signal engine.
    
    Args:
        database: Database instance.
        max_workers: Maximum parallel workers.
        enable_caching: Enable market data caching.
        cache_ttl_seconds: Cache TTL in seconds.
    """
```

#### Methods

```python
async def generate_signals(
    self,
    markets: list[Market],
    strategies: list[BaseStrategy],
    context: StrategyContext,
) -> list[StrategyResult]:
    """Generate signals asynchronously.
    
    Args:
        markets: Markets to analyze.
        strategies: Strategies to run.
        context: Strategy context.
    
    Returns:
        List of strategy results.
    """

def generate_signals_sync(
    self,
    markets: list[Market],
    strategies: list[BaseStrategy],
    context: StrategyContext,
) -> list[StrategyResult]:
    """Generate signals synchronously (for backtesting).
    
    Args:
        markets: Markets to analyze.
        strategies: Strategies to run.
        context: Strategy context.
    
    Returns:
        List of strategy results.
    """

def clear_cache(self) -> None:
    """Clear market data cache."""
```

#### Example

```python
from polytrader.signals.polymarket.signal_engine import SignalEngine

engine = SignalEngine(database=db, max_workers=10)

results = engine.generate_signals_sync(
    markets=[market1, market2],
    strategies=[strategy1, strategy2],
    context=context,
)
```

## Market Conditions

### `MarketConditions`

Analyzed market conditions for strategy selection.

**Location**: `src/polytrader/signals/polymarket/market_conditions.py`

#### Fields

```python
@dataclass
class MarketConditions:
    volatility: float  # 0.0 to 1.0
    trend_strength: float  # 0.0 to 1.0
    liquidity_level: str  # "high", "medium", "low"
    time_to_resolution: timedelta
    volume_profile: str  # "increasing", "decreasing", "stable"
    arbitrage_opportunities: bool
    market_regime: str  # "trending", "ranging", "volatile"
```

### `MarketConditionAnalyzer`

Analyzes markets to determine conditions.

#### Methods

```python
def analyze(self, market: Market) -> MarketConditions:
    """Analyze market conditions.
    
    Args:
        market: Market to analyze.
    
    Returns:
        Market conditions.
    """
```

#### Example

```python
from polytrader.signals.polymarket.market_conditions import MarketConditionAnalyzer

analyzer = MarketConditionAnalyzer()
conditions = analyzer.analyze(market)
```

## Strategy Selector

### `StrategySelector`

Meta-strategy for selecting optimal strategies.

**Location**: `src/polytrader/signals/polymarket/strategy_selector.py`

#### Methods

```python
def select_strategies(
    self,
    market: Market,
    market_conditions: MarketConditions,
) -> list[StrategySelection]:
    """Select optimal strategies for market conditions.
    
    Args:
        market: Market to analyze.
        market_conditions: Current market conditions.
    
    Returns:
        List of strategy selections with priority scores.
    """

def evaluate_strategy_fit(
    self,
    strategy: BaseStrategy,
    market_conditions: MarketConditions,
) -> float:
    """Evaluate how well strategy fits conditions.
    
    Args:
        strategy: Strategy to evaluate.
        market_conditions: Market conditions.
    
    Returns:
        Fit score (0.0 to 1.0).
    """
```

#### Example

```python
from polytrader.signals.polymarket.strategy_selector import StrategySelector

selector = StrategySelector(registry)
selections = selector.select_strategies(market, conditions)
```

## Signal Aggregator

### `SignalAggregator`

Combines signals from multiple strategies.

**Location**: `src/polytrader/signals/polymarket/signal_aggregator.py`

#### Methods

```python
def aggregate(
    self,
    results: list[StrategyResult],
    method: AggregationMethod = AggregationMethod.WEIGHTED_AVERAGE,
) -> list[AggregatedSignal]:
    """Aggregate signals from multiple strategies.
    
    Args:
        results: Strategy results to aggregate.
        method: Aggregation method.
    
    Returns:
        List of aggregated signals.
    """
```

#### Example

```python
from polytrader.signals.polymarket.signal_aggregator import SignalAggregator

aggregator = SignalAggregator()
aggregated = aggregator.aggregate(results)
```

## Signal-to-Order Pipeline

### `SignalToOrderPipeline`

Converts signals to executable orders.

**Location**: `src/polytrader/signals/polymarket/signal_to_order.py`

#### Initialization

```python
def __init__(
    self,
    bet_sizing_engine: Optional[BetSizingEngine],
    risk_manager: PolymarketRiskManager,
):
    """Initialize pipeline.
    
    Args:
        bet_sizing_engine: Optional bet sizing engine (Kelly criterion).
        risk_manager: Risk manager for validation.
    """
```

#### Methods

```python
def process_signal(
    self,
    signal: AggregatedSignal,
    context: StrategyContext,
) -> Optional[Order]:
    """Convert signal to order.
    
    Args:
        signal: Aggregated signal.
        context: Strategy context.
    
    Returns:
        Order or None if rejected by risk manager.
    """
```

#### Example

```python
from polytrader.signals.polymarket.signal_to_order import SignalToOrderPipeline

pipeline = SignalToOrderPipeline(
    bet_sizing_engine=None,  # Not implemented yet
    risk_manager=risk_manager,
)

order = pipeline.process_signal(aggregated_signal, context)
```

## Performance Tracker

### `StrategyPerformanceTracker`

Tracks strategy performance metrics.

**Location**: `src/polytrader/signals/polymarket/strategy_performance.py`

#### Methods

```python
def record_signal(
    self,
    strategy_name: str,
    signal: Signal,
) -> None:
    """Record signal generation.
    
    Args:
        strategy_name: Strategy name.
        signal: Generated signal.
    """

def record_trade_outcome(
    self,
    strategy_name: str,
    outcome: TradeOutcome,
) -> None:
    """Record trade outcome.
    
    Args:
        strategy_name: Strategy name.
        outcome: Trade outcome.
    """

def get_performance(
    self,
    strategy_name: str,
) -> StrategyPerformance:
    """Get performance metrics.
    
    Args:
        strategy_name: Strategy name.
    
    Returns:
        Performance metrics.
    """
```

## Configuration

### `StrategyConfigManager`

Manages strategy configurations.

**Location**: `src/polytrader/signals/polymarket/strategies/strategy_config.py`

#### Methods

```python
def load_config(self, strategy_name: str) -> Optional[StrategyConfig]:
    """Load configuration for strategy.
    
    Args:
        strategy_name: Strategy name.
    
    Returns:
        Configuration or None.
    """

def load_all_configs(self) -> dict[str, StrategyConfig]:
    """Load all configurations.
    
    Returns:
        Dictionary of configurations.
    """

def reload_config(self, strategy_name: str) -> Optional[StrategyConfig]:
    """Reload configuration (hot-reload).
    
    Args:
        strategy_name: Strategy name.
    
    Returns:
        Updated configuration.
    """
```

## Integration Patterns

### Pattern 1: Complete Workflow

```python
# 1. Register strategies
registry = StrategyRegistry()
registry.register(TrendFollowingStrategy)

# 2. Analyze market conditions
analyzer = MarketConditionAnalyzer()
conditions = analyzer.analyze(market)

# 3. Select strategies
selector = StrategySelector(registry)
selections = selector.select_strategies(market, conditions)

# 4. Generate signals
engine = SignalEngine(database=db)
strategies = [registry.create_instance(s.strategy_name) for s in selections]
results = engine.generate_signals_sync([market], strategies, context)

# 5. Aggregate signals
aggregator = SignalAggregator()
aggregated = aggregator.aggregate(results)

# 6. Convert to orders
pipeline = SignalToOrderPipeline(bet_sizing_engine=None, risk_manager=rm)
for signal in aggregated:
    order = pipeline.process_signal(signal, context)
    if order:
        execution_service.submit_order(order)
```

### Pattern 2: Using External Data

```python
# In your strategy
def analyze(self, market, market_data, context):
    # Access external data
    sentiment = market_data.external_data.get("news_sentiment")
    twitter_volume = market_data.external_data.get("twitter_volume")
    
    # Use in strategy logic
    if sentiment > 0.7:
        # Generate signal
        pass
```

### Pattern 3: Stateful Learning

```python
class LearningStrategy(BaseStrategy):
    def __init__(self):
        self._performance = {}
    
    @property
    def is_stateful(self) -> bool:
        return True
    
    def analyze(self, market, market_data, context):
        condition = self._classify(market_data)
        confidence = self._get_learned_confidence(condition)
        # Use learned confidence
        pass
    
    def update_state(self, result, outcome):
        condition = result.market_conditions.get("condition")
        # Update performance tracking
        pass
```

## Performance Considerations

- **Caching**: Signal engine caches market data to reduce database queries
- **Parallel Execution**: Multiple markets/strategies processed concurrently
- **Batch Processing**: Database queries are batched when possible
- **Lazy Loading**: Data loaded only when needed

## Error Handling

All framework components use structured logging. Check logs for:
- `strategy_execution_error`: Strategy raised exception
- `data_load_failed`: Failed to load market data
- `signal_generation_failed`: Signal generation error

Strategies should handle errors gracefully and return empty results rather than raising exceptions.
