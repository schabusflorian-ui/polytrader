# Wilder Independent Review — Technical Execution Strategy

## Strengths

- **ADX regime band**: The strategy correctly uses ADX in a band (`min_adx_trend` to `adx_max`) to filter for trending-but-not-exhausted regimes. Default 20–45, aggressive 22–42. This aligns with my concept: avoid choppy (low ADX) and exhausted (very high ADX) markets.
- **+DI/-DI alignment**: Directional alignment is used correctly: LONG requires +DI > -DI, SHORT requires -DI > +DI (`technical_pattern_strategy.py`, lines 376–381). This confirms trend direction and reduces false signals.
- **Filter order**: MACD → ADX → DI → ATR → Stochastic is logical: momentum first, then trend strength and direction, then volatility, then oscillator confirmation.
- **ATR optional**: ATR is available as an optional volatility filter (`min_atr_pct`, `max_atr_pct`, `atr_period=14`). When set, it correctly gates on tradeable range.
- **ADX period 14**: Standard 14-period ADX is used consistently in strategy and indicators.

## Issues

- **`min_adx_trend=20` (default) may be low**: In `technical_pattern_strategy.py` default constructor, `min_adx_trend=20.0` can let in weak trends in noisy prediction markets. The aggressive preset correctly raises to 22; consider 22–25 for the default as well.
- **ATR not used in presets**: Neither default nor aggressive preset in `register_technical_execution_strategies.py` sets `min_atr_pct` or `max_atr_pct`. Volatility filter is effectively off in production; no ATR-based sizing or tradeable-range gating.
- **`adx_max` default 45 vs aggressive 42**: Slightly inconsistent; aggressive tightens the upper band. Document rationale or align (e.g. cap at 50 to avoid exhausted trends).

## Weaknesses

- **No ATR-based position sizing**: My ATR was designed in part for volatility-adjusted sizing. The strategy uses strength from MACD histogram for sizing hint but does not scale by ATR (e.g. wider stops in high ATR). This could hurt in volatile markets.
- **RSI not used**: RSI is not in the strategy. For overbought/oversold confirmation the system uses Stochastic instead. Acceptable, but RSI could add a second momentum confirmation or be documented as intentionally omitted.
- **Filter order robustness**: If ADX/DI fail first, we never reach ATR/Stochastic. No issue per se, but ATR could arguably run earlier to avoid computing MACD/ADX in obviously untradeable volatility.

## Improvements

1. **Raise default `min_adx_trend` to 22–25** in `TechnicalPatternStrategy.__init__` so the default preset is closer to aggressive and filters weak trends better.
2. **Add optional ATR bounds in aggressive preset**: Set `min_atr_pct` and/or `max_atr_pct` in `TECHNICAL_PATTERN_DEFAULT_CONFIG` (or document why omitted) so production can gate on tradeable volatility when desired.
3. **Cap ADX upper band at 50**: Use `adx_max=50` as a documented ceiling to avoid exhausted trends; keep aggressive at 42 if that was calibrated.
4. **Consider ATR-based sizing hint**: In signal metadata, add an optional `atr_pct` or volatility scale so downstream Kelly/sizing can reduce size when ATR is high.
5. **Document RSI omission**: In agent brief or strategy docstring, state that Stochastic (and DI) provide momentum/overbought-oversold confirmation and RSI is intentionally not used to avoid redundancy.
