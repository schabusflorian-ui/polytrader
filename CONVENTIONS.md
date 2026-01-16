# CONVENTIONS.md — Polytrader Code Standards

> Follow these conventions for all code in the project. Consistency enables speed.

---

## Python Style

### Formatting

- **Formatter:** Black (default settings, line length 88)
- **Import sorting:** isort (Black-compatible profile)
- **Linting:** Ruff (replaces flake8, faster)

```bash
# Format everything
black src/ tests/
isort src/ tests/
ruff check src/ tests/ --fix
```

### Type Hints

All functions must have complete type hints. No exceptions.

```python
# BAD
def calculate_returns(prices):
    return prices.pct_change()

# GOOD
def calculate_returns(prices: pd.Series) -> pd.Series:
    return prices.pct_change()
```

Use `from __future__ import annotations` for forward references.

### Imports

Order (isort handles this):
1. Standard library
2. Third-party packages
3. Local imports

```python
# Standard library
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

# Third-party
import pandas as pd
import numpy as np
from pydantic import BaseModel

# Local
from polytrader.core.models import Position
from polytrader.signals.base import Signal
```

Never use `from module import *`.

---

## Naming Conventions

### Files and Modules

```
lowercase_with_underscores.py
```

### Classes

```python
class OrderManager:          # PascalCase
class RSIIndicator:          # Acronyms stay uppercase
class OHLCVBar:              # Domain terms preserved
```

### Functions and Methods

```python
def calculate_position_size():    # lowercase_with_underscores
def _internal_helper():           # Single underscore for internal
```

### Variables

```python
current_price = 100.50            # lowercase_with_underscores
MAX_POSITION_SIZE = 1000          # UPPERCASE for constants
_cached_value = None              # Underscore for module-private
```

### Trading-Specific Naming

Be precise with trading terminology:

```python
# Prices
bid_price, ask_price, mid_price, last_price
entry_price, exit_price, fill_price

# Quantities  
quantity, filled_quantity, remaining_quantity
position_size, order_size

# Times
timestamp, created_at, filled_at, expires_at
as_of_date  # For point-in-time queries

# Signals
signal_value, signal_strength, signal_direction

# Money
pnl, realized_pnl, unrealized_pnl
gross_pnl, net_pnl  # Before/after costs
```

---

## Code Structure

### File Length

- **Target:** < 300 lines per file
- **Hard limit:** 500 lines — if longer, refactor

### Function Length

- **Target:** < 30 lines per function
- **Hard limit:** 50 lines — if longer, extract helpers

### Class Size

- **Target:** < 200 lines per class
- **Hard limit:** 300 lines — consider splitting responsibilities

### Cyclomatic Complexity

- **Target:** < 10 per function
- Deeply nested code is hard to test and debug

---

## Documentation

### Module Docstrings

Every module needs a docstring explaining its purpose:

```python
"""
Position sizing calculations based on risk parameters.

This module provides functions for calculating appropriate position
sizes given account equity, risk tolerance, and signal strength.

Key functions:
- calculate_position_size: Main entry point for sizing
- apply_risk_limits: Enforce maximum exposure rules
"""
```

### Function Docstrings

Use Google-style docstrings:

```python
def calculate_position_size(
    signal: Signal,
    equity: Decimal,
    risk_per_trade: Decimal,
) -> Decimal:
    """Calculate position size based on signal and risk parameters.
    
    Uses fixed fractional position sizing with signal strength scaling.
    
    Args:
        signal: Trading signal with direction and strength.
        equity: Current account equity.
        risk_per_trade: Maximum risk per trade as decimal (e.g., 0.02 for 2%).
    
    Returns:
        Position size in base currency units.
    
    Raises:
        ValueError: If risk_per_trade is outside [0, 1] range.
        InsufficientEquityError: If equity is below minimum threshold.
    
    Example:
        >>> signal = Signal(direction=1, strength=0.8)
        >>> size = calculate_position_size(signal, Decimal("100000"), Decimal("0.02"))
        >>> print(size)
        Decimal('1600.00')
    """
```

### Comments

```python
# GOOD: Explains WHY, not what
# Using mid-price to avoid bid-ask bounce in signal calculation
price = (bid + ask) / 2

# BAD: Explains what (code already shows this)
# Calculate the average of bid and ask
price = (bid + ask) / 2

# GOOD: Warns about non-obvious behavior
# WARNING: This mutates the input dataframe for performance
df["returns"] = df["close"].pct_change()

# GOOD: References external knowledge
# Based on "Advances in Financial ML" Chapter 5 (Lopez de Prado)
def calculate_triple_barrier_labels(...):
```

---

## Error Handling

### Exception Hierarchy

```python
# Base exception for all polytrader errors
class PolytraderError(Exception):
    """Base exception for polytrader."""
    pass

# Domain-specific exceptions
class DataError(PolytraderError):
    """Data ingestion or quality issues."""
    pass

class SignalError(PolytraderError):
    """Signal generation failures."""
    pass

class RiskError(PolytraderError):
    """Risk limit violations."""
    pass

class ExecutionError(PolytraderError):
    """Order execution failures."""
    pass
```

### Raising Exceptions

