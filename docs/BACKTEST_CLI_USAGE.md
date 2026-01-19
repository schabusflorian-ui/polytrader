# Backtest CLI Usage Guide

## Overview

The backtest CLI provides a command-line interface for running backtests, viewing results, and comparing strategies without writing Python code.

## Installation

Ensure dependencies are installed:
```bash
pip install -e .[dev]
```

## Basic Usage

### List Available Strategies

```bash
python scripts/backtest_cli.py backtest list-strategies
```

### Run a Single Backtest

```bash
python scripts/backtest_cli.py backtest run \
  --strategy MyStrategy \
  --start 2024-01-01 \
  --end 2024-12-31 \
  --capital 10000
```

### View Backtest Results

```bash
python scripts/backtest_cli.py backtest view <result_id>
```

### Export Results

```bash
# Export as JSON
python scripts/backtest_cli.py backtest export <result_id> --format json --output result.json

# Export as CSV
python scripts/backtest_cli.py backtest export <result_id> --format csv --output result.csv

# Export as HTML report
python scripts/backtest_cli.py backtest export <result_id> --format html --output report.html
```

### Compare Multiple Strategies

```bash
python scripts/backtest_cli.py backtest compare \
  --results result1,result2,result3 \
  --output comparison.png
```

### Run Batch Backtests

```bash
# Using CLI arguments
python scripts/backtest_cli.py backtest batch \
  --strategies Strategy1,Strategy2,Strategy3 \
  --start 2024-01-01 \
  --end 2024-12-31 \
  --capital 10000 \
  --output batch_summary.html

# Using config file
python scripts/backtest_cli.py backtest batch \
  --config batch_config.yaml \
  --output batch_summary.html
```

## Configuration Files

### Backtest Config (YAML)

```yaml
slippage_bps: 10
fee_rate: 0.025
gas_fee_per_trade: 0.05
risk_free_rate: 0.02
timestep_minutes: 1
kelly_config:
  fractional_kelly: 0.25
  max_position_size: 0.1
  min_position_size: 0.01
```

### Batch Config (YAML)

```yaml
strategies:
  - Strategy1
  - Strategy2
  - Strategy3
start_date: "2024-01-01"
end_date: "2024-12-31"
initial_capital: 10000
parallel: true
max_workers: 4
backtest:
  slippage_bps: 10
  fee_rate: 0.025
  gas_fee_per_trade: 0.05
```

## Results Storage

Backtest results are stored in:
- **Results**: `~/.polytrader/backtest_results/<result_id>.json`
- **Reports**: `~/.polytrader/backtest_reports/<result_id>.html`

## Features

### Market Resolution Tracking

The backtest engine automatically:
- Detects market resolutions during the backtest period
- Calculates realized P&L when markets resolve
- Tracks resolution metrics in results

### Strategy Comparison

Compare multiple strategies by:
- Sharpe Ratio
- Total Return %
- Max Drawdown %
- Win Rate
- And more...

### Batch Execution

Run multiple strategies in parallel:
- Automatic parallelization
- Aggregate statistics
- Summary reports

## Dependencies

### Strategy Registration

For strategies to appear in `list-strategies`, they must be registered in the `StrategyRegistry`. The strategy agent should:

1. Register strategies using `StrategyRegistry.register()`
2. Or use `auto_register_strategies()` to auto-discover strategies

### Database

The backtest engine requires:
- Market data in the database
- OHLCV bars for price history
- Orderbook snapshots for fill simulation
- Market resolution dates for accurate settlement

## Troubleshooting

### No Strategies Found

If `list-strategies` returns empty:
- Ensure strategies are registered in `StrategyRegistry`
- Check that strategies extend `BaseStrategy`
- Verify strategy module is importable

### No Markets Found

If backtest finds no markets:
- Verify market data exists in database for the date range
- Check market `start_date` and `end_date` fields
- Ensure markets are active during the backtest period

### Import Errors

If you see import errors:
- Ensure `PYTHONPATH` includes the `src` directory
- Or run from project root: `PYTHONPATH=src:$PYTHONPATH python scripts/backtest_cli.py ...`

## Next Steps

1. **Strategy Registration**: Ensure all strategies are registered for CLI discovery
2. **Data Availability**: Verify historical market data is loaded for backtest date ranges
3. **Testing**: Run sample backtests to verify end-to-end functionality
4. **Documentation**: Add strategy-specific documentation for quant traders
