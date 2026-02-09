# Backtest Pre-Flight Checklist

**Always run this checklist BEFORE executing any backtest to avoid data quality issues.**

## Critical Checks

### ✅ 1. Validate Market Data Quality

```python
from polytrader.backtest import DataValidator
from polytrader.data.storage import get_database
from datetime import datetime

db = get_database()
validator = DataValidator(db)

# Validate your market list
market_ids = [...]  # Your markets
start_date = datetime(2026, 1, 15)
end_date = datetime(2026, 1, 25)

# Get quality report
usable_markets, report = validator.filter_usable_markets(
    market_ids,
    start_date,
    end_date,
    min_volume_ratio=0.5,  # At least 50% bars with real trades
    min_bars=10,  # At least 10 OHLCV bars
)

# Print report
print(report.summary())

# ⚠️ CRITICAL: Only use usable_markets for backtesting!
market_ids = usable_markets
```

**Why This Matters:**
- Inactive markets (volume=0) create fake P&L through gap-filled data
- Markets with <50% real trading data produce unreliable results
- This single check prevents 90% of backtest data issues

---

### ✅ 2. Check for Multi-Outcome Markets

```python
# Count multi-outcome markets
multi_outcome = sum(
    1 for q in report.market_quality.values()
    if q.has_multiple_outcomes
)

print(f"Multi-outcome markets: {multi_outcome}/{len(market_ids)}")

if multi_outcome > 0:
    print("⚠️  Multi-outcome markets require careful position tracking!")
    print("    Verify backtest engine uses (market_id, outcome_id) keying")
```

**Why This Matters:**
- Multi-outcome markets can cause position cross-contamination
- Entry on one outcome, exit on another = fake profits
- Fixed in engine.py lines 393-407, 1203-1214, but always verify

---

### ✅ 3. Verify Date Range Coverage

```python
# Check if markets have data for entire period
for market_id, quality in report.market_quality.items():
    coverage_days = (quality.last_bar - quality.first_bar).days
    expected_days = (end_date - start_date).days

    if coverage_days < expected_days * 0.8:  # Less than 80% coverage
        print(f"⚠️  {market_id}: Only {coverage_days}/{expected_days} days coverage")
```

**Why This Matters:**
- Partial coverage creates survivorship bias
- Markets with data only at start/end distort results

---

### ✅ 4. Validate Price Movement

```python
# Markets with no price movement are likely data errors
static_markets = [
    market_id for market_id, q in report.market_quality.items()
    if q.price_range < 0.01  # Less than 1% price change
]

if static_markets:
    print(f"⚠️  {len(static_markets)} markets with minimal price movement")
    print("    Consider removing from backtest universe")
```

---

### ✅ 5. Check for Data Gaps

```python
from polytrader.backtest import should_fill_gaps

# For each market's OHLCV data
# (after loading from DataProvider)
for market_id in market_ids:
    ohlcv = data_provider.get_market_data(...)  # Your method

    if should_fill_gaps(ohlcv, min_fill_ratio=0.3):
        print(f"⚠️  {market_id}: >30% gaps - gap filling will be applied")
```

**Why This Matters:**
- Gap filling forward-fills prices (last known price)
- Too many gaps = strategies see stale prices
- Accept gap filling for <30% gaps, investigate if >50%

---

## Recommended Workflow

### Before Every Backtest:

```python
# 1. Load your market list
market_ids = load_markets(...)  # Your method

# 2. Validate & filter
validator = DataValidator(get_database())
usable_markets, report = validator.filter_usable_markets(
    market_ids,
    start_date,
    end_date,
    min_volume_ratio=0.5,
    min_bars=10,
)

# 3. Review report
print(report.summary())

# 4. Save validated markets
with open(f'reports/validated_markets_{start_date.date()}.json', 'w') as f:
    json.dump({
        'date_range': f'{start_date.date()} to {end_date.date()}',
        'original_count': len(market_ids),
        'usable_count': len(usable_markets),
        'market_ids': usable_markets,
        'quality_summary': {
            'active': report.active_markets,
            'inactive': report.inactive_markets,
            'multi_outcome': report.multi_outcome_markets,
        }
    }, f, indent=2)

# 5. Require approval if >20% markets filtered
if len(usable_markets) < len(market_ids) * 0.8:
    print(f"\n⚠️  WARNING: {len(market_ids) - len(usable_markets)} markets filtered")
    print("Review quality report before proceeding")
    # response = input("Continue? [y/N]: ")
    # if response.lower() != 'y':
    #     sys.exit(1)

# 6. Run backtest with validated markets
result = engine.run_backtest(
    strategies=strategies,
    start_date=start_date,
    end_date=end_date,
    markets_override=[m for m in markets if m.id in usable_markets],
    ...
)
```

---

## Red Flags in Results

### 🚩 Returns Too High
- **If return > 100% for <30 days**: Investigate outcome mismatches
- **Check**: Run outcome verification script (see below)

### 🚩 Too Many Trades
- **If trades > markets * days / 2**: Possible position re-opening bug
- **Check**: Verify positions keyed by (market_id, outcome_id), not just market_id

### 🚩 Perfect Win Rate (>80%)
- **Possible look-ahead bias or price contamination**
- **Check**: Verify all prices use `<= current_time` filter

