# Universa Tail Risk — Implementation Plan (Prediction-Market Aligned)

**Goal:** Implement the expert panel’s audit suggestions so the Universa tail risk strategy is **aligned for prediction-market trading**: resolution-aware exits, tail-specific caps, volatility-regime option, edge filter, and process gates.

**Source:** [docs/UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md](UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md) (Taleb, Spitznagel, Universa IM panel).

---

## 1. Overview

| Phase | Focus | Outcome |
|-------|--------|----------|
| **Phase A** | Strategy code | Resolution-aware time exit; optional edge filter; documented/calibrated strength; vol-regime default or preset. |
| **Phase B** | Risk / agent layer | Tail-specific position/capital caps; sizing respects caps. |
| **Phase C** | Process and monitoring | Walk-forward/bias gate before deploy; concentration monitoring (category, horizon). |

**Constraints (do not break):** Ex-ante only; risk controls on every strategy; walk-forward overfitting_score < 1.5; bias_detection.is_valid(); ≥50 trades, ≥90 days.

---

## 2. Phase A — Strategy code

### A1. Wire time-based exit to resolution

- **What:** In `get_risk_controls_for_signal()`, set `time_based_exit_at` to **min(now + 60 days, resolution_date - 1 day)** using `market.end_date`.
- **Where:** [src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py](src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py) — `get_risk_controls_for_signal()`.
- **Details:** Parse `market.end_date` (support str and datetime); compute days until resolution; `exit_at = min(now + timedelta(days=60), end_date - timedelta(days=1))`; keep a floor (e.g. now + 1 day) to avoid past exit. Use existing `market.end_date` handling from `analyze()`.
- **Acceptance:** Unit test: time exit is before or at resolution when end_date is within 60 days; when end_date > 60 days, exit at now + 60 days.
- **Priority:** High.

### A2. Add optional ex-ante edge filter

- **What:** Reduce “fair lottery” tickets: e.g. require elevated realized vol (already available via VolatilityRegimeDetector), or require tail outcome price below a simple historical percentile if data allows (ex-ante only).
- **Where:** [src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py](src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py) — `analyze()`, before or after tail/optionality check.
- **Details:** Start with “elevated vol” only: e.g. when `require_high_vol_regime=True` or when volatility_percentile above a configurable threshold. Do not use resolution or future data. Optional later: historical price percentile per market/category if available ex-ante.
- **Acceptance:** Backtest with filter on vs off; document effect on trade count and Sharpe. No look-ahead.
- **Priority:** Medium (after A1 and A3).

### A3. Document or calibrate signal strength

- **What:** Tie strength to something interpretable (e.g. volatility regime percentile) or make it a configurable constant; avoid invisible ad hoc formula driving sizing.
- **Where:** [src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py](src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py) — strength calculation in `analyze()`.
- **Details:** Option (a) document current formula and rationale in code/doc; option (b) replace with strength = f(vol_regime_percentile, payoff_mult) with explicit bounds; option (c) make base strength and vol bump configurable (constructor or config). Ensure risk layer does not over-bet on strength.
- **Acceptance:** Formula documented or configurable; backtest with 1–2 alternative strengths to check sensitivity.
- **Priority:** Medium.

### A4. Volatility regime default or preset

- **What:** Backtest with `require_high_vol_regime=True`; if Sharpe/drawdown improve, set default to True or add a “conservative” preset in registration.
- **Where:** [src/polytrader/signals/polymarket/strategies/auto_register.py](src/polytrader/signals/polymarket/strategies/auto_register.py) — Agent 8 block `default_config`; optionally a named preset (e.g. `tail_risk_optionality_conservative`).
- **Details:** Run `run_universa_tail_risk_walk_forward.py` (or equivalent) with `require_high_vol_regime=True` vs False; compare overfitting_score, Sharpe, drawdown, trade count. If True is better, set `require_high_vol_regime: True` in default_config; else keep False but document and optionally add a second registered strategy with True for conservative use.
- **Acceptance:** Backtest comparison documented; default or preset updated if evidence supports it.
- **Priority:** High.

---

## 3. Phase B — Risk / agent layer

### B1. Tail-specific position/capital caps — **DONE**

- **What:** Cap total capital in tail_risk_optionality (e.g. 5–10% of equity) and/or max number of open tail positions. Ensure risk or execution layer enforces this.
- **Where:** [src/polytrader/risk/polymarket/kelly/config.py](src/polytrader/risk/polymarket/kelly/config.py) (`max_tail_capital_pct`, `max_tail_positions`, `max_tail_position_pct`), [src/polytrader/risk/polymarket/kelly/engine.py](src/polytrader/risk/polymarket/kelly/engine.py) (tail cap logic after tier cap, before min bet size).
- **Details:** Kelly engine applies caps when `signal.source` is `tail_risk_optionality` or `tail_risk_optionality_conservative`: total tail capital ≤ `max_tail_capital_pct` of equity, tail position count ≤ `max_tail_positions`, and per-position notional ≤ `max_tail_position_pct` of equity. Set to 0 to disable a cap.
- **Acceptance:** Cap enforced in sizing; documented in this plan and in config docstrings.
- **Priority:** High.

