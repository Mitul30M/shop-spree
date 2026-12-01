# PLAN.md: ShopSphere India Execution Plan

> **Read `AGENTS.md` first** (how to work), then this file (what to do, in what order).
> This plan is a **strict, phase-gated checklist**. Do the items **in order**. Do not start a phase until the previous phase's **Gate** is fully passed.

---

## 0. How to use this plan

### 0.1 Rules of engagement

1. Work **top to bottom**. Within a phase, finish items in the listed order. Do not skip, merge or reorder items.
2. When an item is done, change `- [ ]` to `- [x]` **in this file** and append one line to `outputs/logs/progress_log.md`:
   `YYYY-MM-DD HH:MM | P2.06 | done | evidence: outputs/tables/xyz.csv | note`
3. A phase is finished only when **every item is `[x]`** and its **Gate** checks pass (including the gate `pytest` file for that phase).
4. If an item cannot be completed, **do not move on**. Write the blocker in `progress_log.md`, fix it, or (if it needs a business decision) log an assumption in the data-quality log and continue **only if the assumption is safe** (see `AGENTS.md` §13).
5. If a later phase reveals a mistake in an earlier phase, **go back**, fix it, re-run everything downstream, and log it. Un-tick the affected items.
6. **The test set (1 Apr to 30 Jun 2026) is touched only in Phase 8.** Any earlier touch is a violation, so log it and redo the model work.
7. Every number that appears in the report or slides must trace to a file in `outputs/` (see P11.08).

### 0.2 Standing business-scenario rules (ALWAYS apply, in every phase)

These come from the case brief. Every phase must obey them. Check them again at each gate.

| ID | Rule | Business meaning (example) |
|---|---|---|
| **S1** | **Respect grain.** Never change what a row represents without saying so and checking row counts before and after every join/aggregation. | One journey has 4 touchpoint rows and 1 order of ₹2,000. Summing order value on touchpoint rows gives ₹8,000, which is wrong. |
| **S2** | **Nothing silent.** Every correction, exclusion, assumption goes in `outputs/logs/data_quality_log.md` with rows affected. | "Removed 700 duplicate touchpoints (0.19%)" must be written down, not just done. |
| **S3** | **Never impute outcomes. Never zero-fill missing spend or revenue.** | A missing spend of ₹0 would make CPA look infinitely good. Missing ≠ zero. |
| **S4** | **INR only, and label every money value** as *gross revenue*, *net order value*, *return-adjusted revenue* or *contribution margin*. | "Revenue ₹5 cr" is meaningless. Say "gross revenue ₹5 cr". |
| **S5** | **Metric conventions:** CTR = clicks/impressions; session CVR = orders/sessions; CPA = spend/conversions; ROAS = revenue/spend; contribution ROAS = contribution margin/spend. Zero/missing denominators → `NaN` (not 0). Aggregate as **ratio of sums**, never mean of ratios. | Averaging daily CVRs over-weights tiny days. |
| **S6** | **Association vs attribution vs causal.** Use the right word every time. | "Converted more" (association), "was credited with" (attribution), "caused a lift" (causal, only with design to support it). |
| **S7** | **Prediction point = first `product_view`.** Use only information available at or before it. | Using `order_value` to predict conversion is cheating, since it is only known after the order. |
| **S8** | **Temporal split + train-only fitting.** Train 1 Jul 2024 to 31 Dec 2025; validation 1 Jan to 31 Mar 2026; test 1 Apr to 30 Jun 2026. Fit imputers, encoders, resamplers, feature selection on train only. | A random split lets the model "see the future." |
| **S9** | **Fixed seed (`42`), full reproducibility.** Same code + same data = same test predictions. | Finance must be able to re-run and get the same answer. |
| **S10** | **Budget constraints:** (a) total paid spend = total of the last 90 observed days; (b) every channel within **±30% of its last-90-day share**; (c) **no paid channel < 8%** of spend; (d) paid channels only (exclude Organic and Direct). | The optimiser may not "find" extra money or starve a channel. |
| **S11** | **Protect margin, customer experience and measurement credibility**, not just ROAS. Watch returns, cancellations, payment failures, page load, app crash rate, support contacts, fraud risk. | Cutting spend in a region with a high crash rate may be right even if ROAS looks good. |
| **S12** | **Exactly three** prioritised executive interventions, each with evidence, impact range, owner, guardrail, measurable success criterion. | Not two, not five. |
| **S13** | **Deliverable limits:** report ≤ 15 pages (excl. appendix, data dictionary, references); deck 6 to 8 slides; model card 1 page. | Leadership has little time. |
| **S14** | **Raw data is immutable.** Never edit files in `data/raw/`. | Auditability. |
| **S15** | **Deduplicate on the documented keys; use `event_timestamp`, not `event_date_reported`** for time logic. | The reported date drifts ±1 to 2 days on ~0.9% of rows and breaks campaign-day joins. |
| **S16** | **Subgroups need uncertainty.** Small groups are reported with CIs and flagged "indicative only." | A 40-person subgroup with AUC 0.9 is noise, not a finding. |
| **S17** | **Consent selection bias is real.** Consent = No/Unknown exist only in Control. Never treat the groups as randomised. | Consenting customers are different people to start with. |
| **S18** | **Anonymous traffic is a coverage gap, not rows to drop quietly.** Report its size and its effect. | 15,655 events (4.2%) have no `customer_id`. |
| **S19** | **Reconcile, don't force.** Finance, platform and journey numbers will differ. Quantify and explain the gaps. | Platform says 1,000 orders and finance says 700. Show why. |
| **S20** | **Ethics.** Data is synthetic. Do not use gender (or age by default) as a model feature. Use them for diagnostics only. Respect `fraud_risk_band` and consent in any targeting recommendation. | Fairness and safe personalisation. |

---

## 1. Data facts and traps (claims to VERIFY, not trust)

The data dictionaries are **claims**. Phase 1 verifies each against the real data. Disagreements go in the data-quality log.

