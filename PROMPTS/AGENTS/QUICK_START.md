# Agent Competition Quick Start

## What's Ready

✅ **All infrastructure built and ready**

- Agent Competition System
- Agent Backtest Runner  
- Agent Strategy Registry
- CLI Tools
- Historical Data Checker
- Documentation

## Quick Test (After Agent 1 Implements Strategies)

### 1. Check Historical Data
```bash
python scripts/check_historical_data.py
```

### 2. Register Agent 1
```python
from polytrader.agents.registry import AgentStrategyRegistry

agent_registry = AgentStrategyRegistry()
agent_registry.register_agent(
    agent_name="value_hunter",
    strategy_names=["ValueBasedMarketSelection"],  # Your strategy names
    description="Value-based trading strategies",
    specialization="value-based",
)
```

### 3. Run Single Agent Backtest
```bash
python scripts/backtest_cli.py backtest run \
  --strategy ValueBasedMarketSelection \
  --start 2024-01-01 \
  --end 2024-12-31 \
  --capital 10000
```

### 4. Run Competition (Once Multiple Agents Ready)
```bash
python scripts/agent_competition.py run \
  --start 2024-01-01 \
  --end 2024-12-31 \
  --capital 10000 \
  --agents value_hunter \
  --output leaderboard.json
```

## Files Created

### Core Infrastructure
- `src/polytrader/agents/competition.py` - Competition system
- `src/polytrader/agents/backtest_runner.py` - Agent backtest runner
- `src/polytrader/agents/registry.py` - Agent registry
- `src/polytrader/agents/__init__.py` - Package exports

### Scripts
- `scripts/agent_competition.py` - Competition CLI
- `scripts/check_historical_data.py` - Data checker
- `scripts/register_agents.py` - Agent registration helper

### Documentation
- `docs/AGENT_COMPETITION_SETUP.md` - Setup guide
- `PROMPTS/AGENTS/INFRASTRUCTURE_BUILT.md` - What was built
- `PROMPTS/AGENTS/INFRASTRUCTURE_READINESS.md` - Readiness assessment

## Next Steps

1. **You**: Test Agent 1 (Value Hunter) with backtesting
2. **Me**: Infrastructure is ready, waiting for strategies
3. **Together**: Once Agent 1 works, we can test competition system
4. **Future**: All agents implement strategies → Full competition

## Key Commands

```bash
# Check data
python scripts/check_historical_data.py

# Run single agent backtest
python scripts/backtest_cli.py backtest run --strategy X --start YYYY-MM-DD --end YYYY-MM-DD

# Run competition
python scripts/agent_competition.py run --start YYYY-MM-DD --end YYYY-MM-DD --capital 10000

# List agents
python scripts/agent_competition.py list-agents
```

**Everything is ready. Test Agent 1 and let me know when you're ready for the competition!**
