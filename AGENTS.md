# AGENTS.md: Working agreement for the ShopSphere project

This file tells any coding agent **how to work** on this repo. `PLAN.md` tells you **what to do and in what order**.
Read this file fully at the start of every session, then open `PLAN.md`.

---

## 1. Project in one paragraph

ShopSphere India is a **fictional** (synthetic data) multi-category Indian marketplace. It spends on Paid Search, Paid Social, Display, Email and Affiliate, and also gets Organic and Direct traffic. Platform dashboards show great ROAS, but finance cannot reconcile them with real orders, and leadership doubts whether personalisation creates real value. Our job is to build an **auditable, reproducible measurement framework** and recommend how to allocate a **fixed next-quarter paid budget** across channels and regions, **protecting contribution margin, customer experience and measurement credibility**. Data period: **1 Jul 2024 to 30 Jun 2026**. All money is in **INR**.

**Primary decision:** how to split the fixed budget across channels/regions under the rules below.

---

## 2. Source-of-truth hierarchy

When two sources disagree, the higher one wins:

1. **The user's latest instruction** in the conversation.
2. **The case brief** (`docs/Shopsphere_Marketing_Optimization_Case_Study*`): requirements, constraints, deliverables.
3. **`PLAN.md`**: phases, checklists, gates.
4. **This file**: working rules and standards.
5. **The data itself** is evidence. **Data dictionaries are claims, not truth.** Verify them (Phase 1). If they disagree with the data, trust the data and log the discrepancy.

---

## 3. Mandatory session routine

**At the start of every session:**

1. Read `AGENTS.md`, then `PLAN.md`.
2. Read the last ~30 lines of `outputs/logs/progress_log.md` and the open entries of `outputs/logs/data_quality_log.md`.
3. Find the **first unchecked item** in `PLAN.md`. That is where you work. Never jump ahead.
4. Re-read the **Standing rules S1 to S20** in `PLAN.md` §0.2. They apply to the work you are about to do.

**While working:**

- Do the checklist items **in order**. One item = one verifiable outcome with evidence (a file, table, test).
- After each item: tick it in `PLAN.md` and append a line to `progress_log.md` (format in §11).
- At the end of each phase: run that phase's `pytest tests/test_gate_pN.py`, then check the **Gate** bullets. **Only then** start the next phase.

**At the end of every session:** write a handoff note (template in §16): what is done, what is next, open risks.

---

## 4. Non-negotiable business rules

These mirror `PLAN.md` S1 to S20. The reasoning and the "how" are here so you can apply them in code.

### 4.1 Grain discipline (S1)
- Know the grain of every table before every join or aggregation:
  - customer snapshot: 1 row per snapshot (75,150 rows, 75,000 customers)
  - touchpoint: 1 row per **event**
  - journey: 1 row per `journey_id` (120,000)
  - order: 1 row per `order_id` (20,343)
  - session: 1 row per `session_id`
  - campaign-day: 1 row per `performance_date` + `campaign_id`
  - channel-region-day: 1 row per `performance_date` + `channel` + `region`
- **Before and after every join** log the row count. Assert it with `validate='one_to_one'` / `'many_to_one'` in `pandas.merge`. A join that changes the row count unexpectedly is a bug.
- **Example:** to sum revenue per channel, first collapse to the **order** table, never sum `order_value_inr` over touchpoint rows.

### 4.2 Nothing silent (S2)
- Every correction, exclusion, assumption → one entry in `outputs/logs/data_quality_log.md` with: ID, phase, table, description, rows affected, % of table, rationale, impact.

### 4.3 Missingness (S3)
- **Never impute outcome variables:** `converted_within_7d`, `order_id`, `order_value_inr`, `discount_value_inr`, `contribution_margin_inr`, `returned_within_30d`, revenue, orders.
- **Never zero-fill missing `spend_inr`, `actual_spend_inr`, `attributed_revenue_7d_inr`.** Keep `NaN`, add an `is_*_missing` flag, and handle it explicitly (cross-source fill with a logged rule, or exclusion with sensitivity).
- Structural nulls stay null: never-purchasers (4,485 customers), purchase-only fields, Paid-Search-only fields (`quality_score`, `avg_ad_position`), test-cell-only fields (`incremental_conversions_estimate`).
- True zeros (e.g., a channel-region-day with 0 orders) are **real** and stay.

### 4.4 Currency and labels (S4)
- INR everywhere. Label **every** money number/column/axis: `gross_revenue_inr`, `net_order_value_inr`, `return_adj_revenue_inr`, `contribution_margin_inr`. Never write a bare "revenue".

### 4.5 Metrics (S5)
| Metric | Formula |
|---|---|
| CTR | clicks / impressions |
| Session CVR | orders / sessions |
| CPA | spend / conversions |
| ROAS | revenue / spend |
| Return-adjusted revenue | revenue excluding returned orders |
| Contribution ROAS | contribution margin / spend |