| Table | Grain | Rows × Cols | Key traps |
|---|---|---|---|
| **customer** | 1 row per profile snapshot | 75,150 × 25 | 75,000 unique customers; **150 have 2 versions** → keep latest `record_updated_ts_utc`. `gender` has 16 spellings → 4 values. `region` has 24 spellings → 6 regions. Age nulls (897) and implausible ages (<18, >80). 4,485 **never-purchasers** (structural nulls in `first_order_date`, `days_since_last_purchase`; `lifetime_orders = 0`; churn = 1). **Consent `No`/`Unknown` only appear in Control.** Snapshot refreshed **2026-05-16 to 2026-07-03**. |
| **touchpoint** | 1 row per event | 372,960 × 27 | 120,000 journeys. **700 duplicate `touchpoint_id`s** (differ only in `ingestion_ts_utc`). `event_timestamp` is UTC text. `event_date_reported` off by ±1 to 2 days on ~0.9%. `converted_within_7d` is **journey-level, copied onto every row**. Purchase-only fields (`order_id`, `order_value_inr`, `discount_value_inr`, `contribution_margin_inr`, `returned_within_30d`) are null on ~94.5% of rows. 15,655 anonymous events. `attribution_credit_*` are precomputed and break after dedup. 20,380 purchase rows vs 20,343 orders. |
| **campaign_daily** | 1 row per campaign-day | 17,205 × 23 | 60 campaigns; **80 duplicate (date, campaign) pairs**. `actual_spend_inr` 67 nulls, `attributed_revenue_7d_inr` 93 nulls. `quality_score`/`avg_ad_position` Paid-Search only; `incremental_conversions_estimate` test-cells only. **Holdout rows still carry spend/impressions.** Campaign prefix encodes channel (`CMP_PS/SO/DI/EM/AF`). |
| **channel_region_daily** | 1 row per date × channel × region | 30,660 × 23 | 730 dates × 7 channels × 6 regions = 30,660. `region` has 18 spellings → key unique only after cleaning. `spend_inr` 92 nulls. 55.8% rows have zero orders (real zeros). **Organic and Direct carry spend**, so exclude them from paid analysis. Scenarios (`Baseline` 508 days, `Constrained` 118, `Festival Surge` 104) **partition time**, they are not duplicates. Gross revenue only. |

**Suspicious details to verify explicitly (the dictionaries seem to disagree with themselves):**

- Touchpoint dictionary says "20,343 **journeys** converted" but also "20,343 distinct **orders**" and "37 journeys contain two purchases." Both cannot be true. Count carefully.
- "234 journeys with multiple purchases" (last-touch sums to 2) vs "37 journeys contain two purchases." Reconcile.
- Customer snapshot was refreshed in mid-2026, **after** most journeys happened. Time-varying customer fields (`lifetime_*`, `days_since_last_purchase`, `return_rate_12m`, `avg_discount_pct`, `churn_180d_label`, probably `loyalty_tier`, `customer_segment`) may **leak the future** into 2024/2025 journeys. See P6.06.
- Raw files are described as `.xlsx` (sheet `in`) in the dictionaries but `.csv` in the case brief. Support both.

---

## 2. Target repository layout

```
shopsphere/
├── AGENTS.md  CLAUDE.md  PLAN.md  README.md  requirements.txt  Makefile
├── config/
│   ├── settings.yaml            # seed, split dates, timezone, constraints, channel lists
│   └── mappings/                # explicit gender/region/channel mapping CSVs
├── docs/                        # case brief + 4 data dictionaries (reference copies)
├── data/
│   ├── raw/                     # IMMUTABLE originals
│   ├── interim/                 # raw → parquet (no cleaning)
│   └── clean/                   # analysis-ready relational model
├── src/shopsphere/              # io.py cleaning.py metrics.py attribution.py experiment.py
│                                # features.py modelling.py optimisation.py logging_utils.py
├── notebooks/                   # 00_setup … 10_final_qa (thin; logic lives in src/)
├── tests/                       # test_gate_p0.py … test_gate_p12.py + unit tests
├── outputs/
│   ├── audit/  tables/  figures/  models/  predictions/
│   └── logs/                    # data_quality_log.md  progress_log.md  numbers_ledger.csv
└── report/                      # report, slides, model card, appendix
```

---

## 3. Phase overview

| Phase | Name | Main output | Depends on |
|---|---|---|---|
| 0 | Setup & project contract | Environment, config, folders, raw → parquet | none |
| 1 | Raw data audit | Audit report, claim-verification table | 0 |
| 2 | Cleaning & relational model | Clean tables, row reconciliation, DQ log | 1 |
| 3 | Metrics, funnel, cohort, segments | Funnels, cohorts, segment tables | 2 |
| 4 | Attribution & reconciliation | Last-touch vs multi-touch, 3-way reconciliation | 2, 3 |
| 5 | Experimentation & incrementality | Effects with CIs, balance diagnostics, new design | 2, 3 |
| 6 | Modelling dataset & leakage design | Model table, splits, feature catalogue | 2 |
| 7 | Train, tune, calibrate, set threshold | Frozen model + threshold | 6 |
| 8 | Final test, subgroups, explainability | Test metrics, predictions table, model card | 7 |
| 9 | Budget optimisation & scenarios | Allocation, 3 scenarios, sensitivity | 3, 4, 5 |
| 10 | Executive recommendations | Exactly 3 interventions | 3 to 9 |
| 11 | Deliverables packaging | Report, deck, model card, tables, logs | 10 |
| 12 | Final QA & sign-off | Fresh-run reproduction, compliance audit | 11 |

---

## PHASE 0: Setup and project contract

**Goal:** a reproducible workspace and raw data in a fast format, with nothing cleaned yet.

- [x] **P0.01** Read in full: `AGENTS.md`, this `PLAN.md`, the case brief and the four data dictionaries. Copy the brief and dictionaries into `docs/`.
- [x] **P0.02** Create the folder layout in §2 (empty folders get a `.gitkeep`).
- [x] **P0.03** Detect raw file format (`.csv` or `.xlsx` with sheet `in`). Place originals in `data/raw/` and **never modify them**. Write `outputs/audit/raw_file_manifest.csv` (file name, size, SHA-256, detected format).
- [x] **P0.04** Create `requirements.txt` (pinned versions): pandas, numpy, pyarrow, openpyxl, scipy, statsmodels, scikit-learn, lightgbm (or xgboost), shap, matplotlib, seaborn, cvxpy (optional), pyyaml, pytest, python-docx, python-pptx. Create a virtual environment, install, record Python version in `README.md`.
- [x] **P0.05** Create `config/settings.yaml` with: `seed: 42`; split dates (train 2024-07-01 to 2025-12-31, val 2026-01-01 to 2026-03-31, test 2026-04-01 to 2026-06-30); business timezone placeholder (`Asia/Kolkata`, confirmed in P2.06); paid channels `[Paid Search, Paid Social, Display, Email, Affiliate]`; non-paid channels `[Organic, Direct]`; constraint parameters (`band: 0.30`, `floor: 0.08`, `window_days: 90`); metric conventions.
- [x] **P0.06** Write `src/shopsphere/logging_utils.py` with helpers to (a) append a structured entry to the data-quality log, (b) append a progress-log line, (c) record before/after row counts for any transformation, (d) a `set_seed()` function that seeds Python, NumPy and the ML library.
- [x] **P0.07** Write `src/shopsphere/io.py` to load each raw file once and save `data/interim/raw_<table>.parquet` with **no cleaning** (keep text columns as text).
- [x] **P0.08** Run it. Assert shapes exactly: customer 75,150×25; touchpoint 372,960×27; campaign 17,205×23; channel-region 30,660×23. Any mismatch → log and stop.
- [x] **P0.09** Initialise `outputs/logs/data_quality_log.md` (entry format in `AGENTS.md` §11), `progress_log.md`, `numbers_ledger.csv`, and a `README.md` run-order stub.
- [x] **P0.10** Write `tests/test_gate_p0.py` (shapes, config keys, seed, manifest exists) and make it pass.

