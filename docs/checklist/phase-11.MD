<!-- Verbatim copy of the "PHASE 11" section of PLAN.md (source: docs/plan/plan.MD).
     Do not edit wording. Tick items in PLAN.md, not here.
     Path mapping: docs/decisions/ADR-001-repository-layout.md -->

## PHASE 11: Deliverables packaging

**Goal:** everything required by the brief (§8), in final form.

- [ ] **P11.01** **Notebooks/scripts:** run top-to-bottom from a fresh kernel; numbered `00` to `10`; `Makefile` or `run_all.sh`; `README.md` with run order, environment, seed, expected runtime, and where outputs land.
- [ ] **P11.02** **Analysis report (≤ 15 pages main body):** outline: executive summary; data & quality (A); funnel/cohort/segments (B); attribution & reconciliation (C); experiments (D); conversion model (E); budget (F); recommendations (G); limitations & ethics. Appendix: data dictionary (cleaned), full DQ log, extra tables, references. Every chart: title, units (INR), labelled money type. Verify page count by exporting to PDF.
- [ ] **P11.03** **Executive deck (6 to 8 slides):** suggested storyline: (1) decision and answer; (2) why platform numbers can't be trusted as-is; (3) attribution view; (4) personalisation: real effect; (5) early-journey model and how to use it; (6) budget recommendation and scenarios; (7) the three actions (owner, guardrail, success metric); (8) risks and next steps. One message per slide. Verify slide count.
- [ ] **P11.04** **Predictions table + threshold** final (from P8.06) with a short schema description.
- [ ] **P11.05** **Model card (1 page)** final; verify it fits one page.
- [ ] **P11.06** **Data-quality log** final: every correction, exclusion and assumption has an ID, table, rows affected, rationale, impact.
- [ ] **P11.07** **Environment file** (`requirements.txt`, pinned) final.
- [ ] **P11.08** **Numbers ledger check:** every number in the report and deck exists in `numbers_ledger.csv` with its source file. Fix any mismatch.
- [ ] **P11.09** `tests/test_gate_p11.py` (deliverables exist; page/slide counts within limits; ledger complete).

**GATE 11:** all six deliverables exist and meet size limits.
