# Progress log

Append-only record of checklist progress, blockers, backtracks and session handoffs.
Format: `AGENTS.md` §11 and `docs/decisions/ADR-002-working-conventions.md`.

Line format:

```
YYYY-MM-DD HH:MM | P2.03 | done | evidence: outputs/audit/row_reconciliation.csv | note
```

Special markers:

- `BACKTRACK` — an earlier phase was corrected and downstream artefacts re-ran.
- `BLOCKED` — an item cannot proceed; state the blocker and the next action.
- `TEST SET FIRST USED` — written once, in P8.01 only.

---

<!-- Entries start below. -->
