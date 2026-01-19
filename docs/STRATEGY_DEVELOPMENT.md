# Strategy Development Guide

This guide explains how to create, test, and deploy trading strategies using the Polytrader strategy framework.

## Table of Contents

1. [Overview](#overview)
2. [Creating a Strategy](#creating-a-strategy)
3. [Stateless vs Stateful Strategies](#stateless-vs-stateful-strategies)
4. [Using Market Data](#using-market-data)
5. [Strategy Context](#strategy-context)
6. [Best Practices](#best-practices)
7. [Common Patterns](#common-patterns)
8. [Testing Strategies](#testing-strategies)
9. [Configuration](#configuration)
10. [Examples](#examples)

## Overview

The strategy framework provides a flexible, extensible system for building trading strategies. All strategies implement the `BaseStrategy` interface, which ensures consistency and enables the framework to manage them uniformly.

### Key Concepts

- **BaseStrategy**: Abstract interface all strategies must implement
- **MarketData**: Flexible container for market information (OHLCV, orderbook, external data)
- **StrategyContext**: Account state, positions, risk limits
- **StrategyResult**: Standardized output format with signals and confidence
- **StrategyRegistry**: Plugin-style registration and discovery

## Creating a Strategy

### Step 1: Define Your Strategy Class

```python
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

class MyStrategy(BaseStrategy):
    """My custom trading strategy."""
    
    @property
    def name(self) -> str:
        return "my_strategy"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        # Your strategy logic here
        pass
```

### Step 2: Implement the `analyze()` Method

The `analyze()` method is where your strategy logic lives:

```python
def analyze(
    self,
    market,
    market_data: MarketData,
    context: StrategyContext,
) -> StrategyResult:
    """Analyze market and generate signals."""
    from polytrader.core.models import Signal
    from polytrader.core.types import SignalDirection
    from datetime import datetime
    
    signals = []
    confidence = 0.0
    
    # 1. Check if you have required data
    if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
        return StrategyResult(
            strategy_name=self.name,
            signals=[],
            confidence=0.0,
            market_conditions={"error": "no_data"},
            metadata={},
            timestamp=datetime.utcnow(),
        )
    
    # 2. Extract and analyze data
    prices = market_data.ohlcv["close"]
    # ... your analysis logic ...
    
    # 3. Generate signals if conditions are met
    if should_trade:
        signal = Signal(
            market_id=market.id,
            outcome_id=outcome.id,
            direction=SignalDirection.LONG,
            strength=0.8,
            source=self.name,
            metadata={"reason": "trend_detected"},
        )
        signals.append(signal)
        confidence = 0.75
    
    # 4. Return result
    return StrategyResult(
        strategy_name=self.name,
        signals=signals,
        confidence=confidence,
        market_conditions={"trend": "up"},
        metadata={"analysis": "complete"},
        timestamp=datetime.utcnow(),
    )
```

### Step 3: Register Your Strategy

```python
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

registry = StrategyRegistry()
registry.register(MyStrategy, tags=["custom", "trend"])
```

## Stateless vs Stateful Strategies

### Stateless Strategies

Stateless strategies don't maintain internal state between calls. Each `analyze()` call is independent.

**Use when:**
- Strategy logic is purely based on current market data
- No need to remember past trades or outcomes
- Simpler to test and reason about

**Example:**
```python
class StatelessStrategy(BaseStrategy):
    @property
    def is_stateful(self) -> bool:
        return False  # Default
    
    def analyze(self, market, market_data, context):
        # Pure function - no state needed
        pass
```

### Stateful Strategies

Stateful strategies maintain internal state and can learn from past outcomes.

**Use when:**
- Strategy needs to track performance
- Learning from past trades
- Adapting behavior based on history

**Example:**
```python
class StatefulStrategy(BaseStrategy):
    def __init__(self):
        self._performance_history = []
    
    @property
    def is_stateful(self) -> bool:
        return True
    
    def analyze(self, market, market_data, context):
        # Can use self._performance_history
        pass
    
    def update_state(self, result: StrategyResult, outcome: TradeOutcome):
        """Update state based on trade outcome."""
        self._performance_history.append(outcome)
    
    def reset_state(self):
        """Reset strategy state."""
        self._performance_history.clear()
```

## Using Market Data

The `MarketData` object provides flexible access to market information:

```python
def analyze(self, market, market_data: MarketData, context):
    # OHLCV data (pandas DataFrame)
    if market_data.ohlcv is not None:
        prices = market_data.ohlcv["close"]
        volumes = market_data.ohlcv["volume"]
    
    # Orderbook snapshot
    if market_data.orderbook is not None:
        best_bid = market_data.orderbook.best_bid_price
        best_ask = market_data.orderbook.best_ask_price
        spread = market_data.orderbook.spread
    
    # Pre-computed indicators
    if market_data.indicators:
        rsi = market_data.indicators.get("rsi")
        sma_20 = market_data.indicators.get("sma_20")
    
    # External data (from APIs, etc.)
    if market_data.external_data:
        news_sentiment = market_data.external_data.get("news_sentiment")
        twitter_volume = market_data.external_data.get("twitter_volume")
```

## Strategy Context

The `StrategyContext` provides essential account and risk information:

```python
def analyze(self, market, market_data: MarketData, context: StrategyContext):
    # Account equity
    equity = context.account_equity
    
    # Current positions
    current_position = context.current_positions.get(market.id)
    
    # Risk limits
    max_position_size = context.risk_limits.max_position_size
    max_exposure = context.risk_limits.max_exposure
    
    # Available capital
    available = context.available_capital
    
    # Market conditions (from meta-strategy)
    conditions = context.market_conditions
```

## Best Practices

### 1. Always Check for Data

```python
if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
    return StrategyResult(
        strategy_name=self.name,
        signals=[],
        confidence=0.0,
        market_conditions={"error": "no_data"},
        metadata={},
        timestamp=datetime.utcnow(),
    )
```

### 2. Validate Data Sufficiency

```python
if len(prices) < required_period:
    return StrategyResult(
        strategy_name=self.name,
        signals=[],
        confidence=0.0,
        market_conditions={"error": "insufficient_data"},
        metadata={},
        timestamp=datetime.utcnow(),
    )
```

### 3. Return Meaningful Metadata

```python
return StrategyResult(
    strategy_name=self.name,
    signals=signals,
    confidence=confidence,
    market_conditions={"trend": "up", "strength": 0.8},
    metadata={
        "indicator_value": str(indicator),
        "reason": "crossover_detected",
    },
    timestamp=datetime.utcnow(),
)
```

### 4. Use Confidence Scores Appropriately

- Confidence should reflect your certainty in the signal
- Range: 0.0 (no confidence) to 1.0 (high confidence)
- Used by Kelly criterion engine for bet sizing

### 5. Handle Edge Cases

```python
# Check for NaN values
if pd.isna(calculated_value):
    return StrategyResult(...)

# Check for division by zero
if denominator == 0:
    return StrategyResult(...)
```

## Common Patterns

### Pattern 1: Moving Average Crossover

```python
def analyze(self, market, market_data, context):
    prices = market_data.ohlcv["close"]
    ma_short = prices.rolling(window=5).mean()
    ma_long = prices.rolling(window=20).mean()
    
    if ma_short.iloc[-1] > ma_long.iloc[-1]:
        # Uptrend
        direction = SignalDirection.LONG
    else:
        # Downtrend
        direction = SignalDirection.SHORT
```

### Pattern 2: Mean Reversion

```python
def analyze(self, market, market_data, context):
    prices = market_data.ohlcv["close"]
    mean = prices.rolling(window=20).mean()
    std = prices.rolling(window=20).std()
    
    current_price = prices.iloc[-1]
    z_score = (current_price - mean.iloc[-1]) / std.iloc[-1]
    
    if z_score < -2.0:
        # Oversold - LONG
        direction = SignalDirection.LONG
    elif z_score > 2.0:
        # Overbought - SHORT
        direction = SignalDirection.SHORT
```

### Pattern 3: Using External Data

```python
def analyze(self, market, market_data, context):
    # Get external sentiment data
    sentiment = market_data.external_data.get("news_sentiment", 0.0)
    
    if sentiment > 0.7:
        # Positive sentiment - LONG
        direction = SignalDirection.LONG
        confidence = min(1.0, sentiment)
```

### Pattern 4: Stateful Learning

```python
def analyze(self, market, market_data, context):
    # Get learned confidence for current condition
    condition = self._classify_condition(market_data)
    confidence = self._get_learned_confidence(condition)
    
    # Only trade if confidence is high enough
    if confidence > 0.6:
        # Generate signal
        pass

def update_state(self, result, outcome):
    # Update performance tracking
    condition = result.market_conditions.get("condition")
    if outcome.was_profitable:
        self._wins_by_condition[condition] += 1
    else:
        self._losses_by_condition[condition] += 1
```

## Testing Strategies

### Unit Testing

```python
import pytest
from polytrader.signals.polymarket.strategies.examples.trend_strategy import TrendFollowingStrategy

def test_trend_strategy():
    strategy = TrendFollowingStrategy(short_period=5, long_period=20)
    
    # Create mock market data
    market_data = MarketData(
        market=test_market,
        ohlcv=create_test_ohlcv(),
    )
    
    # Create context
    context = StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=default_risk_limits,
        market_conditions=default_conditions,
        available_capital=Decimal("10000"),
    )
    
    # Run analysis
    result = strategy.analyze(test_market, market_data, context)
    
    # Assertions
    assert result.strategy_name == "trend_following"
    assert len(result.signals) >= 0
    assert 0.0 <= result.confidence <= 1.0
```

## Configuration

Strategies can be configured via YAML/JSON files:

```yaml
# config/strategies/my_strategy.yaml
name: my_strategy
version: 1.0.0
enabled: true
weight: 1.0
# Strategy-specific parameters
short_period: 5
long_period: 20
min_strength: 0.6
```

Load configuration:

```python
from polytrader.signals.polymarket.strategies.strategy_config import StrategyConfigManager

config_manager = StrategyConfigManager()
config = config_manager.load_config("my_strategy")

# Use config in strategy
strategy = MyStrategy(
    short_period=config.short_period,
    long_period=config.long_period,
)
```

## Examples

See the example strategies in `src/polytrader/signals/polymarket/strategies/examples/`:

- **TrendFollowingStrategy**: Moving average crossover
- **MeanReversionStrategy**: Bollinger Bands mean reversion
- **StatefulLearningStrategy**: Learning from outcomes

These serve as templates for building your own strategies.

## Next Steps

1. Review the example strategies
2. Read the [Framework API Documentation](STRATEGY_FRAMEWORK_API.md)
3. Try the [Quick Start Guide](STRATEGY_QUICKSTART.md)
4. Build your first strategy!
