# Agent Prompts for Backtesting

This directory contains specialized prompts for AI agents responsible for backtesting and optimizing different aspects of the Polytrader system.

## Agent Overview

| Agent | File | Responsibility |
|-------|------|----------------|
| **Agent Kelly** | [KELLY_OPTIMIZATION_AGENT.md](KELLY_OPTIMIZATION_AGENT.md) | Kelly criterion optimization, probability calibration, edge estimation |
| **Agent Factor** | [FACTOR_ANALYSIS_AGENT.md](FACTOR_ANALYSIS_AGENT.md) | Factor IC analysis, decay tracking, alpha/beta decomposition |
| **Agent Value** | [VALUE_STRATEGY_AGENT.md](VALUE_STRATEGY_AGENT.md) | Value-based strategies (mean reversion, momentum value, time decay) |
| **Agent InfoFlow** | [INFORMATION_FLOW_STRATEGY_AGENT.md](INFORMATION_FLOW_STRATEGY_AGENT.md) | Information flow, whale following, orderflow strategies |
| **Agent Sentiment** | [SENTIMENT_STRATEGY_AGENT.md](SENTIMENT_STRATEGY_AGENT.md) | Sentiment & contrarian strategies |
| **Agent Arb** | [ARBITRAGE_STRATEGY_AGENT.md](ARBITRAGE_STRATEGY_AGENT.md) | Arbitrage strategies (triangular, stat arb, spread capture) |
| **Agent Micro** | [MICROSTRUCTURE_STRATEGY_AGENT.md](MICROSTRUCTURE_STRATEGY_AGENT.md) | Market microstructure strategies |
| **Agent Efficiency** | [MARKET_EFFICIENCY_STRATEGY_AGENT.md](MARKET_EFFICIENCY_STRATEGY_AGENT.md) | Market efficiency & timing strategies |

## Division of Responsibilities

### Infrastructure (Built by Main Agent)
- Statistical foundation (stratified sampling, bootstrap, multiple comparison)
- Execution simulator (market impact, slippage, partial fills)
- Signal decay tracker
- Regime classifier
- Stress testing framework
- Data providers and backtesting engine

### Kelly Optimization (Agent Kelly)
- `base_fraction` optimization
- `calibration_alpha` tuning
- Probability calibration validation
- Edge estimation accuracy
- Regime-conditional Kelly
- Correlation impact analysis

### Factor Research (Agent Factor)
- Factor IC calculation for all 17+ factors
- Factor decay analysis
- Category-specific IC
- Regime-specific IC
- Factor interaction analysis
- Alpha vs beta decomposition
- New factor discovery

### Strategy Backtesting (Strategy Agents)
Each strategy agent handles:
- Baseline performance assessment
- Parameter optimization
- Category-specific performance
- Regime-conditional performance
- Factor exposure analysis
- Execution reality check
- Stress testing
- Signal decay analysis

## Workflow

```
┌─────────────────────────────────────────────────────────────┐
│                    Main Agent                                │
│  Builds infrastructure: samplers, bootstrap, regime, etc.   │
└─────────────────────────┬───────────────────────────────────┘
                          │
        ┌─────────────────┼─────────────────┐
        │                 │                 │
        ▼                 ▼                 ▼
┌───────────────┐ ┌───────────────┐ ┌───────────────┐
│  Agent Kelly  │ │ Agent Factor  │ │Strategy Agents│
│               │ │               │ │(7 category    │
│ Kelly sizing  │ │ Factor IC     │ │ agents)       │
│ optimization  │ │ & research    │ │               │
└───────────────┘ └───────────────┘ └───────────────┘
        │                 │                 │
        └─────────────────┴─────────────────┘
                          │
                          ▼
              ┌───────────────────────┐
              │  Optimized Parameters │
              │  & Strategy Insights  │
              └───────────────────────┘
```

## How to Use

