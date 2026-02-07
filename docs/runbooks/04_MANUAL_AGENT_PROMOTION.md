# Runbook: Manual Agent Promotion

## Overview

This runbook describes how to manually promote an agent through lifecycle stages when automated promotion is disabled or manual intervention is needed.

## Agent Lifecycle Stages

```
TRAINING → PAPER → CANARY → LIVE → RETIRED
           ↓         ↓        ↓
        (Manual)  (Auto)   (Auto)
```

- **TRAINING**: Learning optimal parameters via backtesting
- **PAPER**: Paper trading with simulated money
- **CANARY**: Live trading with 10% capital (testing phase)
- **LIVE**: Full capital allocation
- **RETIRED**: Decommissioned due to poor performance

## Promotion Criteria

### PAPER → CANARY

**Automated Criteria:**
- **Min days in paper**: 7 days
- **Min trades**: 30 trades
- **Min Sharpe**: 0.8 (30-day)
- **Divergence**: < 30% vs backtest

**Manual Override Scenarios:**
- Exceptional early performance (Sharpe > 1.5 after 3 days + 20 trades)
- Emergency capacity need
- A/B testing new strategy variant

### CANARY → LIVE

**Automated Criteria:**
- **Canary duration**: 24 hours minimum
- **Divergence check**: < 50% vs backtest
- **Performance**: Sharpe >= backtest Sharpe * 0.8
- **Stability**: No circuit breaker trips

**Manual Override Scenarios:**
- Extended canary period (72+ hours) with excellent performance
- Gradual scale-up strategy
- Risk-averse promotion

## Procedure: PAPER → CANARY

### Step 1: Verify Eligibility

```bash
# Check agent status
python3 scripts/query_agent_status.py --agent-name <agent_name>

# Check detailed performance
python3 scripts/query_agent_performance.py --agent-name <agent_name> --days 30
```

**Checklist:**
- [ ] Agent in PAPER stage
- [ ] At least 7 days in paper (or exceptional performance)
- [ ] At least 30 trades executed
- [ ] 30-day Sharpe >= 0.8
- [ ] No major issues or warnings
- [ ] Divergence < 30%

### Step 2: Review Performance

```python
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
from polytrader.agents.governance import AgentGovernance

registry = get_autonomous_agent_registry()
governance = AgentGovernance()

agent = registry.get_agent("<agent_name>")

# Get governance decision
decision = governance.evaluate_agent(agent)

print(f"Governance recommendation: {decision.action}")
print(f"Current stage: {decision.current_stage.value}")

if decision.new_stage:
    print(f"Recommended stage: {decision.new_stage.value}")

print(f"\nReasons:")
for reason in decision.reasons:
    print(f"  - {reason}")

if decision.warnings:
    print(f"\nWarnings:")
    for warning in decision.warnings:
        print(f"  ⚠️ {warning}")
```

**Decision:**
- If `action == "promote"`: Safe to proceed
- If warnings present: Review carefully, proceed with caution
- If `action == "maintain"`: Consider waiting or document override reason

### Step 3: Execute Promotion

```python
from polytrader.agents.autonomous_agent import AgentLifecycleStage
from decimal import Decimal

# Promote to canary
# Canary gets same capital as paper initially (10% of full allocation)
current_capital = agent.allocated_capital
new_capital = current_capital  # Keep same for canary

success = governance.promote_agent(
    agent=agent,
    new_stage=AgentLifecycleStage.CANARY,
    new_capital=new_capital,
)

if success:
    print(f"✅ Agent promoted to CANARY")
    print(f"   Capital: ${new_capital:,.2f}")
    print(f"   Monitoring period: 24 hours")
else:
    print(f"❌ Promotion failed")
```

### Step 4: Enable Canary Monitoring

```python
from polytrader.agents.canary_deployer import get_canary_deployer

deployer = get_canary_deployer()

# Start canary monitoring
deployer.start_canary_monitoring(
    agent_name="<agent_name>",
    duration_hours=24,
)

print("Canary monitoring started")
```

### Step 5: Monitor Canary Period

```bash
# Monitor every 4 hours during canary period
python3 scripts/check_canary_status.py --agent-name <agent_name>

# Check divergence
python3 scripts/check_live_divergence.py --agent-name <agent_name>
```

**Watch For:**
- Divergence > 50% (automatic halt)
- Sharpe ratio drop
- Circuit breaker trips
- Unusual trading patterns

## Procedure: CANARY → LIVE

### Step 1: Verify Canary Success

```bash
# Check canary status
python3 scripts/check_canary_status.py --agent-name <agent_name>
```

**Success Criteria:**
- [ ] 24+ hours in canary
- [ ] Divergence < 50%
- [ ] Sharpe >= 80% of backtest
- [ ] No circuit breaker trips
- [ ] No critical issues

