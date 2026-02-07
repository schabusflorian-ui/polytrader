# Autonomous Agent System - Usage Guide

**Date**: 2026-02-07
**Status**: Production Ready

This guide shows you how to use the autonomous agent system in practice, from basic setup to advanced operations.

---

## Table of Contents

1. [Quick Start](#quick-start)
2. [Creating Your First Agent](#creating-your-first-agent)
3. [Running Tournaments](#running-tournaments)
4. [Monitoring Agents](#monitoring-agents)
5. [Manual Operations](#manual-operations)
6. [Advanced Usage](#advanced-usage)
7. [Troubleshooting](#troubleshooting)

---

## Quick Start

### Prerequisites

```bash
# 1. Ensure database migration has been run
python3 scripts/reset_and_run_migration_049.py --confirm

# 2. Verify tables exist
psql -U polytrader -d polytrader -c "\dt agent_*"

# Expected output: 5 agent tables listed

# 3. Run integration tests (optional but recommended)
python3 -m pytest tests/agents/ -v
```

### 5-Minute Demo

```python
# Create a simple agent and watch it compete
from decimal import Decimal
from polytrader.agents.autonomous_agent import AutonomousAgent, AgentLifecycleStage
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
from polytrader.signals.polymarket.strategies.orderflow_strategy import OrderflowStrategy

# 1. Create an agent
agent = AutonomousAgent(
    name="demo_agent_001",
    version="1.0.0",
    strategies=[OrderflowStrategy()],
    initial_capital=Decimal("10000"),
    lifecycle_stage=AgentLifecycleStage.PAPER,
)

# 2. Register it
registry = get_autonomous_agent_registry()
registry.register_agent(agent)

# 3. Check status
print(f"Agent: {agent.name}")
print(f"Stage: {agent.lifecycle_stage.value}")
print(f"Capital: ${agent.allocated_capital}")

# 4. Verify it's saved to database
agent.save_state()
print("✅ Agent saved to database")
```

---

## Creating Your First Agent

### Step 1: Choose Your Strategies

Pick from available strategies or create your own:

```python
from polytrader.signals.polymarket.strategies import (
    OrderflowStrategy,
    StatisticalArbitrageStrategy,
    MicrostructureImbalanceStrategy,
)

# Option 1: Single strategy agent
strategies = [OrderflowStrategy()]

# Option 2: Multi-strategy agent
strategies = [
    OrderflowStrategy(),
    StatisticalArbitrageStrategy(),
    MicrostructureImbalanceStrategy(),
]

# Option 3: Custom strategy
class MyCustomStrategy(BaseStrategy):
    def generate_signals(self, market_data):
        # Your logic here
        return []

strategies = [MyCustomStrategy()]
```

### Step 2: Create the Agent

```python
from decimal import Decimal
from polytrader.agents.autonomous_agent import (
    AutonomousAgent,
    AgentLifecycleStage,
    AgentConfig,
)

# Basic agent
agent = AutonomousAgent(
    name="my_agent_001",
    version="1.0.0",
    strategies=strategies,
    initial_capital=Decimal("10000"),
    lifecycle_stage=AgentLifecycleStage.PAPER,  # Start in paper trading
)

# Advanced agent with custom config
config = AgentConfig(
    min_signal_strength=0.7,           # Higher bar for signal quality
    max_positions=5,                   # Max concurrent positions
    max_position_size_pct=0.20,        # Max 20% of capital per position
    enable_regime_switching=True,      # Auto-switch strategies based on regime
)

agent = AutonomousAgent(
    name="my_agent_002",
    version="1.0.0",
    strategies=strategies,
    initial_capital=Decimal("10000"),
    lifecycle_stage=AgentLifecycleStage.PAPER,
    config=config,
)
```

### Step 3: Register and Save

```python
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry

# Get registry
registry = get_autonomous_agent_registry()

# Register agent (adds to registry and saves state)
registry.register_agent(agent)

# Verify registration
print(f"Registered agents: {len(registry.list_agents())}")
print(f"Paper trading agents: {len(registry.list_agents_by_stage(AgentLifecycleStage.PAPER))}")
```

---

## Running Tournaments

### Basic Tournament

Run a tournament to rank agents by performance:

```bash
# Run quick tournament (7 days of data)
python3 scripts/backtest/strategy_tournament.py --quick

# Run full tournament (30 days of data)
python3 scripts/backtest/strategy_tournament.py --days 30

# Run with specific strategies
python3 scripts/backtest/strategy_tournament.py \
    --strategies orderflow_strategy,statistical_arbitrage \
    --days 14
```

### Tournament with Auto-Deployment

Automatically deploy top-performing agents:

```python
from polytrader.agents.competition import AgentCompetition
from polytrader.agents.deployment_gatekeeper import DeploymentGatekeeper
from polytrader.backtest.engine import BacktestEngine

# 1. Run tournament
competition = AgentCompetition()
tournament_results = competition.run_tournament(
    agents=registry.list_agents(),
    backtest_days=14,
)

# 2. Rank agents
leaderboard = competition.rank_agents(tournament_results)

# 3. Evaluate top 3 for deployment
gatekeeper = DeploymentGatekeeper()

for rank, (agent_name, result) in enumerate(leaderboard[:3], 1):
    from polytrader.agents.deployment_gatekeeper import DeploymentCandidate

    candidate = DeploymentCandidate(
        agent_name=agent_name,
        agent_version="1.0.0",
        strategy_names=result.strategy_names,
        tournament_rank=rank,
        tournament_id=f"tournament_{datetime.now().date()}",
        backtest_result=result.backtest_result,
        walk_forward_result=result.walk_forward_result,
        composite_score=result.composite_score,
    )

    decision = gatekeeper.evaluate_deployment(
        candidate=candidate,
        total_capital=Decimal("100000"),
    )

    if decision.approved:
        print(f"✅ {agent_name} approved for {decision.deployment_mode}")
        print(f"   Capital: ${decision.allocated_capital}")

        # Deploy to canary
        from polytrader.agents.canary_deployer import CanaryDeployer
        deployer = CanaryDeployer()
        deployment = deployer.deploy_canary(
            agent_name=agent_name,
            agent_version="1.0.0",
            full_capital=decision.allocated_capital,
            backtest_sharpe=result.backtest_result.sharpe_ratio,
            active_strategy_names=result.strategy_names,
            tournament_rank=rank,
        )
        print(f"   Deployed to canary: {deployment.deployment_id}")
    else:
        print(f"❌ {agent_name} rejected: {decision.reason}")
```

---

## Monitoring Agents

### Real-Time Monitoring

```python
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
from polytrader.agents.circuit_breaker import AgentCircuitBreaker
from polytrader.agents.governance import AgentGovernance

# Get components
registry = get_autonomous_agent_registry()
breaker = AgentCircuitBreaker()
governance = AgentGovernance()

# Check all agents
results = registry.check_all_agents()

print(f"Total agents: {results['total_agents']}")
print(f"Circuit breakers triggered: {len(results['circuit_breakers'])}")
print(f"Promotions available: {len(results['promotions'])}")
print(f"Retirements recommended: {len(results['retirements'])}")

# Handle circuit breakers
for breaker_event in results['circuit_breakers']:
    print(f"⚠️  Circuit breaker: {breaker_event['agent_name']}")
    print(f"   Reason: {breaker_event['trigger_type']}")
    print(f"   Agent is now paused")

# Handle promotions
for promotion in results['promotions']:
    agent = registry.get_agent(promotion['agent_name'])
    decision = promotion['decision']

    if decision.approved:
        print(f"🎉 Promoting {agent.name}: {decision.from_stage.value} → {decision.to_stage.value}")
        governance.execute_decision(agent, decision)

# Handle retirements
for retirement in results['retirements']:
    agent = registry.get_agent(retirement['agent_name'])
    decision = retirement['decision']

    if decision.approved:
        print(f"🛑 Retiring {agent.name}: {decision.reason}")
        governance.execute_decision(agent, decision)
```

### Automated Monitoring Daemon

Run continuous monitoring:

```bash
# Run monitoring daemon (checks every hour)
python3 scripts/monitoring/agent_performance_monitor.py --interval 3600

# Dry run (no database updates, no alerts)
python3 scripts/monitoring/agent_performance_monitor.py --dry-run

# Run once (useful for cron jobs)
python3 scripts/monitoring/agent_performance_monitor.py
```

Add to cron for hourly checks:

```bash
# Edit crontab
crontab -e

# Add this line (runs every hour at :05)
5 * * * * cd /path/to/polytrader && python3 scripts/monitoring/agent_performance_monitor.py >> logs/monitoring.log 2>&1
```

---

## Manual Operations

### Promote an Agent

```python
from polytrader.agents.governance import AgentGovernance

governance = AgentGovernance(total_capital=Decimal("100000"))

# Get agent
agent = registry.get_agent("my_agent_001")

# Evaluate promotion
decision = governance.evaluate_promotion(agent)

if decision.approved:
    print(f"Promoting: {decision.from_stage.value} → {decision.to_stage.value}")
    print(f"Capital: ${decision.capital_allocation}")
    governance.execute_decision(agent, decision)
else:
    print(f"Cannot promote: {decision.reason}")
```

### Retire an Agent

```python
# Option 1: Automatic retirement (based on performance)
decision = governance.evaluate_retirement(agent)

if decision.approved:
    print(f"Retiring: {decision.reason}")
    governance.execute_decision(agent, decision)

# Option 2: Manual retirement (use runbooks)
# See docs/runbooks/01_MANUAL_AGENT_RETIREMENT.md
```

### Close a Circuit Breaker

```python
from polytrader.agents.circuit_breaker import AgentCircuitBreaker

breaker = AgentCircuitBreaker()

# Check if breaker is open
if breaker.is_breaker_open("my_agent_001"):
    print("Circuit breaker is open")

    # Get details
    event = breaker.get_open_breaker("my_agent_001")
    print(f"Trigger: {event.trigger_type.value}")
    print(f"Triggered: {event.trigger_time}")

    # Close breaker after fixing issue
    breaker.close_breaker(
        agent_name="my_agent_001",
        resolution_action="manual_fix",
        resolved_by="operator_name",
        resolution_notes="Fixed parameter configuration issue",
    )

    # Unpause agent
    agent = registry.get_agent("my_agent_001")
    agent.unpause()
    agent.save_state()
```

### View Agent Performance

```python
# Get agent metrics
agent = registry.get_agent("my_agent_001")

print(f"Stage: {agent.lifecycle_stage.value}")
print(f"Total Trades: {agent.metrics.total_trades}")
print(f"Win Rate: {agent.metrics.win_rate:.2%}")
print(f"Sharpe (7d): {agent.metrics.sharpe_ratio_7d}")
print(f"Current Drawdown: {agent.metrics.current_drawdown_pct}%")
print(f"Consecutive Losses: {agent.metrics.consecutive_losses}")

# Check promotion eligibility
is_eligible, reason = agent.check_promotion_eligibility()
if is_eligible:
    print("✅ Eligible for promotion")
else:
    print(f"❌ Not eligible: {reason}")

# Check retirement conditions
should_retire, reason = agent.check_retirement_conditions()
if should_retire:
    print(f"⚠️  Should retire: {reason}")
```

---

## Advanced Usage

### Regime-Aware Agent

Configure an agent to switch strategies based on market regime:

```python
# 1. Create agent with regime awareness enabled
config = AgentConfig(enable_regime_switching=True)

agent = AutonomousAgent(
    name="regime_aware_agent",
    version="1.0.0",
    strategies=[
        OrderflowStrategy(),           # Good for high volatility
        StatisticalArbitrageStrategy(), # Good for mean reversion
        MomentumStrategy(),             # Good for trending
    ],
    initial_capital=Decimal("10000"),
    config=config,
)

# 2. Define regime-strategy mapping
from polytrader.agents.state_manager import get_state_manager

state_manager = get_state_manager()
agent_state = agent.get_state()
agent_state.regime_strategy_map = {
    "HIGH_VOLATILITY": ["OrderflowStrategy"],
    "MEAN_REVERTING": ["StatisticalArbitrageStrategy"],
    "TRENDING_UP": ["MomentumStrategy"],
    "TRENDING_DOWN": ["MomentumStrategy"],
}
state_manager.save_agent_state(agent_state)

# 3. Run regime controller
from polytrader.agents.regime_controller import RegimeAwareAgentController

controller = RegimeAwareAgentController()

# Check and switch regime (call this periodically)
transition = controller.check_and_switch_regime(agent)

if transition:
    print(f"Regime switched: {transition.from_regime} → {transition.to_regime}")
    print(f"New strategies: {transition.strategies_after}")
```

### Learning from Trade Outcomes

Configure trade lifecycle management for continuous learning:

```python
from polytrader.execution.trade_lifecycle import (
    get_trade_lifecycle_manager,
    TradeMetadata,
    PositionClosure,
)

lifecycle_manager = get_trade_lifecycle_manager()

# 1. Record trade opening
metadata = TradeMetadata(
    strategy_name="OrderflowStrategy",
    agent_name="my_agent_001",
    original_signal=signal,
    entry_timestamp=datetime.utcnow(),
    entry_price=Decimal("0.52"),
    position_size=Decimal("1000"),
    market_id="market_123",
    outcome_id="outcome_yes",
    regime="HIGH_VOLATILITY",
)

lifecycle_manager.on_trade_opened(
    trade_id="trade_001",
    metadata=metadata,
)

# 2. Record trade closing
closure = PositionClosure(
    metadata=metadata,
    exit_timestamp=datetime.utcnow(),
    exit_price=Decimal("0.58"),
    realized_pnl=Decimal("60.00"),
    was_profitable=True,
)

outcome = lifecycle_manager.on_trade_closed(closure)

# Outcome is automatically:
# - Recorded in database
# - Fed back to strategy (strategy.update_state(outcome))
# - Used for performance tracking
# - Triggers offline re-optimization if thresholds met

print(f"Trade outcome: {'WIN' if outcome.was_profitable else 'LOSS'}")
print(f"Return: {outcome.return_pct}%")
print(f"Hold duration: {outcome.hold_duration_hours:.1f} hours")
```

### Batch Operations

Manage multiple agents at once:

```python
# Get all agents in paper trading
paper_agents = registry.list_agents_by_stage(AgentLifecycleStage.PAPER)

print(f"Found {len(paper_agents)} paper trading agents")

# Check all for promotion eligibility
for agent in paper_agents:
    is_eligible, reason = agent.check_promotion_eligibility()

    if is_eligible:
        print(f"✅ {agent.name}: Ready for promotion")

        # Auto-promote if meets criteria
        decision = governance.evaluate_promotion(agent)
        if decision.approved:
            governance.execute_decision(agent, decision)
            print(f"   Promoted to {decision.to_stage.value}")
    else:
        print(f"⏳ {agent.name}: {reason}")

# Pause all agents (emergency stop)
def emergency_stop_all():
    for agent in registry.list_agents():
        if not agent.is_paused:
            agent.pause("Emergency stop")
            agent.save_state()
    print(f"Paused {len(registry.list_agents())} agents")

# Resume all agents
def resume_all():
    for agent in registry.list_agents():
        if agent.is_paused:
            agent.unpause()
            agent.save_state()
    print(f"Resumed {len(registry.list_agents())} agents")
```

---

## Troubleshooting

### Agent Not Trading

```python
agent = registry.get_agent("my_agent_001")

# Check 1: Is agent paused?
if agent.is_paused:
    print(f"❌ Agent is paused: {agent.pause_reason}")
    print("   Solution: Unpause with agent.unpause()")

# Check 2: Are strategies loaded?
if not agent.strategies:
    print("❌ No strategies loaded")
    print("   Solution: Re-register agent with strategies")

# Check 3: Is agent in correct stage?
if agent.lifecycle_stage == AgentLifecycleStage.TRAINING:
    print("❌ Agent is in TRAINING stage (not trading)")
    print("   Solution: Promote to PAPER or higher")

# Check 4: Check circuit breaker
if breaker.is_breaker_open(agent.name):
    print("❌ Circuit breaker is open")
    event = breaker.get_open_breaker(agent.name)
    print(f"   Reason: {event.trigger_type.value}")
    print("   Solution: Review cause and close breaker")

# Check 5: Check capital
if agent.allocated_capital == Decimal("0"):
    print("❌ Agent has no allocated capital")
    print("   Solution: Promote agent or allocate capital")
```

### Database Connection Issues

```bash
# Verify database connection
python3 -c "from polytrader.data.storage.database import get_engine; engine = get_engine(); print(f'Connected: {engine.url}')"

# Verify tables exist
psql -U polytrader -d polytrader -c "\dt agent_*"

# Re-run migration if needed
python3 scripts/reset_and_run_migration_049.py --confirm
```

### Performance Issues

```python
# Check agent performance metrics
agent = registry.get_agent("my_agent_001")

if agent.metrics.sharpe_ratio_7d and agent.metrics.sharpe_ratio_7d < Decimal("0.5"):
    print(f"⚠️  Low Sharpe: {agent.metrics.sharpe_ratio_7d}")
    print("   Consider: Review strategy parameters")

if agent.metrics.current_drawdown_pct > Decimal("15"):
    print(f"⚠️  High drawdown: {agent.metrics.current_drawdown_pct}%")
    print("   Consider: Reduce position sizes or pause agent")

if agent.metrics.consecutive_losses >= 5:
    print(f"⚠️  {agent.metrics.consecutive_losses} consecutive losses")
    print("   Consider: Review market conditions or strategy logic")

# Get recent trade outcomes
lifecycle_manager = get_trade_lifecycle_manager()
recent_outcomes = lifecycle_manager.get_recent_outcomes(
    agent_name=agent.name,
    limit=20,
)

wins = sum(1 for o in recent_outcomes if o.was_profitable)
print(f"Recent performance: {wins}/{len(recent_outcomes)} wins")
```

---

## Best Practices

### 1. Start in Paper Trading

Always start new agents in PAPER stage:

```python
agent = AutonomousAgent(
    lifecycle_stage=AgentLifecycleStage.PAPER,  # Not LIVE!
    # ... other params
)
```

### 2. Monitor Regularly

Set up automated monitoring:

```bash
# Add to cron
5 * * * * cd /path/to/polytrader && python3 scripts/monitoring/agent_performance_monitor.py
```

### 3. Use Safety Gates

Never bypass safety checks:

```python
# ✅ GOOD: Use gatekeeper
decision = gatekeeper.evaluate_deployment(candidate)
if decision.approved:
    deploy(candidate)

# ❌ BAD: Skip safety checks
deploy(candidate)  # Don't do this!
```

### 4. Test Thoroughly

Before production:

```bash
# Run all tests
python3 -m pytest tests/agents/ -v

# Run integration tests
python3 -m pytest tests/integration/ -v

# Paper trade for minimum 7 days
# Monitor for minimum 30 trades
```

### 5. Keep Backups

Always maintain state backups:

```bash
# Backup agent state
pg_dump -U polytrader -t 'agent_*' polytrader > agent_backup_$(date +%Y%m%d).sql

# Restore if needed
psql -U polytrader polytrader < agent_backup_20260207.sql
```

---

## Next Steps

1. **Create your first agent** (see [Creating Your First Agent](#creating-your-first-agent))
2. **Run a tournament** to see agents compete
3. **Monitor performance** for 7+ days in paper trading
4. **Promote top performers** to canary deployment
5. **Scale to live** after validation

For detailed operational procedures, see:
- [Manual Agent Retirement](runbooks/01_MANUAL_AGENT_RETIREMENT.md)
- [Rollback Deployment](runbooks/02_ROLLBACK_DEPLOYMENT.md)
- [Circuit Breaker Response](runbooks/03_CIRCUIT_BREAKER_RESPONSE.md)
- [Manual Agent Promotion](runbooks/04_MANUAL_AGENT_PROMOTION.md)

For system architecture and design decisions, see:
- [Autonomous Agent Implementation Summary](AUTONOMOUS_AGENT_IMPLEMENTATION_SUMMARY.md)
- [Implementation Status](IMPLEMENTATION_STATUS.md)

---

**Ready to trade autonomously!** 🚀
