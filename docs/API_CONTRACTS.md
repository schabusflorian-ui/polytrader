# API Contracts

This document defines the interfaces between modules, including function signatures, data formats, and error contracts.

## Repository Contracts

### MarketRepository

**Location**: `src/polytrader/data/storage/repositories.py`

**Interface**:
```python
class MarketRepository:
    def get(self, market_id: str) -> Optional[MarketModel]:
        """Get market by ID.
        
        Args:
            market_id: Market identifier
            
        Returns:
            Market model or None if not found
            
        Raises:
            DataConnectionError: Database connection failed
        """
    
    def create(self, market: Market) -> MarketModel:
        """Create new market.
        
        Args:
            market: Market domain model
            
        Returns:
            Created market model
            
        Raises:
            DataValidationError: Invalid market data
            DataConnectionError: Database connection failed
        """
    
    def list_open(self, limit: int = 100) -> list[MarketModel]:
        """List open markets.
        
        Args:
            limit: Maximum number of markets to return
            
        Returns:
            List of open market models
            
        Raises:
            DataConnectionError: Database connection failed
        """
```

**Data Contract**:
- **Input**: `Market` (Pydantic model) or `str` (market_id)
- **Output**: `MarketModel` (SQLAlchemy model) or `list[MarketModel]`
- **Validation**: Pydantic validation on input, SQLAlchemy on output

---

### OutcomeRepository

**Interface**:
```python
class OutcomeRepository:
    def get(self, outcome_id: str) -> Optional[OutcomeModel]:
        """Get outcome by ID."""
    
    def get_by_market(self, market_id: str) -> list[OutcomeModel]:
        """Get all outcomes for a market."""
    
    def bulk_update_prices(
        self,
        updates: dict[str, Decimal],
    ) -> int:
        """Bulk update outcome prices.
        
        Args:
            updates: Dict mapping outcome_id to new price
            
        Returns:
            Number of outcomes updated
        """
```

---

### OrderRepository

**Interface**:
```python
class OrderRepository:
    def create(self, order: Order) -> OrderModel:
        """Create new order."""
    
    def get(self, order_id: str) -> Optional[OrderModel]:
        """Get order by ID."""
    
    def update_status(
        self,
        order_id: str,
        status: OrderStatus,
    ) -> OrderModel:
        """Update order status."""
```

---

## Service Contracts

### MarketDiscoveryService

**Location**: `src/polytrader/data/ingestion/market_discovery.py`

**Interface**:
```python
class MarketDiscoveryService:
    def discover_markets(
        self,
        status: str = "open",
        limit: int = 100,
        incremental: bool = True,
    ) -> int:
        """Discover and sync markets from Gamma API.
        
        Args:
            status: Market status filter ("open", "closed", "resolved")
            limit: Maximum number of markets to fetch
            incremental: Only sync new/changed markets
            
        Returns:
            Number of markets discovered/synced
            
        Raises:
            DataConnectionError: Cannot connect to API or database
            DataValidationError: Invalid market data
        """
```

**Data Contract**:
- **Input**: Status filter, limit, incremental flag
- **Output**: Count of markets processed
- **Side Effects**: Updates database with markets/outcomes

---

### SignalEngine

**Location**: `src/polytrader/signals/polymarket/signal_engine.py`

**Interface**:
```python
class SignalEngine:
    async def generate_signals(
        self,
        markets: list[Market],
        strategies: list[BaseStrategy],
        context: StrategyContext,
    ) -> list[StrategyResult]:
        """Generate signals in parallel for multiple markets/strategies.
        
        Args:
            markets: List of markets to analyze
            strategies: List of strategies to run
            context: Strategy context (account equity, risk limits, etc.)
            
        Returns:
            List of strategy results with signals
            
        Raises:
            SignalGenerationError: Signal generation failed
        """
    
    def generate_signals_sync(
        self,
        markets: list[Market],
        strategies: list[BaseStrategy],
        context: StrategyContext,
    ) -> list[StrategyResult]:
        """Synchronous version for backtesting."""
```

**Data Contract**:
- **Input**: `list[Market]`, `list[BaseStrategy]`, `StrategyContext`
- **Output**: `list[StrategyResult]` (contains signals + metadata)
- **Side Effects**: May persist results to database

