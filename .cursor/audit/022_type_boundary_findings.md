# Audit Findings: Type Inconsistencies at Component Boundaries

**Category:** Cross-Component Integration
**Severity:** P1-P2 MEDIUM-HIGH
**Date:** 2026-02-02

---

## Executive Summary

Type inconsistencies at component boundaries cause:
1. **Empty string bugs:** Optional fields converted to `""` instead of `None`
2. **Precision loss:** `Decimal` → `float` conversions lose accuracy
3. **Runtime errors:** Required fields receiving `None` values

---

## Issue 1: Optional to Empty String Conversions (HIGH)

**Severity:** P1 - Causes downstream logic errors
**Files:** `src/polytrader/api/routes/data.py` and others

### Problem

When converting core models to API responses, `None` values are converted to empty strings `""`. This empty string then looks like a valid ID to downstream code.

### Code with Bug

```python
# src/polytrader/api/routes/data.py

# Line 68-70 (Market)
volume_total=float(market.volume_total) if market.volume_total is not None else None,

# Line 207 (Order) - PROBLEMATIC
market_id=order.market_id or "",  # None becomes "" - looks like valid ID!

# Line 163 (Signal) - PROBLEMATIC
market_id=signal.market_id or "",  # None becomes ""

# Line 252 (Trade) - PROBLEMATIC
market_id=trade.market_id or "",  # None becomes ""
```

### Why This Is Dangerous

```python
# Downstream code doesn't know "" means "missing"
def process_order(market_id: str):
    if market_id:  # "" is truthy? No! But code may not check properly
        market = get_market(market_id)  # Tries to fetch market with id=""
        # Database returns None or raises error
```

### Recommended Fix

**Option A:** Keep as `None` (requires API model change)

```python
# API model
class OrderResponse(BaseModel):
    market_id: Optional[str] = None  # Allow None
    
# Conversion
market_id=order.market_id,  # Pass through None
```

**Option B:** Raise error if required field is None

```python
# Validate before conversion
if order.market_id is None:
    raise ValueError(f"Order {order.id} has no market_id")
    
market_id=order.market_id,
```

**Option C:** Use sentinel value with clear meaning

```python
market_id=order.market_id if order.market_id else "UNKNOWN",
```

### Affected Fields

| Model | Field | Core Type | API Type | Issue |
|-------|-------|-----------|----------|-------|
| Order | `market_id` | `Optional[str]` | `str` (required) | `None` → `""` |
| Signal | `market_id` | `Optional[str]` | `str` (required) | `None` → `""` |
| Signal | `outcome_id` | `Optional[str]` | `Optional[str]` | OK |
| Trade | `market_id` | `Optional[str]` | `str` (required) | `None` → `""` |
| Position | `market_id` | `Optional[str]` | `str` (required) | `None` → `""` |
| Position | `entry_price` | `Optional[Decimal]` | `Decimal` (required) | None handling? |

---

## Issue 2: Decimal to Float Precision Loss (MEDIUM)

**Severity:** P2 - May cause financial calculation errors
**Files:** Multiple API routes and models

### Problem

Core models correctly use `Decimal` for monetary values, but API responses convert to `float`, losing precision.

### Type Flow

```
Core Model (Decimal) → API Response (float) → Frontend (number)
     ↓                        ↓                      ↓
  Precise              Loses precision       JavaScript limits
```

### Affected Fields

| Model | Field | Core Type | API Type | Risk |
|-------|-------|-----------|----------|------|
| Market | `volume_total` | `Decimal` | `float` | High volume precision |
| Market | `volume_24h` | `Decimal` | `float` | High volume precision |
| Market | `liquidity` | `Decimal` | `float` | High value precision |
| Account | `equity` | `Decimal` | `float` | Account balance |
| Account | `cash` | `Decimal` | `float` | Cash balance |
| Account | `margin_used` | `Decimal` | `float` | Margin calculation |
| Position | `entry_price` | `Decimal` | `Decimal` | OK |
| Position | `quantity` | `Decimal` | `Decimal` | OK |

### Example Precision Loss

```python
from decimal import Decimal

value = Decimal("123456789.123456789")
float_value = float(value)  # 123456789.12345679 - lost digits!
```

