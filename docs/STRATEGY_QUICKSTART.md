# Strategy Framework Quick Start

Get started with the Polytrader strategy framework in 5 minutes.

## Prerequisites

- Python 3.9+
- Polytrader installed
- Database configured

## Step 1: Create Your First Strategy

Create a new file `my_first_strategy.py`:

```python
from datetime import datetime
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

class MyFirstStrategy(BaseStrategy):
    """My first trading strategy."""
    
    @property
    def name(self) -> str:
        return "my_first_strategy"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Simple strategy: buy if price increased."""
        signals = []
        confidence = 0.0
        
        # Check if we have price data
        if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "no_data"},
                metadata={},
                timestamp=datetime.utcnow(),
            )
        
        # Get prices
        prices = market_data.ohlcv["close"]
        
        if len(prices) < 2:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "insufficient_data"},
                metadata={},
                timestamp=datetime.utcnow(),
            )
        
        # Simple logic: if price went up, buy
        current_price = float(prices.iloc[-1])
        previous_price = float(prices.iloc[-2])
        
        if current_price > previous_price:
            # Price increased - generate LONG signal
            signal = Signal(
                market_id=market.id,
                outcome_id=market.id,  # Simplified
                direction=SignalDirection.LONG,
                strength=0.7,
                source=self.name,
                metadata={"reason": "price_increased"},
            )
            signals.append(signal)
            confidence = 0.6
        
        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={"trend": "up" if signals else "none"},
            metadata={"current_price": str(current_price)},
            timestamp=datetime.utcnow(),
        )
```

## Step 2: Register Your Strategy

```python
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from my_first_strategy import MyFirstStrategy

# Create registry
registry = StrategyRegistry()

# Register your strategy
registry.register(MyFirstStrategy, tags=["simple", "momentum"])

# Create an instance
strategy = registry.create_instance("my_first_strategy")
```

## Step 3: Run Your Strategy

```python
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.data.storage import Database

# Initialize database
db = Database("your_database_url")

# Create signal engine
engine = SignalEngine(database=db)

# Create context
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.core.types import RiskLimits
from decimal import Decimal

context = StrategyContext(
    account_equity=Decimal("10000"),
    current_positions={},
    risk_limits=RiskLimits(
        max_position_size=Decimal("1000"),
        max_exposure=Decimal("5000"),
    ),
    market_conditions=None,  # Will be set by meta-strategy
    available_capital=Decimal("10000"),
)

# Generate signals
results = engine.generate_signals_sync(
    markets=[your_market],
    strategies=[strategy],
    context=context,
)

# Check results
for result in results:
    print(f"Strategy: {result.strategy_name}")
    print(f"Signals: {len(result.signals)}")
    print(f"Confidence: {result.confidence}")
    for signal in result.signals:
        print(f"  - {signal.direction} with strength {signal.strength}")
```

## Step 4: See It In Action

Run the complete example:

```python
# Complete example
from polytrader.data.storage import Database, MarketRepository
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.core.types import RiskLimits
from decimal import Decimal

# Setup
db = Database("your_database_url")
registry = StrategyRegistry()
registry.register(MyFirstStrategy)

# Get a market
with db.session() as session:
    market_repo = MarketRepository(session)
    market = market_repo.get("your_market_id")

# Create engine and context
engine = SignalEngine(database=db)
context = StrategyContext(
    account_equity=Decimal("10000"),
    current_positions={},
    risk_limits=RiskLimits(
        max_position_size=Decimal("1000"),
        max_exposure=Decimal("5000"),
    ),
    market_conditions=None,
    available_capital=Decimal("10000"),
)

# Run strategy
strategy = registry.create_instance("my_first_strategy")
results = engine.generate_signals_sync(
    markets=[market],
    strategies=[strategy],
    context=context,
)

# Print results
for result in results:
    print(f"\nStrategy: {result.strategy_name}")
    print(f"Confidence: {result.confidence:.2f}")
    print(f"Signals: {len(result.signals)}")
    for signal in result.signals:
        print(f"  {signal.direction} @ strength {signal.strength:.2f}")
```

## Next Steps

1. **Learn More**: Read the [Strategy Development Guide](STRATEGY_DEVELOPMENT.md)
2. **See Examples**: Check out example strategies in `src/polytrader/signals/polymarket/strategies/examples/`
3. **API Reference**: See [Framework API Documentation](STRATEGY_FRAMEWORK_API.md)
4. **Build Better Strategies**: Add indicators, external data, stateful learning

## Common Issues

### "No OHLCV data"

Make sure your database has OHLCV bars loaded. Use the data ingestion layer to populate historical data.

### "Strategy not found"

Make sure you registered your strategy before trying to create an instance:
```python
registry.register(MyStrategy)
strategy = registry.create_instance("my_strategy")
```

### "Insufficient data"

Your strategy needs enough historical data. Check that you have at least the minimum required bars (e.g., 20 bars for moving averages).

## Tips

- Start simple - get a basic strategy working first
- Use the example strategies as templates
- Test with mock data before using real markets
- Check logs for debugging information
- Use confidence scores appropriately (0.0 to 1.0)

Happy trading! 🚀
