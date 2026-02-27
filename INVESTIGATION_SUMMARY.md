# Paper Trading Investigation - Diagnostic Instrumentation Added

## Summary

Added comprehensive diagnostic instrumentation to investigate why signals are being generated (2,985 in 12h) but not converting to orders (0 orders in 12h).

## Changes Made

### 1. New Diagnostic Endpoint: `/health/trade-planning-debug`

**Location:** `src/polytrader/api/routes/health.py` (lines ~1537-1695)

**What it provides:**
- Kill switch status (checks if trading is halted)
- Paper account balance (checks for bankruptcy protection trigger)
- Recent orders (last 24h) with status and error messages
- Signal-to-unified-signal conversion metrics
- Blocker detection and summary

**Example Usage:**
```bash
curl https://polytrader-production-f895.up.railway.app/health/trade-planning-debug | jq
```

**What to look for:**
```json
{
  "ok": true,
  "kill_switch": {
    "is_active": false,  // Should be false
    "status": "OK"
  },
  "account_balance": {
    "equity": 10000.00,
    "would_trigger_bankruptcy": false,  // Should be false
    "status": "OK"
  },
  "blockers": {
    "count": 1,
    "list": ["SIGNAL_TO_ORDER_CONVERSION_FAILURE"],  // This is the issue
    "status": "BLOCKED"
  }
}
```

---

### 2. Enhanced Logging in Trade Planner

**Location:** `src/polytrader/signals/polymarket/trade_planner.py`

**Added logging at 4 critical decision points:**

#### A. Before Strategy Selection (line ~1304)
```python
logger.info(
    "processing_market_for_strategies",
    market_id=market.id,
    market_liquidity=...,
    market_volume_24h=...,
)
```

#### B. After Strategy Selection (line ~1315)
```python
logger.info(
    "strategies_selected_for_market",
    market_id=market.id,
    strategy_count=...,
    strategy_names=[...],
)
```

**If no strategies selected:**
```python
logger.warning(
    "no_strategies_selected_for_market",
    skip_counter_value=...,
)
```

#### C. After Strategy-Market Filter (line ~1345)
```python
logger.info(
    "strategies_after_preference_filter",
    before_filter=...,
    after_filter=...,
    filtered_out=...,
)
```

**If all strategies filtered out:**
```python
logger.warning(
    "no_strategies_match_market_preferences",
    skip_counter_value=...,
)
```

#### D. After Signal Generation (line ~1390)
```python
logger.info(
    "signals_generated_for_market",
    strategy_count=...,
    result_count=...,
    total_signals=...,
)
```

**If no signals generated:**
```python
logger.warning(
    "no_results_from_strategies",
    skip_counter_value=...,
)
```

#### E. After Aggregation (line ~1565)
```python
logger.info(
    "aggregation_complete",
    aggregated_signals_count=...,
)
```

#### F. For Each Aggregated Signal (line ~1571)
```python
logger.info(
    "evaluating_aggregated_signal",
    strength=...,
    confidence=...,
    meets_threshold=...,
)
```

**If signal below threshold:**
```python
logger.warning(
    "signal_below_threshold",
    strength=...,
    min_threshold=0.05,
    skip_counter_value=...,
)
```

---

## How to Use This Diagnostic Information

### Step 1: Check the Diagnostic Endpoint

```bash
# Check for blockers
curl https://polytrader-production-f895.up.railway.app/health/trade-planning-debug | jq '.blockers'

# Check kill switch
curl https://polytrader-production-f895.up.railway.app/health/trade-planning-debug | jq '.kill_switch'

# Check account balance
curl https://polytrader-production-f895.up.railway.app/health/trade-planning-debug | jq '.account_balance'
```

### Step 2: Review Logs After Next Signal Generation Cycle

**Wait for next signal generation cycle (runs every 60 seconds), then check logs for:**

#### Pattern 1: No Strategies Selected
```
logger.warning "no_strategies_selected_for_market"
```
**Meaning:** Meta-strategy selector is not selecting ANY strategies for markets
**Root Cause:** Factor scores not meeting selection thresholds

#### Pattern 2: Strategies Don't Match Preferences
```
logger.warning "no_strategies_match_market_preferences"
```
**Meaning:** Strategies are selected but filtered out by market preferences
**Root Cause:** Market characteristics don't match strategy requirements

#### Pattern 3: No Signals Generated
```
logger.warning "no_results_from_strategies"
logger.warning "no_signals_in_results"
```
**Meaning:** Strategies run but return no signals
**Root Cause:** Market conditions don't meet signal generation criteria

#### Pattern 4: Signals Below Threshold
```
logger.warning "signal_below_threshold"
```
**Meaning:** Signals generated but strength < 0.05 (5%)
**Root Cause:** Signal confidence/strength too low

---

## Expected Log Flow (Normal Operation)

```
1. processing_market_for_strategies (market_id=12345, liquidity=1000, ...)
2. strategies_selected_for_market (strategy_count=5, strategy_names=[...])
3. strategies_after_preference_filter (before_filter=5, after_filter=3)
4. signals_generated_for_market (total_signals=8)
5. aggregation_complete (aggregated_signals_count=2)
6. evaluating_aggregated_signal (strength=0.15, meets_threshold=true) x2
7. trade_planning_completed (planned_count=2)  ← SUCCESS!
```

