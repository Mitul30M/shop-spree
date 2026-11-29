# ShopSphere India — Marketing Attribution, Experimentation & Budget Optimisation

Reproducible measurement framework for a fictional Indian marketplace. The business
question: **how should ShopSphere split a fixed next-quarter paid budget across channels
and regions without damaging contribution margin, customer experience or measurement
credibility?**

All data is synthetic. All money is in **INR** and must be labelled by type
(`gross_revenue_inr`, `net_order_value_inr`, `return_adj_revenue_inr`,
`contribution_margin_inr`).

## Environment

| Item | Value |
|---|---|
| Python | **3.14.6** (Homebrew `python@3.14`, pinned in `.python-version`) |
| Package manager | **uv** (`pyproject.toml` + `uv.lock`) |
| Locked export | `requirements.txt` (`uv export --no-hashes --format requirements-txt`) |

```bash
uv sync                 # create/refresh .venv from uv.lock
uv run python ...       # run anything inside the locked environment
uv run pytest           # tests
```

## Repository map

The plan's target layout is mapped onto this workspace in
[`docs/decisions/ADR-001-repository-layout.md`](docs/decisions/ADR-001-repository-layout.md).
Short version: `data/cleaned/` is the clean model, `visualizations/` holds figures,
`docs/reports/` holds the report and deck.

```
data/raw/        immutable originals (not committed; see the SHA-256 manifest)
data/interim/    raw → parquet, no cleaning
data/cleaned/    analysis-ready relational model
data/cols/       column dictionaries (claims to verify in Phase 1)
docs/plan/       plan.MD (canonical checklist), project.MD (brief summary)
docs/checklist/  phase-0.MD … phase-12.MD (verbatim references)
docs/decisions/  ADRs
docs/reports/    report, deck, model card
src/shopsphere/  reusable logic
outputs/         audit, tables, models, predictions, logs
```

Raw-file integrity: `outputs/audit/raw_file_manifest.csv` records size, SHA-256, format
and shape for each original. Verify with `uv run python scripts/build_raw_manifest.py --check`.

## Run order

To be completed at P0.09 / P11.01. Planned sequence:

| Step | Notebook / script | Output |
|---|---|---|
| 00 | `notebooks/00_setup.ipynb` | environment + manifest check |
| 01 | `notebooks/01_data_audit.ipynb` | audit report |
| … | … | … |
| 10 | `notebooks/10_final_qa.ipynb` | sign-off |

## Working rules

Read [`AGENTS.md`](AGENTS.md) and [`PLAN.md`](PLAN.md) before any work. Every change is
logged in `outputs/logs/` and every reported number is traceable through
`outputs/logs/numbers_ledger.csv`.
