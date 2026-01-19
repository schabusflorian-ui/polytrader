# Phase 4: Trade Planning - Complete Implementation Guide

## Overview

Phase 4 implements the complete trade planning workflow for Polymarket prediction markets. This includes market filtering, signal generation, risk management, order execution, and resolution monitoring.

## Architecture

```
Market Discovery → Market Filtering → Signal Generation → Risk Validation → Order Execution → Resolution Monitoring
```

## Components

### 1. Market Filtering (`MarketFilter`)

**Location**: `src/polytrader/signals/polymarket/market_filter.py`

**Purpose**: Filters markets based on trading criteria to identify opportunities.

**Features**:
- Volume filtering (minimum 24h volume)
- Liquidity filtering (minimum liquidity)
- Time-to-close filtering (avoid markets closing too soon or too far)
- Price spread filtering (for arbitrage detection)
- Category filtering

**Usage**:
```python
from polytrader.signals.polymarket import MarketFilter
from polytrader.core.models_polymarket import MarketStatus
from decimal import Decimal

filter_service = MarketFilter()

# Filter for high-volume, liquid markets closing in 1-7 days
markets = filter_service.filter_markets(
    status=MarketStatus.OPEN,
    min_volume_24h=Decimal("1000"),
    min_liquidity=Decimal("5000"),
    max_time_to_close_hours=168,  # 7 days
    min_time_to_close_hours=24,   # 1 day
    limit=50,
)

# Find arbitrage opportunities
opportunities = filter_service.find_arbitrage_opportunities(
    min_spread=Decimal("0.05"),  # 5% spread
    limit=20,
)
```

**Filter Criteria**:
- `min_volume_24h`: Minimum 24-hour trading volume
- `min_liquidity`: Minimum market liquidity
- `max_time_to_close_hours`: Maximum hours until market closes
- `min_time_to_close_hours`: Minimum hours until market closes
- `min_price_spread`: Minimum price spread between outcomes

### 2. Signal Generation (`PolymarketSignalGenerator`)

**Location**: `src/polytrader/signals/polymarket/signal_generator.py`

**Purpose**: Generates trading signals based on various strategies.

**Signal Types**:

#### a. Trend Signals
- Uses moving average crossover
- Detects uptrends (MA short > MA long) and downtrends (MA short < MA long)
- Signal strength based on divergence between MAs

```python
from polytrader.signals.polymarket import PolymarketSignalGenerator

generator = PolymarketSignalGenerator()

signal = generator.generate_trend_signal(
    market_id="...",
    outcome_id="...",
    lookback_periods=20,
    min_strength=0.6,
)
```

#### b. Momentum Signals
- Detects price momentum (rate of change)
- Signal strength based on momentum magnitude
- Direction based on momentum sign (positive = LONG, negative = SHORT)

```python
signal = generator.generate_momentum_signal(
    market_id="...",
    outcome_id="...",
    lookback_periods=10,
    min_momentum=0.02,  # 2% price change
)
```

#### c. Arbitrage Signals
- Detects when outcome probabilities don't sum to 1.0
- If sum < 1.0: Buy opportunity (outcomes undervalued)
- If sum > 1.0: Sell opportunity (outcomes overvalued)

```python
from polytrader.core.models_polymarket import Market

signal = generator.generate_arbitrage_signal(
    market=market,
    min_spread=Decimal("0.05"),  # 5% spread
)
```

#### d. Time Decay Signals
- Analyzes markets approaching resolution
- Expects price reversion toward 0 or 1 as market closes
- Stronger signal if market closing very soon

```python
signal = generator.generate_time_decay_signal(
    market=market,
    outcome_id="...",
    time_decay_threshold_hours=24.0,
)
```

### 3. Risk Management (`PolymarketRiskManager`)

**Location**: `src/polytrader/risk/polymarket/risk_manager.py`

**Purpose**: Manages risk for prediction market trading.

**Risk Considerations**:

