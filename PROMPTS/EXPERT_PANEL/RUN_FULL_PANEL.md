# Run Full Expert Panel — Master Instructions

Step-by-step instructions to run the full expert panel and produce the **Technical Execution Expert Audit Report**. You can run this in Cursor or another LLM workflow (e.g. multi-turn or scripted).

---

## Prerequisites

- Access to the repository and the following files.
- A way to save intermediate and final outputs (e.g. `PROMPTS/EXPERT_PANEL/artifacts/` or `docs/`).

---

## Input files (load these first)

Ensure the following are available to the reviewer (paths relative to repo root):

| Input | Path |
|-------|------|
| Strategy implementation | `src/polytrader/signals/polymarket/strategies/technical_pattern_strategy.py` |
| Registration and defaults | `src/polytrader/signals/polymarket/strategies/register_technical_execution_strategies.py` |
| Agent brief | `PROMPTS/AGENTS/AGENT_10_technical_execution.md` |
| Calibration and OOS gate | `docs/TECHNICAL_EXECUTION_CALIBRATION.md` |
| Indicators used | `src/polytrader/signals/polymarket/indicators/technical.py` |

---

## Step 1 — Load strategy code and docs

- Open or load the five input files listed above.
- Confirm you have the full strategy logic, default/aggressive presets, calibration/OOS gate, and indicator implementations.

---

## Step 2 — Wilder independent review

- **Prompt**: Use the contents of `PROMPTS/EXPERT_PANEL/WILDER_REVIEW.md`.
- **Input**: The five input files (strategy, registration, agent brief, calibration doc, indicators).
- **Output**: Save the model’s response as **`review_wilder.md`** (e.g. under `PROMPTS/EXPERT_PANEL/artifacts/` or a folder of your choice).

---

## Step 3 — Appel independent review

- **Prompt**: Use the contents of `PROMPTS/EXPERT_PANEL/APPEL_REVIEW.md`.
- **Input**: The same five input files.
- **Output**: Save the model’s response as **`review_appel.md`**.

---

## Step 4 — Lane independent review

- **Prompt**: Use the contents of `PROMPTS/EXPERT_PANEL/LANE_REVIEW.md`.
- **Input**: The same five input files.
- **Output**: Save the model’s response as **`review_lane.md`**.

---

## Step 5 — Joint synthesis

- **Prompt**: Use the contents of `PROMPTS/EXPERT_PANEL/JOINT_SYNTHESIS.md`.
- **Input**: The three saved reviews: `review_wilder.md`, `review_appel.md`, `review_lane.md`.
- **Output**: Save the model’s response as **`synthesis.md`**.

---

## Step 6 — Final audit report

- **Template**: Use the structure in `PROMPTS/EXPERT_PANEL/AUDIT_REPORT_TEMPLATE.md`.
- **Input**: `synthesis.md` and, if needed, the three review files for detail.
- **Task**: Fill in the audit report (Executive summary, Issues, Weaknesses, Areas for improvement, Prioritised recommendations).
- **Output**: Save the report as **`TECHNICAL_EXECUTION_EXPERT_AUDIT_REPORT.md`**.

**Report location** (choose one and stick to it):

- **Option A**: `docs/TECHNICAL_EXECUTION_EXPERT_AUDIT_REPORT.md` (alongside other project docs; recommended for versioning and discoverability).
- **Option B**: `PROMPTS/EXPERT_PANEL/artifacts/TECHNICAL_EXECUTION_EXPERT_AUDIT_REPORT.md`.

The master prompt specifies **Option A** by default so the report lives with other project documentation.

---

## Summary

| Step | Prompt file | Input | Output file |
|------|-------------|--------|-------------|
| 1 | — | Load five input paths | — |
| 2 | `WILDER_REVIEW.md` | Five inputs | `review_wilder.md` |
| 3 | `APPEL_REVIEW.md` | Five inputs | `review_appel.md` |
| 4 | `LANE_REVIEW.md` | Five inputs | `review_lane.md` |
| 5 | `JOINT_SYNTHESIS.md` | `review_wilder.md`, `review_appel.md`, `review_lane.md` | `synthesis.md` |
| 6 | `AUDIT_REPORT_TEMPLATE.md` | `synthesis.md` (+ reviews if needed) | `TECHNICAL_EXECUTION_EXPERT_AUDIT_REPORT.md` → `docs/` (or `artifacts/`) |

---

## Optional: one-shot full panel

If you prefer a **single invocation** that runs all steps in sequence:

1. Instruct the model to perform steps 1–6 in order.
2. Provide all prompt contents (Wilder, Appel, Lane, Joint synthesis, Audit report template) and the five input file paths.
3. Ask for a single final output: the completed **TECHNICAL_EXECUTION_EXPERT_AUDIT_REPORT.md** (and optionally the three reviews and synthesis as intermediate outputs).

This is convenient but uses more context; for very long strategy files, running steps 2–4 separately and then 5–6 may be more reliable.
