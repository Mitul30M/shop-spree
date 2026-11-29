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

### DQ-002 | Phase 0 | touchpoint | DISCREPANCY
- What: `event_timestamp` is not uniformly ISO-8601 UTC text. 335,571 rows end in `Z`, 29,961 end in `+05:30`, and 7,428 were Excel date cells with no offset.
- Rows affected: 37,389 of 372,960 (10.03%)
- Why: Source exports mix timezone conventions; the dictionary's "ISO 8601 UTC text" claim holds for only ~90% of rows.
- Impact: P1.05 must parse with `utc=True` and report the distribution; P2.06 must declare how naive values are interpreted. Interim parquet stores the 7,428 cells as naive ISO text without inventing an offset.
- Evidence: `outputs/audit/event_timestamp_formats.csv`, `outputs/audit/interim_serialisation.csv`