**GATE 0:** all items `[x]`; `pytest tests/test_gate_p0.py` passes; raw hashes recorded.

---

## PHASE 1: Raw data audit (profile before touching)

**Goal:** know exactly what is wrong with the data before changing anything. Produces `outputs/audit/data_audit_report.md` (basis of deliverable A).

- [x] **P1.01** Per table: dtypes, null count and %, distinct counts, min/max → `outputs/audit/schema_profile_<table>.csv`.
- [x] **P1.02** **Key uniqueness tests** (raw): customer `customer_id`; touchpoint `touchpoint_id`; journeys (`journey_id` events per journey 1 to 7); campaign (`performance_date`+`campaign_id`); channel-region (`performance_date`+`channel`+`region`) **before and after** region normalisation. Record duplicate counts.
- [x] **P1.03** **Verify every dictionary claim** and fill `outputs/audit/dictionary_claims_check.csv` with columns *claim, expected, observed, match (Y/N)*. Include at least: 150 duplicate customers; 700 duplicate touchpoint ids; 80 duplicate campaign-days; 4,485 never-purchasers; 15,655 anonymous events; 30.6% null `campaign_id` and only for Organic/Direct; 20,380 purchase rows; 20,343 distinct orders; 120,000 journeys; 96,139 converted rows; 37 vs 234 multi-purchase journeys; consent No/Unknown only in Control; scenario day counts 508/118/104; 30,660 = 730×42; spend null counts (92, 67); attributed revenue nulls (93); `event_date_reported` drift share; 24 region variants (customer) and 18 (channel-region); 16 gender spellings.
- [x] **P1.04** **Categorical inventory:** list every raw distinct value (with counts) for `gender`, `region` (both tables), `state`, `channel` (all tables), `event_type`, `device_type`, `platform`, `experiment_group` (both tables), `personalisation_consent`, `budget_scenario`, `source_system`. Check campaign prefix ↔ channel consistency.
- [x] **P1.05** **Timestamp audit:** parse all `*_ts_utc` and `event_timestamp` as UTC; count parse failures; check `event_timestamp` date vs `event_date_reported`; list drift distribution (−2…+2 days); confirm date ranges per table; check that no events fall outside 2024-07-01 to 2026-07-01 UTC.
- [x] **P1.06** **Referential integrity:** touchpoint `customer_id` ∈ customers (and share null/anonymous); touchpoint `campaign_id` ∈ campaigns (and nulls only for Organic/Direct); each journey has **one** `customer_id` (or all null); each `session_id` belongs to one journey; touchpoint `channel` agrees with campaign table `channel` for the same `campaign_id`.
- [x] **P1.07** **Outcome-field structure:** confirm `converted_within_7d` is constant within a journey; purchase-only fields populated only on `purchase` rows; count journeys with 0, 1, 2+ purchase rows; count journeys **without any `product_view`**; count journeys where a purchase occurs **at or before** the first `product_view`.
- [x] **P1.08** **Implausible values:** age outside 18 to 80; extreme or negative `order_value_inr` / `contribution_margin_inr`; `discount_value_inr` > `order_value_inr`; page load and crash outliers; `spend_inr` / `allocated_budget_inr` > 1.05. Only **list** them. Decisions come in Phase 2.
- [x] **P1.09** **Organic/Direct spend check:** quantify spend carried by non-paid channels in channel-region and confirm campaign table has only the 5 paid channels.
- [x] **P1.10** **Which dates are the last 90 observed days?** Find the max `performance_date` in channel-region and campaign tables; confirm both end 2026-06-30; compute window start (expected 2026-04-02, inclusive 90 days). Log it.
- [x] **P1.11** Write `outputs/audit/data_audit_report.md` (plain language: what we found, how big, what we will do). Build `notebooks/01_data_audit.ipynb` that regenerates it.
- [x] **P1.12** Write `tests/test_gate_p1.py` (claims-check file exists and has no unresolved rows; audit report exists) and make it pass.

**GATE 1:** every claim checked; every discrepancy logged; audit report written. No data modified yet.

---

## PHASE 2: Cleaning and relational model

**Goal:** analysis-ready tables, correct grain, every row accounted for. (Deliverable A.)

