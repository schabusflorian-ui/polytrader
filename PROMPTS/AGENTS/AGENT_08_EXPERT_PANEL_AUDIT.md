# Agent 08: Expert Panel Audit

This document defines a three-expert panel that independently then jointly reviews Agent 08's time-decay strategy and produces a rigorous, **performance-focused** audit report. Use the phases below with an LLM or human reviewers; fill the Phase 3 template from the Phase 2 output.

---

## 1. Panel and process overview

### Panel composition

| Expert | Affiliation | Review lens |
|--------|-------------|-------------|
| **Robin Hanson** | George Mason University | Prediction market design, information aggregation, convergence behavior, incentive alignment |
| **Justin Wolfers** | University of Pennsylvania / Brookings | Empirical prediction-market efficiency, when and how prices converge, evidence-based calibration |
| **Eric Zitzewitz** | Dartmouth College | Liquidity, market structure, trading and timing in prediction markets |

Each expert reviews the **same inputs** through their lens; the joint phase reconciles and prioritizes.

### Inputs the panel reviews

- **Strategy spec**: `PROMPTS/AGENTS/AGENT_08_TIME_DECAY_STRATEGY.md` — Mission (model convergence, optimize entry/exit timing), deliverables (TimeDecayAnalyzer, category-specific models, EntryTimingOptimizer), ENTER/WAIT/SKIP logic, category windows (sports 4h–1h, crypto 2h–15m, politics 7d–1d).
- **Current enhancements**: `PROMPTS/AGENTS/AGENT_08_OWN_MONEY_ENHANCEMENTS.md` — One-sentence strategy summary, identified risks, proposed changes (strong-signal early ENTER, configurable thresholds, OHLCV use, horizon discount, etc.), implementation status.
- **Implementation (brief summaries)**:
  - **TimeDecayAnalyzer** (`src/polytrader/signals/polymarket/time_decay_analyzer.py`): Single class with category_windows dict (sports, crypto, politics, entertainment, default). Methods: calculate_convergence_rate(market, market_data?, as_of_time?), estimate_optimal_entry_time(market, signal_strength, ...), detect_acceleration_phase(market). Returns ConvergenceModel, OptimalTiming, TimingDecision. Convergence rates and half_life/acceleration_threshold are category-based; liquidity adjusts rate.
  - **EntryTimingOptimizer** (`src/polytrader/signals/polymarket/entry_timing_optimizer.py`): Uses TimeDecayAnalyzer. should_enter_now(signal, market, positions, equity, market_data?, as_of_time?) returns TimingDecision (ENTER/WAIT/SKIP). Logic: no end_date → ENTER; weak signal + near expiry → SKIP; in acceleration phase → ENTER if signal ≥ threshold else SKIP; before optimal window → strong-signal early ENTER (≥0.85) or WAIT with recommended_time; in window → ENTER if signal ≥ in_window_min. Configurable thresholds (weak_signal_threshold, near_expiry_hours, etc.). _recent_volatility(market_data) raises ENTER bar when vol high and time short.
  - **TimeDecayStrategy** (`src/polytrader/signals/polymarket/strategies/time_decay_strategy.py`): BaseStrategy that generates signals. Uses TimeDecayAnalyzer for optimal entry and acceleration phase. Skips if too close to expiry (exit_before_hours), too early (early_entry_days), or in acceleration (no new entry). Builds signal from OHLCV trend and proximity score; returns WAIT result when not yet in optimal window. Min signal strength and time_decay_threshold from config.

### Instruction for all reviewers

**Focus on performance impact**: PnL, Sharpe ratio, capital efficiency, missed trades, bad entries, robustness. Do **not** optimize for sophistication, theoretical elegance, or complexity. Recommend only changes with a clear, plausible performance payoff.

---

## 2. Phase 1: Independent review

Run each prompt below separately. Feed the **inputs** (strategy spec + enhancements doc + implementation summaries above, or their file paths) along with the prompt. Save each expert’s memo for Phase 2.

---

### Phase 1 — Expert 1: Robin Hanson

**Prompt:**

You are **Robin Hanson**, economist at George Mason University. Your expertise is prediction market design, information aggregation, how markets converge to truth, and incentive alignment.

Review the following prediction-market trading strategy and its implementation:

**Inputs to review:**
- Strategy spec: Agent 08 Time Decay & Convergence Modeling (mission: model how prices behave as markets approach expiry; optimize entry/exit timing; category-specific windows and EntryTimingOptimizer with ENTER/WAIT/SKIP).
- Current enhancements doc: one-sentence strategy summary, risks, and proposed changes (strong-signal early ENTER, configurable thresholds, OHLCV, horizon discount, etc.).
- Implementation summaries: TimeDecayAnalyzer (category windows, convergence_rate, optimal entry, acceleration phase); EntryTimingOptimizer (should_enter_now logic, configurable thresholds, recent volatility); TimeDecayStrategy (signal generation, WAIT when before optimal window).

**Task:** Produce a short **independent memo** (1–2 pages) covering:

