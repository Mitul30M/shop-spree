# ADR-003 — Notebook convention (one executed notebook per phase)

- **Status:** Accepted
- **Date:** 2026-11-29
- **Related:** `AGENTS.md` §8, §10; `PLAN.md` P1.11, P2.12, P3.13, P4.11, P5.10, P6.11,
  P7.13, P8.09, P9.11, P12.05; `ADR-002` §2

## Context

`PLAN.md` names one notebook per phase using a numbered scheme
(`notebooks/01_data_audit.ipynb`, `02_…`). The user has directed that notebooks be named
`phase-{N}-{short-description}.ipynb` and that each notebook carry context before every code
block and interpretation after outputs that need it.

Two conventions therefore conflict: the plan's filenames, and the user's naming and style
rules. Per the source-of-truth hierarchy (`AGENTS.md` §2), the user's latest instruction wins,
and `PLAN.md` is not edited to match (it stays the canonical checklist wording).

A second tension is `AGENTS.md` §8 ("notebooks only call `src/`"). Phase 1 is inherently
exploratory, so some views are genuinely one-off and do not belong in a reusable module.

## Decision

### 1. Naming

- One notebook per phase: `notebooks/phase-{N}-{short-description}.ipynb`, lowercase
  kebab-case, phase number first.
- The plan's `notebooks/NN_*.ipynb` filenames are **superseded**. Where a plan item says
  "build `notebooks/01_data_audit.ipynb`", the artefact is
  `notebooks/phase-1-data-audit.ipynb`. The plan wording is left untouched.
- Phases 10–11 (recommendations, report, deck, model card) are document-production phases and
  get no notebook unless the work needs one.
- A notebook is **appended to** across the batches of its phase, not recreated. It must stay
  runnable end-to-end from a fresh kernel at every stop point.

### 2. Structure

```
# Phase N — <title>
Why the phase exists, the business question, checklist items covered.

## Setup
Imports, config, set_seed(42), display options. No analysis.

## P1.0x — <checklist item>
[markdown] The question, why it matters, the grain, and the trap being looked for.
[code]     Thin call into src/shopsphere/ (or focused EDA), writing its CSV to outputs/.
[output]
[markdown] "What this shows -> what it means for the business" (only where needed).
```

- **Context before code, meaning after output.** No code block without a preceding markdown
  cell that says what is being asked and why.
- Interpretation cells appear after outputs that require judgement, not after every cell.
- The grain of every input is stated in markdown before any join or aggregation (S1).
- Every table written to `outputs/` is named in the markdown so the number is traceable.
- Money columns and axes are labelled with their money type (S4).

### 3. Where logic lives

- Reusable profiling, cleaning, metric and modelling logic goes in `src/shopsphere/` with
  tests; the notebook calls it.
- Genuinely exploratory views (distributions, variant tables, outlier scans) may stay inline
  in the notebook. When an inline view is reused or becomes an assertion, it moves to `src/`.
- Phase 1 is expected to be the most inline-heavy phase; later phases should be thin.

### 4. Execution and evidence

- Notebooks are **committed with outputs executed**, because the brief requires reproducible
  notebooks and every reported number must trace to a saved artefact.
- Executed with the project virtualenv kernel:
  `uv run jupyter nbconvert --to notebook --execute --inplace <notebook>`.
- Figures are saved to `visualizations/` and displayed inline.
- A notebook that cannot execute top-to-bottom is not done.

## Consequences

- Deviates from the plan's notebook filenames; recorded here so the deviation is auditable
  rather than silent.
- Executed outputs make notebook diffs noisier; accepted in exchange for traceability.
- Inline EDA in Phase 1 is permitted by this ADR and does not breach `AGENTS.md` §8, provided
  anything reused is promoted to `src/shopsphere/`.
