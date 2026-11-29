# Data-quality log

Append-only record of every material correction, exclusion, assumption, decision and
discrepancy. Format and rules: `AGENTS.md` §11 and `docs/decisions/ADR-002-working-conventions.md`.

- IDs are sequential (`DQ-001`, `DQ-002`, …) and never reused.
- Never rewrite an old entry; add a new one that references it.
- Every entry must name the rows affected and the evidence file.

---

### DQ-001 | Phase 0 | docs | ASSUMPTION
- What: Did not duplicate the case brief or the four data dictionaries into `docs/`.
- Rows affected: 0 (documentation only)
- Why: `ADR-001` keeps the brief at the repo root and the dictionaries in `data/cols/`; a second copy would drift from the original.
- Impact: P0.01's intent (one canonical reference) is met; every path is recorded in the ADR.
- Evidence: `docs/decisions/ADR-001-repository-layout.md`

