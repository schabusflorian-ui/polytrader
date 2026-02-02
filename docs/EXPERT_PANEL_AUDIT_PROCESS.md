# Expert Panel Audit Process

This document describes how to re-run the expert panel audit when strategies or the approach change. The panel produces a rigorous audit report focused on **performance improvement** (Sharpe, drawdown, alpha, win rate, profit factor).

## Panel

| Expert | Lens | Focus |
|--------|------|--------|
| **Eugene Fama** | Market efficiency, when prices are wrong, empirical rigor | Trading inefficiency vs noise; efficiency score testability; selection bias, survivorship, look-ahead. |
| **Andrei Shleifer** | Limits to arbitrage, behavioral, persistence of edge | Why edge survives; liquidity, horizon, risk limits; overestimating tradable edge. |
| **Ed Thorp** | Kelly, edge estimation, position sizing | Edge for binary payoffs; fractional Kelly, caps; signal strength to win probability/odds. |

## Scope (Artifacts to Review)

- **Competition and scoring:** `src/polytrader/agents/competition.py`, `PROMPTS/AGENTS/COMPETITION_FRAMEWORK.md`
- **Backtest and sizing:** `src/polytrader/backtest/engine.py`, `src/polytrader/risk/polymarket/kelly/engine.py`, `src/polytrader/risk/polymarket/enhanced_edge_calculator.py`
- **Representative strategies:** Agent 07 (Market Efficiency), Agent 08 (Time Decay / Tail Risk), Agent 09 (reference existing audit); prompts in `PROMPTS/AGENTS/`, strategy code in `src/polytrader/signals/polymarket/strategies/`
- **Strategy selection:** `src/polytrader/signals/polymarket/trade_planner.py`, `PROMPTS/AGENTS/QUICK_REFERENCE_TABLE.md`

Adjust scope if the audit is narrowed (e.g. one agent) or widened (e.g. all agents).

## Steps

### 1. Independent review (per expert)

For each expert (Fama, Shleifer, Thorp):

1. Read the in-scope artifacts.
2. Apply that expert’s lens (see table above).
3. Write a section that:
   - States the lens.
   - Lists concrete findings with file/design references (e.g. file path, parameter names).
   - Notes performance impact where possible.
   - Ends with a short summary (2–4 sentences).

Output: Three sections (1.1 Fama, 1.2 Shleifer, 1.3 Thorp) as in [EXPERT_PANEL_AUDIT_STRATEGIES_AND_APPROACH.md](EXPERT_PANEL_AUDIT_STRATEGIES_AND_APPROACH.md).

### 2. Joint synthesis

1. **Synthesis:** List points where all three agree (e.g. “efficiency score must be validated,” “circuit breaker should apply to sizing”).
2. **Tensions:** List 1–2 disagreements (e.g. Fama: strict validation first; Shleifer: heuristics OK if limits to arbitrage are modeled) and a one-sentence resolution.
3. **Priorities:** List 3–5 agreed priorities ordered by performance impact (high to lower).

Output: Part 2 of the audit document.

### 3. Audit report (Part 3)

1. **Executive summary:** 2–3 short paragraphs; main message and top 2–3 improvements.
2. **Issues table:** Rows (issue | location | performance impact); concrete, cite files/params.
3. **Weaknesses:** Bullet list of structural/design gaps (no portfolio layer, uncalibrated factors, etc.).
4. **Areas for improvement:** High / medium / lower impact; performance-focused only; exclude items with “no clear performance rationale.”
5. **References:** Links to all key files and PROMPTS/AGENTS docs used.

Output: Part 3 and References of the audit document.

## Deliverable

Single document: `docs/EXPERT_PANEL_AUDIT_STRATEGIES_AND_APPROACH.md` (or a renamed copy for a narrower scope, e.g. `docs/EXPERT_PANEL_AUDIT_AGENT07.md`). Structure:

- Header (scope, panel, goal, artifacts reviewed)
- Part 1 — Independent reviews (1.1 Fama, 1.2 Shleifer, 1.3 Thorp)
- Part 2 — Joint review (synthesis, tensions, priorities)
- Part 3 — Audit report (executive summary, issues, weaknesses, improvements, references)

## Checklist (for re-runs)

- [ ] Scope and artifact list updated if new strategies or code paths exist.
- [ ] Each expert section cites specific files and parameters.
- [ ] Part 3 issues and improvements are performance-focused (no “sophistication” for its own sake).
- [ ] References section links to every cited doc and key source file.
