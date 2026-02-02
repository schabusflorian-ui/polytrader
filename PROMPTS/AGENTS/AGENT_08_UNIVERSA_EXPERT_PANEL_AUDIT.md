# Agent 08: Universa Tail Risk — Expert Panel Audit

This document defines a three-expert panel that independently then jointly reviews the Universa Tail Risk strategy and approach and produces a rigorous, **performance-focused** audit report. Use the phases below with an LLM or human reviewers; fill the Phase 3 template from the Phase 2 output.

**Goal:** Performance improvement and practical insights, not academic sophistication.

---

## 1. Panel and process overview

### Panel composition

| Expert | Affiliation / lens | Review focus |
|--------|--------------------|--------------|
| **Nassim Taleb** | Anti-fragility, optionality, barbell, convexity | Payoff over probability; model risk; does the strategy actually capture optionality or just buy cheap lottery tickets? |
| **Mark Spitznagel** | Universa Investments (founder) | Tail hedging in practice; left-tail protection and right-tail exposure; cost of carry; sizing and implementation. |
| **Investment manager at Universa** | Day-to-day portfolio management | Sizing, rebalancing, risk limits; backtest vs live; operational feasibility; what would fail or underperform in production. |

Each expert reviews the **same inputs** through their lens; the joint phase reconciles and prioritizes.

### Inputs the panel reviews

- **Strategy spec**: `PROMPTS/AGENTS/AGENT_08_universa_tail_risk.md` — Mission (tail optionality, Spitznagel/Taleb philosophy), substrategies (Black Swan Capture, Anti-Fragility, Tail Hedging, Barbell, Volatility Exploitation), competition and bias rules, success criteria.
- **Handover / current behaviour**: `PROMPTS/AGENTS/AGENT_08_UNIVERSA_TAIL_RISK_HANDOVER.md` — What is implemented (one strategy: tail_risk_optionality), key files, current behaviour (ex-ante filters, signal rule, risk controls), constraints.
- **Data requirements**: `docs/TAIL_RISK_AGENT_DATA_REQUIREMENTS.md` — What is feasible ex-ante (tail = low price, optionality = 1/price, realized vol from OHLCV, liquidity/volume, time to resolution); what is not available (extreme-events DB, fear index, implied vol).
- **Implementation summary**:
  - **TailRiskOptionalityStrategy** (`src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py`): Ex-ante filters (min liquidity, min volume_24h, time-to-close window); tail = outcome with price ≤ tail_probability_threshold (default 0.10); optionality = payoff 1/price ≥ optionality_multiplier (default 10x); signal = BUY on that outcome; optional volatility regime (VolatilityRegimeDetector from OHLCV) to allow/scale tail bets; risk controls: stop −25%, take-profit +100%, time exit 60 days, no trailing.
  - **Registration**: `src/polytrader/signals/polymarket/strategies/auto_register.py` (Agent 8 block); agent name `universa_tail_risk` via `scripts/agents/register_universa_tail_risk.py`.
  - **Competition / validation**: Walk-forward and bias checks (overfitting_score < 1.5, ≥50 trades, ≥90 days); script `scripts/backtest/run_universa_tail_risk_walk_forward.py`.

### Instruction for all reviewers

**Focus on performance impact**: PnL, Sharpe, drawdowns, capital efficiency, robustness of tail payoff, cost of carry, sizing. Do **not** optimize for theoretical sophistication. Recommend only changes with a clear, plausible performance or robustness payoff.

---

## 2. Phase 1: Independent review

Run each prompt below separately. Feed the **inputs** (strategy spec, handover, data requirements, implementation summary above, or their file paths) along with the prompt. Save each expert’s memo for Phase 2.

---

### Phase 1 — Expert 1: Nassim Taleb

**Prompt:**

You are **Nassim Taleb**. Your expertise is anti-fragility, optionality, barbell strategies, convexity, and the distinction between payoff and probability. You are skeptical of model risk and of strategies that merely label themselves "optionality" without true convex payoff.

Review the following tail-risk / optionality strategy and its implementation:

