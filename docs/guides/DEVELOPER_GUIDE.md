# Developer Guide

This guide helps developers understand how to add new components, follow coding standards, and contribute to Polytrader.

## Table of Contents

1. [Getting Started](#getting-started)
2. [Project Structure](#project-structure)
3. [Adding New Components](#adding-new-components)
4. [Coding Standards](#coding-standards)
5. [Testing Requirements](#testing-requirements)
6. [Code Review Process](#code-review-process)

---

## Getting Started

### Prerequisites

- Python 3.9+
- PostgreSQL 14+ (optional, can use SQLite for development)
- Git

### Setup

1. **Clone Repository**:
   ```bash
   git clone <repository-url>
   cd polytrader
   ```

2. **Create Virtual Environment**:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install Dependencies**:
   ```bash
   pip install -e ".[dev]"
   ```

4. **Set Up Database** (optional):
   ```bash
   # For PostgreSQL
   ./scripts/setup_postgresql.sh
   
   # Or use SQLite (default)
   # No setup needed
   ```

5. **Configure Environment**:
   ```bash
   cp .env.example .env
   # Edit .env with your API keys
   ```

6. **Run Tests**:
   ```bash
   pytest
   ```

---

## Project Structure

```
polytrader/
├── core/              # Core domain (models, types, exceptions)
├── data/              # Data ingestion and storage
├── signals/           # Signal generation
├── risk/              # Risk management
├── execution/         # Order execution
├── backtest/          # Backtesting
├── api/               # REST API
└── observability/     # Monitoring
```

**See**: `docs/MODULE_BOUNDARIES.md` for detailed module boundaries

---

## Adding New Components

### Adding a New Strategy

1. **Create Strategy File**:
   ```python
   # src/polytrader/signals/polymarket/strategies/my_strategy.py
   from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
   from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
   from polytrader.core.models_polymarket import Market
   from polytrader.signals.polymarket.strategies.market_data import MarketData
   from polytrader.core.models import Signal
   
   class MyStrategy(BaseStrategy):
       """My custom trading strategy."""
       
       def analyze(
           self,
           market: Market,
           market_data: MarketData,
           context: StrategyContext,
       ) -> Optional[Signal]:
           # Your strategy logic here
           if condition:
               return Signal(
                   market_id=market.id,
                   outcome_id=outcome_id,
                   direction=SignalDirection.BUY,
                   strength=0.75,
               )
           return None
   ```

2. **Register Strategy** (if using registry):
   ```python
   from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
   
   registry = StrategyRegistry()
   registry.register("my_strategy", MyStrategy)
   ```

3. **Write Tests**:
   ```python
   # tests/unit/test_my_strategy.py
   def test_my_strategy_generates_signal():
       strategy = MyStrategy()
       signal = strategy.analyze(market, market_data, context)
       assert signal is not None
   ```

---

### Adding a New Data Source

1. **Create Data Source Class**:
   ```python
   # src/polytrader/data/sources/my_source.py
   from polytrader.data.sources.base import DataSource
   
   class MyDataSource(DataSource):
       @property
       def name(self) -> str:
           return "my_source"
       
       def fetch(self, symbol: str, **kwargs) -> dict:
           # Fetch data from source
           return {"data": [...]}
   ```

2. **Register Data Source**:
   ```python
   from polytrader.data.sources.registry import DataSourceRegistry
   
   registry = DataSourceRegistry()
   registry.register(MyDataSource())
   ```

**See**: `PROMPTS/AGENT_ALT_DATA.md` for detailed framework

---

### Adding a New Repository

1. **Create Repository Class**:
   ```python
   # src/polytrader/data/storage/repositories/my_repository.py
   from sqlalchemy.orm import Session
   from polytrader.data.storage.models import MyModel
   
   class MyRepository:
       def __init__(self, session: Session):
           self.session = session
       
       def get(self, id: str) -> Optional[MyModel]:
           return self.session.query(MyModel).filter(
               MyModel.id == id
           ).first()
       
       def create(self, entity: MyEntity) -> MyModel:
           db_entity = MyModel(...)
           self.session.add(db_entity)
           return db_entity
   ```

2. **Add to `__init__.py`**:
   ```python
   # src/polytrader/data/storage/repositories/__init__.py
   from .my_repository import MyRepository
   ```

---

### Adding a New API Endpoint

1. **Create Route File**:
   ```python
   # src/polytrader/api/routes/my_endpoint.py
   from fastapi import APIRouter, Depends
   from polytrader.data.storage import get_database
   
   router = APIRouter(prefix="/my-endpoint", tags=["my"])
   
   @router.get("/")
   async def get_my_data(db=Depends(get_database)):
       with db.session() as session:
           # Your logic here
           return {"data": [...]}
   ```

2. **Register Route**:
   ```python
   # src/polytrader/api/main.py
   from polytrader.api.routes.my_endpoint import router as my_router
   
   app.include_router(my_router)
   ```

---

## Coding Standards

### Code Style

**Follow**: Black, isort, Ruff (configured in `pyproject.toml`)

**Format Code**:
```bash
black src/
isort src/
ruff check src/
```

**Before Committing**:
```bash
# Run all formatters
black src/ tests/
isort src/ tests/
ruff check src/ tests/
```

---

### Type Hints

**Required**: All function signatures must have type hints

**Example**:
```python
def calculate_position_size(
    signal_strength: float,
    account_equity: Decimal,
    market: Market,
) -> Decimal:
    """Calculate position size."""
    pass
```

**Use**: `Optional[T]` for nullable types, `list[T]` for lists

---

### Docstrings

**Style**: Google style

**Example**:
```python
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
    """
    pass
```

---

### Naming Conventions

- **Classes**: `PascalCase` (e.g., `MarketRepository`)
- **Functions/Methods**: `snake_case` (e.g., `get_market`)
- **Constants**: `UPPER_SNAKE_CASE` (e.g., `MAX_POSITION_SIZE`)
- **Private Methods**: `_leading_underscore` (e.g., `_validate_order`)

---

### Error Handling

**Use Specific Exceptions**:
```python
# Good
raise DataNotFoundError(f"Market not found: {market_id}")

# Bad
raise Exception("Market not found")
```

**Log Before Raising**:
```python
logger.error("order_execution_failed", order_id=order.id, error=str(e))
raise ExecutionError(f"Failed to execute order: {e}") from e
```

**See**: `docs/ERROR_HANDLING.md` for detailed patterns

---

### Logging

**Use Structured Logging**:
```python
from polytrader.core.logging import get_logger

logger = get_logger(__name__)

logger.info("market_discovered", market_id=market.id, volume=market.volume_24h)
logger.error("order_failed", order_id=order.id, error=str(e))
```

**Log Levels**:
- **DEBUG**: Detailed information for debugging
- **INFO**: Normal operation, important events
- **WARNING**: Recoverable issues
- **ERROR**: Operation failed, needs attention

---

## Testing Requirements

### Test Structure

**Location**: `tests/`

**Organization**:
```
tests/
├── unit/          # Unit tests (fast, isolated)
├── integration/   # Integration tests (with database)
└── fixtures/      # Test data fixtures
```

---

### Writing Tests

**Example**:
```python
# tests/unit/test_my_component.py
import pytest
from polytrader.my_module import MyComponent

def test_my_component_works():
    """Test that my component works correctly."""
    component = MyComponent()
    result = component.do_something()
    assert result == expected_value
```

**Test Naming**: `test_<function_name>_<scenario>`

---

### Test Coverage

**Target**: 90%+ overall, 100% for critical paths

**Check Coverage**:
```bash
pytest --cov=src/polytrader --cov-report=html
open htmlcov/index.html
```

---

### Running Tests

**All Tests**:
```bash
pytest
```

**Unit Tests Only**:
```bash
pytest tests/unit/
```

**Integration Tests**:
```bash
pytest tests/integration/
```

**Specific Test**:
```bash
pytest tests/unit/test_my_component.py::test_my_component_works
```

---

## Code Review Process

### Before Submitting

1. **Run Tests**: All tests must pass
2. **Format Code**: Run Black, isort, Ruff
3. **Type Check**: Run mypy (if configured)
4. **Update Documentation**: Update relevant docs

### Pull Request Checklist

- [ ] All tests pass
- [ ] Code formatted (Black, isort)
- [ ] No linting errors (Ruff)
- [ ] Type hints added
- [ ] Docstrings added
- [ ] Documentation updated
- [ ] No breaking changes (or documented)

### Review Criteria

**Code Quality**:
- Follows coding standards
- Well-documented
- Proper error handling
- Type hints present

**Testing**:
- Adequate test coverage
- Tests are clear and maintainable
- Edge cases covered

**Architecture**:
- Follows module boundaries
- No circular dependencies
- Proper separation of concerns

---

## Common Patterns

### Repository Pattern

```python
class MyRepository:
    def __init__(self, session: Session):
        self.session = session
    
    def get(self, id: str) -> Optional[MyModel]:
        return self.session.query(MyModel).filter(
            MyModel.id == id
        ).first()
```

**See**: `docs/DESIGN_PATTERNS.md` for more patterns

---

### Retry Logic

```python
from polytrader.core.retry import retry_api_call

@retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
def fetch_data(self):
    # Automatically retries on failure
    pass
```

---

### Circuit Breaker

```python
from polytrader.core.circuit_breaker import get_circuit_breaker

circuit_breaker = get_circuit_breaker("my_service")

try:
    result = circuit_breaker.call(lambda: my_service.do_something())
except CircuitBreakerOpenError:
    # Fallback logic
    pass
```

---

## Caching Patterns

### Using In-Memory Cache (Current)

**For API Clients**:
```python
from cachetools import TTLCache
from functools import wraps

cache = TTLCache(maxsize=1000, ttl=60)

def cached_api_call(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        cache_key = f"{func.__name__}:{args}:{kwargs}"
        if cache_key in cache:
            return cache[cache_key]
        result = func(*args, **kwargs)
        cache[cache_key] = result
        return result
    return wrapper

@cached_api_call
def get_market(self, market_id: str):
    return self.client.get(f"/markets/{market_id}").json()
```

**For Database Queries**:
```python
# SignalEngine already uses caching
# See src/polytrader/signals/polymarket/signal_engine.py
```

### Future: Redis Cache (Phase 3)

When scaling horizontally, use cache abstraction layer:
```python
from polytrader.core.cache import get_cache

cache = get_cache()  # Returns InMemoryCache or RedisCache

def get_market(self, market_id: str):
    cache_key = f"market:{market_id}"
    market = cache.get(cache_key)
    if market is None:
        market = self._fetch_market(market_id)
        cache.set(cache_key, market, ttl=60)
    return market
```

**See**: [ARCHITECTURE.md](../ARCHITECTURE.md) DECISION-004 for caching strategy

---

## Message Queue Patterns (Future)

**Status**: Deferred until Orchestration agent completes (see DECISION-005)

If message queue is needed:
- **Redis Pub/Sub**: Simple, lightweight, if Redis already chosen for caching
- **RabbitMQ**: If guaranteed delivery and persistence required
- **Kafka**: Avoid (too complex for current needs)

**See**: [ARCHITECTURE.md](../ARCHITECTURE.md) DECISION-005 for message queue strategy

---

## Resources

- **Architecture**: `ARCHITECTURE.md`
- **Design Patterns**: `docs/DESIGN_PATTERNS.md`
- **Module Boundaries**: `docs/MODULE_BOUNDARIES.md`
- **Error Handling**: `docs/ERROR_HANDLING.md`
- **API Contracts**: `docs/API_CONTRACTS.md`
- **Coding Conventions**: `CONVENTIONS.md`

---

*Last updated: 2025-01-16*
