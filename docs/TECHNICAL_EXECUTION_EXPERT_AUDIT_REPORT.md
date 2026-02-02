# Technical Execution Expert Audit Report

**Strategy**: Technical Execution (technical pattern strategy)  
**Panel**: Wilder, Appel, Lane (independent review + joint synthesis)  
**Sources**: review_wilder.md, review_appel.md, review_lane.md, synthesis.md

---

## 1. Executive summary

The Technical Execution strategy is sound in design: MACD as primary signal, ADX regime band, +DI/-DI alignment, optional ATR, and Stochastic confirmation. **Overall health** is good with one **critical** bug and several **high/medium** improvements. **Top risks**: (1) Stochastic confirmation raises `NameError` because `d_prev` is undefined—must fix before use; (2) hardcoded MACD strength scale may mis-size in prediction markets; (3) default ADX floor may let weak trends through. **Top opportunities**: Fix the bug, make strength scale configurable, raise default min_adx_trend, and add an optional min-histogram filter to improve robustness and sizing.

---

## 2. Issues

| Severity   | Issue | Location / parameter | One-sentence fix |
|-----------|------|----------------------|-------------------|
| **Critical** | Stochastic confirmation uses `d_prev` which is never defined; raises NameError when confirmation is on. | `technical_pattern_strategy.py` lines 401–418 | Define `d_prev = float(d_series.iloc[-2])` after extracting d_series and ensure len(d_series) >= 2. |
| **High** | MACD strength uses hardcoded divisor 0.05; not tunable for different price scales. | `technical_pattern_strategy.py` lines 334, 337 | Add `macd_strength_scale` parameter (default 0.05) and use it in strength calculation. |
| **High** | Default `min_adx_trend=20` can admit weak trends; aggressive uses 22. | `technical_pattern_strategy.py` __init__ | Raise default `min_adx_trend` to 22.0 for consistency and better filtering. |
| **Medium** | No minimum histogram magnitude; tiny crossovers still trigger. | After MACD crossover | Add optional `min_histogram_magnitude` and skip signal when abs(hist_curr) below threshold. |
| **Medium** | ATR not set in aggressive preset; volatility filter unused in production. | `register_technical_execution_strategies.py` | Add optional min_atr_pct/max_atr_pct to default config or document why omitted. |
| **Medium** | Single-bar MACD crossover can whipsaw. | MACD block | Consider optional 2-bar confirmation flag. |

---

## 3. Weaknesses

- **No ATR-based position sizing**: Strategy uses MACD strength for sizing hint but does not scale by ATR; high-volatility markets may be oversized.
- **Strength scale not market-adaptive**: The 0.05 divisor does not adapt to volatility or price scale, so conviction can be misstated across markets.
- **Stochastic adds lag**: Requiring oversold/overbought plus K/D crossover can delay entries; acceptable for confirmation but should be monitored in backtests.
- **RSI not used**: Documented as intentional (Stochastic and DI provide confirmation); no change required but docstring clarity helps.

---

## 4. Areas for improvement

| Priority | Area | Action | Expected impact |
|----------|------|--------|------------------|
| 1 | Fix d_prev bug | Define d_prev and guard len(d_series) >= 2 in Stochastic block | Reliability: stochastic confirmation works. |
| 2 | Configurable strength scale | Add macd_strength_scale param; use in strength = min(1.0, abs(hist_curr)/scale) | Performance/sizing: tunable per market. |
| 3 | Default min_adx_trend | Raise default from 20 to 22 | Robustness: fewer weak-trend signals. |
| 4 | Min histogram magnitude | Optional min_histogram_magnitude filter after crossover | Robustness: fewer noise signals. |
| 5 | Document aggressive + OOS | State in calibration/strategy that aggressive requires overfitting_score < 1.5 | Operational: clear deployment bar. |
| 6 | Optional ATR in preset | Add or document min_atr_pct/max_atr_pct in default config | Robustness/execution: volatility gating when needed. |
| 7 | Optional 2-bar MACD confirmation | Flag to require two bars same side after crossover | Robustness: less whipsaw. |

---

## 5. Prioritised recommendations

1. **Fix the d_prev bug** in the Stochastic confirmation block: set `d_prev = float(d_series.iloc[-2])` and require `len(d_series) >= 2` before using it in LONG/SHORT conditions.
2. **Add `macd_strength_scale`** (default 0.05) to the strategy constructor and use it in the strength calculation so it can be tuned per market or preset.
3. **Raise default `min_adx_trend`** from 20.0 to 22.0 in `TechnicalPatternStrategy.__init__`.
4. **Add optional `min_histogram_magnitude`** parameter; when set, skip signalling when abs(hist_curr) is below the threshold.
5. **Document** in calibration doc and/or strategy docstring that the aggressive preset (10/22/7 MACD, min_adx 22) requires walk-forward overfitting_score < 1.5 and OOS validation.
6. **Consider optional ATR bounds** in aggressive preset (min_atr_pct/max_atr_pct) or document why they are omitted.
7. **Consider optional 2-bar MACD confirmation** (flag) to reduce whipsaw in choppy data.
