# Railway Trading Filters Lowered - Deployment In Progress

**Date:** 2026-02-08 23:15 UTC
**Status:** 🔄 **DEPLOYING** (Build ID: 04f39aab)

---

## What Was Changed

### Problem
The Railway trading loop had **0 markets passing filters**, which meant:
- No trades executing
- No safety control checks being triggered
- Unable to validate safety controls in production environment

**Root Cause:** Overly restrictive hardcoded filters in [trade_planner.py:745-746](src/polytrader/signals/polymarket/trade_planner.py#L745-L746)

### Solution

**Lowered market quality filters 10x:**

| Filter | Before | After | Change |
|--------|--------|-------|--------|
| Min daily volume | $1,000 | **$100** | 10x lower ✅ |
| Min liquidity | $5,000 | **$500** | 10x lower ✅ |

**Code Change:**
```python
# Before (too restrictive)
markets = self.market_filter.filter_markets(
    min_volume_24h=Decimal("1000"),
    min_liquidity=Decimal("5000"),
    ...
)

# After (more permissive)
markets = self.market_filter.filter_markets(
    min_volume_24h=Decimal("100"),   # 10x lower
    min_liquidity=Decimal("500"),    # 10x lower
    ...
)
```

**Commit:** `f2c7ed8` - "feat(trading): lower market filters to enable Railway trading"

---

## Deployment Status

### Timeline

| Time | Event | Status |
|------|-------|--------|
| 23:10 | Code pushed to GitHub | ✅ Complete |
| 23:12 | Railway redeploy triggered | ✅ Complete |
| 23:13 | Build started (ID: 04f39aab) | 🔄 In Progress |
| 23:15+ | Expected completion | ⏳ Pending |

### Current Status

**Building:** Deployment `04f39aab` is currently building

**Check Status:**
```bash
railway deployment list --service "trading loop"
```

**Expected:** Build will complete in 1-2 minutes, then service will restart with new code.

---

## What to Expect After Deployment

### 1. Markets Will Pass Filters

**Before:**
```
[info] market_filter_completed filtered_count=0
[info] markets_filtered_basic count=0
[info] planned_count=0
```

**After (expected):**
```
[info] market_filter_completed filtered_count=15
[info] markets_filtered_basic count=15
[info] planned_count=3
```

You should see **10-50 markets** passing filters instead of 0.

### 2. Safety Controls Will Initialize

On service startup, you'll see:
```
[info] safety_controls_initializing config=production
[info] safety_controls_initialized
    max_position_per_market=50.0
    max_total_exposure=5000.0
    max_daily_drawdown=0.03
    max_orders_per_minute=5
    kill_switch_active=False
```

### 3. Trades Will Execute

Every 30 seconds, the trading loop will:
```
[info] signal_generation_started
[info] trade_planning_started max_trades=10 min_signal_strength=0.6
[info] pre_trade_safety_check_passed market_id=0x... proposed_size=25.0
[info] order_recorded_for_rate_limiting market_id=0x... size=25.0
[info] trade_planning_completed planned_count=3
```

### 4. Safety Rejections (When Limits Hit)

When a trade violates safety limits:
```
[warning] trade_rejected_by_safety_controls
    reason="Market position limit exceeded: $60.00 > $50.00"
    market_id=0x...
    outcome_id=YES
    proposed_size=20.0
```

---

## Monitoring Commands

### Check if Deployment Completed

```bash
railway deployment list --service "trading loop" | head -3
```

**Look for:** Status changes from `BUILDING` to `SUCCESS`

### Watch for Markets Passing Filters

```bash
railway logs --service "trading loop" --follow | grep --line-buffered "filtered_count\|planned_count"
```

**Expected output:**
```
filtered_count=25
planned_count=5
```

### Monitor Safety Control Activity

```bash
railway logs --service "trading loop" --follow | grep --line-buffered -i "safety"
```

**Expected logs:**
- Safety initialization (on startup)
- Pre-trade safety checks (every trade)
- Safety rejections (when limits hit)

### Real-Time Trade Monitoring

```bash
railway logs --service "trading loop" --follow | grep --line-buffered "trade.*plan\|order.*execut"
```

---

## Validation Checklist

Once deployment completes, verify:

### Within 5 Minutes
- [ ] Deployment shows `SUCCESS` status
- [ ] Service restarted successfully
- [ ] Safety controls initialized
- [ ] Markets passing filters (count > 0)

### Within 30 Minutes
- [ ] First trades planned
- [ ] Pre-trade safety checks executing
- [ ] Orders being submitted (or rejected by safety)

### Within 2 Hours
- [ ] At least 10 trades attempted
- [ ] At least 1 safety rejection (test limits)
- [ ] No errors in safety control code
- [ ] Audit logs recording all decisions

---

## Expected Behavior

### Healthy Trading Loop

**Every 30 seconds you should see:**
```
[info] signal_generation_started
[info] market_filter_completed filtered_count=20
[info] markets_filtered_basic count=20
[info] pre_trade_safety_check_passed market_id=0x123... proposed_size=30.0
[info] trade_planning_completed planned_count=2
```

### Safety Controls Active

**When position limits approached:**
```
[info] pre_trade_safety_check_passed market_id=0x123... proposed_size=40.0
# (Total for market now: $40)

[warning] trade_rejected_by_safety_controls
    reason="Market position limit exceeded: $55.00 > $50.00"
    market_id=0x123...
# (Attempted to add $15 more, rejected because $40 + $15 = $55 > $50 limit)
```

### Circuit Breaker

**If drawdown exceeds 3%:**
```
[critical] circuit_breaker_tripped
    reason="Daily drawdown limit exceeded: 3.2% > 3.0%"

[warning] trade_rejected_by_safety_controls
    reason="Daily drawdown limit exceeded..."
```

All subsequent trades will be blocked until portfolio recovers or kill switch is deactivated.

---

## Troubleshooting

### Issue: Still 0 Markets After Deployment

**Check:**
```bash
# Verify new code deployed
railway logs --service "trading loop" --lines 50 | grep "min_volume_24h\|min_liquidity"
```

**Expected:** Should NOT see 1000 or 5000 in recent logs

**If still showing old values:**
- Deployment may have failed
- Check: `railway logs --service "trading loop" | grep -i "error"`

### Issue: No Safety Logs

**Possible causes:**
1. Service hasn't restarted yet (check deployment status)
2. No trades executing yet (wait 30 seconds after restart)
3. Log level filtering (safety logs are `info` level)

**Check:**
```bash
railway logs --service "trading loop" --lines 1000 | grep -E "TradePlanner|Initializ"
```

### Issue: All Trades Rejected

**If seeing:**
```
[warning] trade_rejected_by_safety_controls reason="Market position limit exceeded..."
```

**This is GOOD!** Safety controls are working. They're rejecting trades that violate limits.

**To test further:**
- Monitor for 1 hour
- Some trades should pass if position limits allow
- Rejections should have clear reasons in logs

---

## Next Steps

### Immediate (Once Deployment Completes)
1. ✅ Verify markets passing filters (count > 0)
2. ✅ Confirm safety controls initialized
3. ✅ Watch for first pre-trade safety check

### Short-Term (Next 24 Hours)
4. Monitor trade volume and rejection rate
5. Verify safety limits are appropriate
6. Collect data on market filter effectiveness

### Ongoing (7-Day Validation)
7. Paper trading validation continues
8. Safety control testing (manual kill switch test)
9. Document all safety events
10. Tune limits if needed

---

## Safety Limits (Production Config)

Currently active on Railway:

| Limit | Value | Purpose |
|-------|-------|---------|
| Max position per market | $50 | Prevent overconcentration |
| Max total exposure | $5,000 | Cap total risk |
| Daily drawdown threshold | 3% | Circuit breaker |
| Max orders per minute | 5 | Rate limiting |
| Min market liquidity | $500 | Market quality (NEW - lowered) |
| Min daily volume | $100 | Market quality (NEW - lowered) |

**If these limits are too restrictive:**
- Most trades will be rejected
- Consider raising limits after observing actual trade patterns
- Document changes and rationale

**If these limits are too permissive:**
- Trades may be riskier than intended
- Consider tightening after observing behavior
- Always err on side of caution for production

---

## Success Metrics

### Deployment Success
- [x] Code pushed to GitHub
- [ ] Railway build completes (BUILDING)
- [ ] Service restarts successfully
- [ ] No startup errors

### Trading Activity
- [ ] Markets passing filters (count > 0)
- [ ] Trades being planned (planned_count > 0)
- [ ] Orders being submitted or rejected

### Safety Validation
- [ ] Safety controls initialized
- [ ] Pre-trade checks executing
- [ ] Rejections logging correctly
- [ ] No errors in safety code

---

**Status:** Waiting for deployment `04f39aab` to complete building...

**Check Progress:**
```bash
railway deployment list --service "trading loop"
```

**Watch Logs After Completion:**
```bash
railway logs --service "trading loop" --follow
```

**Last Updated:** 2026-02-08 23:15 UTC
