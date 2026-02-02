# Audit Findings: Backtest & Data Infrastructure (Phase 3)

**Components:**
- `backtest/engine.py` (916 lines)
- `backtest/simulator.py` (581 lines)
- `backtest/data_provider.py` (941 lines)
- `data/polymarket/clob_client.py` (SKIPPED - filtered by .cursorignore)

**Audit Status:** MINOR ISSUES  
**Date:** 2026-02-02

---

## Summary

The Backtest Infrastructure is well-implemented with good anti-bias measures (look-ahead prevention, survivorship bias warnings). Only minor issues found.

---

## P2 - Medium Priority

### Issue 1: Duplicate Dataclass Attributes in SlippageModel

**Location:** `simulator.py`, Lines 28-30  
**Problem:** `market_impact_factor` and `volatility_factor` are defined twice in the `SlippageModel` dataclass.

**Code with bug:**
```python
@dataclass
class SlippageModel:
    """Slippage model configuration."""

    slippage_bps: int = 10
    use_orderbook_depth: bool = True
    market_impact_factor: float = 0.001  # First definition
    volatility_factor: float = 1.0       # First definition
    market_impact_factor: float = 0.001  # DUPLICATE
    volatility_factor: float = 1.0       # DUPLICATE
```

**Fix:** Remove the duplicate lines:
```python
@dataclass
class SlippageModel:
    """Slippage model configuration."""

    slippage_bps: int = 10
    use_orderbook_depth: bool = True
    market_impact_factor: float = 0.001
    volatility_factor: float = 1.0
```

---

### Issue 2: Same PnL Applied to All Trades on Resolution

**Location:** `engine.py`, Lines 795-803  
**Problem:** When a market resolves, the same PnL is applied to ALL matching trades for that market, regardless of their individual entry prices.

**Code with bug:**
```python
# Update trades with exit information
for trade_record in trades:
    if (
        trade_record.market_id == market_id
        and trade_record.exit_time is None
    ):
        trade_record.exit_time = resolution_time
        trade_record.exit_price = resolution_price
        trade_record.pnl = pnl  # WRONG: Same PnL for all trades
        trade_record.is_winning = pnl > 0
```

**Fix:** Calculate PnL per trade based on its entry price:
```python
for trade_record in trades:
    if (
        trade_record.market_id == market_id
        and trade_record.exit_time is None
    ):
        trade_record.exit_time = resolution_time
        trade_record.exit_price = resolution_price
        # Calculate PnL for THIS specific trade
        if trade_record.side == "BUY":
            trade_pnl = (resolution_price - trade_record.entry_price) * trade_record.quantity
        else:  # SELL
            trade_pnl = (trade_record.entry_price - resolution_price) * trade_record.quantity
        trade_record.pnl = trade_pnl
        trade_record.is_winning = trade_pnl > 0
```

---

## P3 - Low Priority

### Issue 3: Position Entry Price Calculation Edge Case

**Location:** `engine.py`, Lines 694-698  
**Problem:** When `position.quantity == 0` after update (position closed), division by zero would occur.

**Code:**
```python
if position.quantity != 0:
    position.entry_price = total_cost / abs(position.quantity)
```

**Note:** This is correctly guarded with `position.quantity != 0`, but the entry price is left at the old value when position closes. Consider setting to `None` when position closes.

---

### Issue 4: Circuit Breaker Logic May Not Reset

**Location:** `engine.py`, Lines 544-554  
**Problem:** The circuit breaker tracks consecutive losses per market, but the reset logic only triggers on resolution. If a market has wins followed by losses, the counter should reset on wins.

**Current behavior:**
```python
consecutive = 0
for t in reversed(market_trades):
    if getattr(t, "is_winning", True):  # Stop counting on first win
        break
    consecutive += 1
consecutive_losses_by_market[market.id] = consecutive
```

**Note:** This actually works correctly - it counts consecutive losses from the end. The code is fine.

---

## Data Provider - PASS

The `data_provider.py` is well-implemented:
- Good prefetching optimization (batch queries)
- Proper look-ahead bias prevention with `max_timestamp`
- Survivorship bias warnings when filtering by status
- Caching for performance
- Gap detection for data quality
- No issues found

---

## Simulator - MINOR ISSUE (see P2-1)

The `simulator.py` is well-implemented:
- Realistic slippage calculation using orderbook depth
- Market impact modeling
- TWAP execution support
- Partial fill simulation
- Gas fee support

---

## CLOB Client - SKIPPED

`data/polymarket/clob_client.py` is filtered by `.cursorignore` and cannot be audited.

**Recommendation:** Review CLOB client separately as it's a critical external integration.

---

## Test Commands

```bash
# Run backtest tests
pytest tests/unit/backtest/ -v
pytest tests/integration/test_backtest*.py -v

# Run simulator tests
pytest tests/unit/ -k "simulator" -v
```

---

## Checklist

- [ ] P2-1: Remove duplicate attributes in SlippageModel
- [ ] P2-2: Fix per-trade PnL calculation on market resolution
- [ ] P3-3: Consider setting entry_price to None when position closes
- [ ] Verify all tests pass after fixes