#### a. Binary Outcome Risk
- **Max Loss = Position Size** (if wrong outcome)
- If buying at price P, max loss = P × quantity (if outcome loses, price → 0)
- If selling at price P, max loss = (1 - P) × quantity (if outcome wins, price → 1)

#### b. Position Sizing
```python
from polytrader.risk.polymarket import PolymarketRiskManager
from decimal import Decimal

risk_manager = PolymarketRiskManager()

position_size = risk_manager.calculate_position_size(
    signal_strength=0.7,
    account_equity=Decimal("10000"),
    market=market,
    outcome_id="...",
    entry_price=Decimal("0.45"),
)
```

**Position Size Formula**:
- Base risk = equity × risk_per_trade
- Adjusted risk = base_risk × signal_strength
- For LONG: position_size = adjusted_risk / entry_price
- For SHORT: position_size = adjusted_risk / (1 - entry_price)

#### c. Risk Checks
- **Position Limits**: Maximum position size per market
- **Category Exposure**: Maximum exposure per market category
- **Time Decay Risk**: Avoid markets closing too soon (< 1 hour)
- **Liquidity Risk**: Ensure sufficient liquidity (position < 10% of liquidity)

```python
# Validate order against all risk rules
risk_manager.validate_order(order, market)
```

### 4. Order Execution (`PolymarketExecutionService`)

**Location**: `src/polytrader/execution/polymarket/execution_service.py`

**Purpose**: Executes orders on Polymarket via CLOB API.

**Features**:
- Order placement with authentication
- Order status updates
- Trade recording
- Position updates
- Order cancellation

**Usage**:
```python
from polytrader.execution.polymarket import PolymarketExecutionService
from polytrader.core.models import Order
from polytrader.core.types import OrderSide, OrderType

execution_service = PolymarketExecutionService()

# Execute order
order = Order(
    market_id="...",
    outcome_id="...",
    side=OrderSide.BUY,
    order_type=OrderType.LIMIT,
    quantity=Decimal("100"),
    price=Decimal("0.45"),
)

executed_order = execution_service.execute_order(order, market)

# Record trade
from polytrader.core.models import Trade

trade = Trade(
    order_id=order.id,
    market_id="...",
    outcome_id="...",
    side=OrderSide.BUY,
    quantity=Decimal("100"),
    price=Decimal("0.45"),
    fee=Decimal("0.01"),
)

execution_service.record_trade(trade)
```

### 5. Resolution Monitoring (`ResolutionMonitor`)

**Location**: `src/polytrader/execution/polymarket/resolution_monitor.py`

**Purpose**: Monitors market resolutions and settles positions.

**Features**:
- Checks market resolution status
- Updates market status in database
- Settles positions (calculates realized P&L)
- Updates outcome resolved prices (0 or 1)

**Usage**:
```python
from polytrader.execution.polymarket import ResolutionMonitor

monitor = ResolutionMonitor()

# Check single market
resolved = monitor.check_market_resolution("market_id")

# Monitor multiple markets
market_ids = ["market1", "market2", "market3"]
resolved_count = monitor.monitor_resolutions(market_ids)
```

**Settlement Logic**:
- Winning outcome: resolved_price = 1.0
- Losing outcomes: resolved_price = 0.0
- Realized P&L = (resolved_price - entry_price) × outcome_token_quantity
- Update account with realized P&L

### 6. Trade Planning Orchestrator (`TradePlanner`)

**Location**: `src/polytrader/signals/polymarket/trade_planner.py`

**Purpose**: Orchestrates the complete trade planning workflow.

**Workflow**:
1. **Market Discovery**: Filter markets by criteria
2. **Signal Generation**: Generate signals for each market/outcome
3. **Risk Validation**: Validate each signal against risk rules
4. **Order Creation**: Create orders for approved signals
5. **Order Execution**: Execute orders (optional)

**Usage**:
```python
from polytrader.signals.polymarket.trade_planner import TradePlanner
from decimal import Decimal

planner = TradePlanner()

# Plan trades
orders = planner.plan_trades(
    account_equity=Decimal("10000"),
    max_trades=10,
    min_signal_strength=0.6,
)

# Execute planned trades
markets_dict = {market.id: market for market in markets}
executed_orders = planner.execute_planned_trades(orders, markets_dict)
```

