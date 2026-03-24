# Runbook: Circuit Breaker Response

## Overview

This runbook describes how to respond when an agent's circuit breaker trips, stopping trading to prevent further losses.

## When This Happens

Circuit breakers automatically trigger when:
- **Consecutive losses** >= 5 (default threshold)
- **Consecutive loss amount** >= $1,000
- **Loss rate** >= 90% in recent 20 trades
- **Manual trip** by operator

## Alert Types

### Critical Alert (PagerDuty)
```
🚨 CIRCUIT BREAKER TRIPPED
Agent: <agent_name>
Trigger: <trigger_type>
Losses: <consecutive_losses>
Action: Trading STOPPED
```

### Warning Alert (Slack)
```
⚠️ Circuit Breaker Approaching Threshold
Agent: <agent_name>
Consecutive Losses: 3/5
Monitor closely
```

## Immediate Response (< 5 minutes)

### Step 1: Acknowledge Alert

```bash
# Acknowledge in PagerDuty (if critical)
# Comment in Slack thread: "Investigating - <your_name>"
```

### Step 2: Assess Damage

```python
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry

registry = get_autonomous_agent_registry()
agent = registry.get_agent("<agent_name>")
circuit_breaker = registry.get_circuit_breaker("<agent_name>")

# Get circuit breaker status
status = circuit_breaker.get_status()
print(f"State: {status['state']}")
print(f"Tripped at: {status['tripped_at']}")
print(f"Reason: {status['trip_reason']}")
print(f"Consecutive losses: {status['consecutive_losses']}")
print(f"Loss amount: ${status['consecutive_loss_amount']:.2f}")

# Get agent status
agent_status = agent.get_status()
print(f"\nAgent Performance:")
print(f"30-day Sharpe: {agent_status.sharpe_ratio_30d}")
print(f"Current drawdown: {agent_status.current_drawdown_pct}%")
print(f"Consecutive losses: {agent_status.consecutive_losses}")
```

**Critical Questions:**
- How much was lost?
- Is this agent-specific or system-wide?
- Are other agents affected?
- Is this a market event or strategy failure?

### Step 3: Check for Systemic Issues

```bash
# Check all agents
python3 scripts/query_all_agent_status.py --format table

# Check market conditions
python3 scripts/check_market_conditions.py --hours 24

# Check other circuit breakers
python3 -c "
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
registry = get_autonomous_agent_registry()
status = registry.get_registry_status()
print(f'Circuit breakers open: {status[\"circuit_breakers_open\"]}')
"
```

**If Multiple Agents Affected:**
- Potential market event (flash crash, API issues, etc.)
- Follow emergency shutdown procedure
- Escalate to team lead immediately

**If Single Agent:**
- Likely strategy-specific issue
- Continue with investigation

## Investigation (< 30 minutes)

### Step 4: Analyze Recent Trades

```bash
# Get recent losing trades
python3 scripts/query_recent_trades.py \
  --agent-name <agent_name> \
  --hours 24 \
  --filter losing \
  --format detailed
```

**Look For:**
- Common market_id (concentrated losses in one market)
- Timing patterns (all losses in specific time window)
- Size patterns (larger than usual positions)
- Entry/exit anomalies

### Step 5: Check Strategy Logic

```python
# Get strategy configuration
from polytrader.agents.state_manager import get_state_manager

state_manager = get_state_manager()
params = state_manager.load_learned_parameters(
    agent_name="<agent_name>",
    strategy_name="<strategy_name>",
)

print(f"Strategy parameters:")
for key, value in params["parameters"].items():
    print(f"  {key}: {value}")

# Check for parameter anomalies
if params["parameters"].get("position_size", 0) > 1000:
    print("⚠️ Position size unusually large")

if params["parameters"].get("stop_loss", 0) > 0.5:
    print("⚠️ Stop loss unusually wide")
```

### Step 6: Review Market Data

```bash
# Check if data quality issues
python3 scripts/check_data_quality.py \
  --agent-name <agent_name> \
  --hours 24

# Check orderbook snapshots
python3 scripts/query_orderbook_quality.py \
  --market-ids <affected_markets> \
  --hours 24
```

