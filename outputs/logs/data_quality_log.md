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

### DQ-003 | Phase 1 | customer + channel_region_daily | DECISION
- What: Categorical normalisation of `region` and `gender` will be a **relabel**, not a dedupe. Mapping is `strip()` + `title()` against an explicit accepted-value file; no row is dropped or merged.
- Rows affected: `channel_region_daily.region` 99 of 30,660 (0.32%); `customer.region` 343 of 75,150 (0.46%); `customer.gender` 16 spellings of 75,150 rows.
- Why: The 24 customer region spellings and 18 channel-region spellings are case/whitespace variants of the same 6 regions. Normalising creates **0 key collisions** — max 1 row per (`performance_date`, `channel`, canonical region) across all 730 dates — so no dedupe is required.
- Impact: Phase 2 must assert a row-count delta of exactly 0 for region cleaning, and must validate against the **union** of both tables' accepted spellings (`customer.region` carries UPPERCASE variants that `channel_region_daily.region` never uses: 24 = 6x4 vs 18 = 6x3). Validation must raise on any unmapped value.
- Evidence: `outputs/audit/categorical_inventory.csv`, `outputs/audit/key_uniqueness.csv`, `visualizations/phase1_region_spelling_variants.png`