- [x] **P2.01** **Explicit mapping tables** in `config/mappings/`: `gender_map.csv` (→ Male, Female, Non-binary, Prefer not to say), `region_map.csv` (→ North, South, East, West, Central, North-East), covering **every** raw variant seen in P1.04. Unmapped values → raise an error, never guess. Apply to both customer and channel-region tables.
- [x] **P2.02** **Customers:** keep the latest `record_updated_ts_utc` per `customer_id` → `customer_dim` (**expected 75,000 rows**). Keep the older versions in `customer_history` (150 rows). Log counts.
- [x] **P2.03** **Touchpoints:** drop duplicate `touchpoint_id` keeping latest `ingestion_ts_utc` (**expected −700 rows → 372,260**). First **prove** the duplicates differ only in `ingestion_ts_utc`. Log.
- [x] **P2.04** **Campaign-day:** deduplicate (`performance_date`, `campaign_id`) keeping latest `record_loaded_ts_utc` (**expected −80 → 17,125**). Prove metrics were identical first. Log.
- [x] **P2.05** **Channel-region-day:** normalise region; assert the key is now unique and rows = 30,660. Keep `spend_inr` nulls as `NaN` plus an `is_spend_missing` flag. Do not impute.
- [x] **P2.06** **Timestamps and business date:** parse `event_timestamp` (UTC) → `event_ts_utc`, `event_ts_ist` (Asia/Kolkata), `event_date_ist`, `event_date_utc`. Test which date basis best reconciles touchpoint events to campaign-day reported volumes (e.g., click events per campaign-day vs `clicks`/`landing_page_sessions`) and to channel-region `total_orders` by purchase date. **Declare the business-date rule in the data-quality log.** Keep `event_date_reported` for audit only.
- [x] **P2.07** **Implausible values policy:** ages outside 18 to 80 → set to `NaN` in `age_clean` (keep original `age`); do not drop customers. Negative contribution margin is **real** (heavy discounts), so keep it. Log each rule and count.
- [x] **P2.08** **Missingness policy table** (`outputs/tables/missingness_policy.csv`): for every column with nulls say *structural (keep) / error (flag) / fill (how)*. Structural nulls kept as nulls: never-purchaser fields, purchase-only fields, Paid-Search-only fields, test-cell-only fields. **Outcome fields are never imputed (S3).**
- [x] **P2.09** **Journey table** (1 row per `journey_id`): `customer_id` (verified single), first/last event time, `n_events`, `n_sessions`, set of channels, first-touch channel, last-touch channel, `converted_within_7d` (validated constant), `n_purchase_rows`, `n_orders`, summed order value / discount / margin, `any_return`, `any_payment_failure`, region, device, platform, experiment_group, `is_anonymous`, `festival_flag`. Assert **120,000 rows**.
- [x] **P2.10** **Order table** (1 row per `order_id`): assert **20,343 rows**; link to `journey_id`; flag journeys with 2+ orders.
- [x] **P2.11** **Session table** (1 row per `session_id`) for session-level funnels and session CVR.
- [x] **P2.12** **Calendar dimension:** one row per date with `festival_period_flag`, `weather_disruption_flag`, `budget_scenario` (check these are constant across channel/region within a date; if not, document). Name the data's `Constrained` scenario as the "conservative" analogue and say so in the log.
- [x] **P2.13** **Join integrity tests:** (a) journey → customer left join: row count unchanged, report matched % and anonymous %; (b) touchpoint → campaign-day on (`campaign_id`, business date): report coverage % and unmatched rows; (c) purchases → channel-region-day on (purchase date, channel, region): report coverage %. Region allocation for campaign-day → region **requires a declared rule**; declare it now (default: allocate by the region's share of the campaign's sessions/clicks in the journey data; if a campaign has `target_region != All India`, assign fully to that region).
- [x] **P2.14** **Row reconciliation table** `outputs/audit/row_reconciliation.csv`: table, rows in, rows out, rows removed, reason, DQ-log ID. Every row must be accounted for.
- [x] **P2.15** Save all clean tables to `data/clean/*.parquet`; write a cleaned data dictionary (appendix material) to `outputs/tables/clean_data_dictionary.csv`.
- [x] **P2.16** `notebooks/02_cleaning.ipynb` + `tests/test_gate_p2.py`: key uniqueness for every clean table, expected row counts, no unmapped categories, no zero-filled spend, order count = 20,343. Make it pass.

**GATE 2:** all clean tables exist with asserted grain; reconciliation table has no unexplained rows; DQ log lists every material change; gate tests pass.

---

## PHASE 3: Metrics library, funnel, cohort and segment analysis

**Goal:** a trustworthy funnel and clear behaviour differences by segment. (Deliverable B.)

- [x] **P3.01** Implement `src/shopsphere/metrics.py`: CTR, session CVR, CPA, ROAS, return-adjusted revenue, contribution ROAS. Rules: denominators of 0 or `NaN` → `NaN`; group-level metrics = **ratio of sums**; unit tests with tiny hand-calculated examples.
- [x] **P3.02** **Money definitions** (declare in DQ log): *gross revenue* = `order_value_inr` as booked (check whether it already nets out discount by examining `discount_value_inr` vs `contribution_margin_inr`; document); *return-adjusted revenue* = revenue excluding orders with `returned_within_30d = 1`; *contribution margin* = given field; *net order value* = state your definition. Label every table and chart accordingly (S4).
- [x] **P3.03** **Journey-level funnel.** Stage order: impression → click → landing_view → site_search → product_view → add_to_cart → checkout_start → purchase. "Reached stage" = journey has ≥ 1 event of that type. Report non-monotonic cases (e.g., purchase without add_to_cart). Cut by: channel (first touch and last touch), device, platform, region, customer segment, festival vs non-festival, anonymous vs known.
- [x] **P3.04** **Session-level funnel and session CVR** (orders/sessions) using the session table and, for operating view, channel-region `sessions`/`total_orders`.
- [x] **P3.05** **Behaviour comparison** by the same cuts: conversion rate, AOV, margin per order, margin per journey, payment-failure rate, return rate (from touchpoint orders), and **cancellation rate** (channel-region `cancelled_orders / total_orders`, since cancellation is not in the touchpoint table). Add 95% CIs (Wilson or bootstrap) to key rates.
- [x] **P3.06** **Festival effect:** festival vs non-festival conversion, AOV, margin, return rate, payment failure. Note festival days are only 104 of 730.
- [x] **P3.07** **Cohort / retention view (at least one):** signup-month (or first-order-month) cohorts → % with an order in month 0, 1, 2 … from journey orders; add churn rate by acquisition channel from the customer table. State the caveat that retention from 120k journeys and snapshot churn labels come from different sources.
- [x] **P3.08** Never-purchaser handling: report share (4,485 / 75,000 = 6%), keep them out of lifetime-GMV averages (S3, S1).
- [x] **P3.09** Save tables to `outputs/tables/`, charts to `outputs/figures/`. Write 6 to 10 insights, each as: *finding → number → so-what for the business*, in `outputs/tables/phase3_insights.md`. Add numbers to `numbers_ledger.csv`.
- [x] **P3.10** `notebooks/03_funnel_cohort_segments.ipynb` + `tests/test_gate_p3.py` (metric unit tests; funnel counts monotone-or-explained; journey counts sum to 120,000 per cut).

**GATE 3:** funnels by every required cut; cohort view; metric tests pass; insights written.

---

## PHASE 4: Attribution and source reconciliation

**Goal:** show how channel credit changes by method and why the three sources disagree. (Deliverable C.)

