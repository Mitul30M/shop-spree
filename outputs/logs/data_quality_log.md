# Data-quality log

Append-only record of every material correction, exclusion, assumption, decision and
discrepancy. Format and rules: `AGENTS.md` §11 and `docs/decisions/ADR-002-working-conventions.md`.

- IDs are sequential (`DQ-001`, `DQ-002`, …) and never reused.
- Never rewrite an old entry; add a new one that references it.
- Every entry must name the rows affected and the evidence file.

---

<!-- Entries start below. First entry will be created in Phase 1/2. -->