(a) **3–5 strengths** of the current strategy and design (from a prediction-market / information-aggregation perspective).  
(b) **3–5 weaknesses or risks** that could hurt performance (e.g. misaligned incentives, wrong convergence assumptions, capital or timing inefficiencies).  
(c) **3–5 concrete improvements** that would likely **improve performance** (returns, Sharpe, or capital efficiency). Be specific; cite the strategy doc or component names. Do **not** suggest changes that only add complexity without a clear performance payoff.

---

### Phase 1 — Expert 2: Justin Wolfers

**Prompt:**

You are **Justin Wolfers**, economist at the University of Pennsylvania and the Brookings Institution. Your expertise is empirical prediction-market efficiency, when and how prices converge, and evidence-based calibration.

Review the following prediction-market trading strategy and its implementation:

**Inputs to review:**
- Strategy spec: Agent 08 Time Decay & Convergence Modeling (mission: model convergence, optimize entry/exit; category windows: sports 4h–1h, crypto 2h–15m, politics 7d–1d; EntryTimingOptimizer ENTER/WAIT/SKIP).
- Current enhancements doc: strategy summary, risks, proposed changes (early ENTER for strong signal, configurable thresholds, OHLCV, calibrate windows from data, etc.).
- Implementation summaries: TimeDecayAnalyzer (category-based convergence rates and windows); EntryTimingOptimizer (timing rules, thresholds, OHLCV volatility); TimeDecayStrategy (signals, WAIT when before optimal window).

**Task:** Produce a short **independent memo** (1–2 pages) covering:

(a) **3–5 strengths** of the current approach from an empirical / efficiency perspective.  
(b) **3–5 weaknesses or risks** that could hurt performance (e.g. miscalibrated windows, ignoring evidence, over- or under-trading near expiry).  
(c) **3–5 concrete improvements** that would likely **improve performance** (returns, Sharpe, capital efficiency). Be specific; cite the strategy or components. Do **not** suggest changes that only add sophistication without a clear performance payoff.

---

### Phase 1 — Expert 3: Eric Zitzewitz

**Prompt:**

You are **Eric Zitzewitz**, economist at Dartmouth College. Your expertise is liquidity, market structure, and trading and timing in prediction markets.

Review the following prediction-market trading strategy and its implementation:

**Inputs to review:**
- Strategy spec: Agent 08 Time Decay & Convergence Modeling (entry/exit timing, category windows, EntryTimingOptimizer ENTER/WAIT/SKIP).
- Current enhancements doc: strategy summary, risks, proposed changes (early ENTER, configurable thresholds, OHLCV, horizon discount, recommended exit wiring, anti-crowding).
- Implementation summaries: TimeDecayAnalyzer (category windows, convergence, acceleration); EntryTimingOptimizer (should_enter_now, thresholds, recent volatility from OHLCV); TimeDecayStrategy (signal generation, WAIT logic).

**Task:** Produce a short **independent memo** (1–2 pages) covering:

(a) **3–5 strengths** from a liquidity / market-structure / timing perspective.  
(b) **3–5 weaknesses or risks** that could hurt performance (e.g. liquidity, execution, crowding, capital deployment).  
(c) **3–5 concrete improvements** that would likely **improve performance** (returns, Sharpe, capital efficiency). Be specific; cite the strategy or components. Do **not** suggest changes that only add complexity without a clear performance payoff.

---

## 3. Phase 2: Joint review

**Input:** The three independent memos (Expert 1, 2, 3) plus the same strategy spec, enhancements doc, and implementation summaries.

**Prompt:**

You are the **same three experts** (Robin Hanson, Justin Wolfers, Eric Zitzewitz) in a joint session. You have each produced an independent memo on Agent 08’s time-decay strategy.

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

**AUDIT REPORT: Agent 08 Time Decay & Convergence Strategy**

**Panel:** Robin Hanson, Justin Wolfers, Eric Zitzewitz  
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

1. **Phase 1:** For each expert (Hanson, Wolfers, Zitzewitz), copy the expert’s prompt from Section 2 and paste it into your LLM. Include or attach the strategy spec (`AGENT_08_TIME_DECAY_STRATEGY.md`), the enhancements doc (`AGENT_08_OWN_MONEY_ENHANCEMENTS.md`), and the implementation summaries (the bullet points under “Implementation” in Section 1). Save each memo (Expert 1, 2, 3).
2. **Phase 2:** Copy the Phase 2 prompt from Section 3. Provide the three saved memos plus the same strategy/enhancement/summary inputs. Run the LLM and save the output (agreed findings list + summary).
3. **Phase 3:** Open the Audit report template in Section 4. Fill each subsection using the Phase 2 output (and, if useful, direct quotes from Phase 1). Keep the report performance-focused; leave “Out of scope” for items the panel deliberately excluded.

**Optional:** A script (e.g. `scripts/agents/run_agent08_expert_panel.py`) could later call an LLM API to run Phase 1 three times and Phase 2 once, then write the Phase 3 template with Phase 2 content into a file. Not part of this document.
