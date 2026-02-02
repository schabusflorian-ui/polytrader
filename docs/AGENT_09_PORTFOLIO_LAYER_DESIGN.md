# Agent 09: Portfolio Layer Design

**Purpose:** Specify a layer that consumes per-market Agent 09 signals and applies **portfolio-level risk parity** (equal risk contribution) and optional correlation. Addresses the expert panel finding: "risk parity in name only" — strategies currently size each market in isolation.

**Status:** Design only. Implementation when backtest or trade planner supports post-signal aggregation.

---

## 1. Inputs

- **Signals:** List of `Signal` (or equivalent) from Agent 09 strategies for a set of markets at time `t`. Each has `market_id`, `outcome_id`, `direction`, `strength`, and optional `metadata` (e.g. `volatility`, `sharpe_ex_ante`).
- **Per-market volatility (ex-ante):** For each market with a signal, the volatility used to produce that signal (e.g. from `signal.metadata["volatility"]` or from the same OHLCV window). Required for risk contribution.
- **Optional — correlation matrix:** Rolling return correlation across markets, computed from OHLCV up to `t` (ex-ante). If absent, assume zero correlation for first version.

---

## 2. Outputs

- **Target weights (or size multipliers):** For each market with a signal, a non-negative weight (or multiplier applied to the strategy’s strength) such that:
  - Risk contribution is equalized (risk parity), or
  - Weights are proportional to inverse volatility (simplified risk parity when correlation = 0).
- **Concentration limit:** No single position exceeds X% of portfolio risk (e.g. 10%). Cap weights if needed.

---

## 3. Formula (equal risk contribution)

**Notation:**  
- \( w_i \) = weight for market \( i \)  
- \( \sigma_i \) = ex-ante vol for market \( i \)  
- \( \Sigma \) = covariance matrix (from rolling returns; if correlation not available, \( \Sigma \) is diagonal with \( \sigma_i^2 \)).

**Risk contribution of market \( i \):**  
\( RC_i = w_i \cdot (\Sigma w)_i / (w^\top \Sigma w) \).

**Risk parity:** Choose \( w \geq 0 \) such that \( RC_i \) are equal (or proportional to a target). For diagonal \( \Sigma \): \( w_i \propto 1/\sigma_i \), i.e. inverse-volatility weighting.

**Steps (diagonal case):**
1. For each market \( i \) with a signal, take \( \sigma_i \) from signal metadata or from same OHLCV window.
2. Set \( w_i \propto 1 / \sigma_i \) (normalize so \( \sum w_i = 1 \) or so that total risk is target).
3. Apply concentration cap: if \( w_i > \) max_weight, rescale so max weight is capped.
4. Output weights (or multipliers = weight / strength_i) for downstream execution.

**Steps (with correlation):**
1. Build \( \Sigma \) from rolling returns (ex-ante) across markets.
2. Solve for \( w \) such that \( RC_i \) are equal (e.g. iterative or optimizer).
3. Apply concentration cap.
4. Output weights.

---

## 4. Integration point

- **Where:** After signals are aggregated for a set of markets (e.g. after `analyze()` has been called for each market in the agent’s universe).
- **Who calls:** Trade planner, backtest runner, or a dedicated "Agent 09 portfolio allocator" that (a) collects signals + vols for the current cycle, (b) runs this layer, (c) passes target weights or adjusted sizes to execution.
- **Data flow:**  
  `Signals (per market)` → **Portfolio layer** (risk parity + optional correlation) → `Target weights / size multipliers` → Execution / backtest.

---

## 5. Correlation from OHLCV (ex-ante)

- **Source:** Rolling window of returns (e.g. last 20 bars) per market from OHLCV.
- **Compute:** Correlation matrix of these returns; then covariance = diag(vols) @ corr @ diag(vols).
- **Update:** Each bar or each signal cycle; no look-ahead.

---

## 6. Limits and bias safety

- All inputs (signals, vols, correlations) use only data available at or before time `t`.
- No resolution outcomes, no future volatility, no "markets that worked well" filters.
- Concentration cap is a fixed rule (e.g. max 10% risk per position); not tuned on future performance.

---

## 7. References

- [AGENT_09_EXPERT_PANEL_AUDIT.md](AGENT_09_EXPERT_PANEL_AUDIT.md) — Issue: no portfolio-level risk parity.
- [AGENT_09_IMPLEMENTATION_NOTES.md](AGENT_09_IMPLEMENTATION_NOTES.md) — Option A: portfolio as allocator on top of signals.
- [AGENT_09_DATA_REQUIREMENTS.md](AGENT_09_DATA_REQUIREMENTS.md) — Correlation can be computed from OHLCV in portfolio layer.