- [x] **P4.01** **Recompute** last-touch and linear credit from the **deduplicated** touchpoints and compare with the provided `attribution_credit_*` columns. Explain differences (duplicates, 234 multi-purchase journeys). Never rely on the precomputed columns.
- [x] **P4.02** **Declare credit rules** in the DQ log: which events are credit-eligible (all events vs exposure/click-type events); tie-breaking by timestamp then `touchpoint_id`; treatment of Organic/Direct; treatment of anonymous journeys; how journeys with 2 purchases are credited (per order).
- [x] **P4.03** Implement **position-based (40% first / 40% last / 20% spread over middle)**. Edge cases: 1 touch → 100%; 2 touches → 50/50. Optional: time-decay as a sensitivity.
- [x] **P4.04** **Credit orders, not rows (S1):** for each method, credited orders, gross revenue, return-adjusted revenue and contribution margin by channel. Check that credit sums to exactly the number of converted journeys/orders.
- [x] **P4.05** **Comparison table:** channel × method (last-touch, linear, position-based) with absolute and % shift, and rank changes. Example insight: "Email wins under last-touch but Paid Social is undervalued, since it starts many journeys."
- [x] **P4.06** **Reconciliation level 1 (journey ↔ channel-region):** journey orders by (business purchase date, channel, region) vs channel-region `total_orders`. Total should be 20,343. Quantify differences by channel and region; explain (date basis, last-touch channel assignment, region normalisation).
- [x] **P4.07** **Reconciliation level 2 (journey ↔ platform):** by channel and month, compare journey orders (each method) with campaign `attributed_conversions_7d` and `view_through_conversions`. Build a **waterfall**: platform claimed → less view-through → less window differences → less duplicate credit (same order claimed by two platforms) → journey orders. Report the platform/journey ratio per channel.
- [x] **P4.08** **Reconciliation level 3 (revenue):** channel-region `gross_revenue_inr` vs journey `order_value_inr` vs campaign `attributed_revenue_7d_inr`. Compute ROAS three ways (platform, journey-gross, journey-contribution) per channel.
- [x] **P4.09** **Explain the gaps** with numbers where possible: timing (click-day vs purchase-day), view-through credit, anonymous traffic (4.2% events), grain effects, attribution-window differences (7d vs journey), nulls in spend/revenue.
- [x] **P4.10** **Implication note:** attribution is **not** causal impact (S6). State which method will feed budget optimisation and how Phase 9 tests sensitivity to the choice.
- [x] **P4.11** `notebooks/04_attribution.ipynb` + `tests/test_gate_p4.py` (credit sums to orders for each method; reconciliation tables exist; totals trace to 20,343).

**GATE 4:** three methods compared; three-level reconciliation done and gaps quantified and explained; gate tests pass.

---

## PHASE 5: Experimentation and incremental impact

**Goal:** honest estimates of what Personalised Offer and Personalised Content really did. (Deliverable D.)

- [x] **P5.01** **Define analysis units and outcomes.** Primary: **customer level** (one row per customer, deduplicated). Secondary: journey level with **customer-clustered** standard errors (journeys within a customer are not independent). Outcomes: conversion (any converted journey in window), orders per customer, order value, contribution margin per customer, return-adjusted margin, margin **net of discount**.
- [x] **P5.02** **Cohort construction:** take `experiment_group` from the customer dimension; compare with the touchpoint `experiment_group` (check consistency). `Unassigned` (anonymous) are excluded from effect estimates and **reported** (S18).
- [x] **P5.03** **Consent structure test:** crosstab `personalisation_consent × experiment_group`. Confirm No/Unknown appear only in Control. State plainly: assignment is **not** random (S17).
- [x] **P5.04** **Balance diagnostics:** standardised mean differences (SMD) for age, income band, city tier, region, device, segment, loyalty tier, acquisition channel, signup date, `app_user_flag`, fraud band. Do it **twice**: (a) all Control vs each treatment; (b) **Consent = Yes only**. Show a Love plot; |SMD| > 0.1 = imbalance.
- [x] **P5.05** **Naive estimates** (all Control vs treatments): conversion lift in percentage points with CI. Label clearly as **biased / association only**.
- [x] **P5.06** **Primary like-for-like estimate:** Consent = Yes only, Control vs Personalised Offer and vs Personalised Content. Report difference in conversion rate (pp), relative lift, **95% CI** (bootstrap by customer). Add an **adjusted** estimate (regression with covariates and/or inverse-probability weighting or matching). Compare naive vs restricted vs adjusted and explain the gap (that gap is the selection effect).
- [x] **P5.07** **Secondary outcomes** (same method): AOV, margin per customer, return-adjusted margin, margin net of discount cost, payment failures. Report in ₹ per 1,000 customers.
- [x] **P5.08** **Practical significance:** declare a break-even (e.g., incremental margin per customer must exceed the cost of delivering the treatment; state the assumed cost). Say whether the **whole CI** clears the threshold. A statistically significant 0.2pp lift that costs more than it earns is **not** practically significant.
- [x] **P5.09** **Heterogeneity (exploratory):** by segment, region, device, loyalty tier. Flag as exploratory, correct or caveat for multiple comparisons, and do not over-interpret small cells (S16).
- [x] **P5.10** **Supporting evidence from campaign cells:** compare `Holdout` vs `Control Creative` and `Creative A/B` vs `Control Creative` on conversions per 1,000 impressions, landing sessions, platform `incremental_conversions_estimate`. Remember Holdout rows still carry spend/impressions. Caveat that cell assignment may not be randomised; show whether spend/impression levels are comparable.
- [x] **P5.11** **Propose a better future experiment:** random assignment **within consenting customers**; a permanent holdout (5 to 10%); stratified randomisation (region, segment, device); sample-ratio-mismatch (SRM) check; pre-registered primary metric and guardrails (returns, payment failure, support contacts); **power calculation** (baseline conversion from data, MDE, sample size, duration); run-length and novelty-effect rules; analysis at customer level.
- [x] **P5.12** **Language audit:** every sentence in this phase uses association / attribution / causal wording correctly (S6).
- [x] **P5.13** `notebooks/05_experiments.ipynb` + `tests/test_gate_p5.py` (consent-only subset has no No/Unknown; CI columns present; bootstrap seed fixed).

**GATE 5:** naive vs like-for-like vs adjusted effects with CIs; balance shown; practical-significance judgement made; better design written.

---

## PHASE 6: Modelling dataset and leakage design

