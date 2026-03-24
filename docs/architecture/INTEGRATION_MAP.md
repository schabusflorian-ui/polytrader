# Integration Map

This document maps how components interact, data flows between them, and integration points.

## Component Interaction Overview

```mermaid
graph TB
    subgraph External["External Systems"]
        Gamma[Gamma API]
        CLOB[CLOB API]
        DataAPI[Data API]
        WS[WebSocket]
    end
    
    subgraph DataIngestion["Data Ingestion"]
        Discovery[Market Discovery]
        PriceIngest[Price Ingestion]
        OrderbookIngest[Orderbook Ingestion]
        RealtimeIngest[Real-time Ingestion]
    end
    
    subgraph Storage["Storage Layer"]
        DB[(PostgreSQL)]
        Repos[Repositories]
    end
    
    subgraph Signals["Signals Layer"]
        Filter[Market Filter]
        Engine[Signal Engine]
        Strategies[Strategies]
        Aggregator[Signal Aggregator]
    end
    
    subgraph Risk["Risk Layer"]
        RiskMgr[Risk Manager]
        Kelly[Kelly Engine]
    end
    
    subgraph Execution["Execution Layer"]
        Planner[Trade Planner]
        ExecService[Execution Service]
        Monitor[Resolution Monitor]
    end
    
    Gamma --> Discovery
    CLOB --> PriceIngest
    CLOB --> OrderbookIngest
    WS --> RealtimeIngest
    
    Discovery --> DB
    PriceIngest --> DB
    OrderbookIngest --> DB
    RealtimeIngest --> DB
    
    DB --> Repos
    Repos --> Filter
    Repos --> Engine
    Repos --> RiskMgr
    Repos --> ExecService
    
    Filter --> Engine
    Engine --> Strategies
    Strategies --> Aggregator
    Aggregator --> Planner
    
    Planner --> RiskMgr
    RiskMgr --> Kelly
    Kelly --> Planner
    
    Planner --> ExecService
    ExecService --> CLOB
    ExecService --> DB
    
    ExecService --> Monitor
    Monitor --> DB
```

## Data Flow Diagrams

### 1. Market Data Ingestion Flow

```
External API (Gamma/CLOB)
    ↓
API Client (GammaClient/CLOBClient)
    ↓
Ingestion Service (MarketDiscoveryService/PriceIngestionService)
    ↓
Repository (MarketRepository/OHLCVBarRepository)
    ↓
Database (PostgreSQL)
    ↓
Available for Signals/Risk/Execution
```

### 2. Signal Generation Flow

```
Database (Market Data)
    ↓
Market Filter (MarketFilter)
    ↓
Signal Engine (SignalEngine)
    ↓
Strategy (BaseStrategy implementations)
    ↓
Signal Aggregation (SignalAggregator)
    ↓
Trade Planner (TradePlanner)
    ↓
Risk Validation (PolymarketRiskManager)
    ↓
Order Creation
```

### 3. Order Execution Flow

```
Trade Planner (validated orders)
    ↓
Execution Service (PolymarketExecutionService)
    ↓
    ├─→ Paper Trading (PaperExecutionService) [if paper_trading=True]
    └─→ Live Trading (CLOBClient) [if paper_trading=False]
    ↓
Trade Recording (TradeRepository)
    ↓
Position Update (PositionRepository)
    ↓
Database (PostgreSQL)
```

### 4. Risk Validation Flow

```
Signal/Order
    ↓
Risk Manager (PolymarketRiskManager)
    ↓
    ├─→ Exposure Check (market/category limits)
    ├─→ Position Sizing (Kelly Engine)
    ├─→ Time Decay Check
    └─→ Liquidity Check
    ↓
Approved Order Size / Rejection
```

## Integration Points

### 1. Data Ingestion → Storage

**Interface**: Repository Pattern
```python
# Ingestion service uses repository
with database.session() as session:
    market_repo = MarketRepository(session)
    market_repo.create_or_update(market)
```

**Data Contract**:
- Input: Pydantic models (`Market`, `Outcome`, `OHLCVBar`)
- Output: Database models (SQLAlchemy ORM)
- Validation: Pydantic validation before storage

**Error Handling**:
- `DataValidationError`: Invalid data format
- `DataConnectionError`: Database connection issues

---

### 2. Storage → Signals

**Interface**: Repository Pattern
```python
# Signal engine uses repositories
with database.session() as session:
    market_repo = MarketRepository(session)
    markets = market_repo.list_open(limit=100)
    
    bar_repo = OHLCVBarRepository(session)
    bars = bar_repo.get_recent(market_id, outcome_id, limit=100)
```

**Data Contract**:
- Input: Database queries (filters, limits)
- Output: Pydantic models (`Market`, `OHLCVBar`)
- Performance: Uses indexes for fast queries

**Error Handling**:
- `DataNotFoundError`: Market/data not found
- `DataConnectionError`: Database issues

---

### 3. Signals → Risk

**Interface**: Trade Planner orchestrates
```python
# Trade planner coordinates signals and risk
orders = planner.plan_trades(
    account_equity=Decimal("10000"),
    max_trades=10,
)
# Internally: signals → risk validation → orders
```

**Data Contract**:
- Input: `Signal` objects with market/outcome/strength
- Output: `Order` objects with validated size
- Validation: Risk manager validates each order

**Error Handling**:
- `RiskLimitExceededError`: Risk limits violated
- `PositionSizeError`: Invalid position size

---

### 4. Risk → Execution

**Interface**: Execution Service
```python
# Execution service receives risk-validated orders
executed_order = execution_service.execute_order(order, market)
```

**Data Contract**:
- Input: `Order` object (risk-validated)
- Output: `Order` object (with execution details)
- State: Order status tracked through state machine

