# Technical Execution Agent – Calibration and OOS Gate

Production uses the **aggressive preset** (cost-aware, spread filter, time-to-close 24–168h). Before live or paper trading, validate with walk-forward and enforce the OOS gate.

## 1. Calibrate on OOS data (walk-forward)

Run walk-forward validation so parameters are validated out-of-sample:

```bash
python3 scripts/backtest/run_technical_execution_walk_forward.py
```

This uses:
- **Train period:** 90 days  
- **Test period:** 30 days  
- **Rolling windows** over the last year  

Output: `overfitting_score`, `avg_test_sharpe` (OOS Sharpe), `consistency_score`, and per-window results.

## 2. OOS gate (only trade when all are satisfied)

| Criterion | Target | Meaning |
|-----------|--------|--------|
| **overfitting_score** | **< 1.5** | Train/test performance ratio; > 1.5 indicates overfitting. |
| **avg_test_sharpe** (OOS Sharpe) | Your bar (e.g. > 0.5 or > 1.0) | Out-of-sample risk-adjusted return. |
| **consistency_score** | e.g. > 50% | Fraction of test windows with positive return. |

- **overfitting_score < 1.0:** Test performance ≥ train (no overfitting).  
- **1.0–1.5:** Acceptable degradation.  
- **> 1.5:** Do not trade until improved (re-tune or reduce complexity).  

See `docs/BIAS_PREVENTION_GUIDE.md` for full overfitting and bias rules.

## 3. Regime filter

The strategy already acts as a **regime filter** via the ADX band:

- **min_adx_trend** to **adx_max**: only signal when ADX is in this range (trending, not choppy or exhausted).  
- No extra regime service is required; ADX band is the proxy.

## 4. Time-to-close window

Defaults (aggressive preset): **min_hours_to_close=24**, **max_hours_to_close=168** (1 week).

- Enough time for the technical move to play out.  
- Not so long that noise dominates.  

To tune: run walk-forward over a grid of `(min_hours_to_close, max_hours_to_close)` and pick the pair that maximizes OOS Sharpe (or your metric) while keeping overfitting_score < 1.5.

## 5. Production defaults

Registration uses **aggressive preset** defaults (see `register_technical_execution_strategies.TECHNICAL_PATTERN_DEFAULT_CONFIG`):

- Cost-aware gating (`min_edge_after_cost_pct`, `max_spread_bps`)  
- Time-to-close 24–168h  
- Differentiated MACD/ADX params (10/22/7 MACD, min_adx 22, adx_max 42)  
- **OOS gate**: Only trade when walk-forward **overfitting_score < 1.5** and OOS Sharpe meets your bar. The aggressive preset (faster MACD, tighter ADX) increases signal frequency and **requires** out-of-sample validation; do not deploy without passing the OOS gate above.