---

## Outcome Mismatch Detection

Always run this after backtests to verify no cross-outcome contamination:

```python
def detect_outcome_mismatches(result: BacktestResult) -> int:
    """Detect trades where entry/exit used different outcomes."""
    mismatches = 0

    for trade in result.trades:
        if trade.entry_price and trade.exit_price:
            entry = float(trade.entry_price)
            exit = float(trade.exit_price)

            # Binary markets: <0.5 = NO, >=0.5 = YES
            entry_side = "NO" if entry < 0.50 else "YES"
            exit_side = "NO" if exit < 0.50 else "YES"

            if entry_side != exit_side:
                mismatches += 1
                print(f"⚠️  Trade {trade.market_id}: "
                      f"Entry {entry:.3f} ({entry_side}) → "
                      f"Exit {exit:.3f} ({exit_side})")

    return mismatches

# After backtest
mismatches = detect_outcome_mismatches(result)
if mismatches > 0:
    print(f"\n🚨 CRITICAL: {mismatches} outcome mismatches detected!")
    print("Do NOT trust these results - position tracking is broken")
else:
    print("✅ No outcome mismatches - results are valid")
```

---

## Data Quality Standards

### Minimum Requirements

| Metric | Minimum | Recommended |
|--------|---------|-------------|
| Bars with volume | 10 | 50+ |
| Volume ratio | 50% | 80%+ |
| Price movement | 1% | 5%+ |
| Date coverage | 80% | 95%+ |

### Quality Ratings

- **Excellent**: 80%+ real volume, 5%+ price range, full coverage
- **Good**: 50-80% real volume, 1-5% price range
- **Poor**: 30-50% real volume, minimal price movement
- **Unusable**: <30% real volume or zero trading activity

---

## Common Pitfalls

### ❌ DON'T:
- Run backtests without validating data first
- Include markets with zero trading volume
- Assume all bars in database are real trades
- Trust results with >80% win rate without investigation
- Use market_id-only position tracking for multi-outcome markets

### ✅ DO:
- Always run DataValidator before backtests
- Filter to markets with >=50% real volume
- Verify no outcome mismatches after backtest
- Review data quality report before trusting results
- Use (market_id, outcome_id) tuple for position keys

---

## Integration Example

```python
# scripts/backtest/run_validated_backtest.py
from polytrader.backtest import BacktestEngine, DataValidator
from datetime import datetime
import sys

# Configuration
START_DATE = datetime(2026, 1, 15)
END_DATE = datetime(2026, 1, 25)
MIN_VOLUME_RATIO = 0.5
MIN_BARS = 10

# Step 1: Validate data
print("Step 1: Validating market data...")
validator = DataValidator(get_database())
usable_markets, report = validator.filter_usable_markets(
    market_ids,
    START_DATE,
    END_DATE,
    min_volume_ratio=MIN_VOLUME_RATIO,
    min_bars=MIN_BARS,
)

print(report.summary())

# Require approval if major filtering occurred
if len(usable_markets) < len(market_ids) * 0.8:
    print(f"\n⚠️  {len(market_ids) - len(usable_markets)} markets filtered")
    response = input("Continue with filtered markets? [y/N]: ")
    if response.lower() != 'y':
        sys.exit(0)

# Step 2: Run backtest
print(f"\nStep 2: Running backtest on {len(usable_markets)} validated markets...")
result = engine.run_backtest(...)

# Step 3: Verify results
print("\nStep 3: Verifying results...")
mismatches = detect_outcome_mismatches(result)

if mismatches > 0:
    print(f"🚨 FAILED: {mismatches} outcome mismatches detected")
    sys.exit(1)

# Step 4: Save validated results
print("\n✅ SUCCESS: Backtest completed with validated data")
print(f"Return: {result.total_return_pct:.2f}%")
print(f"Trades: {result.total_trades}")
```

---

## Automated Testing

Add this to your test suite:

```python
# tests/backtest/test_data_quality.py
def test_backtest_data_quality():
    """Ensure all backtest markets meet quality standards."""
    validator = DataValidator(get_database())

    # Test with known good markets
    market_ids = load_test_markets()
    usable, report = validator.filter_usable_markets(
        market_ids,
        datetime(2026, 1, 15),
        datetime(2026, 1, 25),
    )

    # Assert minimum standards
    assert report.active_markets >= report.total_markets * 0.8
    assert report.issues_by_type.get('zero_trading_volume', 0) == 0

def test_no_outcome_mismatches():
    """Verify backtest has no outcome cross-contamination."""
    result = run_test_backtest()
    mismatches = detect_outcome_mismatches(result)
    assert mismatches == 0, f"Found {mismatches} outcome mismatches"
```

---

## Summary

**Before Every Backtest:**
1. ✅ Run DataValidator.filter_usable_markets()
2. ✅ Review quality report
3. ✅ Check for multi-outcome markets
4. ✅ Verify date coverage

**After Every Backtest:**
1. ✅ Check for outcome mismatches
2. ✅ Validate win rate is realistic (<80%)
3. ✅ Verify returns match trade count
4. ✅ Review trade-by-trade for anomalies

**Golden Rule:** If data quality report shows issues, fix the data before trusting the backtest results.
