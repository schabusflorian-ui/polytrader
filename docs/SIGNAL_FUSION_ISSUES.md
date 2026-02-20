# Signal Fusion System - Known Issues and Improvement Opportunities

**Created:** 2026-02-20
**Status:** Documented for future implementation
**Priority:** Medium (not blocking paper trading)

---

## Overview

Three issues were identified in the signal fusion system related to single-source signal handling. These affect confidence calculation, data staleness handling, and audit trail clarity.

---

## Issue 1: Single-Source Confidence Inflation

### Problem

When a single trusted source (whale_net_flow, insider_risk, orderbook_imbalance) generates a signal, the agreement score calculation produces artificially high confidence.

### Technical Details

**Location:** `src/polytrader/signals/polymarket/signal_fusion_engine.py`

**Agreement Calculation (lines 342-373):**
```python
def _calculate_agreement(self, signals: Dict[str, Any], direction: str) -> float:
    agreeing = 0
    total = 0
    for signal_data in signals.values():
        score = signal_data.get("score", 0.0)
        total += 1
        if direction == "BUY" and score > 0:
            agreeing += 1
        # ...
    return agreeing / total if total > 0 else 0.0  # Single source: 1/1 = 1.0
```

**Confidence Penalty (lines 168-176):**
```python
if agreement_score < 0.5:
    fused["confidence"] *= 0.8  # Never triggered for single sources!
```

### Impact

| Aspect | Single Source | Multi-Source (2+) |
|--------|---------------|-------------------|
| Agreement Score | 1.0 (perfect) | 0.5-1.0 (actual) |
| Confidence Penalty | Never applied | Applied if < 0.5 |
| Quality Rating | Can be "high" | Earned "high" |
| Position Sizing | Based on inflated confidence | Based on validated confidence |

### Recommended Fix

Apply explicit confidence discount for single-source signals:

```python
# In _fuse_signals() or generate_unified_signal():
if len(signals) == 1:
    # Single source has no agreement validation
    fused["agreement_score"] = 0.0  # Or set to 0.5 as "unknown"
    fused["confidence"] *= 0.7  # 30% discount for lack of consensus
```

---

## Issue 2: Whale Data Staleness Gap

### Problem

Whale position data can be up to 30 days old but is reported as fresh (`age_seconds=0.0`), with no time decay applied to older positions.

### Technical Details

**Whale Activity Query (factor_calculator.py:1046-1047):**
```sql
WHERE tma.market_id = :market_id
  AND tp.trader_tier = 'whale'
  AND tp.api_last_updated > NOW() - INTERVAL '7 days'
  AND tma.last_trade_timestamp > NOW() - INTERVAL '30 days'  -- 30 DAYS!
```

**Hard-coded Age (signal_collector.py:252):**
```python
whale_signal = {
    "score": combined_score,
    "age_seconds": 0.0,  # HARD-CODED TO ZERO
    "timestamp": datetime.utcnow(),
}
```

**No Decay in Fusion (signal_fusion_engine.py:264-281):**
```python
for source_id, signal_data in signals.items():
    weight = weights.get(source_id, 0.0)
    weighted_score += score * weight
    weighted_confidence += confidence * weight
    # NO AGE DECAY APPLIED
```

### Impact

| Risk | Severity | Description |
|------|----------|-------------|
| Old position bias | Critical | 30-day-old positions weighted equally with current |
| False freshness | High | Signals report `age_seconds=0.0` when data is old |
| No time decay | High | Weighting doesn't degrade with age |
| Regime shift ignored | Medium | Old positioning may be invalid after market changes |

### Recommended Fix

1. **Correct age reporting:**
```python
# In _collect_whale_signals():
latest_trade_timestamp = factors.latest_trade_timestamp
age_seconds = (datetime.utcnow() - latest_trade_timestamp).total_seconds()
whale_signal["age_seconds"] = age_seconds
```

2. **Apply exponential decay:**
```python
# In _fuse_signals():
decay_rate = 0.05  # 5% decay per day
age_days = signal_data.get("age_seconds", 0) / 86400
decay_factor = math.exp(-decay_rate * age_days)
weighted_score += score * weight * decay_factor
```

3. **Reduce staleness threshold:**
```python
# In signal_fusion_engine.py:
staleness_threshold = 21600  # 6 hours instead of 300 seconds
```

---

## Issue 3: Audit Trail Clarity

### Problem

While signal composition data exists in JSONB fields, there's no explicit way to query single-source vs multi-source signals without JSONB manipulation.

### Current Schema

**unified_signals table (models.py:822-880):**
```python
contributing_signals = Column(JSONB)  # {"whale_net_flow": 0.65}
signal_weights = Column(JSONB)        # {"whale_net_flow": 1.0}
```

**To distinguish single vs multi-source:**
```sql
-- Current workaround (inefficient):
SELECT * FROM unified_signals
WHERE (SELECT COUNT(*) FROM jsonb_object_keys(contributing_signals)) = 1
  AND contributing_signals ? 'whale_net_flow';
```

### Recommended Improvement

Add explicit audit columns:

```python
# New columns for UnifiedSignalModel:
num_contributing_sources = Column(Integer, nullable=False)
is_single_trusted_source = Column(Boolean, default=False)
primary_source = Column(String(255), nullable=True)
```

**Benefits:**
- Direct queries: `WHERE num_contributing_sources = 1`
- Index-friendly filtering
- Clearer audit reports
- API can expose source count directly

### Implementation

In `_persist_signal()`:
```python
model = UnifiedSignalModel(
    # ... existing fields ...
    num_contributing_sources=len(signal.contributing_signals),
    is_single_trusted_source=(
        len(signal.contributing_signals) == 1
        and list(signal.contributing_signals.keys())[0] in TRUSTED_SINGLE_SOURCES
    ),
    primary_source=max(
        signal.contributing_signals,
        key=signal.contributing_signals.get
    ) if signal.contributing_signals else None,
)
```

---

## Summary

| Issue | Severity | Effort | Impact |
|-------|----------|--------|--------|
| Confidence inflation | Medium | Low | Overconfident single-source signals |
| Data staleness | High | Medium | Stale data treated as fresh |
| Audit trail | Low | Low | Query inconvenience |

### Recommended Order of Implementation

1. **Quick win:** Add audit columns (schema change, low risk)
2. **Important:** Fix confidence discount (logic change, medium risk)
3. **Complex:** Implement staleness decay (requires testing with historical data)

---

## Related Files

| File | Lines | Description |
|------|-------|-------------|
| `signal_fusion_engine.py` | 30-32 | TRUSTED_SINGLE_SOURCES definition |
| `signal_fusion_engine.py` | 113-124 | Single source bypass logic |
| `signal_fusion_engine.py` | 168-176 | Confidence penalty (not applied) |
| `signal_fusion_engine.py` | 342-373 | Agreement calculation |
| `signal_collector.py` | 252 | Hard-coded age_seconds=0.0 |
| `factor_calculator.py` | 1046-1047 | 30-day whale lookback |
| `models.py` | 822-880 | unified_signals schema |

---

## Testing Considerations

Before implementing fixes:

1. **Backtest impact:** Run backtests with proposed confidence discount to measure P&L impact
2. **Data freshness audit:** Query actual whale data age distribution
3. **Schema migration:** Plan zero-downtime migration for new columns
4. **API compatibility:** Ensure API consumers handle new fields gracefully
