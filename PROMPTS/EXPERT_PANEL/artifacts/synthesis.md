# Joint Synthesis — Expert Panel

## Agreed

- **ADX regime band is correct**: All three experts implicitly or explicitly agree the strategy uses ADX in a band (min to max) appropriately for trending-but-not-exhausted regimes.
- **MACD as primary, confirmations after**: Appel and Lane agree MACD is primary; Stochastic and DI are confirmations. Wilder’s filter order (MACD → ADX → DI → ATR → Stochastic) supports this.
- **Stochastic confirmation logic (intent)**: Lane and Appel agree Stochastic is used correctly as confirmation (oversold bounce LONG, overbought drop SHORT). Lane identified the implementation bug (d_prev).
- **Parameter consistency**: Wilder and Appel agree aggressive preset is tighter (higher min_adx_trend, faster MACD) and should be validated with walk-forward/OOS.
- **Strength scaling should be tunable**: Appel’s hardcoded 0.05 and Wilder’s suggestion for ATR-based sizing both point to making strength/scale configurable or volatility-aware.

## Disputed

- **Default min_adx_trend**: Wilder suggests raising default to 22–25; no disagreement, but aggressive already uses 22. Consensus: raise default to at least 22 for consistency.
- **ATR in presets**: Wilder wants optional ATR bounds in presets; Appel/Lane did not emphasise it. Rationale: ATR is optional and not blocking; document or add in preset as optional.
- **2-bar MACD confirmation**: Appel suggests optional 2-bar confirmation to reduce whipsaw; others did not. Rationale: Improves robustness; implement as optional flag if feasible.

## Prioritised list for audit report

1. **Critical – Fix d_prev bug** (Lane): In Stochastic confirmation block, define `d_prev = float(d_series.iloc[-2])` and ensure `len(d_series) >= 2`. Without this, stochastic confirmation raises NameError. Location: `technical_pattern_strategy.py` lines 401–418.
2. **High – Make MACD strength scale configurable** (Appel): Add `macd_strength_scale` (default 0.05) so strength = min(1.0, abs(hist_curr) / scale) is tunable per market. Location: strategy `__init__` and lines 334, 337.
3. **High – Raise default min_adx_trend** (Wilder): Change default `min_adx_trend` from 20.0 to 22.0 in `TechnicalPatternStrategy.__init__` for consistency with aggressive and better weak-trend filtering.
4. **Medium – Add min_histogram_magnitude filter** (Appel): Optional parameter to skip crossovers where abs(histogram) is below threshold; reduces noise. Location: after MACD crossover, before direction assignment.
5. **Medium – Document aggressive MACD and OOS** (Appel/Wilder): In calibration doc or strategy docstring, state that aggressive 10/22/7 requires overfitting_score < 1.5 and OOS validation.
6. **Medium – Optional ATR in aggressive preset** (Wilder): Add optional min_atr_pct/max_atr_pct to TECHNICAL_PATTERN_DEFAULT_CONFIG or document why omitted.
7. **Low – Optional 2-bar MACD confirmation** (Appel): Add flag to require histogram same side for two bars after crossover; reduces whipsaw.
