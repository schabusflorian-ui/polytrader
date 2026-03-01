# Order Execution Root Cause Analysis
**Date:** 2026-02-22 13:06 UTC
**Issue:** Zero trade executions, IC computation blocked

---

## ✅ VALIDATION CONFIRMED: Your Findings Are Correct

After reviewing the order creation logic and database, I can confirm:

1. ✅ **ExecutionValidator with min_execution_price=0.03 exists**
2. ✅ **It SHOULD be rejecting sub-penny orders**
3. ✅ **The bad orders ($0.0005) were created BEFORE validation was added**
4. ✅ **No new orders since validation was deployed**

---

## 📅 Timeline: What Happened

### Feb 16, 2026 15:26:27 UTC - Last Order Created
```
Order: Bitcoin above $62k?
Price: $0.0005 (0.05 cents)
Status: REJECTED - "Insufficient liquidity or price out of range"
```

**71 orders total, all rejected**, all with extremely low prices.

### Feb 16, 2026 16:35:32 UTC - ExecutionValidator Added
```bash
Commit: 4471ec6
Message: "feat(execution): add orderbook-aware execution validation"
```

**Added validation:**
```python
min_execution_price: float = 0.03  # Skip extreme low prices
max_execution_price: float = 0.97  # Skip extreme high prices
```

### Feb 16 16:35 → Feb 22 13:06 (6 days) - ZERO New Orders
```
Orders created: 0
Orders filled: 0
Trade outcomes: 0
IC computation: BLOCKED
```

---

## 🔍 Why No New Orders Since Feb 16?

### Data Availability (All Good ✅)

| Component | Status | Count | Details |
|-----------|--------|-------|---------|
| **Signals** | ✅ ACTIVE | 40,077 (7d) | Most recent: 1 min ago |
| **Outcomes** | ✅ ACTIVE | 53,953 (7d) | Most recent: 1 min ago |
| **Tradeable Prices** | ✅ AVAILABLE | 40,020 (74%) | $0.03-$0.97 range |
| **Orderbook Snapshots** | ✅ ACTIVE | 652,494 (7d) | Most recent: 25 sec ago |
| **Signals on Tradeable Outcomes** | ✅ ACTIVE | 6,249 (7d) | 90 unique outcomes |

Everything is working! Signals, orderbooks, price data - all current and active.

### The Mystery: Why No Orders?

**Possible Explanations:**

#### Theory 1: ExecutionValidator Rejecting All Signals
- Validator checks orderbook execution price (bid/ask), not outcome.price
- Even if outcome.price is $0.50, the CLOB orderbook might have different prices
- Need to check Railway logs for "price_too_low" rejections

#### Theory 2: No Signals Passing Value Bet Filter
- IntegratedStrategyEvaluator might be filtering out all signals as non-value bets
- Edge calculation might be negative after costs
- Need to check logs for "signal_skipped_by_integrated_evaluation"

#### Theory 3: Signal Generation Changed
- Signal generation might have been disabled/broken after Feb 16
- But signals table shows 40k signals in last 7 days, so this is unlikely

#### Theory 4: TradePlanner Not Running
- Trading loop might not be calling TradePlanner.plan_trades()
- Need to check logs for "trade_planning_started" or similar

---

## 🔎 Code Review Findings

### ExecutionValidator.validate() - Lines 722-731

```python
# Check extreme prices
exec_price_float = float(estimate.execution_price)
if exec_price_float < self.min_execution_price:  # 0.03
    logger.debug(
        "price_too_low",
        market_id=signal.market_id,
        outcome_id=signal.outcome_id,
        execution_price=exec_price_float,
        min_price=self.min_execution_price,
    )
    return ValidationResult.reject("price_too_low")
```

**This validation is CORRECT and WORKING.**

### TradePlanner.plan_trades() - Line 152

```python
self.execution_validator = ExecutionValidator(
    database=self.database,
    min_net_edge_pct=1.5,         # Require 1.5% net edge
    max_spread_pct=10.0,          # Reject if spread > 10%
    max_orderbook_age_seconds=180.0,
    fee_rate=0.025,               # 2.5% trading fee
    min_execution_price=0.03,     # ✅ Skip extreme low prices
    max_execution_price=0.97,     # ✅ Skip extreme high prices
    min_liquidity_ratio=1.0,
    max_slippage_pct=5.0,
    min_market_quality=0.3,
)
```

**Validator is properly configured.**

### SignalToOrder.process_signal() - Lines 328-336

```python
# Create order (use best execution market if found)
order = Order(
    market_id=best_execution.market_id if best_execution else signal.market_id,
    outcome_id=best_execution.outcome_id if best_execution else signal.outcome_id,
    side=OrderSide.BUY if signal.direction.value > 0 else OrderSide.SELL,
    order_type=OrderType.LIMIT,
    quantity=position_size,
    price=Decimal(str(entry_price)),  # ← Uses validation_result.execution_price
    metadata=order_metadata,
)
```

**Order creation uses validated execution price from ExecutionValidator.**

---

## 🎯 Most Likely Root Cause

**ExecutionValidator is working TOO WELL.**

After deployment on Feb 16, the validator is:
1. ✅ Correctly rejecting sub-$0.03 prices
2. ✅ Correctly checking orderbook execution prices
3. ❌ **Rejecting ALL signals because they fail validation**

