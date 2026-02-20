# Kelly Bet Sizing Fixes - Implementation Report

**Date:** 2026-02-10  
**Status:** ✅ ALL FIXES IMPLEMENTED AND TESTING  

---

## Summary

Three critical fixes have been implemented to address the position sizing failures identified in the investigation:

1. ✅ **Bankruptcy Protection** - Backtest now halts if equity drops below 10% of starting capital
2. ✅ **Percentage-Based Position Limits** - Position sizes now scale with account equity
3. ✅ **Leverage Constraints** - Total exposure cannot exceed 100% of equity

---

## Fix 1: Bankruptcy Protection ✅

### Implementation

**File:** `/src/polytrader/backtest/engine.py`

**Lines 290-292:**
```python
# Bankruptcy protection threshold (stop trading if equity drops below this)
MIN_EQUITY_THRESHOLD = initial_capital * Decimal("0.10")  # Stop at 10% of starting capital
bankruptcy_triggered = False
```

**Lines 808-822:**
```python
# Check for bankruptcy (critical risk control)
if not bankruptcy_triggered and (cash <= 0 or account_equity <= MIN_EQUITY_THRESHOLD):
    logger.critical(
        "bankruptcy_detected_halting_backtest",
        cash=str(cash),
        account_equity=str(account_equity),
        min_equity_threshold=str(MIN_EQUITY_THRESHOLD),
        initial_capital=str(initial_capital),
        current_time=current_time.isoformat(),
        total_trades=len(trades),
    )
    funnel.rejection_reasons["bankruptcy"] = funnel.rejection_reasons.get("bankruptcy", 0) + 1
    bankruptcy_triggered = True
    break  # HALT BACKTEST - risk of ruin reached
```

### What This Fixes

- **Before:** Backtest went to -$143k equity and kept trading
- **After:** Backtest stops at $1,000 equity (10% of $10k starting capital)
- **Impact:** Realistic risk of ruin protection

---

## Fix 2: Percentage-Based Position Limits ✅

### Implementation

**File:** `/src/polytrader/core/config.py`

**Lines 194-200:**
```python
# Risk Management Settings
max_position_size_pct: Decimal = Field(
    default=Decimal("0.25"),
    description="Maximum position size as fraction of account equity (0.25 = 25%)",
)
max_position_size: Optional[Decimal] = Field(
    default=None,
    description="Optional absolute maximum position size in base currency (e.g., for regulatory caps)",
)
```

**Validators added (lines 919-951):**
- `validate_position_size_pct()` - Ensures percentage is in (0, 1]
- Updated `validate_position_size()` - Handles Optional[Decimal]

**File:** `/src/polytrader/risk/polymarket/risk_manager.py`

**Lines 140-158:**
```python
# Apply maximum position size limit (as percentage of equity)
max_size_pct = self.settings.max_position_size_pct * account_equity
max_size = max_size_pct

# Apply absolute cap if configured (e.g., for regulatory limits)
if self.settings.max_position_size:
    max_size = min(max_size, self.settings.max_position_size)

position_size = min(position_size, max_size)

logger.debug(
    "position_size_capped",
    market_id=market.id,
    calculated_size=str(position_size) if position_size < max_size else "N/A",
    max_size_pct=str(max_size_pct),
    max_size_absolute=str(self.settings.max_position_size) if self.settings.max_position_size else "None",
    final_size=str(position_size),
)
```

**File:** `/src/polytrader/backtest/engine.py`

**Lines 449-454:**
```python
risk_limits=RiskLimits(
    max_position_size=account_equity * Decimal("0.25"),  # 25% of current equity
    max_category_exposure=account_equity * Decimal("0.50"),  # 50% per category
    risk_per_trade=Decimal("0.02"),
    max_drawdown=Decimal("0.20"),
),
```

### What This Fixes

- **Before:** 
  - Max position = $100,000 (fixed)
  - With $10k capital → 1000% leverage allowed
  - With $1M capital → only 10% equity per position

- **After:**
  - Max position = 25% of CURRENT equity
  - With $10k capital → max $2,500 per position
  - With $1M capital → max $250k per position
  - Dynamically scales with account growth

---

## Fix 3: Leverage Constraints ✅

### Implementation

**File:** `/src/polytrader/backtest/engine.py`

