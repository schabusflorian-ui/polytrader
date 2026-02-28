# Agent Promotion Calibration Assessment

Assessment of agent lifecycle promotion thresholds as of 2026-02-28.

## Current Threshold Inventory

### PAPER -> CANARY Promotion

| Threshold | Value | Source File | Class |
|-----------|-------|-------------|-------|
| Min Sharpe | 0.8 | `agents/autonomous_agent.py` | `AgentConfig.min_sharpe_for_promotion` |
| Min trades | 30 | `agents/autonomous_agent.py` | `AgentConfig.min_trades_for_promotion` |
| Min days | 7 | `agents/autonomous_agent.py` | `AgentConfig.min_days_for_promotion` |
| Min Sharpe | 0.8 | `agents/governance.py` | `GovernanceConfig.min_sharpe_paper` |
| Min trades | 30 | `agents/governance.py` | `GovernanceConfig.min_trades_paper` |
| Min days | 7 | `agents/governance.py` | `GovernanceConfig.min_days_paper` |
| Max divergence | 30% | `agents/governance.py` | `GovernanceConfig.max_divergence_paper` |

### CANARY -> LIVE Promotion

| Threshold | Value | Source File | Class |
|-----------|-------|-------------|-------|
| Min hours | 24 | `agents/governance.py` | `GovernanceConfig.min_hours_canary` |
| Max drawdown | 10% | `agents/governance.py` | `GovernanceConfig.max_drawdown_canary` |
| Min Sharpe | 0.7 | `agents/governance.py` | `GovernanceConfig.min_sharpe_canary` |
| Days in stage | >= 1 | `agents/autonomous_agent.py` | `check_promotion_eligibility()` |
| Drawdown | <= 10% | `agents/autonomous_agent.py` | `max_drawdown_trigger / 2` |

### Retirement Triggers

| Threshold | Value | Source File | Class |
|-----------|-------|-------------|-------|
| Max drawdown | 20% | `agents/autonomous_agent.py` | `AgentConfig.max_drawdown_trigger` |
| Max consecutive losses | 10 | `agents/autonomous_agent.py` | `AgentConfig.max_consecutive_losses` |
| Min Sharpe (live only) | 0.3 | `agents/autonomous_agent.py` | `check_retirement_conditions()` |
| Max drawdown | 20% | `agents/governance.py` | `GovernanceConfig.max_drawdown_retire` |
| Min Sharpe (live) | 0.3 | `agents/governance.py` | `GovernanceConfig.min_sharpe_retire` |
| Max consecutive losses | 10 | `agents/governance.py` | `GovernanceConfig.max_consecutive_losses_retire` |

### Deployment Gatekeeper (Tournament Deployment)

| Threshold | Value | Source File |
|-----------|-------|-------------|
| Min Sharpe | 0.5 | `DeploymentConfig.min_sharpe` |
| Min trades | 30 | `DeploymentConfig.min_trades` |
| Min win rate | 0.40 | `DeploymentConfig.min_win_rate` |
| Max overfitting score | 1.5 | `DeploymentConfig.max_overfitting_score` |
| Max drawdown | 25% | `DeploymentConfig.max_drawdown` |
| Min profit factor | 1.2 | `DeploymentConfig.min_profit_factor` |

## Consistency Analysis

### Noted Discrepancies

1. **AgentConfig vs GovernanceConfig** — Thresholds are duplicated across both classes with consistent values (Sharpe 0.8, 30 trades, 7 days). This is intentional — `AgentConfig` is per-agent, `GovernanceConfig` is system-wide.

2. **DeploymentConfig.min_sharpe (0.5) vs AgentConfig.min_sharpe_for_promotion (0.8)** — Different contexts. Deployment gatekeeper allows deployment at Sharpe 0.5 (tournament baseline), while promotion requires 0.8 (higher bar for advancing lifecycle stages).

3. **Canary drawdown** — `GovernanceConfig.max_drawdown_canary = 10%` vs `AgentConfig.max_drawdown_trigger = 20%` with `check_promotion_eligibility()` using `max_drawdown_trigger / 2 = 10%`. These align correctly.