- Zero or missing denominator → `NaN`, never `0` and never `inf`.
- Group-level metric = **sum(numerator) / sum(denominator)**, never the mean of row-level ratios.
- Put all formulas in `src/shopsphere/metrics.py` with unit tests. Do not re-implement metrics in notebooks.

### 4.6 Attribution vs causal (S6)
- *Association:* "customers who received X converted more."
- *Attribution:* "under linear credit, Email is credited with 22% of orders."
- *Causal:* "X caused a lift of 2pp (95% CI …)" only when the design supports it, and always with its limits.
- Platform conversions, last-touch, linear and position-based are **attribution**. They are **not** incremental impact.

### 4.7 Prediction point and leakage (S7)
- Prediction unit: one row per journey. Prediction point: the **first `product_view`** (by `event_timestamp`, tie-break `touchpoint_id`).
- Allowed: information with timestamp ≤ prediction point.
- Banned as features: `converted_within_7d`-derived anything; purchase-only fields; `touch_position` (needs journey end); `attribution_credit_*` (needs journey length); future events; anything from the customer snapshot that is time-varying and refreshed in mid-2026 (`lifetime_*`, `days_since_last_purchase`, `return_rate_12m`, `avg_discount_pct`, `churn_180d_label`, and by default `loyalty_tier`, `customer_segment`).
- **Smell test:** a feature that is suspiciously powerful is a leak until proven otherwise.

### 4.8 Time split and train-only fitting (S8)
- Train 2024-07-01 to 2025-12-31 | Validation 2026-01-01 to 2026-03-31 | Test 2026-04-01 to 2026-06-30, by prediction-point business date.
- Imputers, encoders, scalers, resamplers, feature selection, calibrators' fit data: **never** touch test. Use `sklearn` `Pipeline` so this is automatic.
- **The test set is evaluated once, in Phase 8,** with a frozen model and threshold.
- Repeat customers appear across periods, so discuss dependence; bootstrap by **customer**.

### 4.9 Reproducibility (S9)
- Seed = **42** from `config/settings.yaml`. Call `set_seed()` at the top of every script/notebook, and pass `random_state` explicitly to every estimator, splitter, sampler and bootstrap.
- Save model, calibrator, pipeline, threshold, feature list, package versions and a config hash. Re-running must reproduce the predictions file byte for byte (or hash-identical).

### 4.10 Budget constraints (S10), **always handled by code, not by eye**
- Total paid spend in next quarter = total paid spend in the **last 90 observed days** (expected 2026-04-02 to 2026-06-30 inclusive; verify against max date).
- Per channel: `lower = max(0.08, 0.70 × s_c)`, `upper = 1.30 × s_c`, where `s_c` is the channel's share in the last 90 days (±30% is interpreted **relative** to its own share; log that assumption).
- Paid channels: Paid Search, Paid Social, Display, Email, Affiliate. **Exclude Organic and Direct** (they carry spend in the data, but are not paid media).
- Shares sum to 1; total ₹ equals baseline total. **Write an assertion function** that checks all of these for every scenario and runs in tests.
- **Example:** channel at 30% share → allowed 21% to 39%. Channel at 10% → 7% to 13%, but the 8% floor makes it **8% to 13%**.

### 4.11 Guardrails beyond ROAS (S11)
- Look at contribution margin, returns, cancellations, payment failures, page load, app crash rate, support contacts, fraud risk. A recommendation that raises ROAS but worsens these needs an explicit guardrail or must be rejected.
- Personalisation/targeting: respect `personalisation_consent` and `fraud_risk_band`. Never recommend targeting High-fraud-risk customers with discounts without a guardrail.

### 4.12 Exactly three recommendations (S12)
- Each has: Evidence, Expected impact range (₹), Owner (role), Risk/guardrail, Measurable success criterion. Not two, not four.

### 4.13 Deliverable limits (S13)
- Report ≤ 15 pages (excl. appendix, data dictionary, references); deck 6 to 8 slides; model card 1 page. Verify by actually exporting and counting.

### 4.14 Raw data (S14)
- `data/raw/` is read-only. Never edit, rename or overwrite. Work from `data/interim/` and `data/clean/`.

### 4.15 Deduplication and time (S15)
- Customers: latest `record_updated_ts_utc` per `customer_id`.
- Touchpoints: latest `ingestion_ts_utc` per `touchpoint_id` (after proving the rows differ only there).
- Campaign-day: latest `record_loaded_ts_utc` per (`performance_date`, `campaign_id`).
- Use **`event_timestamp`** (UTC, parsed) for ordering and joins. `event_date_reported` is audit-only.
- Declare the business-date timezone rule (default IST) after testing which basis reconciles best.

