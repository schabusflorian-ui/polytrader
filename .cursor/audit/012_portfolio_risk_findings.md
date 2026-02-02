# Audit Findings: Portfolio & Risk Infrastructure (Phase 4)

**Components:**
- `portfolio/hrp_engine.py` (386 lines)
- `risk/polymarket/tail_risk.py` (339 lines)
- `risk/polymarket/dynamic_limits.py` (234 lines)

**Audit Status:** PASS (minor observation)  
**Date:** 2026-02-02

---

## Summary

The Portfolio & Risk Infrastructure is well-implemented. All three components follow best practices with proper error handling and fallbacks. No issues requiring fixes.

---

## Component Reviews

### HRP Engine - PASS

`hrp_engine.py` implements Hierarchical Risk Parity correctly:
- Based on López de Prado's 2016 paper
- Proper correlation-based clustering with scipy
- Graceful fallback to equal-weight when scipy unavailable
- Recursive bisection for risk parity allocation
- Constraint handling (min/max weights)
- Input validation for covariance matrix

**No issues found.**

---

### Tail Risk Calculator - PASS

`tail_risk.py` implements proper tail risk metrics:
- Value at Risk (VaR) at 95% and 99% confidence
- Conditional VaR (Expected Shortfall) 
- Hill estimator for tail index (fat-tail detection)
- Proper limit checking for tail risk violations

**No issues found.**

---

### Dynamic Limits - PASS (with observation)

`dynamic_limits.py` implements regime-aware risk adjustment:
- Clean regime detection (NORMAL, VOLATILE, STRESS, CRISIS)
- Proper limit scaling based on regime
- Conservative scaling factors (75%, 50%, 25%)

**Observation:** This file contains ANOTHER `RegimeDetector` class (line 53). This is the **4th implementation** of RegimeDetector in the codebase:

1. `backtest/regime_detector.py` - UNUSED (recommended for deletion)
2. `signals/polymarket/regime_detector.py` - CANONICAL (8 imports)
3. `risk/polymarket/kelly/regime_detector.py` - DUPLICATE
4. `risk/polymarket/dynamic_limits.py` - DUPLICATE (found in this audit)

**Recommendation:** The `RegimeDetector` in `dynamic_limits.py` should also be refactored to use the canonical `signals/polymarket/regime_detector.py` implementation. See audit file `009_regime_detector_duplicates.md` for the consolidation plan.

---

## Test Commands

```bash
# Run HRP tests
pytest tests/unit/ -k "hrp" -v
pytest tests/integration/ -k "portfolio" -v

# Run tail risk tests  
pytest tests/unit/ -k "tail_risk" -v

# Run dynamic limits tests
pytest tests/unit/ -k "dynamic_limits" -v
```

---

## Checklist

- [x] HRP Engine - No issues
- [x] Tail Risk Calculator - No issues
- [x] Dynamic Limits - No issues (but add to RegimeDetector consolidation plan)
- [ ] Update `009_regime_detector_duplicates.md` to include this 4th implementation