**Inputs to review:**
- Strategy spec: Universa Tail Risk Agent (mission: tail optionality, Spitznagel/Taleb approach; substrategies: Black Swan, Anti-Fragility, Tail Hedging, Barbell, Volatility Exploitation; competition and bias rules).
- Handover: one strategy implemented (tail_risk_optionality); ex-ante filters (liquidity, volume, time-to-close); signal rule (outcome price ≤ 0.10, payoff 1/price ≥ 10x); risk controls (−25% stop, +100% take-profit, 60-day time exit).
- Data requirements: feasible ex-ante (tail = low price, optionality = 1/price, realized vol, liquidity/volume, time to resolution); not available (extreme-events DB, fear index, implied vol).
- Implementation: TailRiskOptionalityStrategy (filters, tail/optionality rule, optional vol regime, risk controls); registration; walk-forward and bias script.

**Task:** Produce a short **independent memo** (1–2 pages) covering:

(a) **3–5 strengths** of the current strategy from an optionality / anti-fragility / payoff perspective.  
(b) **3–5 weaknesses or risks** that could hurt performance (e.g. false optionality, model risk, wrong payoff structure, fragility to assumptions).  
(c) **3–5 concrete improvements** that would likely **improve performance or robustness** (returns, Sharpe, capital efficiency, true optionality). Be specific; cite the strategy doc or component names. Do **not** suggest changes that only add sophistication without a clear performance payoff.

---

### Phase 1 — Expert 2: Mark Spitznagel

**Prompt:**

You are **Mark Spitznagel**, founder of Universa Investments. Your expertise is tail hedging in practice: protecting against the left tail while maintaining exposure to the right tail, cost of carry, sizing, and implementation of tail hedges.

Review the following tail-risk strategy and its implementation:

**Inputs to review:**
- Strategy spec: Universa Tail Risk Agent (tail optionality, substrategies, competition rules).
- Handover: tail_risk_optionality (ex-ante filters, tail = price ≤ 0.10, optionality ≥ 10x, optional vol regime; risk controls: −25% stop, +100% take-profit, 60-day time exit).
- Data requirements: ex-ante feasible signals (low price, 1/price, realized vol, liquidity/volume, time to resolution); not available (extreme-events DB, fear index, implied vol).
- Implementation: TailRiskOptionalityStrategy; registration; walk-forward and bias script.

**Task:** Produce a short **independent memo** (1–2 pages) covering:

(a) **3–5 strengths** from a tail-hedging / left-tail protection / right-tail exposure perspective.  
(b) **3–5 weaknesses or risks** that could hurt performance (e.g. cost of carry, sizing, alignment with how Universa would run tail hedges, execution).  
(c) **3–5 concrete improvements** that would likely **improve performance** (returns, Sharpe, capital efficiency, robustness). Be specific; cite the strategy or components. Do **not** suggest changes that only add complexity without a clear performance payoff.

---

### Phase 1 — Expert 3: Investment manager at Universa

**Prompt:**

You are an **investment manager at Universa Investments**. Your expertise is day-to-day portfolio management: sizing, rebalancing, risk limits, and the gap between backtest and live. You care about what works in production and what would fail or underperform.

Review the following tail-risk strategy and its implementation:

**Inputs to review:**
- Strategy spec: Universa Tail Risk Agent (tail optionality, substrategies, competition rules).
- Handover: tail_risk_optionality (ex-ante filters, signal rule, risk controls).
- Data requirements: what is feasible ex-ante; what is not available.
- Implementation: TailRiskOptionalityStrategy; registration; walk-forward and bias script.

**Task:** Produce a short **independent memo** (1–2 pages) covering:

(a) **3–5 strengths** from a portfolio-management / operational perspective.  
(b) **3–5 weaknesses or risks** that could hurt performance in practice (e.g. sizing, rebalancing, risk limits, backtest vs live, execution, diversification across tail bets).  
(c) **3–5 concrete improvements** that would likely **improve performance or operational robustness**. Be specific; cite the strategy or components. Do **not** suggest changes that only add sophistication without a clear performance payoff.

---

## 3. Phase 2: Joint review