---

## Expected Log Flow (Current Broken State)

Look for one of these patterns:

### Blocker 1: No Strategies Selected
```
1. processing_market_for_strategies
2. no_strategies_selected_for_market (skip_counter_value=1)
   ^ STOPS HERE - no strategies = no signals = no orders
```

### Blocker 2: Strategies Filtered Out
```
1. processing_market_for_strategies
2. strategies_selected_for_market (strategy_count=5)
3. no_strategies_match_market_preferences (skip_counter_value=1)
   ^ STOPS HERE - strategies don't match market
```

### Blocker 3: No Signals Generated
```
1. processing_market_for_strategies
2. strategies_selected_for_market (strategy_count=3)
3. strategies_after_preference_filter (after_filter=2)
4. no_results_from_strategies (skip_counter_value=1)
   ^ STOPS HERE - strategies run but produce no signals
```

### Blocker 4: Signals Below Threshold
```
1. processing_market_for_strategies
2. strategies_selected_for_market (strategy_count=3)
3. strategies_after_preference_filter (after_filter=2)
4. signals_generated_for_market (total_signals=5)
5. aggregation_complete (aggregated_signals_count=2)
6. signal_below_threshold (strength=0.03, min_threshold=0.05) x2
   ^ STOPS HERE - signals too weak
7. trade_planning_completed (planned_count=0)  ← NO ORDERS
```

---

## Next Steps

### 1. Deploy These Changes
```bash
git add src/polytrader/api/routes/health.py src/polytrader/signals/polymarket/trade_planner.py
git commit -m "feat(diagnostics): add trade planning debug endpoint and detailed logging

- Add /health/trade-planning-debug endpoint to expose blockers
- Add INFO-level logging at each trade planning decision point
- Log skip counters to identify where signal-to-order conversion fails
- Check kill switch, account balance, and recent orders

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"

git push origin main
```

### 2. Wait for Deployment + Signal Generation Cycle
- Railway will auto-deploy (takes ~2-3 minutes)
- Wait for next signal generation cycle (runs every 60 seconds)

### 3. Collect Diagnostic Data

#### Check Endpoint
```bash
curl https://polytrader-production-f895.up.railway.app/health/trade-planning-debug | jq > diagnostic_output.json
```

#### Check Logs (Railway Console or CLI)
```bash
railway logs --filter "trade_planning" | grep -E "(processing_market_for_strategies|strategies_selected|no_strategies|signals_generated|aggregation_complete|signal_below_threshold|trade_planning_completed)"
```

### 4. Analyze Skip Counters

Look for the `trade_planning_completed` log entry:
```json
{
  "event": "trade_planning_completed",
  "planned_count": 0,
  "no_strategies_selected": 45,        // HIGH = Blocker 1
  "no_strategies_match_preferences": 5, // HIGH = Blocker 2
  "no_signals_generated": 0,            // HIGH = Blocker 3
  "signals_below_threshold": 0,         // HIGH = Blocker 4
  "signals_processed": 0
}
```

### 5. Root Cause Identification

| Skip Counter | Root Cause | Fix |
|--------------|------------|-----|
| `no_strategies_selected` HIGH | Factor score threshold too high | Lower threshold in line 920-937 |
| `no_strategies_match_preferences` HIGH | Strategy-market mismatch | Adjust strategy preferences |
| `no_signals_generated` HIGH | Strategy conditions not met | Review strategy logic |
| `signals_below_threshold` HIGH | Signal strength too low | Lower `min_signal_strength` |

---

## Files Modified

1. `src/polytrader/api/routes/health.py`
   - Added `/health/trade-planning-debug` endpoint (lines ~1537-1695)

2. `src/polytrader/signals/polymarket/trade_planner.py`
   - Added diagnostic logging at 6 decision points
   - Upgraded logging from DEBUG to INFO for investigation
   - Added skip_counter_value to warning logs

---

## Rollback Plan

If logging causes performance issues (unlikely):

```bash
# Revert changes
git revert HEAD

# Or manually downgrade logger.info back to logger.debug in trade_planner.py
```

---

## Questions for Next Investigation Phase

Once logs are collected, we'll need to answer:

1. **Which skip counter is incrementing?**
   - This tells us exactly where in the pipeline orders are getting blocked

2. **For markets that ARE processed, what happens?**
   - Do they generate signals? Are signals aggregated? Do they pass threshold?

3. **Are there ANY markets reaching order creation?**
   - If yes, what's special about them?
   - If no, where do they all stop?

4. **Is kill switch active?**
   - Quick binary check

5. **Is account balance triggering bankruptcy protection?**
   - Equity < $1,000 (10% of $10,000) would halt ALL trading

---

## Expected Timeline

| Phase | Duration | Action |
|-------|----------|--------|
| Deploy | 2-3 min | Push to Railway |
| Wait for cycle | 1-2 min | Signal generation runs every 60s |
| Collect logs | 1 min | Check endpoint + logs |
| Analyze | 5 min | Identify which skip counter is high |
| Fix | 10-30 min | Adjust thresholds or logic |
| Verify | 2-3 min | Redeploy and confirm orders created |

**Total: ~20-45 minutes** to root cause and fix.
