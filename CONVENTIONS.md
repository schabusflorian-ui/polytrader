# Code Conventions

## Python Style
- Python 3.11+ required
- Use type hints everywhere
- Follow PEP 8 with 100 char line limit
- Use `ruff` for linting and formatting

## Naming
- Classes: PascalCase (`MarketData`, `RiskManager`)
- Functions/methods: snake_case (`get_position`, `calculate_risk`)
- Constants: UPPER_SNAKE_CASE (`MAX_POSITION_SIZE`)
- Private: prefix with underscore (`_internal_state`)

## Async Conventions
- Async functions: prefix with `async_` only if sync version exists
- Use `asyncio.gather` for concurrent operations
- Always use `async with` for context managers
- Prefer `asyncio.TaskGroup` over bare `create_task`

## Pydantic Models
```python
from pydantic import BaseModel, Field
from decimal import Decimal

class Order(BaseModel):
    """Always include docstring."""

    market_id: str = Field(..., description="Market identifier")
    side: OrderSide
    size: Decimal = Field(..., gt=0)
    price: Decimal | None = None  # None for market orders

    model_config = {"frozen": True}  # Immutable by default
```

## Error Handling
- Define domain-specific exceptions in `core/exceptions.py`
- Never catch bare `Exception` except at top level
- Use `Result` pattern for expected failures
- Log errors with structured context

## Testing
- Test files mirror source structure: `src/polytrader/core/models.py` → `tests/unit/core/test_models.py`
- Use `pytest` fixtures for common setup
- Mock external services, never real API calls in unit tests
- Integration tests in `tests/integration/`

## Imports
```python
# Standard library
from decimal import Decimal
from datetime import datetime, UTC

# Third party
from pydantic import BaseModel

# Local
from polytrader.core.models import Order
```

## Decimal Handling
- Always use `Decimal` for prices and quantities
- Never use `float` for financial calculations
- Define precision constants per exchange