**Input:** The three independent memos (Expert 1: Taleb, Expert 2: Spitznagel, Expert 3: Universa IM) plus the same strategy spec, handover, data requirements, and implementation summary.

**Prompt:**

You are the **same three experts** (Nassim Taleb, Mark Spitznagel, and an investment manager at Universa) in a joint session. You have each produced an independent memo on the Universa Tail Risk strategy.

**Task:**

(a) **Agreement:** Where do you agree on strengths, weaknesses, or improvements? Summarize.  
(b) **Disagreement:** Where do you disagree? What is the resolution or majority view?  
(c) **Agreed findings:** Produce a single **prioritized list of findings** (issues, weaknesses, improvement areas) that the panel agrees would **materially affect performance**. Exclude suggestions that only add sophistication or theoretical appeal.  
(d) **Summary:** Write 1–2 paragraphs summarizing the panel’s view and the top performance-related priorities.

**Output:** Agreed findings list (prioritized) + 1–2 paragraph summary.

---

## 4. Phase 3: Audit report template

Fill this template from the Phase 2 output (and optionally Phase 1 memos). **Focus on performance improvement** (returns, Sharpe, capital efficiency, robustness). Do not add recommendations that only increase sophistication or theoretical appeal.

---

**AUDIT REPORT: Universa Tail Risk Strategy (Agent 08)**

**Panel:** Nassim Taleb, Mark Spitznagel, Investment Manager at Universa  
**Process:** Independent review (Phase 1) → Joint synthesis (Phase 2) → This report (Phase 3).  
**Scope:** Performance-focused; no sophistication-only recommendations.

---

### Executive summary

(2–3 sentences: what the panel concluded and the top 1–2 performance priorities.)

---

### Critical issues

(List: description | impact on performance | component)

| # | Description | Impact on performance | Component |
|---|-------------|------------------------|-----------|
| 1 | | | |
| 2 | | | |
| … | | | |

---

### Weaknesses

(List: description | risk | component)

| # | Description | Risk | Component |
|---|-------------|------|-----------|
| 1 | | | |
| 2 | | | |
| … | | | |

---

### Areas for improvement

(List: improvement | expected performance benefit | priority H/M/L)

| # | Improvement | Expected benefit | Priority |
|----|-------------|------------------|----------|
| 1 | | | |
| 2 | | | |
| … | | | |

---

### Prioritized recommendations

(Ordered list of top 5–10 actions; each one line + short rationale.)

1. **Action:** … **Rationale:** …
2. **Action:** … **Rationale:** …
…

---

### Out of scope

(What the panel explicitly did not recommend; e.g. complexity for its own sake, theoretical embellishments with no clear performance payoff.)

---

## 5. How to run the process

1. **Phase 1:** For each expert (Taleb, Spitznagel, Universa IM), copy that expert’s prompt from Section 2 and paste it into your LLM. Include or attach the strategy spec (`AGENT_08_universa_tail_risk.md`), the handover (`AGENT_08_UNIVERSA_TAIL_RISK_HANDOVER.md`), the data requirements doc (`docs/TAIL_RISK_AGENT_DATA_REQUIREMENTS.md`), and the implementation summary (the bullet points under “Implementation summary” in Section 1). Save each memo (e.g. `review_taleb.md`, `review_spitznagel.md`, `review_universa_im.md`).
2. **Phase 2:** Copy the Phase 2 prompt from Section 3. Provide the three saved memos plus the same strategy/handover/data/implementation inputs. Run the LLM and save the output (agreed findings list + summary; e.g. `synthesis_universa.md`).
3. **Phase 3:** Open the Audit report template in Section 4. Fill each subsection using the Phase 2 output (and, if useful, direct quotes from Phase 1). Keep the report performance-focused; leave “Out of scope” for items the panel deliberately excluded. Save the report (e.g. `AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT_REPORT.md` in PROMPTS/AGENTS/ or `docs/UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md`).

**Optional:** See `PROMPTS/EXPERT_PANEL/RUN_UNIVERSA_PANEL.md` for step-by-step run instructions. A script could later call an LLM API to run Phase 1 three times and Phase 2 once, then populate the Phase 3 template; not part of this document.
