# Agent Competition Setup Guide

## Overview

This guide explains how to set up and run the agent competition system for evolutionary strategy selection.

## Prerequisites

### 1. Historical Data

Check what historical data is available:

```bash
python scripts/check_historical_data.py
```

If insufficient data, backfill:

```bash
# Backfill last 180 days
python scripts/backfill_historical.py --all --days 180

# Or backfill specific time period
python scripts/backfill_historical.py --all --start-date 2024-01-01 --end-date 2024-12-31
```

### 2. Strategy Registration

Strategies must be registered in `StrategyRegistry` before agents can use them.

Strategies are auto-registered from:
- `src/polytrader/signals/polymarket/strategies/examples/`

Or manually register:

```python
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.auto_register import register_strategy_from_class

registry = StrategyRegistry()
register_strategy_from_class(
    registry=registry,
    strategy_class=YourStrategy,
    default_config={},
    description="Your description",
)
```

### 3. Agent Registration

Register agents with their strategies:

```python
from polytrader.agents.registry import AgentStrategyRegistry

agent_registry = AgentStrategyRegistry()

agent_registry.register_agent(
    agent_name="value_hunter",
    strategy_names=["ValueBasedMarketSelection", "ClearWinDetection"],
    description="Value-based trading strategies",
    specialization="value-based",
    substrategies=["Value-Based Market Selection", "Clear Win Detection"],
)
```

Or use the helper script (after strategies are implemented):

```bash
python scripts/register_agents.py
```

## Running Agent Competition

### Using CLI

```bash
# Run competition for all agents
python scripts/agent_competition.py run \
  --start 2024-01-01 \
  --end 2024-12-31 \
  --capital 10000 \
  --output leaderboard.json

# Run competition for specific agents
python scripts/agent_competition.py run \
  --start 2024-01-01 \
  --end 2024-12-31 \
  --capital 10000 \
  --agents value_hunter,sentiment_trader,arbitrage_specialist

# List all registered agents
python scripts/agent_competition.py list-agents

# Show agent details
python scripts/agent_competition.py show-agent value_hunter
```

### Using Python API

```python
from datetime import datetime
from decimal import Decimal
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.agents.backtest_runner import AgentBacktestRunner, AgentBacktestConfig
from polytrader.agents.competition import AgentCompetition

# Initialize
agent_registry = AgentStrategyRegistry()
competition = AgentCompetition()
runner = AgentBacktestRunner(agent_registry=agent_registry, competition=competition)

# Run competition
config = AgentBacktestConfig(
    start_date=datetime(2024, 1, 1),
    end_date=datetime(2024, 12, 31),
    initial_capital=Decimal("10000"),
)

result = runner.run_all_agents(config)

# Access leaderboard
leaderboard = result.leaderboard
print(f"Top agent: {leaderboard.rankings[0].agent_name}")
print(f"Sharpe: {leaderboard.rankings[0].sharpe_ratio}")
print(f"Capital allocated: ${leaderboard.rankings[0].capital_allocation}")
```

## Competition Metrics

Agents are ranked based on weighted score:

- **Sharpe Ratio** (40%): Risk-adjusted returns
- **Maximum Drawdown** (20%): Downside protection
- **Alpha** (20%): Returns above benchmark
- **Win Rate** (10%): Percentage of profitable trades
- **Profit Factor** (10%): Gross profit / Gross loss

## Capital Allocation

Based on rankings:

- **Tier 1 (Top 3)**: 30% of total capital (10% each)
- **Tier 2 (Rank 4-6)**: 20% of total capital (~6.67% each)
- **Tier 3 (Rank 7-9)**: 10% of total capital (~3.33% each)
- **Tier 4 (Bottom 1)**: 5% of total capital

## Workflow

### Phase 1: Single Agent Testing

1. Implement agent strategies
2. Register strategies in StrategyRegistry
3. Register agent in AgentStrategyRegistry
4. Run backtest for single agent:

```bash
python scripts/backtest_cli.py backtest run \
  --strategy YourStrategy \
  --start 2024-01-01 \
  --end 2024-12-31 \
  --capital 10000
```

### Phase 2: Competition Infrastructure

1. Verify historical data
2. Register all agents
3. Test competition system with 2-3 agents

### Phase 3: Full Competition

1. All agents implement strategies
2. Run full competition
3. Generate leaderboard
4. Analyze results
5. Evolutionary selection (bottom performers revise)

## Troubleshooting

### No Historical Data

**Problem**: `no_markets_found` error

**Solution**:
```bash
# Check data
python scripts/check_historical_data.py

# Backfill if needed
python scripts/backfill_historical.py --all --days 180
```

### Strategy Not Found

**Problem**: `Strategy not found: X`

**Solution**:
- Ensure strategy is registered in StrategyRegistry
- Check strategy name matches exactly
- Verify strategy is in auto-registration path

### Agent Not Found

**Problem**: `Agent not found: X`

**Solution**:
- Register agent using `AgentStrategyRegistry.register_agent()`
- Or use `python scripts/register_agents.py`
- Verify agent name matches

### Insufficient Trades

**Problem**: Agent has < 10 trades (minimum requirement)

**Solution**:
- Check strategy is generating signals
- Verify market data is available
- Adjust strategy parameters to be more active
- Check time period has sufficient markets

## Next Steps

1. **Test with Agent 1** (Value Hunter)
2. **Build competition infrastructure** (in progress)
3. **Verify historical data**
4. **Register all agents**
5. **Run initial competition**
6. **Evolutionary selection**
