# Agent 09: Improvement Plan (Post–Expert Panel Audit)

**Source:** [AGENT_09_EXPERT_PANEL_AUDIT.md](AGENT_09_EXPERT_PANEL_AUDIT.md).  
**Goal:** Address issues, weaknesses, and improvement areas for **performance** (not sophistication).

---

## Summary

| Priority | Item | Status | Owner / Action |
|----------|------|--------|----------------|
| High 1 | Portfolio layer (risk parity across positions, correlation) | Designed | See [AGENT_09_PORTFOLIO_LAYER_DESIGN.md](AGENT_09_PORTFOLIO_LAYER_DESIGN.md); implement when backtest/trade planner supports post-signal aggregation. |
| High 2 | Validate edge proxy and caps (walk-forward, tune max_strength, kelly_fraction, high-edge uncap) | Documented | Run walk-forward; tune via [scripts/agents/tune_agent09_params.py](scripts/agents/tune_agent09_params.py) or backtest CLI with overrides. |
| High 3 | Regime robustness (backtest regime logic; consider scale vs skip in range) | Documented + option exists | Regime strategy supports `skip_range_regime=False` (scale in range); validate with backtest across regimes. |
| Medium 4 | Volatility-adjusted risk controls | Implemented | Optional `use_vol_scaled_stop` in systematic_risk_parity (and optionally others); uses signal metadata `volatility` when set. |
| Medium 5 | Entry bar tuning (min_abs_return_for_signal, min_sharpe_for_signal) | Documented | Tune via config/backtest; see "Tuning guidance" below. |
| Medium 6 | Correlation from OHLCV in portfolio layer | Designed | Part of portfolio layer design; implement with layer. |
| Low 7 | Liquidity filter | Deferred | Implement when market_data or context exposes liquidity (ex-ante only). |
| Low 8 | Time-to-resolution filter | Deferred | Implement when ex-ante time-to-resolution is available. |

---

## Implementation Steps (Completed / In Progress)

### Step 1: Portfolio layer design (done)

- **Deliverable:** [AGENT_09_PORTFOLIO_LAYER_DESIGN.md](AGENT_09_PORTFOLIO_LAYER_DESIGN.md).
- **Content:** Inputs (signals + per-market vol), output (target weights), formula (equal risk contribution; optional correlation), integration point (after signal aggregation).

### Step 2: Volatility-scaled stop (done)

- **Where:** `systematic_risk_parity_strategy.py` (optionally extend to regime_adaptive and thorp).
- **What:** Optional `use_vol_scaled_stop`, `vol_stop_multiplier`, `vol_stop_floor_pct`. When enabled and `signal.metadata` contains `"volatility"`, stop-loss trigger = max(floor, min(fixed_stop, -mult * vol)). Ex-ante vol from same bar that produced the signal.
- **Rationale:** High-vol markets get wider stops; low-vol keep tighter. Improves PnL profile without look-ahead.

### Step 3: Regime scale-vs-skip and tuning guidance (done)

- **Regime:** `regime_adaptive_systematic_strategy` already supports `skip_range_regime=False` (then strength is scaled by `range_regime_scale` in range). Document in implementation notes; validate with backtest (trend vs range periods).
- **Tuning:** Document suggested ranges for `min_abs_return_for_signal`, `min_sharpe_for_signal`, `max_strength`, `kelly_fraction`, `max_edge_for_cap` in [AGENT_09_IMPLEMENTATION_NOTES.md](AGENT_09_IMPLEMENTATION_NOTES.md) and/or in registration defaults comments.

### Step 4: Param tuning script / doc (done)

- **Deliverable:** Script or doc that (a) runs backtest with Agent 09 strategies and (b) accepts param overrides (e.g. min_abs_return_for_signal, stop_loss_pct) for tuning. See [scripts/agents/tune_agent09_params.py](scripts/agents/tune_agent09_params.py) (stub or full script) and/or "Tuning guidance" in implementation notes.

---

## Tuning Guidance (from audit)

- **min_abs_return_for_signal:** Default 1.5%. Raise to reduce trades and improve quality; lower to capture more signals. Validate with walk-forward.
- **min_sharpe_for_signal:** Default 0 (off). Set to e.g. 0.2–0.3 to require minimum ex-ante Sharpe; reduces noise, may reduce opportunity.
- **max_strength / max_strength_high_edge:** Tune with backtest; high-edge uncap (0.95 / 0.6) should be validated so it doesn’t overbet when edge proxy is noisy.
- **kelly_fraction (Thorp):** Default 0.25. Conservative; increase only with evidence from walk-forward.
- **Regime skip_range_regime:** True = no signal in range (fewer whipsaws). False = scale by range_regime_scale (more signals, more risk in range). Backtest both.

---

## References

- [AGENT_09_EXPERT_PANEL_AUDIT.md](AGENT_09_EXPERT_PANEL_AUDIT.md) — Full audit.
- [AGENT_09_PORTFOLIO_LAYER_DESIGN.md](AGENT_09_PORTFOLIO_LAYER_DESIGN.md) — Portfolio layer spec.
- [AGENT_09_IMPLEMENTATION_NOTES.md](AGENT_09_IMPLEMENTATION_NOTES.md) — Strategies, registration, limits.
