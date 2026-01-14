# PolyTrader - Working Instructions

## Project Overview
Prediction market trading platform supporting Polymarket and other prediction market exchanges.

## Quick Start
```bash
# Install dependencies
pip install -e ".[dev]"

# Run tests
pytest

# Start paper trading
python -m polytrader.cli paper --config config.yaml

# Run backtest
python -m polytrader.cli backtest --strategy momentum --start 2024-01-01
```

## Architecture
- **src/polytrader/core/**: Domain models (Market, Order, Position, Trade)
- **src/polytrader/exchanges/**: Exchange adapters (Polymarket, Paper)
- **src/polytrader/strategies/**: Trading strategy implementations
- **src/polytrader/data/**: Data persistence layer (SQLite/TimescaleDB)
- **src/polytrader/backtest/**: Backtesting engine
- **src/polytrader/risk/**: Risk management and position sizing

## Key Patterns
1. All exchange interactions go through the `Exchange` protocol
2. Strategies receive market data via `DataFeed` and emit `Signal` objects
3. Risk manager validates all orders before submission
4. Paper trading uses the same interface as live trading

## Testing
- Unit tests: `pytest tests/unit/`
- Integration tests: `pytest tests/integration/`
- Run with coverage: `pytest --cov=polytrader`

## Configuration
See `config.example.yaml` for configuration options.
