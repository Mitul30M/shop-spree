<!-- Verbatim copy of the "PHASE 2" section of PLAN.md (source: docs/plan/plan.MD).
     Do not edit wording. Tick items in PLAN.md, not here.
     Path mapping: docs/decisions/ADR-001-repository-layout.md -->

## PHASE 2: Cleaning and relational model

**Goal:** analysis-ready tables, correct grain, every row accounted for. (Deliverable A.)

- [ ] **P2.01** **Explicit mapping tables** in `config/mappings/`: `gender_map.csv` (→ Male, Female, Non-binary, Prefer not to say), `region_map.csv` (→ North, South, East, West, Central, North-East), covering **every** raw variant seen in P1.04. Unmapped values → raise an error, never guess. Apply to both customer and channel-region tables.
- [ ] **P2.02** **Customers:** keep the latest `record_updated_ts_utc` per `customer_id` → `customer_dim` (**expected 75,000 rows**). Keep the older versions in `customer_history` (150 rows). Log counts.
- [ ] **P2.03** **Touchpoints:** drop duplicate `touchpoint_id` keeping latest `ingestion_ts_utc` (**expected −700 rows → 372,260**). First **prove** the duplicates differ only in `ingestion_ts_utc`. Log.
- [ ] **P2.04** **Campaign-day:** deduplicate (`performance_date`, `campaign_id`) keeping latest `record_loaded_ts_utc` (**expected −80 → 17,125**). Prove metrics were identical first. Log.
- [ ] **P2.05** **Channel-region-day:** normalise region; assert the key is now unique and rows = 30,660. Keep `spend_inr` nulls as `NaN` plus an `is_spend_missing` flag. Do not impute.
- [ ] **P2.06** **Timestamps and business date:** parse `event_timestamp` (UTC) → `event_ts_utc`, `event_ts_ist` (Asia/Kolkata), `event_date_ist`, `event_date_utc`. Test which date basis best reconciles touchpoint events to campaign-day reported volumes (e.g., click events per campaign-day vs `clicks`/`landing_page_sessions`) and to channel-region `total_orders` by purchase date. **Declare the business-date rule in the data-quality log.** Keep `event_date_reported` for audit only.
- [ ] **P2.07** **Implausible values policy:** ages outside 18 to 80 → set to `NaN` in `age_clean` (keep original `age`); do not drop customers. Negative contribution margin is **real** (heavy discounts), so keep it. Log each rule and count.
- [ ] **P2.08** **Missingness policy table** (`outputs/tables/missingness_policy.csv`): for every column with nulls say *structural (keep) / error (flag) / fill (how)*. Structural nulls kept as nulls: never-purchaser fields, purchase-only fields, Paid-Search-only fields, test-cell-only fields. **Outcome fields are never imputed (S3).**
- [ ] **P2.09** **Journey table** (1 row per `journey_id`): `customer_id` (verified single), first/last event time, `n_events`, `n_sessions`, set of channels, first-touch channel, last-touch channel, `converted_within_7d` (validated constant), `n_purchase_rows`, `n_orders`, summed order value / discount / margin, `any_return`, `any_payment_failure`, region, device, platform, experiment_group, `is_anonymous`, `festival_flag`. Assert **120,000 rows**.
- [ ] **P2.10** **Order table** (1 row per `order_id`): assert **20,343 rows**; link to `journey_id`; flag journeys with 2+ orders.
- [ ] **P2.11** **Session table** (1 row per `session_id`) for session-level funnels and session CVR.
- [ ] **P2.12** **Calendar dimension:** one row per date with `festival_period_flag`, `weather_disruption_flag`, `budget_scenario` (check these are constant across channel/region within a date; if not, document). Name the data's `Constrained` scenario as the "conservative" analogue and say so in the log.
- [ ] **P2.13** **Join integrity tests:** (a) journey → customer left join: row count unchanged, report matched % and anonymous %; (b) touchpoint → campaign-day on (`campaign_id`, business date): report coverage % and unmatched rows; (c) purchases → channel-region-day on (purchase date, channel, region): report coverage %. Region allocation for campaign-day → region **requires a declared rule**; declare it now (default: allocate by the region's share of the campaign's sessions/clicks in the journey data; if a campaign has `target_region != All India`, assign fully to that region).
- [ ] **P2.14** **Row reconciliation table** `outputs/audit/row_reconciliation.csv`: table, rows in, rows out, rows removed, reason, DQ-log ID. Every row must be accounted for.
- [ ] **P2.15** Save all clean tables to `data/clean/*.parquet`; write a cleaned data dictionary (appendix material) to `outputs/tables/clean_data_dictionary.csv`.
- [ ] **P2.16** `notebooks/02_cleaning.ipynb` + `tests/test_gate_p2.py`: key uniqueness for every clean table, expected row counts, no unmapped categories, no zero-filled spend, order count = 20,343. Make it pass.

**GATE 2:** all clean tables exist with asserted grain; reconciliation table has no unexplained rows; DQ log lists every material change; gate tests pass.