**Goal:** a leak-free one-row-per-journey table and splits. (Deliverable E, part 1.)

- [x] **P6.01** **Declare the prediction point:** the **first `product_view` event** in a journey (ordered by `event_timestamp`, tie-break `touchpoint_id`). Write the rule in the DQ log and model card draft.
- [x] **P6.02** **Eligibility:** keep journeys that **have** a `product_view` and where no purchase happens at/before it. Count and log excluded journeys, and report their conversion rate (so exclusion bias is visible).
- [x] **P6.03** **Label:** `converted_within_7d` at journey level (validated constant). Check **right-censoring**: journeys whose prediction point is within 7 days of the end of data (~25 to 30 Jun 2026). Does their conversion rate drop vs earlier weeks? Declare handling (keep if not censored; otherwise document or exclude).
- [x] **P6.04** **Temporal split** by prediction-point business date: train 2024-07-01 to 2025-12-31; validation 2026-01-01 to 2026-03-31; test 2026-04-01 to 2026-06-30. Report rows, positives and prevalence per split. Assert no date overlap.
- [x] **P6.05** **Feature catalogue** `outputs/tables/feature_catalogue.csv`: every candidate feature with *source column, available at prediction point (Y/N), leakage risk, decision, reason*.
  - **Allowed (examples):** events **up to and including** the prediction point: first-touch channel, channels so far, number of events/sessions so far, time since first event, hour and day-of-week (IST), device, platform, region_observed, product_category at the product view, festival flag for the date, whether the journey already had a payment failure *before* the point, customer **static** attributes (below), campaign attributes of touches so far (objective, creative type, bid strategy).
  - **Banned:** `converted_within_7d` and anything derived from it; all purchase-only fields (`order_*`, `discount_value_inr`, `contribution_margin_inr`, `returned_within_30d`); `touch_position` (needs journey end); `attribution_credit_*` (needs total touches); total journey length or number of future events; any event after the prediction point; `fraud_review_flag` set after the point; `ingestion_ts_utc`.
- [x] **P6.06** **Customer snapshot leakage review.** The snapshot was refreshed 2026-05-16 to 2026-07-03. So `lifetime_orders`, `lifetime_gmv_inr`, `days_since_last_purchase`, `return_rate_12m`, `avg_discount_pct`, `churn_180d_label`, and likely `loyalty_tier` and `customer_segment` describe the customer **after** many journeys. **Default: exclude them.** Allowed customer features: `signup_date` (→ tenure at prediction point), `city_tier`, `state`/`region`, `annual_income_band`, `preferred_language`, `preferred_device`, `acquisition_channel`, `app_user_flag`. Derive "prior orders" **only** from journey orders with timestamp strictly before the prediction point. Run a **demonstration ablation** (not used in the final model) showing how much test AUC inflates if leaky fields are added, and put it in the report as evidence for the choice.
- [x] **P6.07** **Sensitive/design features:** `gender` and `age` are **not** model features (S20); keep them only for diagnostics. `experiment_group` and `personalisation_consent` are excluded from the main model (they encode the selection mechanism); test as an ablation and document.
- [x] **P6.08** **Anonymous journeys:** keep them; customer features are structurally missing, so add an `is_anonymous` indicator and use train-fitted handling. This is not outcome imputation.
- [x] **P6.09** **Repeat-customer dependence:** quantify share of test customers who also appear in train/validation; plan subgroup reporting for new vs returning customers; use customer-grouped bootstrap for CIs; discuss in report.
- [x] **P6.10** **Preprocessing pipeline** (`sklearn` Pipeline/ColumnTransformer): imputation, rare-category grouping, one-hot/target-free encoding, scaling for the baseline. **All fit on train only.** Resampling (if used) only inside training. Feature selection (if any) only on train.
- [x] **P6.11** **Leakage unit tests** (`tests/test_leakage.py`): every feature timestamp ≤ prediction point; banned columns absent; split dates non-overlapping; preprocessing objects fit only on train rows; model table has one row per `journey_id`.
- [x] **P6.12** `notebooks/06_model_dataset.ipynb` + `tests/test_gate_p6.py`.

**GATE 6:** model table with one row per journey, declared prediction point, split counts, feature catalogue with decisions, leakage tests passing. **Test labels not yet used.**

---

## PHASE 7: Train, tune, calibrate, set threshold

**Goal:** a frozen model and threshold, chosen using train and validation only.

- [x] **P7.01** **Reference baselines:** (a) predict train prevalence for everyone; (b) **logistic regression** (proper baseline). Record validation PR-AUC, ROC-AUC, Brier.
- [x] **P7.02** **Non-linear model(s):** gradient boosting (LightGBM / XGBoost / HistGradientBoosting); optionally Random Forest. Fixed seed.
- [x] **P7.03** **Imbalance handling:** report prevalence first. Compare (i) none, (ii) class weights, (iii) resampling **inside train only**. Pick by validation PR-AUC **and** calibration. Note that class weighting/resampling distort probabilities, so calibration is mandatory.
- [x] **P7.04** **Tune on validation data only** (small random/Bayesian search). Log every trial in `outputs/models/tuning_log.csv`. Never look at test labels.
- [x] **P7.05** **Calibration:** fit a calibrator (isotonic or Platt) on validation predictions (consider a time-ordered half-split of validation to avoid optimism). Report Brier before/after and reliability curve.
- [x] **P7.06** **Business-cost threshold:** declare in ₹ a cost matrix, e.g. *cost of intervening on a journey* (offer/discount/message), *margin value of a converted journey × assumed incremental effect*, *margin lost by not intervening on a would-be-buyer*. Use observed average margin per order from data; if costs are assumed, say so and show **sensitivity to the cost ratio**. Choose the threshold that **minimises expected cost on validation**; plot the cost curve; compare against "intervene on none" and "intervene on all".
- [x] **P7.07** **Freeze:** save model, calibrator, pipeline, threshold, feature list, seed, package versions, data hash into `outputs/models/` with a `model_manifest.json` and a hash of the config. Record in the progress log that the test set was **not** touched.
- [x] **P7.08** `notebooks/07_modelling.ipynb` + `tests/test_gate_p7.py` (manifest exists; model reloads and reproduces validation predictions exactly).

**GATE 7:** frozen artifacts and threshold; validation-only evidence; test untouched.

---

## PHASE 8: Final test evaluation, subgroups, explainability

**Goal:** one honest, final evaluation. (Deliverable E, part 2; model card; predictions table.)

