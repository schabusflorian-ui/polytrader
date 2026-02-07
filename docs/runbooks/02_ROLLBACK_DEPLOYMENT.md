# Runbook: Deployment Rollback

## Overview

This runbook describes how to rollback an agent deployment when issues are detected after auto-deployment or manual promotion.

## When to Use This Runbook

- New agent version causing losses
- Live performance significantly worse than backtest (>50% divergence)
- Canary deployment failing health checks
- Critical bug discovered in production
- Unexpected trading behavior

## Prerequisites

- Database access
- Access to previous agent version/parameters
- Understanding of canary deployment process
- Approval from team lead (for live agents)

## Severity Levels

### Critical (Immediate Rollback)
- Circuit breaker tripped immediately after deployment
- Live vs backtest Sharpe divergence > 80%
- Rapid drawdown > 10% in first hour
- Trading logic error detected

### High (Rollback within 1 hour)
- Divergence 50-80%
- Drawdown 5-10% in first 4 hours
- Multiple failed trades
- Performance below minimum thresholds

### Medium (Rollback within 24 hours)
- Divergence 30-50%
- Underperforming but not dangerous
- Can wait for more data

## Procedure

### Step 1: Assess Situation

```bash
# Check current agent performance
python3 scripts/query_agent_status.py --agent-name <agent_name>

# Check canary status (if in canary stage)
python3 scripts/check_canary_status.py --agent-name <agent_name>

# Check recent trades
python3 scripts/query_recent_trades.py --agent-name <agent_name> --hours 24
```

**Red Flags:**
- Sharpe ratio dropped significantly
- Win rate < 40%
- Drawdown > 10%
- Many trades rejected/failed

### Step 2: Stop New Deployments

```python
from polytrader.agents.canary_deployer import get_canary_deployer

deployer = get_canary_deployer()

# Halt canary if in canary stage
deployer.halt_canary(
    agent_name="<agent_name>",
    reason="Performance issues detected",
)
```

**Verification:**
- Canary status = HALTED
- No further capital scaling
- Agent remains at canary capital level

### Step 3: Identify Rollback Target

```sql
-- Get deployment history
SELECT
    agent_name,
    agent_version,
    deployment_mode,
    allocated_capital,
    live_deployment_date,
    live_sharpe_ratio,
    updated_at
FROM agent_deployment_state
WHERE agent_name = '<agent_name>'
ORDER BY updated_at DESC
LIMIT 5;

-- Get previous stable version
SELECT
    agent_version,
    deployment_mode,
    parameters
FROM agent_strategy_parameters
WHERE agent_name = '<agent_name>'
  AND validation_sharpe > 0.5
ORDER BY created_at DESC
LIMIT 1;
```

**Decision Criteria:**
- Previous version had Sharpe > 0.5
- Previous version ran successfully for > 7 days
- Parameters are available and validated

### Step 4: Execute Rollback

#### Option A: Rollback to Previous Version (Full Rollback)

```python
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
from polytrader.agents.state_manager import get_state_manager

registry = get_autonomous_agent_registry()
state_manager = get_state_manager()

# Get current agent
agent = registry.get_agent("<agent_name>")

# Stop current version
circuit_breaker = registry.get_circuit_breaker("<agent_name>")
circuit_breaker.manual_reset("Rollback in progress")

# Load previous parameters
previous_params = state_manager.load_learned_parameters(
    agent_name="<agent_name>",
    strategy_name="<strategy_name>",
    regime=None,  # or specific regime
)

# Update agent parameters
agent.strategy_params = previous_params["parameters"]
agent.version = "<previous_version>"
agent.save_state()

# Resume trading
circuit_breaker.manual_reset("Rollback complete, resuming trading")
```

#### Option B: Downgrade Lifecycle Stage (Partial Rollback)

```python
from polytrader.agents.governance import AgentGovernance
from polytrader.agents.autonomous_agent import AgentLifecycleStage

governance = AgentGovernance()

# Downgrade from LIVE → CANARY or CANARY → PAPER
success = governance.downgrade_agent(
    agent=agent,
    new_stage=AgentLifecycleStage.CANARY,  # or PAPER
    reason="Performance degradation, rolling back to canary",
)

print(f"Downgrade successful: {success}")
```

#### Option C: Hot-Reload Parameters (Strategy Rollback)

```python
from polytrader.signals.polymarket.strategy_hot_reload import get_strategy_hot_reloader

reloader = get_strategy_hot_reloader()

# Reload strategy with previous parameters
success = reloader.hot_reload_strategy(
    strategy_name="<strategy_name>",
    agent_name="<agent_name>",
    parameters=previous_params,
    regime="<regime>",
)

print(f"Hot-reload successful: {success}")
```

### Step 5: Verify Rollback

```bash
# Check agent status
python3 scripts/query_agent_status.py --agent-name <agent_name>

# Verify version
python3 -c "
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
agent = get_autonomous_agent_registry().get_agent('<agent_name>')
print(f'Agent version: {agent.version}')
print(f'Lifecycle stage: {agent.lifecycle_stage.value}')
print(f'Parameters loaded: {agent.strategy_params.keys()}')
"

# Monitor first few trades
python3 scripts/monitor_agent_trades.py --agent-name <agent_name> --count 10
```

**Success Criteria:**
- Agent running previous version
- Parameters match previous stable version
- First few trades execute successfully
- No immediate circuit breaker trips

### Step 6: Monitor Recovery

Monitor for 24 hours:

```bash
# Continuous monitoring
python3 scripts/monitoring/agent_performance_monitor.py --interval 3600

# Or manual checks every 4 hours
python3 scripts/query_agent_performance.py --agent-name <agent_name> --hours 24
```

**Watch For:**
- Sharpe ratio recovering to previous levels
- Win rate stabilizing
- No unexpected trading patterns
- Drawdown not increasing

### Step 7: Document Rollback

Create rollback report:

```markdown
## Deployment Rollback Report

**Agent Name:** <agent_name>
**Rollback Date:** <date>
**Executed By:** <your_name>

**Failed Deployment:**
- Version: <failed_version>
- Deployed At: <deployment_timestamp>
- Time in Production: <duration>
- Reason for Rollback: <reason>

**Performance Issues:**
- Live Sharpe: <value> (Backtest: <value>, Divergence: <pct>%)
- Max Drawdown: <value>%
- Win Rate: <value>%
- Consecutive Losses: <count>

**Rollback Details:**
- Rolled Back To: <previous_version>
- Rollback Method: [Full / Partial / Hot-Reload]
- Downtime: <duration>

**Post-Rollback Performance:**
- 1-hour Sharpe: <value>
- 24-hour Sharpe: <value>
- Recovery Status: [Recovered / Partial / Ongoing]

**Root Cause:**
<Analysis of what went wrong>

**Prevention:**
<Actions to prevent recurrence>