```python
# Include context in exception messages
raise DataError(f"Missing price data for {symbol} on {date}")

# Chain exceptions to preserve stack trace
try:
    result = external_api.fetch(symbol)
except APIError as e:
    raise DataError(f"Failed to fetch {symbol}") from e
```

### Catching Exceptions

```python
# BAD: Catches everything, hides bugs
try:
    do_something()
except:
    pass

# BAD: Catches too broadly
try:
    do_something()
except Exception as e:
    logger.error(e)

# GOOD: Catches specific exceptions
try:
    price = fetch_price(symbol)
except NetworkError:
    price = get_cached_price(symbol)
except DataNotFoundError:
    raise  # Let it propagate
```

---

## Testing Conventions

### Test File Naming

```
tests/
├── unit/
│   ├── test_position_sizing.py      # Matches: position_sizing.py
│   └── test_risk_calculator.py      # Matches: risk_calculator.py
├── integration/
│   └── test_order_flow.py           # End-to-end flows
└── fixtures/
    └── market_data.py               # Shared test data
```

### Test Function Naming

```python
# Pattern: test_<function>_<scenario>_<expected>
def test_calculate_size_with_max_risk_returns_capped_size():
    ...

def test_calculate_size_with_zero_equity_raises_error():
    ...

def test_calculate_size_with_negative_signal_returns_short():
    ...
```

### Test Structure (Arrange-Act-Assert)

```python
def test_position_size_respects_max_limit():
    # Arrange
    signal = Signal(direction=1, strength=1.0)
    equity = Decimal("1000000")
    max_size = Decimal("10000")
    
    # Act
    result = calculate_position_size(signal, equity, max_size=max_size)
    
    # Assert
    assert result <= max_size
    assert result > 0
```

---

## Logging Conventions

### Logger Setup

```python
import structlog

logger = structlog.get_logger(__name__)
```

### Log Levels

| Level | Use For |
|-------|---------|
| DEBUG | Detailed diagnostic info (disabled in prod) |
| INFO | Normal operations: trades, signals, state changes |
| WARNING | Recoverable issues: retry succeeded, fallback used |
| ERROR | Failures requiring attention: API down, data missing |
| CRITICAL | System unusable: cannot connect to broker |

### Structured Logging

```python
# GOOD: Structured with context
logger.info(
    "order_submitted",
    symbol=order.symbol,
    side=order.side,
    quantity=order.quantity,
    order_id=order.id,
)

# BAD: Unstructured string formatting
logger.info(f"Submitted order {order.id} for {order.quantity} {order.symbol}")
```

### What to Log

```python
# External API calls
logger.info("api_request", url=url, method="GET")
logger.info("api_response", url=url, status=response.status, latency_ms=latency)

# Trading decisions
logger.info("signal_generated", symbol=symbol, direction=direction, strength=strength)
logger.info("order_created", order_id=order.id, reason=reason)
logger.info("order_filled", order_id=order.id, fill_price=price, slippage=slippage)

# Errors with context
logger.error("order_rejected", order_id=order.id, reason=rejection.reason)
```

---

## Git Conventions

### Branch Names

```
feature/add-momentum-signal
feature/implement-risk-parity
fix/handle-partial-fills
fix/timezone-conversion-bug
refactor/extract-order-router
docs/api-documentation
test/add-backtest-coverage
```

### Commit Messages

```
<type>(<scope>): <description>

[optional body]

[optional footer]
```

Types: `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`

Examples:
```
feat(signals): add Bollinger Band breakout indicator

Implements BB breakout signal with configurable lookback
and standard deviation multiplier.

Closes #42
```

```
fix(execution): handle exchange timeout gracefully

Previously, timeout errors caused position state to become
inconsistent. Now we query position after timeout before
retrying.
```

---

## Configuration

### Environment Variables

```python
# Use pydantic Settings for validation
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    database_url: str
    broker_api_key: str
    broker_api_secret: str
    log_level: str = "INFO"
    max_position_size: Decimal = Decimal("100000")
    
    class Config:
        env_file = ".env"
```

### Never Hardcode

```python
# BAD
API_KEY = "sk-abc123..."
MAX_POSITION = 10000

# GOOD
API_KEY = os.environ["BROKER_API_KEY"]
MAX_POSITION = settings.max_position_size
```

---

## Performance Guidelines

### Pandas

```python
# BAD: Iterating row by row
for idx, row in df.iterrows():
    df.loc[idx, "signal"] = calculate(row)

# GOOD: Vectorized operations
df["signal"] = calculate_vectorized(df)

# GOOD: Apply when vectorization not possible
df["signal"] = df.apply(calculate, axis=1)
```

### Database

```python
# BAD: N+1 queries
for trade in trades:
    position = get_position(trade.symbol)  # Query per trade

# GOOD: Batch query
symbols = [t.symbol for t in trades]
positions = get_positions(symbols)  # Single query
position_map = {p.symbol: p for p in positions}
```

### Memory

```python
# For large datasets, use generators
def stream_prices(file_path: Path) -> Iterator[OHLCVBar]:
    for chunk in pd.read_csv(file_path, chunksize=10000):
        for _, row in chunk.iterrows():
            yield OHLCVBar.from_row(row)
```

---

*These conventions are living guidelines. Propose changes via PR if something isn't working.*