- [x] **P8.01** Score the **test set once** with the frozen model. Metrics: **PR-AUC, ROC-AUC, Brier, calibration curve and ECE**, with bootstrap 95% CIs (resample **customers**, not rows).
- [x] **P8.02** Compare against baseline and prevalence baseline; compare validation vs test to show **time drift**; comment on degradation.
- [x] **P8.03** **Cost at the frozen threshold on test:** confusion matrix, precision, recall, expected ₹ cost vs "none" and "all". Do **not** re-tune the threshold on test.
- [x] **P8.04** **Subgroup diagnostics** by **region, device, gender, age band**: n, positives, prevalence, PR-AUC, ROC-AUC, Brier, calibration-in-the-large, FPR, FNR at threshold, each with CI. Flag groups with n < 200 or positives < 30 as **indicative only** (S16). Add new vs returning customers (P6.09). Comment on any material gaps and what they would mean for fairness.
- [x] **P8.05** **Explainability:** permutation importance (on validation or test) + SHAP (global summary, a few dependence plots, 2 to 3 local examples). **Leakage smell test:** if one feature dominates implausibly, stop and investigate.
- [x] **P8.06** **Predictions table** `outputs/predictions/test_predictions.csv` (+ parquet): `journey_id, customer_id, prediction_ts, split, predicted_probability (calibrated), raw_score, predicted_label, decision_threshold, actual_converted_within_7d, model_version, seed`. Also write the threshold to `outputs/predictions/decision_threshold.json`.
- [x] **P8.07** **Reproducibility proof:** re-run the scoring script from saved artifacts; the predictions file hash must match.
- [x] **P8.08** **Model card (one page)** `report/model_card.md`: intended use, who/what it is **not** for, data window, features used, performance (with CIs), calibration, subgroup findings, limitations (repeat customers, snapshot features excluded, synthetic data, drift), monitoring plan (PSI drift, monthly calibration check, subgroup tracking, retrain triggers, champion/challenger).
- [x] **P8.09** `notebooks/08_final_evaluation.ipynb` + `tests/test_gate_p8.py` (predictions table has all test journeys exactly once; threshold present; hash matches).

**GATE 8:** test evaluated once; subgroup and explainability done; predictions table and model card produced.

---

## PHASE 9: Budget optimisation and scenarios

**Goal:** a constrained, defensible next-quarter allocation. (Deliverable F.)