---

### PolymarketRiskManager

**Location**: `src/polytrader/risk/polymarket/risk_manager.py`

**Interface**:
```python
class PolymarketRiskManager:
    def validate_order(
        self,
        order: Order,
        market: Market,
    ) -> bool:
        """Validate order against risk limits.
        
        Args:
            order: Order to validate
            market: Market for the order
            
        Returns:
            True if order passes risk checks
            
        Raises:
            RiskLimitExceededError: Risk limit violated
            PositionSizeError: Invalid position size
        """
    
    def calculate_position_size(
        self,
        signal_strength: float,
        account_equity: Decimal,
        market: Market,
        outcome_id: str,
        entry_price: Decimal,
    ) -> Decimal:
        """Calculate approved position size.
        
        Args:
            signal_strength: Signal strength (0-1)
            account_equity: Total account equity
            market: Market for the position
            outcome_id: Outcome identifier
            entry_price: Entry price
            
        Returns:
            Approved position size (quantity)
            
        Raises:
            RiskLimitExceededError: Cannot calculate size (limits exceeded)
        """
```

**Data Contract**:
- **Input**: `Order` or signal parameters
- **Output**: `bool` (validation) or `Decimal` (position size)
- **Side Effects**: None (pure validation)

---

### PolymarketExecutionService

**Location**: `src/polytrader/execution/polymarket/execution_service.py`

**Interface**:
```python
class PolymarketExecutionService:
    def execute_order(
        self,
        order: Order,
        market: Market,
    ) -> Order:
        """Execute order (live or paper trading).
        
        Args:
            order: Order to execute
            market: Market for the order
            
        Returns:
            Executed order with fill details
            
        Raises:
            OrderRejectedError: Broker rejected order
            ExecutionError: Execution failed
            BrokerConnectionError: Cannot connect to broker
        """
    
    def cancel_order(
        self,
        order_id: str,
    ) -> bool:
        """Cancel order.
        
        Args:
            order_id: Order identifier
            
        Returns:
            True if cancellation successful
            
        Raises:
            ExecutionError: Cancellation failed
        """
```

**Data Contract**:
- **Input**: `Order`, `Market` or `str` (order_id)
- **Output**: `Order` (executed) or `bool` (cancellation status)
- **Side Effects**: Creates trades, updates positions in database

---

## API Client Contracts

### GammaClient

**Location**: `src/polytrader/data/polymarket/gamma_client.py`

**Interface**:
```python
class GammaClient:
    def get_markets(
        self,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict]:
        """Get markets from Gamma API.
        
        Args:
            status: Market status filter
            limit: Maximum number of markets
            
        Returns:
            List of market dictionaries
            
        Raises:
            DataConnectionError: API connection failed
            DataError: API returned error
        """
    
    def get_market(self, market_id: str) -> dict:
        """Get single market by ID."""
    
    def get_market_outcomes(self, market_id: str) -> list[dict]:
        """Get outcomes for a market."""
```

**Data Contract**:
- **Input**: `str` (market_id, status) or `int` (limit)
- **Output**: `dict` or `list[dict]` (raw API response)
- **Error Handling**: Retries with exponential backoff

---

### CLOBClient

**Location**: `src/polytrader/data/polymarket/clob_client.py`

**Interface**:
```python
class CLOBClient:
    def get_orderbook(
        self,
        token_id: str,
    ) -> OrderbookSnapshot:
        """Get orderbook for a token.
        
        Args:
            token_id: CLOB token identifier
            
        Returns:
            Orderbook snapshot
            
        Raises:
            DataError: Failed to fetch orderbook
        """
    
    def get_price_history(
        self,
        token_id: str,
        market_id: str,
        interval: str = "1h",
        start_ts: Optional[int] = None,
        end_ts: Optional[int] = None,
    ) -> list[dict]:
        """Get historical price data.
        
        Args:
            token_id: CLOB token identifier
            market_id: Market identifier
            interval: Time interval ("1m", "5m", "1h", "1d")
            start_ts: Start timestamp (Unix)
            end_ts: End timestamp (Unix)
            
        Returns:
            List of price history records
        """
    
    def place_order(
        self,
        order: Order,
    ) -> dict:
        """Place order on CLOB.
        
        Args:
            order: Order to place
            
        Returns:
            Order response from API
            
        Raises:
            OrderRejectedError: Order rejected
            ExecutionError: Execution failed
        """
```

