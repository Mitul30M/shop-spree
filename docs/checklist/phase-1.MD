<!-- Verbatim copy of the "PHASE 1" section of PLAN.md (source: docs/plan/plan.MD).
     Do not edit wording. Tick items in PLAN.md, not here.
     Path mapping: docs/decisions/ADR-001-repository-layout.md -->

## PHASE 1: Raw data audit (profile before touching)

**Goal:** know exactly what is wrong with the data before changing anything. Produces `outputs/audit/data_audit_report.md` (basis of deliverable A).

- [ ] **P1.01** Per table: dtypes, null count and %, distinct counts, min/max → `outputs/audit/schema_profile_<table>.csv`.
- [ ] **P1.02** **Key uniqueness tests** (raw): customer `customer_id`; touchpoint `touchpoint_id`; journeys (`journey_id` events per journey 1 to 7); campaign (`performance_date`+`campaign_id`); channel-region (`performance_date`+`channel`+`region`) **before and after** region normalisation. Record duplicate counts.
- [ ] **P1.03** **Verify every dictionary claim** and fill `outputs/audit/dictionary_claims_check.csv` with columns *claim, expected, observed, match (Y/N)*. Include at least: 150 duplicate customers; 700 duplicate touchpoint ids; 80 duplicate campaign-days; 4,485 never-purchasers; 15,655 anonymous events; 30.6% null `campaign_id` and only for Organic/Direct; 20,380 purchase rows; 20,343 distinct orders; 120,000 journeys; 96,139 converted rows; 37 vs 234 multi-purchase journeys; consent No/Unknown only in Control; scenario day counts 508/118/104; 30,660 = 730×42; spend null counts (92, 67); attributed revenue nulls (93); `event_date_reported` drift share; 24 region variants (customer) and 18 (channel-region); 16 gender spellings.
- [ ] **P1.04** **Categorical inventory:** list every raw distinct value (with counts) for `gender`, `region` (both tables), `state`, `channel` (all tables), `event_type`, `device_type`, `platform`, `experiment_group` (both tables), `personalisation_consent`, `budget_scenario`, `source_system`. Check campaign prefix ↔ channel consistency.
- [ ] **P1.05** **Timestamp audit:** parse all `*_ts_utc` and `event_timestamp` as UTC; count parse failures; check `event_timestamp` date vs `event_date_reported`; list drift distribution (−2…+2 days); confirm date ranges per table; check that no events fall outside 2024-07-01 to 2026-07-01 UTC.
- [ ] **P1.06** **Referential integrity:** touchpoint `customer_id` ∈ customers (and share null/anonymous); touchpoint `campaign_id` ∈ campaigns (and nulls only for Organic/Direct); each journey has **one** `customer_id` (or all null); each `session_id` belongs to one journey; touchpoint `channel` agrees with campaign table `channel` for the same `campaign_id`.
- [ ] **P1.07** **Outcome-field structure:** confirm `converted_within_7d` is constant within a journey; purchase-only fields populated only on `purchase` rows; count journeys with 0, 1, 2+ purchase rows; count journeys **without any `product_view`**; count journeys where a purchase occurs **at or before** the first `product_view`.
- [ ] **P1.08** **Implausible values:** age outside 18 to 80; extreme or negative `order_value_inr` / `contribution_margin_inr`; `discount_value_inr` > `order_value_inr`; page load and crash outliers; `spend_inr` / `allocated_budget_inr` > 1.05. Only **list** them. Decisions come in Phase 2.
- [ ] **P1.09** **Organic/Direct spend check:** quantify spend carried by non-paid channels in channel-region and confirm campaign table has only the 5 paid channels.
- [ ] **P1.10** **Which dates are the last 90 observed days?** Find the max `performance_date` in channel-region and campaign tables; confirm both end 2026-06-30; compute window start (expected 2026-04-02, inclusive 90 days). Log it.
- [ ] **P1.11** Write `outputs/audit/data_audit_report.md` (plain language: what we found, how big, what we will do). Build `notebooks/01_data_audit.ipynb` that regenerates it.
- [ ] **P1.12** Write `tests/test_gate_p1.py` (claims-check file exists and has no unresolved rows; audit report exists) and make it pass.

**GATE 1:** every claim checked; every discrepancy logged; audit report written. No data modified yet.
