# Expert Panel Audit – Technical Execution Strategy

A panel of three domain experts independently and jointly reviews the Technical Execution strategy and produces a rigorous audit report focused on **performance improvement and practical insights**, not academic sophistication.

## Panel Roster

### 1. J. Welles Wilder Jr.

- **Relevance:** Creator of ADX (Average Directional Index), ATR (Average True Range), RSI (Relative Strength Index), and +DI/-DI (Directional Movement). Author of *New Concepts in Technical Trading Systems* (1978).
- **Lens:** Trend strength and regime (ADX band), volatility sizing (ATR), directional alignment (+DI/-DI). Reviews whether the system uses his concepts correctly for trend identification and volatility filtering.

### 2. Gerald Appel

- **Relevance:** Creator of MACD (Moving Average Convergence Divergence). Author of *The New Science of Technical Analysis* (1985) and later works on MACD, histogram, and crossovers.
- **Lens:** MACD parameters (fast/slow/signal periods), histogram crossover logic, strength scaling, and use of MACD as the primary signal with confirmations.

### 3. George Lane

- **Relevance:** Developer of the Stochastic oscillator (%K and %D). Emphasised that price closes tend to cluster near the high in uptrends and near the low in downtrends.
- **Lens:** Stochastic (%K/%D), oversold/overbought thresholds, and confirmation (e.g. oversold bounce for LONG, overbought drop for SHORT).

## Workflow

1. **Independent review** – Each expert reviews the strategy and approach from their lens. Output: a structured review (strengths, issues, weaknesses, 3–5 concrete improvements).
2. **Joint synthesis** – The panel reconciles views, highlights agreement and disagreement, and produces a single prioritised list of issues and improvements.
3. **Audit report** – A single document with Issues, Weaknesses, Areas for Improvement, and Prioritised Recommendations (actionable, performance-oriented).

## Inputs to Provide When Running Prompts

When running the expert review prompts (or the full panel), ensure the reviewer has access to:

| Input | Path |
|-------|------|
| Strategy implementation | `src/polytrader/signals/polymarket/strategies/technical_pattern_strategy.py` |
| Registration and defaults | `src/polytrader/signals/polymarket/strategies/register_technical_execution_strategies.py` |
| Agent brief | `PROMPTS/AGENTS/AGENT_10_technical_execution.md` |
| Calibration and OOS gate | `docs/TECHNICAL_EXECUTION_CALIBRATION.md` |
| Indicators used | `src/polytrader/signals/polymarket/indicators/technical.py` |

## Prompts in This Folder

| File | Purpose |
|------|--------|
| `WILDER_REVIEW.md` | Wilder independent review prompt |
| `APPEL_REVIEW.md` | Appel independent review prompt |
| `LANE_REVIEW.md` | Lane independent review prompt |
| `JOINT_SYNTHESIS.md` | Joint synthesis prompt (input: three reviews) |
| `AUDIT_REPORT_TEMPLATE.md` | Audit report section structure |
| `RUN_FULL_PANEL.md` | Master instructions to run full panel and produce report |

## Generated Artifact

The final audit report should be saved as:

- `docs/TECHNICAL_EXECUTION_EXPERT_AUDIT_REPORT.md`

(or `PROMPTS/EXPERT_PANEL/artifacts/TECHNICAL_EXECUTION_EXPERT_AUDIT_REPORT.md` if you prefer to keep it under this folder).

---

## Other panels

| Panel | Master document | Run instructions | Output |
|-------|-----------------|------------------|--------|
| **Universa Tail Risk** (Taleb, Spitznagel, Universa IM) | `PROMPTS/AGENTS/AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT.md` | `RUN_UNIVERSA_PANEL.md` | `docs/UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md` or `AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT_REPORT.md` |
