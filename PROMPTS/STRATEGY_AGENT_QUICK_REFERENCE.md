# Strategy Development Agent - Quick Reference

## Essential Imports

```python
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from datetime import datetime
```

## Strategy Template

```python
class YourStrategy(BaseStrategy):
    def __init__(self, param1: int = 10):
        self.param1 = param1
    
    @property
    def name(self) -> str:
        return "your_strategy"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def analyze(self, market, market_data: MarketData, context: StrategyContext) -> StrategyResult:
        signals = []
        confidence = 0.0
        
        # Check data availability
        if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "no_data"},
                metadata={},
                timestamp=datetime.utcnow(),
            )
        
        # Your logic here
        
        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={},
            metadata={},
            timestamp=datetime.utcnow(),
        )
```

## Available Data

### MarketData Fields
- `market_data.ohlcv` - OHLCV DataFrame (timestamp, open, high, low, close, volume)
- `market_data.ohlcv_by_outcome` - OHLCV for all outcomes (dict)
- `market_data.all_outcomes` - List of all outcomes
- `market_data.orderbook` - Current orderbook snapshot
- `market_data.orderbook_history` - Recent orderbook snapshots
- `market_data.indicators` - Pre-computed indicators (RSI, MACD, etc.)
- `market_data.external_data` - External data (may be None)

### Helper Functions
```python
from polytrader.signals.polymarket.strategies.helpers import (
    calculate_margin,
    detect_arbitrage_opportunity,
    find_min_margin_pair,
)

from polytrader.signals.polymarket.indicators import (
    calculate_macd,
    calculate_rsi,
    calculate_bollinger_bands,
)
```

## Flagging Dependencies

Create `REQUIREMENTS.md`:
```markdown
# Strategy Requirements

## Data Requirements
- [ ] News sentiment (flag to Data Engineering Agent)
- [ ] Social media data (flag to Data Engineering Agent)

## Framework Enhancements
- [ ] Real-time WebSocket (flag to Framework team)
```

## Registration

```python
from polytrader.signals.polymarket.strategies.auto_register import register_strategy_from_class

register_strategy_from_class(
    registry=registry,
    strategy_class=YourStrategy,
    default_config={"param1": 10},
    description="Your description",
    tags=["tag1"],
)
```

## Testing

```python
def test_strategy():
    strategy = YourStrategy()
    result = strategy.analyze(market, market_data, context)
    assert result.strategy_name == "your_strategy"
    assert isinstance(result.signals, list)
```

## Key Files

- Main prompt: `PROMPTS/AGENT_STRATEGY_DEVELOPMENT.md`
- Coordination: `PROMPTS/AGENT_COORDINATION_GUIDE.md`
- Checklist: `PROMPTS/STRATEGY_AGENT_CHECKLIST.md`
- Docs: `docs/STRATEGY_DEVELOPMENT.md`