### 4.16 Subgroups (S16)
- Always report n, positives and a CI. Flag n < 200 or positives < 30 as "indicative only." Do not write conclusions from tiny cells.

### 4.17 Experiment selection bias (S17)
- Consent `No`/`Unknown` exist only in Control. Therefore:
  - naive all-Control comparison = biased,
  - primary comparison = **Consent = Yes only**,
  - check balance (SMD) both ways, adjust, and be modest about causal claims.

### 4.18 Anonymous traffic (S18)
- 15,655 events (~4.2%) have no `customer_id` and `experiment_group = Unassigned`. Keep them in funnel/attribution analysis, exclude from customer-level effect estimates, and **report the gap**.

### 4.19 Reconcile, don't force (S19)
- Platform vs journey vs finance numbers will differ. Show the **gap and its drivers** (timing, view-through, anonymous, grain, window). Never rescale one source to match another.

### 4.20 Ethics (S20)
- Data is synthetic: say so in the report. Gender and age are **not** model features (diagnostics only). Report subgroup gaps honestly. No attempt to re-identify anyone.

---

## 5. Data handling rules per table

| Table | Must do | Must not do |
|---|---|---|
| **customer** | Normalise `gender` (16 spellings → 4) and `region` (24 → 6) with **explicit mapping files**; dedupe to latest snapshot (→ 75,000); keep history in a separate table; treat age outside 18 to 80 as `NaN` in a *new* column | Divide by `lifetime_orders` or average `lifetime_gmv_inr` without excluding never-purchasers; impute `first_order_date`; use snapshot time-varying fields as features |
| **touchpoint** | Dedupe `touchpoint_id`; parse `event_timestamp`; collapse to journey/order/session tables before aggregating; recompute attribution after dedupe | Count `converted_within_7d` on event rows; sum order values across event rows; trust `attribution_credit_*` columns; use `event_date_reported` for joins |
| **campaign_daily** | Dedupe the 80 pairs; keep holdout rows (they carry spend/impressions); treat Paid-Search-only and test-cell-only nulls as "not applicable" | Replace null spend/revenue with 0; compare `attributed_conversions_7d` to journey orders without noting view-through and window differences |
| **channel_region_daily** | Normalise `region` (18 → 6) before key checks; filter to paid channels for paid ROAS/optimisation; keep real zero-order rows; treat `budget_scenario` as time partitions | Zero-fill null spend; treat the 3 scenarios as duplicate versions of one day; include Organic/Direct in the ±30%/8% rule |

---

## 6. Modelling standards

- Baseline: logistic regression (+ prevalence baseline). Non-linear: gradient boosting (LightGBM/XGBoost/HistGB), optionally Random Forest.
- Handle imbalance **inside train only** (class weights or resampling). Mandatory calibration afterwards.
- Tune on **validation only**; log every trial.
- Report **PR-AUC, ROC-AUC, Brier score, calibration curve/ECE**, and a **business-cost threshold** in ₹ chosen on validation, frozen, then applied to test.
- Subgroup diagnostics: region, device, gender, age band (with CIs).
- Explainability: permutation importance + SHAP; investigate any dominant feature.
- Cluster-aware uncertainty (bootstrap customers).

---

## 7. Statistics standards

- Always give **effect size + 95% CI + practical significance** (in ₹), not just p-values.
- Use cluster-aware inference when journeys share a customer.
- Multiple comparisons: label heterogeneity analysis exploratory.
- State assumptions of every method used. Fix seeds in bootstraps.
- Plain-language interpretation after every table/figure: *what it shows → what it means for the business*.

---

## 8. Code standards

- Python ≥ 3.10. Pinned `requirements.txt`. Type hints and docstrings on public functions.
- Logic in `src/shopsphere/`; notebooks only **call** it and show results (thin notebooks, run top-to-bottom from a fresh kernel).
- No hard-coded paths or magic numbers: read from `config/settings.yaml`. Use `pathlib`.
- Data format: parquet for interim/clean. Keep timestamps timezone-aware (UTC) with IST derived columns.
- Vectorised pandas; avoid row loops over 372k rows. Be memory-aware (use categoricals).
- Every cleaning/transform function: **assert** expected grain/row count and **log** counts.
- Unit tests for metrics, dedup, attribution credit sums, budget constraints, leakage. Gate tests per phase.
- Explicit mappings in CSV (never regex guessing); unmapped values must raise.
- Commit small, meaningful changes (if git is used). Never commit raw data or secrets.

---

## 9. Reporting and communication style

- **Simple language.** Short sentences. Define jargon once. Use business examples ("Meta says 1,000 orders; finance sees 700 because …").
- Every chart: title, axis labels with units, money type, n or CI where relevant, one-line takeaway.
- Every claim traces to a file in `outputs/` via `numbers_ledger.csv` (columns: `number_id, value, unit, description, source_file, phase, date`).
- Be direct about limitations (synthetic data, selection bias, attribution ambiguity, drift).
- Executive outputs: lead with the decision and the answer, then evidence.