---

## Strategy Contracts

### BaseStrategy

**Location**: `src/polytrader/signals/polymarket/strategies/base_strategy.py`

**Interface**:
```python
class BaseStrategy(ABC):
    @abstractmethod
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> Optional[Signal]:
        """Analyze market and generate signal.
        
        Args:
            market: Market to analyze
            market_data: Market data (OHLCV bars, orderbook, etc.)
            context: Strategy context (account equity, risk limits, etc.)
            
        Returns:
            Signal if trading opportunity found, None otherwise
            
        Raises:
            SignalGenerationError: Analysis failed
        """
```

**Data Contract**:
- **Input**: `Market`, `MarketData`, `StrategyContext`
- **Output**: `Optional[Signal]`
- **Side Effects**: None (pure analysis)

---

### StrategyContext

**Location**: `src/polytrader/signals/polymarket/strategies/strategy_context.py`

**Interface**:
```python
@dataclass
class StrategyContext:
    account_equity: Decimal
    risk_limits: RiskLimits
    current_positions: list[Position]
    market_conditions: MarketConditions
    timestamp: datetime
```

**Data Contract**:
- **Input**: Account equity, risk limits, positions, market conditions
- **Output**: Context object for strategies
- **Immutable**: Should not be modified by strategies

---

## Error Contracts

### Exception Hierarchy

All exceptions inherit from `PolytraderError`:

```python
PolytraderError (base)
├── ConfigurationError
├── DataError
│   ├── DataNotFoundError
│   ├── DataValidationError
│   └── DataConnectionError
├── SignalError
│   ├── SignalGenerationError
│   └── SignalValidationError
├── RiskError
│   ├── RiskLimitExceededError
│   ├── PositionSizeError
│   └── ExposureLimitError
├── ExecutionError
│   ├── OrderRejectedError
│   ├── OrderTimeoutError
│   └── ExecutionFailedError
└── BrokerError
    ├── BrokerConnectionError
    ├── BrokerTimeoutError
    └── BrokerAuthenticationError
```

### Error Response Format

**Standard Format**:
```python
{
    "error": "Error type",
    "message": "Human-readable error message",
    "context": {
        "field": "value",  # Additional context
    },
}
```

**Example**:
```python
raise OrderRejectedError(
    "Order rejected: Insufficient liquidity",
    order_id=order.id,
    market_id=order.market_id,
)
```

---

## Data Format Contracts

### Market Data Format

**Input** (from API):
```python
{
    "id": "123",
    "question": "Will X happen?",
    "outcomes": [
        {"id": "456", "name": "Yes", "price": 0.65}
    ],
    "volume_24h": 10000.0,
    "liquidity": 5000.0,
}
```

**Output** (to domain):
```python
Market(
    id="123",
    question="Will X happen?",
    volume_24h=Decimal("10000.0"),
    liquidity=Decimal("5000.0"),
)
```

### Signal Format

**Input** (from strategy):
```python
Signal(
    market_id="123",
    outcome_id="456",
    direction=SignalDirection.BUY,
    strength=0.75,
    timestamp=datetime.utcnow(),
)
```

**Output** (to risk manager):
```python
Order(
    market_id="123",
    outcome_id="456",
    side=OrderSide.BUY,
    quantity=Decimal("100"),
    price=Decimal("0.65"),
)
```

---

## Versioning

### API Versioning

**Current**: No versioning (initial development)

**Future**: Use URL versioning
```
/api/v1/markets
/api/v2/markets
```

### Data Model Versioning

**Current**: Database migrations handle schema changes

**Future**: Consider model versioning for breaking changes

---

## Breaking Changes

### When to Version

- **Breaking Changes**: Change function signature, remove parameter
- **Data Format Changes**: Change data structure
- **Behavior Changes**: Change function behavior

### Migration Strategy

1. **Deprecation Period**: Keep old interface, log warnings
2. **New Version**: Add new interface alongside old
3. **Migration**: Update all callers
4. **Removal**: Remove old interface after migration

---

*Last updated: 2025-01-16*