**Data Issues:**
- Missing orderbook data
- Stale prices
- API errors
- Network issues

## Decision Matrix

### Scenario 1: Strategy Failure (Most Common)

**Symptoms:**
- Losses concentrated in specific markets
- Strategy logic appears flawed
- No data quality issues

**Actions:**
1. Keep circuit breaker closed
2. Retire agent or downgrade to paper
3. Re-optimize strategy with recent data
4. Run walk-forward validation before re-deploying

**Timeline:** Do not resume trading until strategy fixed (days/weeks)

### Scenario 2: Market Event

**Symptoms:**
- Multiple agents affected
- Losses occurred in brief time window
- Market prices recovered
- Data quality OK

**Actions:**
1. Wait for cooldown period (24 hours)
2. Monitor market recovery
3. Test with half-open state
4. Resume gradually if safe

**Timeline:** 24-48 hours

### Scenario 3: Data Quality Issue

**Symptoms:**
- Missing/stale data detected
- API errors in logs
- Orderbook snapshots incomplete

**Actions:**
1. Fix data pipeline
2. Backfill missing data
3. Verify data quality
4. Manual reset when data OK

**Timeline:** 1-4 hours

### Scenario 4: Position Sizing Error

**Symptoms:**
- Losses larger than expected
- Position sizes exceed limits
- Risk management failure

**Actions:**
1. Keep circuit breaker closed
2. Check position sizing logic
3. Verify risk limits configured correctly
4. Fix bug, deploy patch
5. Test in paper trading before live

**Timeline:** 1-2 days

## Recovery Procedures

### Manual Reset (Use with Caution)

```python
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry

registry = get_autonomous_agent_registry()
circuit_breaker = registry.get_circuit_breaker("<agent_name>")

# Only reset if root cause fixed
circuit_breaker.manual_reset(
    reason="<specific reason: e.g., 'Data quality issue resolved, pipeline fixed'>"
)

# Verify
print(f"Trading allowed: {circuit_breaker.is_trading_allowed()}")
```

**⚠️ Warning:** Only reset if:
- Root cause identified and fixed
- Market conditions stable
- No ongoing issues
- Team lead approval obtained

### Automatic Half-Open Recovery

```python
# Circuit breaker automatically transitions to HALF_OPEN after cooldown
# In half-open state:
# - Allows limited trading (3 test trades by default)
# - If test trades successful → returns to CLOSED (normal operation)
# - If test trades fail → returns to OPEN

# Check cooldown status
from datetime import datetime, timedelta

if circuit_breaker.state == "open" and circuit_breaker.tripped_at:
    elapsed = datetime.utcnow() - circuit_breaker.tripped_at
    cooldown_hours = circuit_breaker.config.cooldown_hours
    remaining = timedelta(hours=cooldown_hours) - elapsed

    print(f"Cooldown remaining: {remaining.total_seconds() / 3600:.1f} hours")
```

## Post-Incident

### Document Incident

```markdown
## Circuit Breaker Incident Report

**Date:** <date>
**Agent:** <agent_name>
**On-Call:** <your_name>

**Timeline:**
- HH:MM - Circuit breaker tripped
- HH:MM - Alert acknowledged
- HH:MM - Investigation started
- HH:MM - Root cause identified
- HH:MM - Fix deployed
- HH:MM - Circuit breaker reset
- HH:MM - Incident resolved

**Trigger Details:**
- Type: [Consecutive Losses / Loss Amount / Loss Rate / Manual]
- Value: <trigger_value>
- Threshold: <threshold_value>

**Root Cause:**
<Detailed explanation>

**Impact:**
- Total losses: $<amount>
- Downtime: <duration>
- Markets affected: <list>
- Trades lost: <count>

**Resolution:**
<What was done to fix>

**Prevention:**
<Actions to prevent recurrence>

**Follow-Up:**
- [ ] Strategy re-optimized
- [ ] Paper trading validated
- [ ] Monitoring enhanced
- [ ] Runbook updated
