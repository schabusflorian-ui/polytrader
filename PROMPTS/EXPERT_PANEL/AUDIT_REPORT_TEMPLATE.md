# Technical Execution Expert Audit Report — Template

Use this structure when writing the final audit report. Fill each section from the joint synthesis and the three expert reviews. The report should be **performance-oriented and actionable**; no academic filler.

---

## 1. Executive summary

(One short paragraph.)

- **Overall health**: Brief assessment of the Technical Execution strategy (e.g. sound / needs work / material gaps).
- **Top 2–3 risks**: Main concerns that could hurt performance or reliability.
- **Top 2–3 opportunities**: Highest-impact improvements or fixes.

---

## 2. Issues

(List each issue with severity and a one-sentence fix.)

| Severity | Issue | Location / parameter | One-sentence fix |
|----------|--------|----------------------|-------------------|
| Critical / High / Medium | (Description) | (File, function, or parameter) | (Action to resolve) |

- **Critical**: Must fix before relying on the strategy.
- **High**: Should fix soon; materially affects performance or robustness.
- **Medium**: Worth fixing; improves performance or maintainability.

---

## 3. Weaknesses

(Design or robustness gaps that could hurt performance or reliability.)

- (Bullet list: describe each weakness and, if relevant, how it could manifest in live or backtest.)

---

## 4. Areas for improvement

(Prioritised; each actionable with expected impact.)

| Priority | Area | Action | Expected impact (performance / robustness / execution) |
|----------|------|--------|--------------------------------------------------------|
| 1, 2, … | (Short name) | (What to do) | (e.g. fewer false signals, better sizing, clearer regime filter) |

---

## 5. Prioritised recommendations

(Numbered list, ordered by impact and feasibility. No academic filler; each item should be something the team can implement.)

1. (Recommendation one.)
2. (Recommendation two.)
3. (… continue as needed.)

---

## Document metadata (optional)

- **Strategy**: Technical Execution (technical pattern strategy).
- **Panel**: Wilder, Appel, Lane (independent review + joint synthesis).
- **Date**: (Fill when report is generated.)
- **Sources**: `review_wilder.md`, `review_appel.md`, `review_lane.md`, `synthesis.md`.