### Step 2: Scale Up Capital

```python
from polytrader.agents.autonomous_agent import AgentLifecycleStage
from decimal import Decimal

# Promote to live with 10x capital
current_capital = agent.allocated_capital
new_capital = current_capital * Decimal("10")  # Scale up 10x

# Check capital availability
available = registry.get_available_capital()
if new_capital > available:
    print(f"⚠️ Insufficient capital: need ${new_capital:,.2f}, available ${available:,.2f}")
    # Adjust capital or free up from other agents
    new_capital = available

success = governance.promote_agent(
    agent=agent,
    new_stage=AgentLifecycleStage.LIVE,
    new_capital=new_capital,
)

if success:
    print(f"✅ Agent promoted to LIVE")
    print(f"   Capital: ${new_capital:,.2f}")
else:
    print(f"❌ Promotion failed")
```

### Step 3: Post-Promotion Monitoring

```bash
# Intensive monitoring for first 24 hours
python3 scripts/monitoring/agent_performance_monitor.py --interval 1800

# Then regular hourly monitoring
python3 scripts/monitoring/agent_performance_monitor.py --interval 3600
```

## Emergency Demotion

If agent underperforms after promotion:

```python
from polytrader.agents.governance import AgentGovernance
from polytrader.agents.autonomous_agent import AgentLifecycleStage

governance = AgentGovernance()

# Downgrade back to previous stage
success = governance.downgrade_agent(
    agent=agent,
    new_stage=AgentLifecycleStage.CANARY,  # or PAPER
    reason="Performance degradation after promotion",
)

if success:
    print("Agent downgraded successfully")
```

## Manual Override (Use with Extreme Caution)

For exceptional cases only:

```python
# Direct lifecycle stage change (bypasses governance checks)
from polytrader.agents.state_manager import get_state_manager

state_manager = get_state_manager()

# ⚠️ WARNING: Bypasses all safety checks
state_manager.update_deployment_state(
    agent_name="<agent_name>",
    updates={
        "deployment_mode": "live",  # or "canary", "paper"
        "allocated_capital": Decimal("<amount>"),
        "live_deployment_date": datetime.utcnow(),
    },
)

print("⚠️ Manual override applied - monitor closely!")
```

**Document Override:**
- Reason for bypass
- Approver name
- Risk assessment
- Monitoring plan

## Rollback Procedure

If promotion causes issues:

1. **Immediate:** Trigger circuit breaker
2. **Within 1 hour:** Downgrade to previous stage
3. **Within 24 hours:** Complete analysis and fix
4. **Document:** Create incident report

See: [02_ROLLBACK_DEPLOYMENT.md](./02_ROLLBACK_DEPLOYMENT.md)

## Verification Checklist

**After PAPER → CANARY:**
- [ ] Agent lifecycle_stage = CANARY
- [ ] Capital unchanged (stays at 10% level)
- [ ] Canary monitoring active
- [ ] 24-hour timer started
- [ ] Alerts configured
- [ ] Team notified

**After CANARY → LIVE:**
- [ ] Agent lifecycle_stage = LIVE
- [ ] Capital scaled up 10x
- [ ] Performance monitoring intensified
- [ ] Registry capital accounting correct
- [ ] Team notified
- [ ] Success documented

## Common Issues

### Issue: Promotion fails with "insufficient capital"

**Solution:**
```python
# Free up capital from underperforming agents
registry = get_autonomous_agent_registry()
print(f"Available: ${registry.get_available_capital():,.2f}")

# Option 1: Reduce capital from another agent
other_agent = registry.get_agent("<other_agent_name>")
governance.downgrade_agent(other_agent, AgentLifecycleStage.PAPER, "Freeing capital")

# Option 2: Increase total capital
# (Requires business decision and external capital injection)
```

### Issue: Agent promoted but not trading

**Cause:** Circuit breaker may be in OPEN state

**Solution:**
```python
circuit_breaker = registry.get_circuit_breaker("<agent_name>")
if not circuit_breaker.is_trading_allowed():
    circuit_breaker.manual_reset("Post-promotion reset")
```

### Issue: Performance different in new stage

**Cause:** Different capital leads to different position sizes

**Solution:**
- Expected behavior
- Monitor closely for 24-48 hours
- Ensure position sizing scales correctly

## Related Runbooks

- [01_MANUAL_AGENT_RETIREMENT.md](./01_MANUAL_AGENT_RETIREMENT.md)
- [02_ROLLBACK_DEPLOYMENT.md](./02_ROLLBACK_DEPLOYMENT.md)
- [03_CIRCUIT_BREAKER_RESPONSE.md](./03_CIRCUIT_BREAKER_RESPONSE.md)