## Complete Workflow Example

```python
from polytrader.signals.polymarket import MarketFilter, PolymarketSignalGenerator
from polytrader.risk.polymarket import PolymarketRiskManager
from polytrader.execution.polymarket import PolymarketExecutionService, ResolutionMonitor
from polytrader.signals.polymarket.trade_planner import TradePlanner
from polytrader.core.models_polymarket import MarketStatus
from decimal import Decimal

# 1. Initialize services
planner = TradePlanner()

# 2. Plan trades
account_equity = Decimal("10000")
orders = planner.plan_trades(
    account_equity=account_equity,
    max_trades=10,
    min_signal_strength=0.6,
)

# 3. Execute orders
markets = planner.market_filter.filter_markets(
    status=MarketStatus.OPEN,
    min_volume_24h=Decimal("1000"),
    limit=50,
)
markets_dict = {market.id: market for market in markets}
executed_orders = planner.execute_planned_trades(orders, markets_dict)

# 4. Monitor resolutions
monitor = ResolutionMonitor()
market_ids = [market.id for market in markets]
resolved_count = monitor.monitor_resolutions(market_ids)
```

## Signal Strategies

### Trend Following
- **Best for**: Markets with clear trends
- **Timeframe**: Medium-term (hours to days)
- **Entry**: When short MA crosses above/below long MA
- **Exit**: When trend reverses or market closes

### Momentum Trading
- **Best for**: Markets with strong price movements
- **Timeframe**: Short-term (minutes to hours)
- **Entry**: When momentum exceeds threshold
- **Exit**: When momentum weakens

### Arbitrage
- **Best for**: Markets with price inefficiencies
- **Timeframe**: Immediate
- **Entry**: When probabilities don't sum to 1.0
- **Exit**: When arbitrage opportunity closes

### Time Decay
- **Best for**: Markets approaching resolution
- **Timeframe**: Very short-term (hours)
- **Entry**: When market closing soon and price far from 0.5
- **Exit**: At market resolution

## Risk Management Rules

### Position Sizing
- Base risk: `equity × risk_per_trade` (default: 2%)
- Adjusted by signal strength
- Maximum position size limit

### Exposure Limits
- Maximum position per market: `max_position_size × 2`
- Maximum exposure per category: `max_position_size × 5`
- Total portfolio exposure: Configurable

### Time Decay Risk
- Minimum time to close: 1 hour
- Avoid markets closing too soon (high volatility)

### Liquidity Risk
- Position size < 10% of market liquidity
- Ensures ability to exit position

## Configuration

All risk parameters are configurable via `Settings`:

```python
# In .env or config
RISK_PER_TRADE=0.02  # 2% risk per trade
MAX_POSITION_SIZE=100000  # Maximum position size
```

## Monitoring & Alerts

### Resolution Monitoring
- Periodic checks for market resolutions
- Automatic position settlement
- P&L calculation and account updates

### Order Status
- Track order status via WebSocket
- Update positions on fills
- Handle partial fills

## Best Practices

1. **Diversification**: Spread positions across multiple markets and categories
2. **Signal Strength**: Only trade signals with strength > 0.6
3. **Time Management**: Avoid markets closing within 1 hour
4. **Liquidity**: Only trade markets with sufficient liquidity
5. **Risk Limits**: Never exceed position size or exposure limits
6. **Monitoring**: Regularly check market resolutions
7. **Backtesting**: Test strategies on historical data before live trading

## Next Steps

1. **Backtesting**: Implement backtesting engine for signal strategies
2. **Portfolio Management**: Add portfolio-level risk management
3. **Advanced Signals**: Implement more sophisticated signal strategies
4. **Real-time Monitoring**: Add real-time dashboard for positions and P&L
5. **Alerting**: Add alerts for market resolutions and risk limit breaches
