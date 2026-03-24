# Runbook: Manual Agent Retirement

## Overview

This runbook describes how to manually retire an agent when automated governance is insufficient or emergency action is required.

## When to Use This Runbook

- Agent is causing unexpected losses
- Agent behavior is anomalous (suspicious trading patterns)
- Need to free up capital immediately
- Circuit breaker repeatedly triggering
- Automated retirement failed or is disabled

## Prerequisites

- Database access
- Understanding of agent lifecycle stages
- Approval from team lead (for production agents)

## Procedure

### Step 1: Verify Agent Status

```bash
# Check agent status
python3 scripts/query_agent_status.py --agent-name <agent_name>

# Check recent performance
python3 scripts/query_agent_performance.py --agent-name <agent_name> --days 7
```

**Expected Output:**
- Current lifecycle stage
- Recent trades and PnL
- Current positions
- Performance metrics

### Step 2: Stop Trading (Circuit Breaker)

```python
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry

registry = get_autonomous_agent_registry()
circuit_breaker = registry.get_circuit_breaker("<agent_name>")

# Manual trip
circuit_breaker.manual_reset("Manual stop - investigating anomaly")
```

**Verification:**
- `is_trading_allowed()` returns `False`
- No new trades placed by agent

### Step 3: Close Open Positions (if needed)

```python
# Get current positions
from polytrader.execution.position_manager import get_position_manager

position_manager = get_position_manager()
positions = position_manager.get_agent_positions("<agent_name>")

# Close all positions
for position in positions:
    position_manager.close_position(
        position_id=position.id,
        reason="Agent retirement",
    )
```

**Verification:**
- All positions closed
- No open orders
- Capital freed up

### Step 4: Retire Agent via Governance

```python
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry

registry = get_autonomous_agent_registry()
agent = registry.get_agent("<agent_name>")

# Retire agent
success = registry.governance.retire_agent(
    agent=agent,
    reason="Manual retirement: <reason>",
)

print(f"Retirement successful: {success}")
```

**Verification:**
- Agent lifecycle_stage = RETIRED
- allocated_capital = 0
- retirement_date and retirement_reason recorded in database

### Step 5: Verify Database State

```sql
-- Check agent deployment state
SELECT
    agent_name,
    deployment_mode,
    allocated_capital,
    retirement_reason,
    retirement_date
FROM agent_deployment_state
WHERE agent_name = '<agent_name>';

-- Check performance snapshots stopped
SELECT
    agent_name,
    snapshot_time,
    sharpe_ratio_30d
FROM live_performance_snapshots
WHERE agent_name = '<agent_name>'
ORDER BY snapshot_time DESC
LIMIT 5;
```

**Expected Results:**
- `deployment_mode` = 'retired'
- `allocated_capital` = 0
- `retirement_date` = recent timestamp
- No new performance snapshots

### Step 6: Document Retirement

Create incident report:

```markdown
## Agent Retirement Incident Report

**Agent Name:** <agent_name>
**Date:** <date>
**Retired By:** <your_name>

**Reason for Retirement:**
<Detailed explanation>

**Performance at Retirement:**
- Total trades: <count>
- 30-day Sharpe: <value>
- Max drawdown: <value>
- Consecutive losses: <count>

**Actions Taken:**
1. Circuit breaker activated
2. Positions closed: <list positions>
3. Agent retired via governance
4. Capital freed: $<amount>

**Follow-Up:**
<Any actions needed, investigation required, etc.>
```

## Rollback Procedure

If retirement was accidental:

```python
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry

registry = get_autonomous_agent_registry()

# Re-register agent with previous configuration
agent = registry.register_agent(
    name="<agent_name>",
    version="<version>",
    strategy_names=["<strategies>"],
    initial_capital=<previous_capital>,
    lifecycle_stage=AgentLifecycleStage.PAPER,  # Start in paper, not live
)

# Reset circuit breaker
circuit_breaker = registry.get_circuit_breaker("<agent_name>")
circuit_breaker.manual_reset("Recovered from accidental retirement")
```

## Common Issues

### Issue: Agent keeps generating signals after retirement

**Cause:** Signal engine still has agent registered

**Solution:**
```python
from polytrader.signals.polymarket.signal_engine import get_signal_engine

engine = get_signal_engine()
engine.unregister_agent("<agent_name>")
```

### Issue: Capital not freed up

**Cause:** Open positions still exist

**Solution:**
- Close all positions manually (Step 3)
- Verify with position manager
- Check for pending orders

### Issue: Database update failed

**Cause:** Transaction rollback or constraint violation

**Solution:**
```python
# Manually update database
from polytrader.agents.state_manager import get_state_manager

state_manager = get_state_manager()
state_manager.update_deployment_state(
    agent_name="<agent_name>",
    updates={
        "deployment_mode": "retired",
        "allocated_capital": 0,
        "retirement_reason": "<reason>",
        "retirement_date": datetime.utcnow(),
    },
)
```

## Verification Checklist

- [ ] Agent status shows RETIRED
- [ ] No new trades being placed
- [ ] All positions closed
- [ ] Capital freed up and reallocated
- [ ] Circuit breaker in OPEN state
- [ ] Database state updated correctly
- [ ] Performance monitoring stopped
- [ ] Incident report documented
- [ ] Team notified via Slack

## Related Runbooks

- [02_ROLLBACK_DEPLOYMENT.md](./02_ROLLBACK_DEPLOYMENT.md)
- [03_CIRCUIT_BREAKER_RESPONSE.md](./03_CIRCUIT_BREAKER_RESPONSE.md)
- [04_MANUAL_AGENT_PROMOTION.md](./04_MANUAL_AGENT_PROMOTION.md)

## Emergency Contacts

- **On-Call Engineer:** Check PagerDuty
- **Team Lead:** <contact>
- **Database Admin:** <contact>
