# PolyTrader Quick Start Guide

Get started with PolyTrader in 5 minutes.

## Installation

```bash
cd polytrader
pip install -e ".[dev]"
```

## Quick Commands

### Check Status
```bash
polytrader status
polytrader status --json  # JSON output
```

### Run a Backtest

With generated sample data:
```bash
polytrader backtest --strategy momentum --balance 10000
```

With custom parameters:
```bash
polytrader backtest \
    --strategy mean_reversion \
    --balance 5000 \
    --days 60 \
    --output results.json
```

### Generate Sample Data
```bash
polytrader data --generate --market-id election-2024 --days 90 --output data.db
```

### Run Backtest with Database
```bash
polytrader backtest --db data.db --strategy momentum
```

### Paper Trading
```bash
polytrader paper --balance 10000 --strategy momentum
```

Press `Ctrl+C` to stop.

## Using CSV Data

### CSV Format
Your CSV should have columns for timestamp, bid, ask, and/or last price:

```csv
timestamp,bid,ask,last
2024-01-01 00:00:00,0.45,0.55,0.50
2024-01-01 01:00:00,0.46,0.56,0.51
```

### Import CSV Data
```bash
polytrader data --input prices.csv --market-id my-market --output data.db
```

### Backtest with CSV
```bash
polytrader backtest --data prices.csv --market-id my-market --strategy momentum
```

## Configuration File

Create `config.yaml` from the example:

```bash
cp config.example.yaml config.yaml
```

Then use with any command:
```bash
polytrader paper --config config.yaml
polytrader backtest --config config.yaml --strategy momentum
```

### Key Config Options

```yaml
# Risk management
risk:
  max_position_size: 1000
  max_daily_drawdown: 0.05  # 5%

# Strategies
strategies:
  - name: momentum
    enabled: true

# Logging
logging:
  level: INFO  # DEBUG, INFO, WARNING, ERROR
  format: console  # console or json
```

## Available Strategies

| Strategy | Description |
|----------|-------------|
| `momentum` | Buys when price is trending up, sells when trending down |
| `mean_reversion` | Buys when price is below average, sells when above |

## Running Tests

```bash
# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ --cov=polytrader

# Run specific test file
pytest tests/test_backtest.py -v
```

## Live Trading (Polymarket)

⚠️ **WARNING: Live trading uses real money!**

Set environment variables:
```bash
export POLYMARKET_API_KEY="your-key"
export POLYMARKET_API_SECRET="your-secret"
export POLYMARKET_PASSPHRASE="your-passphrase"
```

Then run:
```bash
polytrader live --strategy momentum
```

## Troubleshooting

### "Module not found" errors
Make sure you installed in development mode:
```bash
pip install -e ".[dev]"
```

### Database errors
Check the database path:
```bash
polytrader status --db /path/to/your.db
```

### View detailed logs
Use DEBUG level:
```bash
# In config.yaml
logging:
  level: DEBUG
```

## Next Steps

- Read [ARCHITECTURE.md](../ARCHITECTURE.md) for system design
- Read [CONVENTIONS.md](../CONVENTIONS.md) for code standards
- Check [config.example.yaml](../config.example.yaml) for all options
