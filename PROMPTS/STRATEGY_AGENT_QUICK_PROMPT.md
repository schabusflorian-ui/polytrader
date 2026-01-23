# Strategy Agent: Investigate Signal Generation Issues

## Problem
Your strategy generated **zero signals** in 12 hours despite:
- 33,566 open markets available
- Very permissive thresholds (0.5% edge, 10% confidence, $500 liquidity)
- System running normally

**This is NOT a threshold problem.** Investigate strategy-specific issues.

---

## Research Tasks

1. **Data Requirements**
   - What data does your strategy need? (OHLCV, orderbook, features, etc.)
   - Is this data available? Check `MarketData` container.
   - How many markets have sufficient data?

2. **Blocking Conditions**
   - What checks does your strategy perform?
   - Which checks are blocking signals? (Add logging)
   - Are there hardcoded thresholds ignoring config?

3. **Threshold Configuration**
   - Does your strategy use `ThresholdConfig`?
   - Are thresholds loaded from `config/strategy_thresholds.yaml`?
   - Any non-configurable thresholds?

4. **Implementation Issues**
   - Bugs in `analyze()` method?
   - Silent failures?
   - Exceptions being ignored?

---

## Deliverables

1. **Diagnostic Script** (`scripts/diagnose_[strategy_name].py`)
   - Test with verbose logging
   - Show where markets are rejected
   - Report data availability

2. **Findings Report** (`[STRATEGY_NAME]_RESEARCH_FINDINGS.md`)
   - Data requirements
   - Blocking conditions
   - Fixes applied

3. **Fixes Applied**
   - Add detailed logging
   - Fix bugs/restrictive logic
   - Use config thresholds
   - Add fallback logic

---

## Success Criteria

✅ Generate at least 1 signal when tested with 20 markets  
✅ Log why markets are rejected  
✅ Work with available data  
✅ Use configurable thresholds  

**Goal:** Get your strategy generating signals for validation.

---

**Template:** See `PROMPTS/STRATEGY_RESEARCH_TEMPLATE.md`