- [ ] **P9.01** **Baseline window:** the last 90 observed days (expected 2026-04-02 to 2026-06-30 inclusive, as confirmed in P1.10). Compute **total paid spend** and each paid channel's share `s_c` (**paid channels only**, S10).
- [ ] **P9.02** **Spend of record:** choose between channel-region `spend_inr` (finance mart) and campaign `actual_spend_inr`. Reconcile them for the window, and declare the choice. **Missing spend is not zero (S3):** fill from the other source for the same channel-day if possible, else keep missing, and run a sensitivity both ways. Log.
- [ ] **P9.03** **Compute bounds** (interpretation: ±30% is **relative to the channel's own share**; log this assumption):
  `lower_c = max(0.08, 0.70 × s_c)` and `upper_c = 1.30 × s_c`, with `Σ shares = 1`.
  Show a table. **Check feasibility** (`Σ lower ≤ 1 ≤ Σ upper`). Also compute the ₹ bounds from total spend.
- [ ] **P9.04** **Define the objective explicitly:** maximise **expected next-quarter return-adjusted contribution margin** across paid channels, `Σ_c f_c(spend_c)`, where `f_c` are response curves (total spend is fixed, so this is equivalent to maximising contribution ROAS). Also compute alternatives for sensitivity: return-adjusted revenue and gross revenue.
- [ ] **P9.05** **Outcome series per channel (and channel-region):** build return-adjusted contribution margin by (business purchase date, channel, region) from journey orders credited under the chosen attribution method (from P4.10), joined to channel-region-day spend. Declare the method; repeat with the other methods for sensitivity.
- [ ] **P9.06** **Response curves with diminishing returns** (e.g., power/log-log with elasticity < 1, or saturating Hill curve) per paid channel, with controls: festival flag, competitor intensity, weather flag, region, day-of-week/trend. Caveat **confounding** (spend tends to follow demand) and use holdout/incrementality evidence (P5.10) to temper platform-type claims. Report fit quality and parameter uncertainty (bootstrap).
- [ ] **P9.07** **Validate curves:** train on earlier data, test on the last 90 days; check concavity and non-negative marginal return; **do not extrapolate beyond the observed spend range** (cap any channel's shift to the range supported by data).
- [ ] **P9.08** **Solve the optimisation** (SLSQP/cvxpy, multiple starts). **Programmatic constraint checks** on the solution: total = baseline total (±₹1), every share within `[lower_c, upper_c]`, every share ≥ 8%, only paid channels. Report binding constraints.
- [ ] **P9.09** **Three scenarios** (total spend **identical** in all three): **Baseline**, **Conservative** (maps to the data's `Constrained` periods: lower demand/returns higher/response weaker), **Festival-surge** (anchored on observed `Festival Surge` days and `festival_period_flag`: higher demand and conversion, CPA pressure). Define each scenario's assumptions numerically from data. Output allocation, expected contribution margin, uplift vs the current allocation, with intervals. Note that the next quarter may not contain festivals, so festival-surge is a what-if.
- [ ] **P9.10** **Region split within channel:** declare a rule (e.g., proportional to regional marginal return within channel, subject to `[0.7×, 1.3×]` of the region's last-90-day share, or hold region mix). **Customer-experience guardrails (S11):** do not increase spend where page load, app crash rate, cancellations, support contacts or payment failures are materially worse; flag any region where the optimiser wants to.
- [ ] **P9.11** **Sensitivity analysis:** elasticity ±, margin ±, attribution method (last-touch/linear/position), spend-of-record choice, missing-spend treatment, objective choice, response-curve family. Use Monte Carlo/bootstrap draws and report **the share of draws in which the recommended allocation beats the current one**, plus a tornado chart. If the recommendation is not robust, recommend a **smaller, staged shift** and say why.
- [ ] **P9.12** **Recommendation table:** channel, current share and ₹, proposed share and ₹, change %, binding constraint (if any), expected contribution-margin impact range, confidence.
- [ ] **P9.13** `notebooks/09_budget_optimisation.ipynb` + `tests/test_gate_p9.py` (constraint checks pass for all three scenarios; totals identical).

**GATE 9:** feasible allocations for 3 scenarios; constraints verified by code; sensitivity shows robustness (or a staged plan).

---

## PHASE 10: Executive recommendations (exactly three)

**Goal:** translate evidence into three actionable, measurable interventions. (Deliverable G.)

- [ ] **P10.01** List 6 to 10 candidate interventions from Phases 3 to 9 (budget shift, measurement fix, personalisation redesign, checkout/payment friction, early-journey targeting, region guardrails, etc.).
- [ ] **P10.02** Score each on impact (₹), confidence, effort, risk. Choose **exactly three** and rank them.
- [ ] **P10.03** For **each**, write: **Evidence** (numbers with source phase/table); **Expected impact range** (low to high ₹ per quarter, with assumptions); **Implementation owner** (a role, e.g., Head of Performance Marketing, Head of Finance Analytics, Product Lead, Checkout); **Risk / guardrail** (what could go wrong and the stop-condition); **Measurable success criterion** (metric, threshold, measurement method, date).
- [ ] **P10.04** Check consistency with S10 to S12 and the limitations (attribution ≠ causal; consent bias; synthetic data). At least one recommendation should address **measurement credibility** (e.g., unified attribution plus a proper experiment).
- [ ] **P10.05** Language audit (S6) and plain-English review: a finance director must understand each in under a minute.
- [ ] **P10.06** Save to `report/recommendations.md`; add numbers to the ledger.

**GATE 10:** exactly three recommendations, all fields complete, traceable to evidence.

---

## PHASE 11: Deliverables packaging

**Goal:** everything required by the brief (§8), in final form.

- [ ] **P11.01** **Notebooks/scripts:** run top-to-bottom from a fresh kernel; numbered `00` to `10`; `Makefile` or `run_all.sh`; `README.md` with run order, environment, seed, expected runtime, and where outputs land.
- [ ] **P11.02** **Analysis report (≤ 15 pages main body):** outline: executive summary; data & quality (A); funnel/cohort/segments (B); attribution & reconciliation (C); experiments (D); conversion model (E); budget (F); recommendations (G); limitations & ethics. Appendix: data dictionary (cleaned), full DQ log, extra tables, references. Every chart: title, units (INR), labelled money type. Verify page count by exporting to PDF.
- [ ] **P11.03** **Executive deck (6 to 8 slides):** suggested storyline: (1) decision and answer; (2) why platform numbers can't be trusted as-is; (3) attribution view; (4) personalisation: real effect; (5) early-journey model and how to use it; (6) budget recommendation and scenarios; (7) the three actions (owner, guardrail, success metric); (8) risks and next steps. One message per slide. Verify slide count.
- [ ] **P11.04** **Predictions table + threshold** final (from P8.06) with a short schema description.
- [ ] **P11.05** **Model card (1 page)** final; verify it fits one page.
- [ ] **P11.06** **Data-quality log** final: every correction, exclusion and assumption has an ID, table, rows affected, rationale, impact.
- [ ] **P11.07** **Environment file** (`requirements.txt`, pinned) final.
- [ ] **P11.08** **Numbers ledger check:** every number in the report and deck exists in `numbers_ledger.csv` with its source file. Fix any mismatch.
- [ ] **P11.09** `tests/test_gate_p11.py` (deliverables exist; page/slide counts within limits; ledger complete).

**GATE 11:** all six deliverables exist and meet size limits.

---

## PHASE 12: Final QA and sign-off

- [ ] **P12.01** **Fresh-environment reproduction:** new virtual env → install → run all → compare test-prediction file hash and key metrics with the delivered ones. Must match.
- [ ] **P12.02** **Business-rule compliance audit:** go through S1 to S20 one by one and write the evidence (file/line/test) for each in `outputs/logs/compliance_checklist.md`.
- [ ] **P12.03** **Test-set discipline audit:** confirm from the progress log that test labels were first used in P8.01.
- [ ] **P12.04** **Constraint audit (Phase 9):** re-verify total spend equality, ±30% band, 8% floor, paid-only, for all three scenarios.
- [ ] **P12.05** **Deliverables inventory** against brief §8 (6 items) with file paths.
- [ ] **P12.06** **Ethics and language audit:** sensitive features, subgroup discussion, synthetic-data statement, association/attribution/causal wording.
- [ ] **P12.07** **Final summary to the user** (plain language): what was done, headline results, the three recommendations, known limitations, assumptions made, and **open questions for the user**.

**GATE 12 = PROJECT COMPLETE.**

---

## Appendix A: Decisions the agent must declare (and where)

| # | Decision | Declared in | Default if no guidance |
|---|---|---|---|
| D1 | Business date basis (UTC vs IST) | P2.06 | IST (Asia/Kolkata); confirm by reconciliation |
| D2 | Money definitions (gross, net, return-adjusted) | P3.02 | As in P3.02 |
| D3 | Attribution credit eligibility and edge cases | P4.02 | All events carrying a channel; per-order credit |
| D4 | Region allocation for campaign data | P2.13 | By region share of campaign sessions/clicks; targeted region if specific |
| D5 | Prediction point | P6.01 | First `product_view` |
| D6 | Handling of last-7-days label window | P6.03 | Keep if no censoring evidence; else document/exclude |
| D7 | Cost matrix for threshold | P7.06 | Data-derived average margin; assumed intervention cost with sensitivity |
| D8 | Practical-significance threshold | P5.08 | Break-even vs assumed treatment cost |
| D9 | Spend of record + missing-spend rule | P9.02 | Finance-mart `spend_inr`; cross-fill; never zero |
| D10 | ±30% interpretation | P9.03 | Relative to each channel's own share |
| D11 | Scenario definitions | P9.09 | Anchored on data's budget_scenario partitions |
| D12 | Attribution method feeding optimisation | P4.10/P9.05 | Chosen with justification; others as sensitivity |

## Appendix B: Open questions to raise with the user in the final summary

1. The brief's Section 9 ends with an **empty bullet** (".") that may be a truncated requirement.
2. Dictionary inconsistencies (20,343 converted journeys vs 20,343 orders vs 37 or 234 multi-purchase journeys). Report what the data shows.
3. Whether **Email** is paid media for the ±30%/8% rule (this plan treats the 5 channels in the campaign table as paid).
4. Business-provided costs for the threshold and practical significance (this plan uses assumptions plus sensitivity).
5. Confirmation that ±30% is relative to each channel's own share.