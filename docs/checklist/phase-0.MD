<!-- Verbatim copy of the "PHASE 0" section of PLAN.md (source: docs/plan/plan.MD).
     Do not edit wording. Tick items in PLAN.md, not here.
     Path mapping: docs/decisions/ADR-001-repository-layout.md -->

## PHASE 0: Setup and project contract

**Goal:** a reproducible workspace and raw data in a fast format, with nothing cleaned yet.

- [ ] **P0.01** Read in full: `AGENTS.md`, this `PLAN.md`, the case brief and the four data dictionaries. Copy the brief and dictionaries into `docs/`.
- [ ] **P0.02** Create the folder layout in §2 (empty folders get a `.gitkeep`).
- [ ] **P0.03** Detect raw file format (`.csv` or `.xlsx` with sheet `in`). Place originals in `data/raw/` and **never modify them**. Write `outputs/audit/raw_file_manifest.csv` (file name, size, SHA-256, detected format).
- [ ] **P0.04** Create `requirements.txt` (pinned versions): pandas, numpy, pyarrow, openpyxl, scipy, statsmodels, scikit-learn, lightgbm (or xgboost), shap, matplotlib, seaborn, cvxpy (optional), pyyaml, pytest, python-docx, python-pptx. Create a virtual environment, install, record Python version in `README.md`.
- [ ] **P0.05** Create `config/settings.yaml` with: `seed: 42`; split dates (train 2024-07-01 to 2025-12-31, val 2026-01-01 to 2026-03-31, test 2026-04-01 to 2026-06-30); business timezone placeholder (`Asia/Kolkata`, confirmed in P2.06); paid channels `[Paid Search, Paid Social, Display, Email, Affiliate]`; non-paid channels `[Organic, Direct]`; constraint parameters (`band: 0.30`, `floor: 0.08`, `window_days: 90`); metric conventions.
- [ ] **P0.06** Write `src/shopsphere/logging_utils.py` with helpers to (a) append a structured entry to the data-quality log, (b) append a progress-log line, (c) record before/after row counts for any transformation, (d) a `set_seed()` function that seeds Python, NumPy and the ML library.
- [ ] **P0.07** Write `src/shopsphere/io.py` to load each raw file once and save `data/interim/raw_<table>.parquet` with **no cleaning** (keep text columns as text).
- [ ] **P0.08** Run it. Assert shapes exactly: customer 75,150×25; touchpoint 372,960×27; campaign 17,205×23; channel-region 30,660×23. Any mismatch → log and stop.
- [ ] **P0.09** Initialise `outputs/logs/data_quality_log.md` (entry format in `AGENTS.md` §11), `progress_log.md`, `numbers_ledger.csv`, and a `README.md` run-order stub.
- [ ] **P0.10** Write `tests/test_gate_p0.py` (shapes, config keys, seed, manifest exists) and make it pass.

**GATE 0:** all items `[x]`; `pytest tests/test_gate_p0.py` passes; raw hashes recorded.