**Error Handling**:
- `OrderRejectedError`: Broker rejects order
- `ExecutionError`: Execution fails
- `BrokerConnectionError`: Cannot connect to broker

---

### 5. Execution → Storage

**Interface**: Repository Pattern
```python
# Execution service records trades
with database.session() as session:
    trade_repo = TradeRepository(session)
    trade_repo.create(trade)
    
    position_repo = PositionRepository(session)
    position_repo.create_or_update(position)
```

**Data Contract**:
- Input: `Trade`, `Position` objects
- Output: Database records
- Consistency: Transactions ensure atomicity

**Error Handling**:
- `DataConnectionError`: Database issues
- `DataValidationError`: Invalid trade/position data

---

## API Contracts

### 1. Market Discovery Service

**Interface**:
```python
class MarketDiscoveryService:
    def discover_markets(
        self,
        status: str = "open",
        limit: int = 100,
        incremental: bool = True,
    ) -> int:
        """Returns: Number of markets discovered/synced"""
```

**Input**: Status filter, limit, incremental flag
**Output**: Count of markets processed
**Side Effects**: Updates database with markets/outcomes

---

### 2. Signal Engine

**Interface**:
```python
class SignalEngine:
    async def generate_signals(
        self,
        markets: list[Market],
        strategies: list[BaseStrategy],
        context: StrategyContext,
    ) -> list[StrategyResult]:
        """Returns: List of strategy results with signals"""
```

**Input**: Markets, strategies, context
**Output**: Strategy results (signals + metadata)
**Side Effects**: May persist results to database

---

### 3. Risk Manager

**Interface**:
```python
class PolymarketRiskManager:
    def validate_order(
        self,
        order: Order,
        market: Market,
    ) -> bool:
        """Returns: True if order passes risk checks"""
    
    def calculate_position_size(
        self,
        signal_strength: float,
        account_equity: Decimal,
        market: Market,
        outcome_id: str,
        entry_price: Decimal,
    ) -> Decimal:
        """Returns: Approved position size"""
```

**Input**: Order or signal parameters
**Output**: Validation result or position size
**Side Effects**: None (pure validation)

---

### 4. Execution Service

**Interface**:
```python
class PolymarketExecutionService:
    def execute_order(
        self,
        order: Order,
        market: Market,
    ) -> Order:
        """Returns: Executed order with fill details"""
    
    def cancel_order(
        self,
        order_id: str,
    ) -> bool:
        """Returns: True if cancellation successful"""
```

**Input**: Order, market
**Output**: Executed order or cancellation status
**Side Effects**: Creates trades, updates positions in database

---

## Integration Test Coverage

### Current Coverage

✅ **Data Ingestion → Storage**
- Tests: `tests/integration/test_data_ingestion.py`
- Coverage: Market discovery, price ingestion, orderbook ingestion

✅ **Signals → Risk → Execution**
- Tests: `tests/integration/test_trade_planning.py`
- Coverage: Full workflow from signals to execution

✅ **Execution → Storage**
- Tests: `tests/integration/test_execution.py`
- Coverage: Trade recording, position updates

### Missing Coverage

❌ **Real-time Ingestion → Signals**
- Need: Test WebSocket → database → signals flow

❌ **Error Propagation**
- Need: Test error handling across component boundaries

❌ **Performance Under Load**
- Need: Test system behavior with high data volume

---

## Data Contracts

### Market Data Contract

```python
# Input (from API)
{
    "id": "123",
    "question": "Will X happen?",
    "outcomes": [
        {"id": "456", "name": "Yes", "price": 0.65}
    ],
    "volume_24h": 10000.0,
    "liquidity": 5000.0,
}

# Output (to database)
MarketModel(
    id="123",
    question="Will X happen?",
    volume_24h=Decimal("10000.0"),
    liquidity=Decimal("5000.0"),
)
```

### Signal Contract

```python
# Input (from strategy)
Signal(
    market_id="123",
    outcome_id="456",
    direction=SignalDirection.BUY,
    strength=0.75,
    timestamp=datetime.utcnow(),
)

# Output (to risk manager)
Order(
    market_id="123",
    outcome_id="456",
    side=OrderSide.BUY,
    quantity=Decimal("100"),
    price=Decimal("0.65"),
)
```

### Order Contract

```python
# Input (from trade planner)
Order(
    market_id="123",
    outcome_id="456",
    side=OrderSide.BUY,
    quantity=Decimal("100"),
    price=Decimal("0.65"),
)

# Output (from execution)
Order(
    id="order_789",
    broker_order_id="clob_123",
    status=OrderStatus.FILLED,
    filled_quantity=Decimal("100"),
    filled_price=Decimal("0.64"),  # Slippage
)
```

---

## Error Propagation

### Error Flow

```
Component A (raises DataError)
    ↓
Component B (catches, logs, re-raises or transforms)
    ↓
Component C (handles or propagates)
    ↓
User/Orchestrator (handles final error)
```

### Error Transformation

```python
# API client raises generic error
try:
    response = client.get("/markets")
except httpx.RequestError as e:
    # Transform to domain-specific error
    raise BrokerConnectionError(f"Failed to connect: {e}") from e
```

---

## Performance Considerations

### Bottlenecks

1. **Database Queries**: Use indexes, batch operations
2. **API Calls**: Use retry, circuit breakers, caching
3. **Signal Generation**: Parallelize with ThreadPoolExecutor
4. **Risk Calculations**: Cache results when possible

### Optimization Strategies

1. **Batch Operations**: Group database writes
2. **Connection Pooling**: Reuse database connections
3. **Caching**: Cache frequently accessed data
4. **Async I/O**: Use async for I/O-bound operations

---

*Last updated: 2025-01-16*