---

## 10. Where things go

| Item | Location |
|---|---|
| Raw data (immutable) | `data/raw/` |
| Raw → parquet (no cleaning) | `data/interim/` |
| Clean relational model | `data/clean/` |
| Reusable code | `src/shopsphere/` |
| Notebooks | `notebooks/` (`00_…` to `10_…`) |
| Tests | `tests/` |
| Tables / figures | `outputs/tables/`, `outputs/figures/` |
| Audit outputs | `outputs/audit/` |
| Models | `outputs/models/` |
| Predictions + threshold | `outputs/predictions/` |
| Logs | `outputs/logs/` |
| Report, deck, model card | `report/` |

---

## 11. Logs: required formats

**`outputs/logs/data_quality_log.md`**: one block per entry:
```
### DQ-017 | Phase 2 | touchpoint | EXCLUSION
- What: Removed duplicate touchpoint_id rows, kept latest ingestion_ts_utc
- Rows affected: 700 of 372,960 (0.19%)
- Why: Proven identical except ingestion_ts_utc
- Impact: Event counts and attribution credit no longer inflated
- Evidence: outputs/audit/row_reconciliation.csv
```
Types: `CORRECTION`, `EXCLUSION`, `ASSUMPTION`, `DECISION`, `DISCREPANCY`.

**`outputs/logs/progress_log.md`**: one line per checklist item:
`2026-12-01 14:05 | P2.03 | done | outputs/audit/row_reconciliation.csv | −700 rows`
Also log: blockers, backtracking, and the single line "TEST SET FIRST USED" when it happens (Phase 8 only).

---

## 12. Definition of done

- **Item done:** output exists, is verified (test/assertion/inspection), logged, and ticked in `PLAN.md`.
- **Phase done:** all items ticked, gate tests pass, gate bullets satisfied, relevant DQ-log entries written.
- **Project done:** Gate 12 passed: fresh-environment reproduction matches, all S1 to S20 evidenced, all six deliverables present within limits.

---

## 13. When something is unclear or goes wrong

1. **Safe, reversible, documented?** If you can make a reasonable assumption that is cheap to change, make it, log it as `ASSUMPTION` (with the default in `PLAN.md` Appendix A if one exists), and continue. Surface it in the final summary.
2. **Needs a business decision that changes results materially** (e.g., how Email is classified, a real cost figure)? Use the documented default, run a **sensitivity analysis** so the decision's effect is visible, and flag it for the user.
3. **Data contradicts a dictionary or the brief?** Trust the data, log `DISCREPANCY`, continue, and flag it.
4. **A test or gate fails?** Fix the cause. Never weaken a test or edit a gate to pass. Never tick an item that isn't truly done.
5. **You find an error in an earlier phase?** Go back, fix, re-run downstream, un-tick affected items, log it.
6. **Tool/package problems?** Choose an equivalent that keeps reproducibility, record it in `requirements.txt`, and note it.

Stop and ask the user only when: instructions conflict with each other, an irreversible action is needed, or a required input (file) is missing.

---

## 14. Prohibited actions

- Editing anything in `data/raw/`.
- Using test data before Phase 8, or re-tuning anything after seeing test results.
- Imputing outcomes; zero-filling spend/revenue.
- Using banned/leaky features; fitting any preprocessing on validation/test.
- Presenting attribution or association as causal impact.
- Forcing reconciliations (rescaling a source to match another).
- Using an optimisation result that breaks any S10 constraint.
- Writing "revenue" without a money-type label; mixing currencies/units.
- Ticking checklist items without evidence; skipping phases or gates.
- Delivering more or fewer than three executive recommendations.
- Inventing numbers: every figure must come from code output saved in `outputs/`.
- Trying to identify real people. The data is synthetic; keep it that way.

---

## 15. Quick mental checklist before any analysis cell

1. What is the **grain** of my input and output? Did the row count change as expected?
2. Am I using **only information available at the time** (if modelling)?
3. Did I handle **missing/zero denominators** and avoid zero-filling?
4. Is every money value **labelled and in INR**?
5. Am I using **ratio of sums**?
6. Is the wording **association / attribution / causal** correct?
7. Does the budget result obey **S10** (total, ±30%, ≥8%, paid only)?
8. Did I log everything material in the **DQ log**?

---

## 16. Handoff note template (end of each session)

```
## Handoff: <date/time>
- Phase / last completed item: P?.??
- Next item to do: P?.??
- Files created/changed:
- Assumptions made (DQ IDs):
- Open risks / things to verify:
- Test status: <which gate tests pass/fail>
```