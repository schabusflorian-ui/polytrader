# Agent Backtesting Infrastructure - Handoff Document

## Overview

The backtest agent has prepared complete infrastructure for Agents 01-06 to independently backtest and optimize their strategies.

## What's Ready

### Infrastructure ✅
- Full backtest engine with CLI
- Walk-forward validation
- Parameter optimization (grid search + Bayesian)
- Monte Carlo simulation
- Tail risk analysis
- Black swan stress testing
- Kelly criterion integration
- Market resolution simulation
- CLV tracking (edge detection)
- Strategy comparison tools

### Data ✅
- 190,154+ OHLCV bars (5-min)
- 11,043 markets covered
- 47+ hours historical data (Jan 17-19, 2026)
- Market resolutions tracked
- Whale trader data available

### Self-Service Tools ✅
- Quick start script: `scripts/agent_backtest_quickstart.py`
- Full workflow: `scripts/agent_backtest_workflow.py`
- Data validation: `scripts/validate_backtest_data.py`
- Monte Carlo: `scripts/run_agent_monte_carlo.py`
- Configuration templates for all 6 agents

### Documentation ✅
- `docs/AGENT_BACKTESTING_GUIDE.md` - Complete usage guide
- `docs/AGENT_BACKTEST_TROUBLESHOOTING.md` - Problem solving
- `docs/BACKTEST_CLI_USAGE.md` - CLI reference
- `docs/BACKTEST_PRODUCTION_READY.md` - Status overview

## Getting Started (Per Agent)

### Agent 01 (Value Hunter)

**Quick Start:**
```bash
python scripts/agent_backtest_quickstart.py --agent-id 1
```

**Your Data:**
- ✅ OHLCV bars available
- ✅ Market metadata available
- ✅ Resolution data available

**Your Strategies:**
- MeanReversionValueStrategy
- MomentumValueStrategy  
- TimeDecayValueStrategy

**Focus:** CLV > 0 (must beat closing line)

**Config:** `config/backtest_templates/agent_01_config.yaml`

### Agent 02 (Sentiment Trader)

**Quick Start:**
```bash
python scripts/agent_backtest_quickstart.py --agent-id 2
```

**Your Data:**
- ✅ OHLCV bars available
- ✅ Whale consensus data available
- ⚠️  Sentiment data (may be limited)

**Your Strategies:**
- ContrararianStrategy
- SentimentMeanReversionStrategy
- VolatilitySentimentStrategy

**Focus:** Regime robustness

**Config:** `config/backtest_templates/agent_02_config.yaml`

### Agent 03 (Arbitrage Specialist)

**Quick Start:**
```bash
python scripts/agent_backtest_quickstart.py --agent-id 3
```

**Your Data:**
- ✅ OHLCV bars available
- ✅ Multiple outcomes available
- ✅ Cross-market data available

**Your Strategies:**
- StatisticalArbitrageStrategy
- TriangularArbitrageStrategy
- CorrelationArbitrageStrategy
- CrossPlatformArbitrageStrategy

**Focus:** Win rate > 80%, fast execution

**Config:** `config/backtest_templates/agent_03_config.yaml`

### Agent 04 (Information Edge)

**Quick Start:**
```bash
python scripts/agent_backtest_quickstart.py --agent-id 4
```

**Your Data:**
- ✅ OHLCV bars available
- ✅ Whale positions available
- ⚠️  Orderbook data (limited)

**Your Strategies:**
- InformationAsymmetryStrategy
- WhaleFollowingStrategy
- InformationFlowStrategy

**Focus:** Early signal detection

**Config:** `config/backtest_templates/agent_04_config.yaml`

### Agent 05 (Timing Master)

**Quick Start:**
```bash
python scripts/agent_backtest_quickstart.py --agent-id 5
```

**Your Data:**
- ✅ OHLCV bars with timestamps available
- ✅ Market close dates available
- ✅ Time-decay analysis possible

**Your Strategies:**
- TimeDecayStrategy
- OptimalTimingStrategy
- TemporalPatternStrategy

**Focus:** Entry/exit timing accuracy

**Config:** `config/backtest_templates/agent_05_config.yaml`

### Agent 06 (Market Maker)

**Quick Start:**
```bash
python scripts/agent_backtest_quickstart.py --agent-id 6
```

**Your Data:**
- ✅ OHLCV bars available
- ⚠️  Orderbook data (schema ready, no data yet)
- ⚠️  Can use mid-price proxy for now

**Your Strategies:**
- LiquidityFarmingStrategy
- SpreadCaptureStrategy
- BondingStrategy

**Focus:** Spread capture, inventory management

**Config:** `config/backtest_templates/agent_06_config.yaml`

**Note:** Limited by orderbook data availability. Can backtest on OHLCV but full validation requires orderbook snapshots.

## Workflow for Each Agent

### 1. Validate Data

```bash
python scripts/validate_backtest_data.py --agent-id <ID>
```

Check that your required data is available.

### 2. Run Baseline

```bash
python scripts/agent_backtest_quickstart.py --agent-id <ID>
```

Establishes baseline performance.

### 3. Optimize Parameters (Optional)

```bash
# Use Python API for parameter optimization
python -c "
from polytrader.backtest import ParameterOptimizer
from yourstrategies import YourStrategy
# ... run optimization
"
```

### 4. Validate with Walk-Forward

```bash
python scripts/agent_backtest_workflow.py \
  --agent-id <ID> \
  --strategies YourStrategy
```

Prevents overfitting.

### 5. Assess Risks

```bash
python scripts/run_agent_monte_carlo.py \
  --agent-id <ID> \
  --strategy YourStrategy \
  --iterations 1000
```

Understand worst-case scenarios.

### 6. Deploy Improvements

Update your strategy parameters with optimized values and deploy to paper trading.

## Success Criteria

Each agent must meet:
- ✅ Overfitting score < 1.5
- ✅ Sharpe ratio > 1.0 (agent-specific targets vary)
- ✅ Positive CLV (has edge)
- ✅ Risk of ruin < 5%
- ✅ Sample size adequate

## Support

**Questions?**
- Read: `docs/AGENT_BACKTESTING_GUIDE.md`
- Troubleshoot: `docs/AGENT_BACKTEST_TROUBLESHOOTING.md`
- CLI usage: `docs/BACKTEST_CLI_USAGE.md`

**Issues?**
- Check your agent's roadblock document in `PROMPTS/AGENTS/`
- Verify data: `python scripts/validate_backtest_data.py --agent-id <ID>`
- Check bias prevention: `docs/BIAS_PREVENTION_GUIDE.md`

## Next Steps

1. Each agent: Run quickstart to verify setup
2. Each agent: Backtest all their strategies
3. Each agent: Optimize best performers
4. System: Track all agents' progress
5. System: Generate leaderboard
6. Deploy: Best strategies to paper trading

**The infrastructure is ready. Agents can now independently backtest and optimize their strategies.**
