# Strategy Agent Research Prompt

## Your Task: Investigate Why Your Strategy Isn't Generating Signals

Your strategy has been tested with **very permissive thresholds** (0.5% edge, 10% confidence, $500 liquidity) and **33,566 open markets**, yet it generated **zero signals** in 12 hours of monitoring.

**This is not a threshold problem.** The issue is strategy-specific.

---

## Research Questions

### 1. Data Requirements
- What data does your strategy require? (OHLCV, orderbook, features, category priors, etc.)
- Is this data available in the `MarketData` container?
- How many markets have sufficient data? (Check `market_data.ohlcv_bars`, `market_data.orderbook_snapshots`, etc.)
- What's the minimum data requirement? (e.g., "needs at least 5 OHLCV bars")

### 2. Internal Logic & Blocking Conditions
- What are ALL the checks your strategy performs before generating a signal?
- Which checks are blocking signal generation? (Add logging to identify)
- Are there hardcoded thresholds that ignore the config file?
- Are there timing windows, phase checks, or other conditions that block signals?

### 3. Threshold Configuration
- Does your strategy use `ThresholdConfig`? (Check `use_config_thresholds` parameter)
- Are internal thresholds loaded from `config/strategy_thresholds.yaml`?
- Are there thresholds that aren't configurable? (Hardcoded values)

### 4. Market Conditions
- What market conditions does your strategy require?
- Are current markets matching these conditions?
- What percentage of markets pass your strategy's filters?

### 5. Implementation Issues
- Are there bugs in your `analyze()` method?
- Is error handling silently failing?
- Are exceptions being caught and ignored?

---

## Deliverables

1. **Diagnostic Script** (`scripts/diagnose_[strategy_name].py`)
   - Tests your strategy with verbose logging
   - Shows exactly where markets are being rejected
   - Reports data availability per market
   - Identifies blocking conditions

2. **Findings Report** (`[STRATEGY_NAME]_RESEARCH_FINDINGS.md`)
   - Data requirements analysis
   - Blocking conditions identified
   - Threshold configuration status
   - Recommendations for fixes

3. **Fixes Applied**
   - Add detailed logging to `analyze()` method
   - Fix any bugs or overly restrictive logic
   - Ensure thresholds use config file
   - Add fallback logic when data unavailable

---

## Success Criteria

Your strategy should be able to:
- ✅ Generate at least 1 signal when tested with 20 markets
- ✅ Log why markets are rejected (if any)
- ✅ Work with available data (not require perfect data)
- ✅ Use configurable thresholds from YAML file

---

## Quick Start

1. Review your strategy's `analyze()` method
2. Add logging at each decision point
3. Create diagnostic script to test with real markets
4. Identify exact blocking conditions
5. Fix issues and re-test

**Goal:** Get your strategy generating signals, even if just a few for validation.

---

**Context:** System has 33,566 open markets, very permissive thresholds, but zero signals. Your strategy needs to work with this reality.