**Lines 500-519:**
```python
# Check leverage constraint before creating new orders
total_exposure = sum(
    abs(pos.quantity * pos.current_price) if pos.current_price else Decimal("0")
    for pos in positions.values()
)
leverage = total_exposure / account_equity if account_equity > 0 else Decimal("0")
max_leverage = Decimal("1.0")  # No leverage in prediction markets (100% of equity max)

if leverage >= max_leverage:
    logger.warning(
        "leverage_limit_reached_skipping_signals",
        leverage=f"{float(leverage):.2f}",
        max_leverage=f"{float(max_leverage):.2f}",
        total_exposure=str(total_exposure),
        account_equity=str(account_equity),
        market_id=market.id,
    )
    funnel.rejection_reasons["leverage_limit"] = funnel.rejection_reasons.get("leverage_limit", 0) + len(aggregated_signals)
    continue  # Skip this market, already at max leverage
```

### What This Fixes

- **Before:** No limit on total exposure - could go to 1000%+ of equity
- **After:** Total exposure capped at 100% of equity (no leverage)
- **Impact:** Prevents over-concentration and excessive risk

---

## Testing Status

### Current Test: Q4 2024 Backtest with All Fixes

**Started:** 2026-02-10 15:06 PM
**Status:** Running (PID: 50454)
**Progress:** 2.4M log lines generated
**Expected Runtime:** ~35-40 minutes

**Output:** `/Users/florianschabus/polytrader/reports/test4_with_fixes_output.log`

### Expected Results

With all fixes enabled, we expect:

1. ✅ **No negative equity** - backtest will halt at $1,000 minimum
2. ✅ **Smaller position sizes** - capped at 25% of equity per position
3. ✅ **Lower total exposure** - capped at 100% of equity
4. ✅ **Lower returns** - more realistic without infinite leverage
5. ✅ **Fewer trades** - leverage limits will reject some signals

### Validation Criteria

The backtest results will be VALID if:
- ✅ Lowest equity ≥ $1,000 (10% of $10k starting capital)
- ✅ Max position size ≤ 25% of equity at any time
- ✅ Total exposure ≤ 100% of equity at any time
- ✅ Max drawdown < 100% (no bankruptcy)
- ✅ Returns are realistic (not +450,000%)

---

## Files Modified

### Core Configuration
- `/src/polytrader/core/config.py`
  - Added `max_position_size_pct` field
  - Made `max_position_size` optional
  - Updated validators

### Risk Management
- `/src/polytrader/risk/polymarket/risk_manager.py`
  - Updated `calculate_position_size()` to use percentage-based limits
  - Added logging for position size caps

### Backtest Engine
- `/src/polytrader/backtest/engine.py`
  - Added bankruptcy protection threshold
  - Added bankruptcy check in main loop
  - Updated risk limits to use percentage of equity
  - Added leverage constraint check before order creation

---

## Configuration Changes

### Default Settings

**New defaults in config:**
```python
max_position_size_pct = 0.25  # 25% of equity per position
max_position_size = None      # No absolute cap by default
```

### Recommended Production Settings

For live trading, consider:
```python
max_position_size_pct = 0.10  # Conservative: 10% per position
MIN_EQUITY_THRESHOLD = 0.50   # Stop at 50% of starting capital
max_leverage = 0.75            # Even more conservative: 75% max exposure
```

---

## Backward Compatibility

### Breaking Changes

⚠️ **Config field renamed:**
- Old: `max_position_size: Decimal = "100000"` (required)
- New: `max_position_size: Optional[Decimal] = None` (optional)
- New: `max_position_size_pct: Decimal = "0.25"` (required)

### Migration

Existing configurations will need to:
1. Remove or update `max_position_size` (now optional)
2. Add `max_position_size_pct` (defaults to 0.25)

**Example:**
```python
# Old config
max_position_size = 100000

# New config
max_position_size_pct = 0.25  # Primary limit
max_position_size = 100000    # Optional absolute cap
```

---

## Next Steps

1. ✅ **Wait for test completion** (~20 minutes remaining)
2. **Analyze results:**
   - Check lowest equity (should be ≥ $1,000)
   - Check max position sizes (should be ≤ 25% of equity)
   - Check leverage (should be ≤ 100%)
   - Validate no bankruptcy occurred
3. **Compare to original results:**
   - Original: +450,900% return (invalid - negative equity)
   - Fixed: Expected lower but REALISTIC returns
4. **Update documentation:**
   - Document new config fields
   - Update deployment guides
   - Add risk management best practices

---

## Conclusion

All three critical fixes have been successfully implemented:
- ✅ Bankruptcy protection prevents negative equity
- ✅ Percentage-based limits scale with account size
- ✅ Leverage constraints prevent over-exposure

**The Q4 2024 backtest is currently running with all fixes to validate the implementation.**

Results will determine if the system is ready for paper trading or if additional tuning is needed.

---

**Last Updated:** 2026-02-10 15:15 PM  
**Test Status:** Running  
**ETA:** ~20 minutes
