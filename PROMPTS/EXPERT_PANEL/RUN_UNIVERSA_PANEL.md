# Run Universa Tail Risk Expert Panel — Master Instructions

Step-by-step instructions to run the Universa Tail Risk expert panel and produce the **Universa Tail Risk Expert Audit Report**. You can run this in Cursor or another LLM workflow (e.g. multi-turn or scripted).

**Panel:** Nassim Taleb, Mark Spitznagel, Investment Manager at Universa.  
**Goal:** Performance improvement and practical insights, not academic sophistication.

---

## Prerequisites

- Access to the repository and the following files.
- A way to save intermediate and final outputs (e.g. `PROMPTS/EXPERT_PANEL/artifacts/` or `docs/`).
- Master document: `PROMPTS/AGENTS/AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT.md` (contains all Phase 1–3 prompts and the audit report template).

---

## Input files (load these first)

Ensure the following are available to the reviewer (paths relative to repo root):

| Input | Path |
|-------|------|
| Strategy spec | `PROMPTS/AGENTS/AGENT_08_universa_tail_risk.md` |
| Handover / current behaviour | `PROMPTS/AGENTS/AGENT_08_UNIVERSA_TAIL_RISK_HANDOVER.md` |
| Data requirements | `docs/TAIL_RISK_AGENT_DATA_REQUIREMENTS.md` |
| Strategy implementation | `src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py` |

The **implementation summary** (short bullets) is in Section 1 of `AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT.md`; you can copy it or refer reviewers to that section.

---

## Step 1 — Load inputs

- Open or load the four input files above and the implementation summary from the master document.
- Confirm you have the full strategy spec, handover, data constraints, and implementation logic.

---

## Step 2 — Taleb independent review

- **Prompt**: Use **Phase 1 — Expert 1: Nassim Taleb** from `PROMPTS/AGENTS/AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT.md` (Section 2).
- **Input**: Strategy spec, handover, data requirements, implementation summary (or file paths).
- **Output**: Save the model’s response as **`review_taleb.md`** (e.g. under `PROMPTS/EXPERT_PANEL/artifacts/` or a folder of your choice).

---

## Step 3 — Spitznagel independent review

- **Prompt**: Use **Phase 1 — Expert 2: Mark Spitznagel** from `PROMPTS/AGENTS/AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT.md` (Section 2).
- **Input**: The same four inputs (strategy spec, handover, data requirements, implementation summary).
- **Output**: Save the model’s response as **`review_spitznagel.md`**.

---

## Step 4 — Universa IM independent review

- **Prompt**: Use **Phase 1 — Expert 3: Investment manager at Universa** from `PROMPTS/AGENTS/AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT.md` (Section 2).
- **Input**: The same four inputs.
- **Output**: Save the model’s response as **`review_universa_im.md`**.

---

## Step 5 — Joint synthesis

- **Prompt**: Use **Phase 2: Joint review** from `PROMPTS/AGENTS/AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT.md` (Section 3).
- **Input**: The three saved reviews (`review_taleb.md`, `review_spitznagel.md`, `review_universa_im.md`) plus the same strategy spec, handover, data requirements, and implementation summary.
- **Output**: Save the model’s response as **`synthesis_universa.md`**.

---

## Step 6 — Final audit report

- **Template**: Use **Phase 3: Audit report template** from `PROMPTS/AGENTS/AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT.md` (Section 4).
- **Input**: `synthesis_universa.md` and, if needed, the three review files for detail.
- **Task**: Fill in the audit report (Executive summary, Critical issues, Weaknesses, Areas for improvement, Prioritized recommendations, Out of scope).
- **Output**: Save the report as **`AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT_REPORT.md`** or **`docs/UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md`**.

**Report location** (choose one and stick to it):

- **Option A**: `docs/UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md` (alongside other project docs; recommended for versioning and discoverability).
- **Option B**: `PROMPTS/AGENTS/AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT_REPORT.md`.
- **Option C**: `PROMPTS/EXPERT_PANEL/artifacts/UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md`.

---

## Summary

| Step | Prompt source | Input | Output file |
|------|---------------|--------|-------------|
| 1 | — | Load four input paths + implementation summary | — |
| 2 | Phase 1 — Taleb (Section 2 of master doc) | Four inputs | `review_taleb.md` |
| 3 | Phase 1 — Spitznagel (Section 2 of master doc) | Four inputs | `review_spitznagel.md` |
| 4 | Phase 1 — Universa IM (Section 2 of master doc) | Four inputs | `review_universa_im.md` |
| 5 | Phase 2 — Joint review (Section 3 of master doc) | Three reviews + four inputs | `synthesis_universa.md` |
| 6 | Phase 3 — Audit report template (Section 4 of master doc) | `synthesis_universa.md` (+ reviews if needed) | `AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT_REPORT.md` or `docs/UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md` |

**Master document:** `PROMPTS/AGENTS/AGENT_08_UNIVERSA_EXPERT_PANEL_AUDIT.md`

---

## Optional: one-shot full panel

If you prefer a **single invocation** that runs all steps in sequence:

1. Instruct the model to perform steps 1–6 in order.
2. Provide the master document (or the Phase 1–3 prompt text) and the four input file paths (or their contents).
3. Ask for a single final output: the completed **Universa Tail Risk Expert Audit Report** (and optionally the three reviews and synthesis as intermediate outputs).

For long strategy files, running steps 2–4 separately and then 5–6 may be more reliable.
