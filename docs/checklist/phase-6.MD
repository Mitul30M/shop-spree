<!-- Verbatim copy of the "PHASE 6" section of PLAN.md (source: docs/plan/plan.MD).
     Do not edit wording. Tick items in PLAN.md, not here.
     Path mapping: docs/decisions/ADR-001-repository-layout.md -->

## PHASE 6: Modelling dataset and leakage design

**Goal:** a leak-free one-row-per-journey table and splits. (Deliverable E, part 1.)

- [ ] **P6.01** **Declare the prediction point:** the **first `product_view` event** in a journey (ordered by `event_timestamp`, tie-break `touchpoint_id`). Write the rule in the DQ log and model card draft.
- [ ] **P6.02** **Eligibility:** keep journeys that **have** a `product_view` and where no purchase happens at/before it. Count and log excluded journeys, and report their conversion rate (so exclusion bias is visible).
- [ ] **P6.03** **Label:** `converted_within_7d` at journey level (validated constant). Check **right-censoring**: journeys whose prediction point is within 7 days of the end of data (~25 to 30 Jun 2026). Does their conversion rate drop vs earlier weeks? Declare handling (keep if not censored; otherwise document or exclude).
- [ ] **P6.04** **Temporal split** by prediction-point business date: train 2024-07-01 to 2025-12-31; validation 2026-01-01 to 2026-03-31; test 2026-04-01 to 2026-06-30. Report rows, positives and prevalence per split. Assert no date overlap.
- [ ] **P6.05** **Feature catalogue** `outputs/tables/feature_catalogue.csv`: every candidate feature with *source column, available at prediction point (Y/N), leakage risk, decision, reason*.
  - **Allowed (examples):** events **up to and including** the prediction point: first-touch channel, channels so far, number of events/sessions so far, time since first event, hour and day-of-week (IST), device, platform, region_observed, product_category at the product view, festival flag for the date, whether the journey already had a payment failure *before* the point, customer **static** attributes (below), campaign attributes of touches so far (objective, creative type, bid strategy).
  - **Banned:** `converted_within_7d` and anything derived from it; all purchase-only fields (`order_*`, `discount_value_inr`, `contribution_margin_inr`, `returned_within_30d`); `touch_position` (needs journey end); `attribution_credit_*` (needs total touches); total journey length or number of future events; any event after the prediction point; `fraud_review_flag` set after the point; `ingestion_ts_utc`.
- [ ] **P6.06** **Customer snapshot leakage review.** The snapshot was refreshed 2026-05-16 to 2026-07-03. So `lifetime_orders`, `lifetime_gmv_inr`, `days_since_last_purchase`, `return_rate_12m`, `avg_discount_pct`, `churn_180d_label`, and likely `loyalty_tier` and `customer_segment` describe the customer **after** many journeys. **Default: exclude them.** Allowed customer features: `signup_date` (→ tenure at prediction point), `city_tier`, `state`/`region`, `annual_income_band`, `preferred_language`, `preferred_device`, `acquisition_channel`, `app_user_flag`. Derive "prior orders" **only** from journey orders with timestamp strictly before the prediction point. Run a **demonstration ablation** (not used in the final model) showing how much test AUC inflates if leaky fields are added, and put it in the report as evidence for the choice.
- [ ] **P6.07** **Sensitive/design features:** `gender` and `age` are **not** model features (S20); keep them only for diagnostics. `experiment_group` and `personalisation_consent` are excluded from the main model (they encode the selection mechanism); test as an ablation and document.
- [ ] **P6.08** **Anonymous journeys:** keep them; customer features are structurally missing, so add an `is_anonymous` indicator and use train-fitted handling. This is not outcome imputation.
- [ ] **P6.09** **Repeat-customer dependence:** quantify share of test customers who also appear in train/validation; plan subgroup reporting for new vs returning customers; use customer-grouped bootstrap for CIs; discuss in report.
- [ ] **P6.10** **Preprocessing pipeline** (`sklearn` Pipeline/ColumnTransformer): imputation, rare-category grouping, one-hot/target-free encoding, scaling for the baseline. **All fit on train only.** Resampling (if used) only inside training. Feature selection (if any) only on train.
- [ ] **P6.11** **Leakage unit tests** (`tests/test_leakage.py`): every feature timestamp ≤ prediction point; banned columns absent; split dates non-overlapping; preprocessing objects fit only on train rows; model table has one row per `journey_id`.
- [ ] **P6.12** `notebooks/06_model_dataset.ipynb` + `tests/test_gate_p6.py`.

**GATE 6:** model table with one row per journey, declared prediction point, split counts, feature catalogue with decisions, leakage tests passing. **Test labels not yet used.**