### For Agent Kelly
```bash
# Load the prompt and execute tasks
cat docs/agent_prompts/KELLY_OPTIMIZATION_AGENT.md

# Agent should produce:
# - KELLY_OPTIMIZATION_REPORT.yaml
# - Recommended parameter changes
```

### For Factor Agent
```bash
cat docs/agent_prompts/FACTOR_ANALYSIS_AGENT.md

# Agent should produce:
# - FACTOR_ANALYSIS_REPORT.yaml
# - Factor IC rankings
# - Decay analysis
```

### For Strategy Agents
```bash
cat docs/agent_prompts/VALUE_STRATEGY_AGENT.md  # or other strategy agent

# Agent should produce:
# - [CATEGORY]_STRATEGY_BACKTEST_REPORT.yaml
# - Parameter recommendations
# - Category/regime filters
```

## Output Location

### File Reports
All agent reports should be saved to:
```
reports/backtesting/
├── KELLY_OPTIMIZATION_REPORT.yaml
├── FACTOR_ANALYSIS_REPORT.yaml
├── VALUE_STRATEGY_BACKTEST_REPORT.yaml
├── INFORMATION_FLOW_STRATEGY_BACKTEST_REPORT.yaml
├── SENTIMENT_CONTRARIAN_BACKTEST_REPORT.yaml
├── ARBITRAGE_STRATEGY_BACKTEST_REPORT.yaml
├── MICROSTRUCTURE_STRATEGY_BACKTEST_REPORT.yaml
└── MARKET_EFFICIENCY_BACKTEST_REPORT.yaml
```

### Database Recording (REQUIRED)

**ALL agents MUST save backtest results to the database.**

```python
from polytrader.data.storage.repositories import BacktestResultRepository
from polytrader.data.storage.database import Database

database = Database()
session = database.get_session()
repo = BacktestResultRepository(session)

# Save result with all metrics, learnings, and recommendations
result = repo.save_result(
    agent_name="agent_XX_name",
    strategy_name="StrategyName",
    start_date=start_date,
    end_date=end_date,
    metrics={...},
    parameters={...},
    validation={...},
    learnings={...},
    recommendations=[...],
)
```

**Database Tables:**
| Table | Purpose |
|-------|---------|
| `backtest_results` | All backtest runs with metrics, params, learnings |
| `backtest_result_trades` | Individual trades from each run |

**Query Past Results:**
```python
# Get recent runs
recent = repo.get_by_agent("agent_01_value", limit=10)

# Get best results
best = repo.get_best_results(agent_name="agent_01_value", metric="sharpe_ratio")

# Get summary stats
summary = repo.get_summary_stats("agent_01_value", days=90)
```

### Learnings Location

Strategy-specific learnings go to:
```
docs/learnings/
├── agent_01/
│   ├── strategy_learnings.yaml
│   ├── edge_discoveries.yaml
│   ├── failed_hypotheses.yaml
│   ├── parameter_insights.yaml
│   ├── regime_learnings.yaml
│   └── changelog.md
├── KNOWLEDGE_BASE.yaml  # Cross-agent proven insights
└── ...
```

## Common Guidelines for All Agents

### Statistical Rigor
1. Always use walk-forward validation
2. Apply multiple comparison correction
3. Report bootstrap confidence intervals
4. Check for overfitting (train vs test)

### Risk Awareness
1. Report max drawdown
2. Include stress test results
3. Flag regime dependencies
4. Consider execution reality

### Communication
1. Flag critical issues immediately
2. Produce structured YAML reports
3. Include confidence levels for recommendations
4. Document assumptions and limitations

## Dependencies

All agents depend on infrastructure built by the main agent:
- `src/polytrader/backtest/stratified_sampler.py`
- `src/polytrader/backtest/bootstrap_analyzer.py`
- `src/polytrader/backtest/multiple_comparison.py`
- `src/polytrader/backtest/signal_decay_tracker.py`
- `src/polytrader/backtest/regime_analyzer.py`
- `src/polytrader/backtest/tca.py`
- `src/polytrader/backtest/capacity_analyzer.py`