4. **Canary min_trades** — `CanaryConfig.min_trades_for_promotion = 10` (in canary_deployer.py) vs `AgentConfig.min_trades_for_promotion = 30`. Not a conflict: the CanaryConfig threshold applies only during the CANARY stage, while AgentConfig applies during PAPER. Canary requires fewer trades because it's real-money validation (10 trades at $1-5k is already meaningful).

### Assessment

The thresholds are **internally consistent** and **reasonable for the current stage**:

- **PAPER -> CANARY (Sharpe > 0.8)**: This is the primary quality gate. A Sharpe of 0.8 on 30 trades over 7 days is a moderate bar — high enough to filter noise, low enough to pass genuine alpha. However, 30 trades may be insufficient for statistical significance. At 30 trades, Sharpe confidence intervals are wide (~+-0.5).

- **CANARY -> LIVE (24h + drawdown < 10%)**: This is a sanity check, not a statistical test. The purpose is to verify that the agent doesn't immediately blow up with real money. The 24-hour window is short, which is appropriate — canary should be brief.

- **Retirement (drawdown > 20%)**: Conservative and appropriate. 20% drawdown is a hard stop that protects capital.

## Data Requirements for Empirical Calibration

**Current status: Insufficient data for calibration.**

The 11 agents have been in PAPER mode since deployment. To calibrate thresholds empirically, we need:

1. **At least 4 weeks** of paper trading data per agent (currently accumulating)
2. **Multiple promotion/retirement events** to analyze threshold sensitivity
3. **Correlation between PAPER performance and CANARY/LIVE performance** — this is the key question: does Sharpe in PAPER predict Sharpe in CANARY?

### Calibration Plan (After 30+ Days of Paper Trading)

1. **Extract** per-agent PAPER performance time series from `agent_deployment_state`
2. **Calculate** empirical Sharpe confidence intervals at 30 trades (bootstrap)
3. **Simulate** promotion decisions at different Sharpe thresholds (0.5, 0.6, 0.7, 0.8, 1.0, 1.2)
4. **Measure** false positive rate (promoted agents that would have failed) and false negative rate (agents stuck in PAPER that would have succeeded)
5. **Adjust** thresholds to balance capital risk vs missed alpha

### Monitoring Queries

```sql
-- Current agent performance for calibration data collection
SELECT
    agent_name,
    lifecycle_stage,
    live_sharpe_ratio_7d,
    live_sharpe_ratio_30d,
    max_drawdown_pct,
    total_trades,
    EXTRACT(EPOCH FROM (NOW() - created_at)) / 86400 AS days_in_stage
FROM agent_deployment_state
WHERE lifecycle_stage IN ('PAPER', 'CANARY', 'LIVE')
ORDER BY live_sharpe_ratio_30d DESC;

-- Historical lifecycle transitions
SELECT
    agent_name,
    old_stage,
    new_stage,
    transition_date,
    sharpe_at_transition,
    trades_at_transition
FROM agent_lifecycle_transitions
ORDER BY transition_date DESC;
```

## Recommendations

| Priority | Action | When |
|----------|--------|------|
| **Now** | Document current thresholds (this document) | Done |
| **Now** | Add holdout validation to learner (prevents overfitting to PAPER) | Done (Task 1) |
| **4 weeks** | Run calibration analysis with accumulated PAPER data | After accumulating 30+ days |
| **4 weeks** | Consider increasing min_trades from 30 to 50+ for Sharpe reliability | Pending calibration results |
| **8 weeks** | Analyze correlation between PAPER and CANARY performance | After first CANARY promotions |

## Related Files

- `src/polytrader/agents/autonomous_agent.py` — AgentConfig, lifecycle checks
- `src/polytrader/agents/governance.py` — GovernanceConfig, system-wide governance
- `src/polytrader/agents/canary_deployer.py` — CanaryConfig, canary-specific thresholds
- `src/polytrader/agents/state_manager.py` — Agent state persistence
- `docs/AGENT_DEPLOYMENT_STATUS.md` — Current deployment status
