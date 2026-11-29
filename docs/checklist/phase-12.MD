<!-- Verbatim copy of the "PHASE 12" section of PLAN.md (source: docs/plan/plan.MD).
     Do not edit wording. Tick items in PLAN.md, not here.
     Path mapping: docs/decisions/ADR-001-repository-layout.md -->

## PHASE 12: Final QA and sign-off

- [ ] **P12.01** **Fresh-environment reproduction:** new virtual env → install → run all → compare test-prediction file hash and key metrics with the delivered ones. Must match.
- [ ] **P12.02** **Business-rule compliance audit:** go through S1 to S20 one by one and write the evidence (file/line/test) for each in `outputs/logs/compliance_checklist.md`.
- [ ] **P12.03** **Test-set discipline audit:** confirm from the progress log that test labels were first used in P8.01.
- [ ] **P12.04** **Constraint audit (Phase 9):** re-verify total spend equality, ±30% band, 8% floor, paid-only, for all three scenarios.
- [ ] **P12.05** **Deliverables inventory** against brief §8 (6 items) with file paths.
- [ ] **P12.06** **Ethics and language audit:** sensitive features, subgroup discussion, synthetic-data statement, association/attribution/causal wording.
- [ ] **P12.07** **Final summary to the user** (plain language): what was done, headline results, the three recommendations, known limitations, assumptions made, and **open questions for the user**.

**GATE 12 = PROJECT COMPLETE.**