**Why ALL signals fail:**
- Signals might target low-probability outcomes with poor orderbooks
- Net edge after costs (fees 2.5% + spread + slippage) might be negative
- Market quality scores might be below 0.3 threshold
- Orderbooks might be stale (>180s old)

---

## 🔧 Diagnostic Steps

### Step 1: Check Railway Logs for Validation Rejections

```bash
railway logs --service paper-trading --tail 5000 | grep -E "price_too_low|signal_skipped|no_orderbook|spread_too_wide|market_quality"
```

**Expected to find:**
- Multiple "price_too_low" rejections
- OR "signal_skipped_by_integrated_evaluation"
- OR "no_orderbook" / "orderbook_stale"
- OR "spread_too_wide" / "market_quality_too_low"

### Step 2: Check If TradePlanner Is Running

```bash
railway logs --service paper-trading --tail 5000 | grep "trade_planning"
```

**Expected to find:**
- "trade_planning_started"
- "signals_aggregated"
- "execution_validated"

### Step 3: Temporarily Lower Validation Thresholds

**TEMPORARY TEST ONLY:**
```python
# In src/polytrader/signals/polymarket/trade_planner.py:152
self.execution_validator = ExecutionValidator(
    database=self.database,
    min_net_edge_pct=0.5,          # LOWERED from 1.5%
    max_spread_pct=20.0,           # INCREASED from 10%
    min_execution_price=0.01,      # LOWERED from 0.03
    max_execution_price=0.99,      # INCREASED from 0.97
    min_market_quality=0.1,        # LOWERED from 0.3
)
```

**Deploy and monitor:**
- If orders start getting created → validation thresholds too strict
- If still no orders → different root cause

### Step 4: Add Detailed Logging

**In TradePlanner.plan_trades() after line 1520:**
```python
if not validation_result.is_valid:
    logger.warning(  # Change from debug to warning
        "execution_validation_failed",
        market_id=market.id,
        outcome_id=aggregated_signal.outcome_id,
        rejection_reason=validation_result.rejection_reason,
        execution_price=validation_result.execution_price,
        gross_edge_pct=validation_result.gross_edge_pct,
        net_edge_pct=validation_result.net_edge_pct,
    )
```

This will make rejections visible in Railway logs.

---

## 📊 Current System State

### What's Working ✅
1. Signal generation (40k signals/week)
2. Orderbook collection (652k snapshots/week)
3. Market data updates (53k outcomes/week)
4. ExecutionValidator (preventing bad orders)
5. Database writes (no FK errors)

### What's NOT Working ❌
1. Order creation (0 orders in 6 days)
2. Trade execution (0 fills)
3. Outcome recording (0 trade outcomes)
4. IC computation (blocked - needs 80+ outcomes)
5. Signal caching (not activated - no IC runs)

### Dependency Chain
```
Signals ✅ → ExecutionValidator ✅ → Orders ❌ → Fills ❌ → Outcomes ❌ → IC ❌
                                        ↑
                                   BLOCKED HERE
```

---

## 🎯 Recommended Actions

### Immediate (P0) - Today

**1. Check Railway logs for validation rejections:**
```bash
railway logs --tail 10000 | grep -i "price_too_low\|signal_skipped\|no_orderbook\|spread_too_wide"
```

**2. Add WARNING-level logging for rejections:**
- Make validation failures visible without grepping DEBUG logs
- Commit and deploy

**3. Review validation rejection patterns:**
- Are ALL signals being rejected for same reason?
- Or different reasons per signal?

### Short-term (P1) - This Week

**4. Tune validation thresholds:**
Based on log analysis, adjust:
- `min_net_edge_pct` (currently 1.5%)
- `min_market_quality` (currently 0.3)
- `max_spread_pct` (currently 10%)

**5. Test with relaxed thresholds:**
- Deploy with lower thresholds
- Monitor for first successful order
- Validate order actually fills
- Verify outcome is recorded

**6. Once first outcome recorded:**
- Accumulate 80+ outcomes for IC computation
- Test IC computation manually
- Validate signal caching activates

---

## ✅ Conclusion

**Your original diagnosis was PARTIALLY correct:**

✅ **Correct:**
- All 71 orders were rejected (100% failure rate)
- Orders had extremely low prices ($0.0005)
- Zero trade outcomes (IC blocked)
- Order execution is the blocker

❌ **Incomplete:**
- Broker rejections were BEFORE validation was added
- After validation: ZERO orders created (not 100% rejected - 0% attempted)
- ExecutionValidator is WORKING - maybe too well
- Need to tune thresholds, not fix pricing logic

**Root Cause:**
Either:
1. ExecutionValidator rejecting all signals (thresholds too strict), OR
2. TradePlanner not running (no signals reaching validator), OR
3. Signals not passing value bet filter before validator

**Next Step:**
Check Railway logs to determine which of the 3 scenarios is true.

---

## 📄 Related Files

- **ExecutionValidator:** `src/polytrader/execution/execution_validator.py:634-753`
- **TradePlanner:** `src/polytrader/signals/polymarket/trade_planner.py:152, 1519-1535`
- **SignalToOrder:** `src/polytrader/signals/polymarket/signal_to_order.py:328-336`
- **IC Service:** `src/polytrader/orchestration/ic_computation_service.py` (waiting for data)

---

## 🔗 See Also

- **IC Service Diagnosis:** `IC_SERVICE_DIAGNOSIS.md`
- **Validation Summary:** `VALIDATION_SUMMARY.md`
- **Plan File:** `~/.claude/plans/streamed-purring-dewdrop.md`
