# Agent Prompts for Backtest Integration

## Strategy Agent

**Prompt:**
```
Register all production strategies in StrategyRegistry so they appear in backtest CLI.

Requirements:
- Use StrategyRegistry.register() or auto_register_strategies()
- Ensure strategy.name, strategy.version, and default_config are set
- Strategies must extend BaseStrategy
- CLI uses get_default_registry() which auto-registers from examples module

Verify: python scripts/backtest_cli.py backtest list-strategies should show all strategies
```

## Data Agent

**Prompt:**
```
Ensure historical market data is available for backtest engine.

Requirements:
- Load OHLCV bars for common backtest date ranges (2024-01-01 onwards)
- Populate markets.resolution_date and markets.resolved_outcome_id for resolved markets
- Load orderbook snapshots if available (for realistic fill simulation)
- Verify data completeness: markets.active during backtest periods

Verify: BacktestEngine should find markets when running backtests
```

## API Agent (Optional - for frontend)

**Prompt:**
```
Create REST API endpoints for backtest execution.

Endpoints needed:
- POST /api/backtest/run - Accept backtest params, return job_id
- GET /api/backtest/results/{result_id} - Return serialized BacktestResult
- GET /api/backtest/results - List all results
- POST /api/backtest/compare - Compare multiple results

Use BacktestEngine.run_backtest() and BacktestResultSerializer.to_dict().
Handle async execution for long-running backtests.
```