### B2. Sizing respects strength and caps — **DONE**

- **What:** Ensure sizing layer does not over-bet on arbitrary signal strength; use tail-specific sizing (e.g. small % per tail) and respect B1 caps.
- **Where:** Same as B1; strategy emits strength; Kelly engine applies B1 caps and `max_tail_position_pct` (default 2% of equity per tail bet).
- **Details:** Kelly engine caps tail strategies by total capital, position count, and per-position %; strength still drives base Kelly but is constrained by these caps.
- **Acceptance:** Sizing logic documented; caps and tail limits applied.
- **Priority:** High (with B1).

---

## 4. Phase C — Process and monitoring

### C1. Walk-forward and bias gate before deploy — **DONE**

- **What:** Enforce run of `run_universa_tail_risk_walk_forward.py` (overfitting_score < 1.5, bias_detection.is_valid()) before enabling paper or live for universa_tail_risk; add to checklist or CI.
- **Where:** [scripts/backtest/run_universa_tail_risk_walk_forward.py](scripts/backtest/run_universa_tail_risk_walk_forward.py); [docs/DEPLOYMENT_RUNBOOK.md](DEPLOYMENT_RUNBOOK.md) (Pre-Deployment → Strategy-specific gates).
- **Details:** Runbook now includes a checklist item: run the walk-forward script before enabling universa_tail_risk for paper/live; only proceed if exit code 0. See DEPLOYMENT_RUNBOOK.md. Optionally add a CI job or pre-deploy script: “Before enabling universa_tail_risk for paper/live, run `python3 scripts/backtest/run_universa_tail_risk_walk_forward.py`; only proceed if exit code 0.” Optionally add a CI job or pre-deploy script that runs this and fails if gate fails.
- **Acceptance:** Process documented; gate run before any “first use” of universa_tail_risk in paper/live.
- **Priority:** High.

### C2. Concentration monitoring (category, horizon) — **DONE**

- **What:** In live/paper, track concentration of tail positions by category and by time-to-resolution; add soft limits or alerts if one bucket dominates.
- **Where:** Monitoring dashboard, risk layer, or logging/alerting. May require aggregating positions by strategy name `tail_risk_optionality` and by market category and end_date.
- **Details:** Define “concentration” (e.g. % of tail capital in one category, or in one horizon bucket). Set soft limit (e.g. alert if > 40% in one category) and document; optionally block new tail signals in that bucket until rebalanced. Start with monitoring and alerts; add hard limits only if needed.
- **Acceptance:** Concentration visible in monitoring or logs; alerts or limits documented and (if implemented) tested.
- **Priority:** Medium (can follow Phase A/B).

---

## 5. Implementation order (suggested)

1. **A1** — Resolution-aware time exit (strategy; high impact, contained change).
2. **A4** — Backtest vol regime True vs False; update default or add preset.
3. **B1 / B2** — Identify sizing/cap point; implement and document tail caps.
4. **C1** — Document and enforce walk-forward/bias gate before deploy.
5. **A3** — Document or calibrate strength.
6. **A2** — Optional edge filter (e.g. elevated vol); backtest.
7. **C2** — Concentration monitoring and alerts.

---

## 6. Acceptance criteria for “Universa-aligned for prediction markets”

- **Strategy:** Time exit is resolution-aware (min(60d, days_to_resolution - 1)). Optionality rule and ex-ante filters unchanged. Risk controls intact. Vol regime default or preset set from backtest evidence. Strength documented or configurable.
- **Risk/agent:** Tail-specific position/capital caps enforced; sizing respects caps and does not over-bet on strength.
- **Process:** Walk-forward and bias check (overfitting_score < 1.5, bias valid) run and passed before paper/live. Concentration monitored (and optionally limited).
- **No regressions:** Existing unit tests and `run_universa_tail_risk_walk_forward.py` pass; no new look-ahead or resolution use in signals.

---

## 8. References

- Audit report: [docs/UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md](UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md)
- Panel synthesis: [PROMPTS/EXPERT_PANEL/artifacts/synthesis_universa.md](PROMPTS/EXPERT_PANEL/artifacts/synthesis_universa.md)
- Handover: [PROMPTS/AGENTS/AGENT_08_UNIVERSA_TAIL_RISK_HANDOVER.md](PROMPTS/AGENTS/AGENT_08_UNIVERSA_TAIL_RISK_HANDOVER.md)
- Data requirements: [docs/TAIL_RISK_AGENT_DATA_REQUIREMENTS.md](TAIL_RISK_AGENT_DATA_REQUIREMENTS.md)
