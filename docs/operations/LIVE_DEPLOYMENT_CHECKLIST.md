# Live Deployment Checklist

Step-by-step checklist for deploying polytrader from PAPER to LIVE trading on Railway.

## Prerequisites

Complete all items before proceeding to canary deployment.

### Stream Completion
- [ ] Stream A: Factor validation passing, all strategies backtested
- [ ] Stream B: Execution infrastructure validated (slippage tracking, order routing)
- [ ] Stream C: Data pipelines stable (OHLCV, orderbook, whale, factor collection)
- [ ] Stream D: Learning safety rails, kill switch tested, divergence diagnostics active

### Paper Trading Validation
- [ ] All 11 agents running in PAPER for >= 7 days
- [ ] At least 3 agents with Sharpe > 0.8 over 7-day window
- [ ] No agent has triggered retirement conditions
- [ ] Position reconciliation passing (no mismatches)
- [ ] Kill switch tested (activate -> verify halt -> deactivate -> verify resume)

### Safety Controls Verified
- [ ] [PRE_GO_LIVE_CHECKLIST.md](PRE_GO_LIVE_CHECKLIST.md) completed
- [ ] [RAILWAY_VALIDATION_GUIDE.md](RAILWAY_VALIDATION_GUIDE.md) safety checks passing
- [ ] Database backups verified (daily + weekly services running)
- [ ] Alert delivery configured (monitoring/alert_delivery.py)

---

## Phase 1: Canary Setup (Day 1)

### 1.1 Select Canary Agent

Choose the single highest-conviction agent based on:

```sql
SELECT agent_name, live_sharpe_ratio_7d, live_sharpe_ratio_30d,
       total_trades, max_drawdown_pct, composite_score
FROM agent_deployment_state
WHERE lifecycle_stage = 'PAPER'
ORDER BY composite_score DESC
LIMIT 5;
```

Selection criteria:
- Highest composite score (Sharpe + consistency + trade count)
- At least 50 trades in PAPER
- Max drawdown < 10% during PAPER
- Strategy with clear alpha thesis (not noise)

### 1.2 Fund Account

- [ ] Fund Polymarket account with canary capital: **$1,000 - $5,000**
- [ ] Verify account balance via API: `GET /api/accounts/balance`
- [ ] Document starting balance and timestamp

### 1.3 Configure Canary Service

Option A: Modify existing paper-trading service:
```bash
# In Railway dashboard, update environment variables:
PAPER_TRADING=false
ENABLE_LIVE_TRADING=true
CANARY_AGENT_NAME=<selected_agent>
CANARY_CAPITAL=1000  # Start small
```

Option B: Create dedicated canary Railway service (recommended for isolation):
- Duplicate paper-trading service config
- Set environment variables as above
- Set `numReplicas = 1`

### 1.4 Conservative Position Limits

| Limit | Value | Rationale |
|-------|-------|-----------|
| Max position size | $100 | Limit per-trade exposure |
| Max open positions | 5 | Limit total exposure |
| Max daily orders | 20 | Prevent overtrading |
| Max drawdown trigger | 10% | Tighter than paper (10% vs 20%) |
| Kill switch check interval | 10s | Default |

### 1.5 Verify Safety Systems

- [ ] Kill switch responds to `is_active()` check
- [ ] Circuit breaker thresholds set (5 failures -> open)
- [ ] Leader election active (prevents duplicate trades)
- [ ] Reconciliation task scheduled (every 5 minutes)
- [ ] Data staleness monitor running (every 30 seconds)

### 1.6 Deploy

- [ ] Push configuration changes to Railway
- [ ] Verify service starts successfully (check Railway logs)
- [ ] Verify first health check passes
- [ ] Confirm agent transitions to CANARY stage in database

---

## Phase 2: Canary Monitoring (Days 1-14)

### Daily Checks (every day for 2 weeks)

```bash
# Quick status check via API
curl https://<api-url>/api/health/live
curl https://<api-url>/api/performance/<agent_name>
```

- [ ] **PnL and drawdown** — Is the agent profitable? Drawdown within limits?
- [ ] **Position reconciliation** — Do local positions match exchange?
- [ ] **Trade log review** — Any unexpected behavior? (wrong markets, wrong sizes)
- [ ] **Order fill quality** — Average slippage acceptable? (target: < 50 bps)
- [ ] **Kill switch responsiveness** — Still reachable and responsive?
- [ ] **Data freshness** — OHLCV and orderbook data current?

### Key Metrics to Monitor

| Metric | Target | Red Line |
|--------|--------|----------|
| Sharpe ratio (7d) | > 0.5 | < 0.0 |
| Max drawdown | < 5% | > 10% |
| Trades per day | 2-10 | > 50 (overtrading) |
| Win rate | > 40% | < 25% |
| Avg slippage | < 50 bps | > 100 bps |
| Position sync | 100% match | Any mismatch |

