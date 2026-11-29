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

2026-11-29 12:50 | P0.01 | done | evidence: data/cols/*.md, Shopsphere_Marketing_Optimization_Case_Study.docx | read in full; no duplicate copies (DQ-001)
2026-11-29 12:50 | P0.02 | done | evidence: repo tree (config/, src/shopsphere/, tests/, outputs/, docs/reports/) | adapted layout per ADR-001; no empty folders
2026-11-29 12:50 | P0.03 | done | evidence: outputs/audit/raw_file_manifest.csv | 4 xlsx files, SHA-256 recorded and re-verified; shapes match brief
2026-11-29 12:50 | P0.04 | done | evidence: requirements.txt, pyproject.toml, uv.lock, README.md | Python 3.14.6; lightgbm 4.7.0, shap 0.54.1, cvxpy 1.9.4 all install
2026-11-29 12:50 | P0.05 | done | evidence: config/settings.yaml | seed 42, splits, IST placeholder, paid/non-paid channels, band/floor/window, paths
