# Audit Findings: RegimeDetector Duplicates Investigation

**Investigation:** 4 RegimeDetector implementations  
**Audit Status:** CONSOLIDATION RECOMMENDED  
**Date:** 2026-02-02

---

## Summary

Found 4 RegimeDetector classes across the codebase with varying usage:

| Location | Imports | Purpose | Recommendation |
|----------|---------|---------|----------------|
| `backtest/regime_detector.py` | 0 | Historical price analysis | **DELETE** (unused) |
| `signals/polymarket/regime_detector.py` | 8 | Strategy adaptation | **KEEP** (canonical) |
| `risk/polymarket/kelly/regime_detector.py` | 1 | Kelly sizing adjustment | **REFACTOR** (use signals version) |
| `risk/polymarket/dynamic_limits.py` | 3 | Risk limit adjustment | **REFACTOR** (use signals version) |

---

## Detailed Analysis

### 1. `backtest/regime_detector.py` - UNUSED

**Status:** DELETE  
**Imports:** None found  
**Purpose:** Historical price data regime detection using ADX, volatility, Hurst exponent

**Recommendation:** This file is dead code. Delete it.

```bash
rm src/polytrader/backtest/regime_detector.py
```

---

### 2. `signals/polymarket/regime_detector.py` - CANONICAL

**Status:** KEEP as the canonical implementation  
**Imports:** 8 files
- `signals/polymarket/adaptive_weighting.py`
- `signals/polymarket/signal_fusion_engine.py`
- `signals/polymarket/trade_planner.py`
- `signals/polymarket/strategies/tail_risk_strategy.py`
- `signals/polymarket/strategies/tail_risk_variants.py`
- `signals/polymarket/strategies/statistical_arbitrage_strategy.py`
- `signals/polymarket/strategies/dynamic_arbitrage_detector.py`
- `orchestration/autonomous_system.py`

**Features:**
- Multiple regime types (trending, mean-reverting, volatile)
- Confidence scoring
- Regime change detection
- Historical regime tracking

**Recommendation:** This is the most complete and widely used. Make it the canonical implementation.

---

### 3. `risk/polymarket/kelly/regime_detector.py` - REFACTOR

**Status:** Refactor to use signals version  
**Imports:** 1 file (`kelly/engine.py`)  
**Purpose:** Detect market regimes for Kelly sizing (calm/volatile/crisis)

**Current functionality:**
- Simple 3-regime classification (calm, volatile, crisis)
- Returns regime adjustment factor

**Recommendation:** 
1. Add regime adjustment factors to signals RegimeDetector, OR
2. Create adapter that wraps signals RegimeDetector for Kelly use

**Migration:**
```python
# Old (kelly/regime_detector.py)
from polytrader.risk.polymarket.kelly.regime_detector import RegimeDetector as KellyRegimeDetector

# New (use signals version with adapter)
from polytrader.signals.polymarket.regime_detector import RegimeDetector

class KellyRegimeAdapter:
    """Adapts signals RegimeDetector for Kelly sizing."""
    
    def __init__(self, detector: RegimeDetector):
        self.detector = detector
    
    def get_current_regime(self) -> str:
        """Map signals regime to Kelly regime (calm/volatile/crisis)."""
        regime = self.detector.detect_regime(...)
        mapping = {
            "trending": "calm",
            "mean_reverting": "calm",
            "volatile": "volatile",
            "highly_volatile": "crisis",
        }
        return mapping.get(regime.regime_type, "volatile")
```

---

### 4. `risk/polymarket/dynamic_limits.py` RegimeDetector - REFACTOR

**Status:** Refactor to use signals version  
**Imports:** 3 files (`risk/__init__.py`, `api/routes/risk.py`, `api/routes/regime.py`)  
**Purpose:** Risk limit adjustment based on volatility thresholds

**Current functionality:**
- Simple volatility-based regime (normal/volatile/stress/crisis)
- Returns MarketRegime enum

**Recommendation:** Similar to Kelly - create adapter or extend signals version.

---

## Recommended Consolidation Plan

### Phase 1: Delete unused code
```bash
# Delete unused backtest RegimeDetector
rm src/polytrader/backtest/regime_detector.py
```

### Phase 2: Enhance signals RegimeDetector
Add methods/properties needed by Kelly and dynamic_limits:
- `get_kelly_regime() -> str` - Returns calm/volatile/crisis
- `get_risk_regime() -> MarketRegime` - Returns normal/volatile/stress/crisis
- `get_regime_adjustment_factor() -> float` - Returns 0.0-1.0 multiplier

### Phase 3: Update imports
- Update `kelly/engine.py` to use signals version
- Update `risk/__init__.py`, `api/routes/risk.py`, `api/routes/regime.py` to use signals version

### Phase 4: Delete redundant code
- Delete `risk/polymarket/kelly/regime_detector.py`
- Remove RegimeDetector from `risk/polymarket/dynamic_limits.py` (keep other classes)

---

## Benefits of Consolidation

1. **Single source of truth** - One regime detection algorithm
2. **Consistent behavior** - All components use same regime classification
3. **Easier maintenance** - Bug fixes apply everywhere
4. **Less code** - ~400 lines removed

---

## Risks of Consolidation

1. **Breaking changes** - Need to update 12 import sites
2. **Behavior changes** - Different detection algorithms may produce different results
3. **Testing required** - Comprehensive regression testing needed

---

## Checklist

- [ ] Delete `backtest/regime_detector.py` (unused)
- [ ] Enhance `signals/polymarket/regime_detector.py` with Kelly/Risk methods
- [ ] Create adapter or update `kelly/engine.py` to use signals version
- [ ] Update `dynamic_limits.py` to use signals RegimeDetector
- [ ] Update API routes to use signals version
- [ ] Delete `kelly/regime_detector.py` after migration
- [ ] Remove duplicate from `dynamic_limits.py` after migration
- [ ] Verify all tests pass