### Red Flags (Immediate Action Required)

| Condition | Action |
|-----------|--------|
| Drawdown > 10% | Activate kill switch. Review trades. |
| Position sync mismatch | Halt trading. Manual reconciliation. |
| API errors > 5 consecutive | Check Polymarket API status. Review logs. |
| Slippage > 100 bps consistently | Check liquidity filters. Reduce position sizes. |
| Agent generates 0 trades for 48h | Investigate. Possible data staleness or signal issue. |
| Kill switch unreachable | Emergency: scale service to 0 replicas in Railway. |

---

## Phase 3: Rollback Procedure

### Revert to Paper Trading

If any red flag triggers or performance is unsatisfactory:

1. **Activate kill switch**
   ```sql
   UPDATE kill_switch_state
   SET is_active = TRUE,
       activated_at = NOW(),
       activated_by = 'operator',
       activation_reason = 'Reverting canary to paper'
   WHERE id = 1;
   ```

2. **Cancel pending orders** — Kill switch monitor loop handles this automatically (within 10 seconds).

3. **Set environment variables**
   ```
   PAPER_TRADING=true
   ENABLE_LIVE_TRADING=false
   ```

4. **Restart service** — Redeploy via Railway dashboard.

5. **Verify paper mode** — Check logs for `paper_trading_mode=true`.

6. **Review open positions** — Decide whether to:
   - Let positions expire naturally (safest for prediction markets)
   - Manually close positions at market price
   - Hedge positions if directional risk is unacceptable

### Emergency Liquidation

Only use if positions represent immediate risk:

```bash
# Scale trading service to 0 replicas (immediate stop)
# Via Railway Dashboard: Service -> Settings -> Scale to 0

# Then manually close positions via Polymarket API
```

See [INCIDENT_RESPONSE_PLAYBOOK.md](INCIDENT_RESPONSE_PLAYBOOK.md) for detailed procedures.

---

## Phase 4: Scale-Up Criteria (After 14 Days)

### When to Add More Agents

All conditions must be met:

- [ ] Canary Sharpe > 0.5 over full 14 days
- [ ] Max drawdown < 10% for the entire period
- [ ] Zero critical incidents (no kill switch activations)
- [ ] Position reconciliation 100% accurate (no mismatches)
- [ ] Fill quality acceptable (avg slippage < 50 bps)
- [ ] No manual interventions required

### Scale-Up Procedure

1. **Add 2-3 agents per week** — Select by tournament rank
2. **Increase capital gradually** — $5k -> $10k -> $25k -> $50k
3. **Monitor aggregate metrics** — Portfolio-level Sharpe, drawdown, correlation
4. **Keep kill switch tested** — Activate/deactivate test weekly
5. **Review each agent individually** — One bad agent can poison portfolio

### Capital Allocation by Stage

| Stage | Per-Agent Capital | Rationale |
|-------|-------------------|-----------|
| CANARY | $1-5k | Proof of concept |
| Early LIVE (weeks 3-4) | $5-10k | Validated performance |
| Steady LIVE (months 2+) | $10-30k | Tournament rank-based |
| Full allocation | Per governance policy | `GovernanceConfig.capital_live_pct` |

---

## Phase 5: Full Deployment

### Criteria for Full Live

- [ ] 5+ agents running LIVE for 30+ days
- [ ] Portfolio Sharpe > 0.7 (aggregate)
- [ ] Portfolio max drawdown < 15%
- [ ] All safety systems tested and stable
- [ ] Backup/restore procedure validated
- [ ] On-call procedures documented

### Ongoing Monitoring Requirements

- Daily: Check dashboard, review trade log, verify reconciliation
- Weekly: Kill switch test, backup verification, performance review
- Monthly: Threshold calibration review, strategy tournament update

---

## Cross-References

- [PRE_GO_LIVE_CHECKLIST.md](PRE_GO_LIVE_CHECKLIST.md) — Environment variables, secrets
- [RAILWAY_OPERATIONS.md](RAILWAY_OPERATIONS.md) — Railway-specific procedures
- [RAILWAY_VALIDATION_GUIDE.md](RAILWAY_VALIDATION_GUIDE.md) — Safety validation commands
- [OPERATIONAL_RUNBOOKS.md](OPERATIONAL_RUNBOOKS.md) — General operations
- [INCIDENT_RESPONSE_PLAYBOOK.md](INCIDENT_RESPONSE_PLAYBOOK.md) — Incident response
- [PROMOTION_CALIBRATION_ASSESSMENT.md](PROMOTION_CALIBRATION_ASSESSMENT.md) — Threshold analysis
