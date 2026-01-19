# Design Patterns in Polytrader

This document catalogs the design patterns used throughout the Polytrader codebase, providing examples and guidance on when to use each pattern.

## Overview

Polytrader follows several well-established design patterns to ensure code maintainability, testability, and scalability. Understanding these patterns helps developers contribute effectively to the codebase.

---

## 1. Repository Pattern

**Purpose**: Abstract data access logic, making it easy to swap data sources and test business logic.

**Location**: `src/polytrader/data/storage/repositories.py`

**Example**:
```python
class MarketRepository:
    def __init__(self, session: Session):
        self.session = session
    
    def get(self, market_id: str) -> Optional[MarketModel]:
        return self.session.query(MarketModel).filter(
            MarketModel.id == market_id
        ).first()
    
    def create(self, market: Market) -> MarketModel:
        db_market = MarketModel(...)
        self.session.add(db_market)
        return db_market
```

**When to Use**:
- All database access should go through repositories
- Provides consistent interface for data operations
- Makes testing easier (can mock repositories)
- Enables future data source changes

**Benefits**:
- Separation of concerns (business logic doesn't know about SQL)
- Testability (can mock repositories)
- Flexibility (can swap implementations)

---

## 2. Strategy Pattern

**Purpose**: Define a family of algorithms (trading strategies), encapsulate each one, and make them interchangeable.

**Location**: `src/polytrader/signals/polymarket/strategies/`

**Example**:
```python
class BaseStrategy(ABC):
    @abstractmethod
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> Optional[Signal]:
        """Analyze market and generate signal."""
        pass

class TrendStrategy(BaseStrategy):
    def analyze(self, market, market_data, context):
        # Trend analysis logic
        return Signal(...)

class MomentumStrategy(BaseStrategy):
    def analyze(self, market, market_data, context):
        # Momentum analysis logic
        return Signal(...)
```

**When to Use**:
- Multiple algorithms for the same task (different trading strategies)
- Need to switch algorithms at runtime
- Want to add new algorithms without modifying existing code

**Benefits**:
- Open/Closed Principle (open for extension, closed for modification)
- Easy to add new strategies
- Strategies are testable in isolation

---

## 3. Factory Pattern

**Purpose**: Create objects without specifying the exact class of object that will be created.

**Location**: `src/polytrader/signals/polymarket/strategies/strategy_registry.py`

**Example**:
```python
class StrategyRegistry:
    def __init__(self):
        self._strategies: dict[str, type[BaseStrategy]] = {}
    
    def register(self, name: str, strategy_class: type[BaseStrategy]):
        self._strategies[name] = strategy_class
    
    def create_instance(self, name: str) -> BaseStrategy:
        if name not in self._strategies:
            raise ValueError(f"Strategy not found: {name}")
        return self._strategies[name]()
```

**When to Use**:
- Need to create objects based on configuration or runtime conditions
- Want to centralize object creation logic
- Need to support plugin-like architecture (strategy registration)

**Benefits**:
- Centralized creation logic
- Easy to add new types
- Supports dependency injection

---

## 4. Observer Pattern (Event-Driven)

**Purpose**: Define a one-to-many dependency between objects so that when one object changes state, all dependents are notified.

**Location**: Used in WebSocket subscriptions, real-time ingestion

**Example**:
```python
class WebSocketClient:
    def __init__(self):
        self.subscriptions: dict[str, Callable] = {}
    
    def subscribe_price(self, market_id: str, callback: Callable):
        subscription_id = f"price:{market_id}"
        self.subscriptions[subscription_id] = callback
    
    async def listen(self):
        async for message in self.websocket:
            data = json.loads(message)
            callback = self.subscriptions.get(data["subscription_id"])
            if callback:
                callback(data)
```

**When to Use**:
- Need to notify multiple objects about state changes
- Decouple event sources from event handlers
- Real-time data streams (WebSocket, market updates)

**Benefits**:
- Loose coupling between components
- Easy to add/remove observers
- Supports event-driven architecture

---

## 5. Circuit Breaker Pattern

**Purpose**: Prevent cascading failures by stopping requests to a failing service.

**Location**: `src/polytrader/core/circuit_breaker.py`

**Example**:
```python
class CircuitBreaker:
    def __init__(self, config: CircuitBreakerConfig):
        self.failure_count = 0
        self.state = "closed"  # closed, open, half-open
    
    def call(self, func):
        if self.state == "open":
            raise CircuitBreakerOpenError()
        
        try:
            result = func()
            self._on_success()
            return result
        except Exception as e:
            self._on_failure()
            raise
```

**When to Use**:
- External API calls (Polymarket APIs)
- Database operations
- Any operation that can fail and should be protected

**Benefits**:
- Prevents cascading failures
- Fast failure (fail fast instead of waiting for timeout)
- Automatic recovery (half-open state)

---

## 6. Retry Pattern

**Purpose**: Automatically retry failed operations with exponential backoff.

**Location**: `src/polytrader/core/retry.py`

**Example**:
```python
@retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
def get_markets(self) -> list[dict]:
    response = self.client.get("/events")
    if response.status_code != 200:
        raise DataError("Failed to fetch markets")
    return response.json()
```

**When to Use**:
- Network operations (API calls)
- Transient failures (timeouts, connection errors)
- Operations that may succeed on retry

**Benefits**:
- Handles transient failures automatically
- Exponential backoff prevents overwhelming services
- Configurable retry logic

---

## 7. Dependency Injection

**Purpose**: Invert the control of object creation and dependencies.

**Location**: Throughout codebase (constructors accept dependencies)

**Example**:
```python
class TradePlanner:
    def __init__(
        self,
        database: Optional[Database] = None,
        market_filter: Optional[MarketFilter] = None,
        risk_manager: Optional[PolymarketRiskManager] = None,
    ):
        self.database = database or get_database()
        self.market_filter = market_filter or MarketFilter(self.database)
        self.risk_manager = risk_manager or PolymarketRiskManager(self.database)
```

**When to Use**:
- All service classes should accept dependencies via constructor
- Makes testing easier (can inject mocks)
- Enables configuration and flexibility

**Benefits**:
- Testability (can inject mocks)
- Flexibility (can swap implementations)
- Clear dependencies

---

## 8. Builder Pattern

**Purpose**: Construct complex objects step by step.

**Location**: Used implicitly in model construction

**Example**:
```python
# Pydantic models use builder-like pattern
order = Order(
    market_id="123",
    outcome_id="456",
    side=OrderSide.BUY,
    order_type=OrderType.LIMIT,
    quantity=Decimal("100"),
    price=Decimal("0.65"),
)
```

**When to Use**:
- Complex object construction with many optional parameters
- Need to validate object state during construction
- Pydantic models provide this pattern automatically

---

## 9. Singleton Pattern (Global Instances)

**Purpose**: Ensure a class has only one instance and provide global access.

**Location**: `src/polytrader/core/config.py`, `src/polytrader/data/storage/database.py`

**Example**:
```python
_database: Database | None = None

def get_database() -> Database:
    global _database
    if _database is None:
        settings = get_settings()
        _database = Database(settings.database_url)
    return _database
```

**When to Use**:
- Expensive resources (database connections, configuration)
- Need single instance across application
- Use sparingly (prefer dependency injection when possible)

**Benefits**:
- Resource efficiency
- Global access
- Lazy initialization

**Considerations**:
- Can make testing harder (shared state)
- Prefer dependency injection for testability

---

## 10. Template Method Pattern

**Purpose**: Define the skeleton of an algorithm in a base class, letting subclasses override specific steps.

**Location**: `src/polytrader/signals/polymarket/strategies/base_strategy.py`

**Example**:
```python
class BaseStrategy(ABC):
    def analyze(self, market, market_data, context):
        # Template method
        self.validate_inputs(market, market_data, context)
        signal = self._analyze_impl(market, market_data, context)
        return self._post_process(signal)
    
    @abstractmethod
    def _analyze_impl(self, market, market_data, context):
        # Subclasses implement this
        pass
```

**When to Use**:
- Multiple classes share common algorithm structure
- Want to enforce algorithm steps
- Base class defines flow, subclasses implement details

**Benefits**:
- Code reuse
- Enforces structure
- Easy to add new implementations

---

## 11. Adapter Pattern

**Purpose**: Allow incompatible interfaces to work together.

**Location**: Used when integrating external APIs

**Example**:
```python
class CLOBClient:
    """Adapter for Polymarket CLOB API."""
    
    def get_orderbook(self, market_id: str, outcome_id: str) -> OrderbookSnapshot:
        # Adapts CLOB API response to our OrderbookSnapshot model
        response = self.client.get(f"/book?market={market_id}&tokenId={outcome_id}")
        return self._parse_orderbook(response.json(), market_id, outcome_id)
```

**When to Use**:
- Integrating external APIs with different interfaces
- Converting between data formats
- Making incompatible interfaces compatible

**Benefits**:
- Decouples client code from external APIs
- Easy to swap implementations
- Centralizes adaptation logic

---

## Pattern Usage Guidelines

### When to Use Each Pattern

| Pattern | Use When | Example |
|---------|----------|---------|
| **Repository** | Data access | All database operations |
| **Strategy** | Multiple algorithms | Trading strategies |
| **Factory** | Object creation | Strategy registry |
| **Observer** | Event notifications | WebSocket subscriptions |
| **Circuit Breaker** | External services | API calls, database |
| **Retry** | Transient failures | Network operations |
| **Dependency Injection** | All services | All service classes |
| **Builder** | Complex objects | Pydantic models |
| **Singleton** | Expensive resources | Database, config |
| **Template Method** | Algorithm structure | Base strategy class |
| **Adapter** | External APIs | API clients |

### Anti-Patterns to Avoid

1. **God Object**: Classes with too many responsibilities
   - **Solution**: Split into smaller, focused classes

2. **Tight Coupling**: Direct dependencies between modules
   - **Solution**: Use dependency injection, interfaces

3. **Magic Numbers**: Hard-coded values
   - **Solution**: Use constants, configuration

4. **Copy-Paste Code**: Duplicate logic
   - **Solution**: Extract to shared functions/classes

5. **Premature Optimization**: Optimizing before measuring
   - **Solution**: Profile first, optimize bottlenecks

---

## Best Practices

1. **Prefer Composition over Inheritance**: Use dependency injection
2. **Program to Interfaces**: Depend on abstractions (ABC, protocols)
3. **Single Responsibility**: Each class should have one reason to change
4. **Open/Closed Principle**: Open for extension, closed for modification
5. **Don't Repeat Yourself**: Extract common patterns

---

## References

- [Design Patterns: Elements of Reusable Object-Oriented Software](https://en.wikipedia.org/wiki/Design_Patterns)
- [Python Design Patterns](https://python-patterns.guide/)
- [Refactoring Guru - Design Patterns](https://refactoring.guru/design-patterns)

---

*Last updated: 2025-01-16*