### Recommended Fix

**Option A:** Keep Decimal in API (Pydantic supports it)

```python
class MarketResponse(BaseModel):
    volume_total: Optional[Decimal] = None  # Keep as Decimal
    
    class Config:
        json_encoders = {
            Decimal: str  # Serialize as string for precision
        }
```

**Option B:** Use string representation

```python
volume_total: Optional[str] = None  # "123456789.123456789"
```

**Option C:** Document precision limits

```python
# Accept float but document limits
volume_total: Optional[float] = None  # Max precision: ~15 significant digits
```

---

## Issue 3: Required vs Optional Mismatches (MEDIUM)

**Severity:** P2 - May cause validation errors
**Files:** Core models vs API models

### Mismatches Found

| Field | Core Model | API Response | Issue |
|-------|------------|--------------|-------|
| `Order.id` | `Optional[str]` | `str` (required) | New orders have no ID |
| `Order.market_id` | `Optional[MarketID]` | `str` (required) | May be None |
| `Position.market_id` | `Optional[MarketID]` | `str` (required) | May be None |
| `Position.entry_price` | `Optional[Decimal]` | `Decimal` (required) | May be None |
| `Signal.market_id` | `Optional[MarketID]` | `str` (required) | May be None |

### Risk

API validation will fail or produce incorrect data when core model has `None` for a field that API requires.

### Recommended Fix

Align optionality between layers:

```python
# Option A: Make API fields optional
class OrderResponse(BaseModel):
    id: Optional[str] = None
    market_id: Optional[str] = None

# Option B: Validate core models have required fields
def to_api_response(order: Order) -> OrderResponse:
    if order.id is None:
        raise ValueError("Cannot convert order without ID to API response")
    if order.market_id is None:
        raise ValueError("Cannot convert order without market_id to API response")
    return OrderResponse(
        id=order.id,
        market_id=order.market_id,
        ...
    )
```

---

## Issue 4: Internal Decimal to Float Conversions

**File:** `src/polytrader/core/models.py`
**Severity:** P3 - Potential calculation errors
**Line:** 210

### Code with Bug

```python
class Position:
    @property
    def direction(self) -> PositionDirection:
        return PositionDirection.from_quantity(float(self.quantity))  # Decimal → float
```

### Risk

For very large or precise quantities, the float conversion may lose precision, potentially affecting position direction calculation.

### Recommended Fix

```python
@property
def direction(self) -> PositionDirection:
    # Compare directly with Decimal zero
    if self.quantity > Decimal("0"):
        return PositionDirection.LONG
    elif self.quantity < Decimal("0"):
        return PositionDirection.SHORT
    else:
        return PositionDirection.FLAT
```

---

## Type Flow Diagram

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   Core Models   │     │   API Models    │     │    Frontend     │
│   (Python)      │────▶│   (Pydantic)    │────▶│  (TypeScript)   │
├─────────────────┤     ├─────────────────┤     ├─────────────────┤
│ Decimal         │ ⚠️  │ float           │     │ number          │
│ Optional[str]   │ ⚠️  │ str (required)  │     │ string          │
│ None            │ ⚠️  │ ""              │     │ ""              │
└─────────────────┘     └─────────────────┘     └─────────────────┘
```

---

## Checklist for Fix Agent

### High Priority (P1)
- [ ] Fix empty string conversions in `api/routes/data.py` (lines 163, 207, 252)
- [ ] Align optionality for `market_id` fields across models
- [ ] Add validation for required fields before API conversion

### Medium Priority (P2)
- [ ] Evaluate Decimal vs float for monetary API fields
- [ ] Document precision limits if keeping float
- [ ] Fix `Position.direction` to avoid float conversion

### Low Priority (P3)
- [ ] Review all `or ""` patterns across codebase
- [ ] Add type validation tests at API boundaries

---

## Verification Commands

```bash
# Find empty string fallbacks
grep -rn 'or ""' src/polytrader/api/

# Find Decimal to float conversions
grep -rn "float(.*Decimal" src/polytrader/
grep -rn "float(self\." src/polytrader/

# Find Optional vs required mismatches
# (Manual review of models.py vs api/models.py)
```
