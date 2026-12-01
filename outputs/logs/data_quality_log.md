# Data-quality log

Append-only record of every material correction, exclusion, assumption, decision and
discrepancy. Format and rules: `AGENTS.md` §11 and `docs/decisions/ADR-002-working-conventions.md`.

- IDs are sequential (`DQ-001`, `DQ-002`, …) and never reused.
- Never rewrite an old entry; add a new one that references it.
- Every entry must name the rows affected and the evidence file.

---

### DQ-001 | Phase 0 | docs | ASSUMPTION
- What: Did not duplicate the case brief or the four data dictionaries into `docs/`.
- Rows affected: 0 (documentation only)
- Why: `ADR-001` keeps the brief at the repo root and the dictionaries in `data/cols/`; a second copy would drift from the original.
- Impact: P0.01's intent (one canonical reference) is met; every path is recorded in the ADR.
- Evidence: `docs/decisions/ADR-001-repository-layout.md`

### DQ-002 | Phase 0 | touchpoint | DISCREPANCY
- What: `event_timestamp` is not uniformly ISO-8601 UTC text. 335,571 rows end in `Z`, 29,961 end in `+05:30`, and 7,428 were Excel date cells with no offset.
- Rows affected: 37,389 of 372,960 (10.03%)
- Why: Source exports mix timezone conventions; the dictionary's "ISO 8601 UTC text" claim holds for only ~90% of rows.
- Impact: P1.05 must parse with `utc=True` and report the distribution; P2.06 must declare how naive values are interpreted. Interim parquet stores the 7,428 cells as naive ISO text without inventing an offset.
- Evidence: `outputs/audit/event_timestamp_formats.csv`, `outputs/audit/interim_serialisation.csv`

### DQ-003 | Phase 1 | customer + channel_region_daily | DECISION
- What: Categorical normalisation of `region` and `gender` will be a **relabel**, not a dedupe. Mapping is `strip()` + `title()` against an explicit accepted-value file; no row is dropped or merged.
- Rows affected: `channel_region_daily.region` 99 of 30,660 (0.32%); `customer.region` 343 of 75,150 (0.46%); `customer.gender` 16 spellings of 75,150 rows.
- Why: The 24 customer region spellings and 18 channel-region spellings are case/whitespace variants of the same 6 regions. Normalising creates **0 key collisions** — max 1 row per (`performance_date`, `channel`, canonical region) across all 730 dates — so no dedupe is required.
- Impact: Phase 2 must assert a row-count delta of exactly 0 for region cleaning, and must validate against the **union** of both tables' accepted spellings (`customer.region` carries UPPERCASE variants that `channel_region_daily.region` never uses: 24 = 6x4 vs 18 = 6x3). Validation must raise on any unmapped value.
- Evidence: `outputs/audit/categorical_inventory.csv`, `outputs/audit/key_uniqueness.csv`, `visualizations/phase1_region_spelling_variants.png`


### DQ-004 | Phase 1 | touchpoint | DISCREPANCY
- What: 10,661 touchpoint rows have `channel` = Organic or Direct but carry a `campaign_id` whose campaign belongs to a paid channel. Paid-channel rows show zero disagreement.
- Rows affected: 10,661 of 258,704 rows with a non-null `campaign_id` (4.12%); 10,661 of 124,917 Organic/Direct rows (8.53%).
- Why: Non-paid sessions are tagged with paid campaign ids. The direction is one-sided (R07 = 0 violations among 248,043 paid rows), so this is a systematic tagging rule, not corruption.
- Impact: Attribution must key on `touchpoint.channel`, never on the campaign's channel. Joining touchpoints to campaigns on `campaign_id` would move 10,661 organic/direct events into paid channels and inflate paid-attributed revenue. Also note the converse of C15: all null `campaign_id` are Organic/Direct, but not all Organic/Direct rows are null.
- Evidence: `outputs/audit/referential_integrity.csv` (R07, R08)

### DQ-005 | Phase 1 | touchpoint | DISCREPANCY
- What: 45,683 journeys (38.07%) contain no `product_view` event, so they have no prediction point under the S7 definition (first `product_view`).
- Rows affected: 45,683 of 120,000 journeys; 2,036 of those also contain a purchase (1.70% of all journeys).
- Why: The journey event mix varies; many journeys consist only of impressions, clicks or landing views.
- Impact: The modelling population is 74,317 journeys, not 120,000, and the exclusion is not random — 43,647 excluded journeys never convert while 2,036 do. Phase 6 must report the modelling population and its base rate explicitly. The 2,036 converting-but-unscoreable journeys need a documented fallback (different prediction point, or exclusion with coverage stated).
- Evidence: `outputs/audit/outcome_structure.csv`

### DQ-006 | Phase 1 | touchpoint | CORRECTION
- What: The 7,428 `event_timestamp` cells with no timezone offset are **IST wall-clock** times, not UTC. This resolves the open question in DQ-002.
- Rows affected: 7,428 of 372,960 (1.99%)
- Why: Read as IST they agree with `event_date_reported` on 99.64% of those rows; read as UTC, on 76.05%. Known-offset rows reconcile at 99.59%, so IST sits at the same noise level. Concrete proof: an offset-less `2025-11-17T04:13:38` is reported as `2025-11-16`, which is only consistent with 04:13 IST = 22:43 UTC on the 16th.
- Impact: Parse rule is explicit offsets honoured, offset-less read as `Asia/Kolkata` (`shopsphere.timeutils.parse_event_timestamp`). Consequences: (a) `event_date_reported` drift is **0.41%**, not the dictionary's ~0.9% — C26 therefore fails verification; (b) under the correct rule **0** events fall outside 2024-07-01..2026-06-30 UTC, whereas the naive-as-UTC rule manufactured 4; (c) journeys where a purchase appeared to precede the first `product_view` fall from 259 to 0.
- Evidence: `outputs/audit/naive_timestamp_zone_test.csv`, `outputs/audit/reported_date_drift.csv`, `outputs/audit/dictionary_claims_check.csv` (C26), `visualizations/phase1_naive_timestamp_reconciliation.png`

### DQ-007 | Phase 1 | customer | DISCREPANCY
- What: Every customer snapshot row was written between 2026-05-16 and 2026-07-03 (`record_updated_ts_utc`). The table is an as-of-mid-2026 snapshot, not a historical record.
- Rows affected: 75,150 of 75,150 (100%)
- Why: The source exports the current customer state with 150 customers carrying two versions inside that window.
- Impact: All time-varying customer fields (`lifetime_*`, `days_since_last_purchase`, `return_rate_12m`, `avg_discount_pct`, `churn_180d_label`, and by default `loyalty_tier` and `customer_segment`) describe customers *after* the 2024–2025 events being modelled. They are banned as features for early journeys (S7) and would leak the future if used. Static fields (gender, region, signup cohort, acquisition channel) remain usable.
- Evidence: `outputs/audit/timestamp_audit.csv`, `outputs/audit/date_ranges.csv`

### DQ-008 | Phase 1 | touchpoint | ASSUMPTION
- What: No business-date timezone has been declared in Phase 1. Both bases are recorded: UTC places all 372,960 events inside 2024-07-01..2026-06-30 (0 outside), while IST puts 192 events on 2026-07-01.
- Rows affected: 192 of 372,960 (0.05%) at the period boundary; the basis also shifts any near-midnight daily total.
- Why: `config/settings.yaml` declares IST as the default business timezone, but S15 requires choosing the basis that reconciles best, and that test is PLAN.md P2.06.
- Impact: Carried as an open decision. The choice affects daily totals near midnight, the definition of the last-90-observed-days window (P1.10/P9) and the train/validation/test boundaries (S8). Nothing is filtered on a date basis until P2.06 decides.
- Evidence: `outputs/audit/business_date_basis.csv`, `outputs/audit/date_ranges.csv`

### DQ-009 | Phase 1 | channel_region_daily + campaign_daily | DECISION
- What: The budget baseline window is **2026-04-02 to 2026-06-30 inclusive** (90 dates), ending on the maximum `performance_date` observed in both platform tables. Paid spend in the window is **INR 6,438,173.30** across the five paid channels.
- Rows affected: 3,780 channel-region rows in the window (90 dates x 42 rows), of which 2,700 are paid.
- Why: S10 fixes the next quarter's paid budget at the last 90 observed days. Both tables end on 2026-06-30 and all 90 dates fall in the **Baseline** `budget_scenario`, so the window is unambiguous and free of scenario mixing. The end date is taken from the data, not the calendar.
- Impact: This total is the fixed budget to be allocated in Phase 9; it is not rescaled to match any platform dashboard (S19). 12 paid rows in the window have null `spend_inr` (0.44%); they are **not** zero-filled. Filling only those rows from `allocated_budget_inr` raises the baseline to INR 6,455,215.04 (+0.26%), recorded as a sensitivity. Two channels are below the 8% floor on baseline share — **Display 7.67%** and **Email 4.52%** — so the floor, not the ±30% band, sets their lower bound.
- Evidence: `outputs/audit/budget_window.csv`, `outputs/audit/budget_window_summary.csv`, `outputs/audit/spend_by_channel.csv`

### DQ-010 | Phase 2 | customer + channel_region_daily | DECISION
- What: `gender` and `region` are normalised through explicit lookup files in `config/mappings/` (`gender_map.csv`, `region_map.csv`). Raw labels are retained beside the canonical ones as `gender_raw` / `region_raw`.
- Rows affected: `customer.gender` 16 spellings → 4 categories (368 rows relabelled); `customer.region` 24 spellings → 6 regions (343 rows relabelled); `channel_region_daily.region` 18 spellings → 6 regions (99 rows relabelled). 0 unmapped values; 0 nulls introduced.
- Why: S2/§8 require explicit CSV mappings and an error on unmapped values, never a regex guess. The two region columns do not share a raw set (`customer.region` carries UPPERCASE variants that `channel_region_daily.region` never uses), so one mapping file covers the union and both columns are validated against it.
- Impact: `apply_mapping` raises `ValueError` on any value outside the file, so a future extract with a new spelling stops the run instead of silently adding a seventh region. No key collisions are created: normalisation is a relabel, asserted to change 0 rows in the channel-region key (P2.05).
- Evidence: `config/mappings/gender_map.csv`, `config/mappings/region_map.csv`, `outputs/audit/mapping_application.csv`

### DQ-011 | Phase 2 | customer | EXCLUSION
- What: Kept the latest `record_updated_ts_utc` per `customer_id` in `customer_dim` (75,000 rows); moved the 150 superseded snapshots to `customer_history`.
- Rows affected: 150 of 75,150 (0.20%) moved, not deleted.
- Why: the table is a snapshot log, not a dimension. Keeping both versions double-counts 150 customers in every aggregate.
- Impact: `customer_id` is unique in `customer_dim`. For 149 of the 150 duplicated customers the two snapshots are identical apart from the timestamp; for **CUST0050000** `churn_180d_label` genuinely changed from 1 to 0 between two snapshots nine hours apart on 2026-06-03. That is direct evidence that these fields are time-varying as-of-mid-2026 state and must not be used as features for 2024–25 journeys (see DQ-007).
- Evidence: `outputs/audit/duplicate_proof.csv`, `outputs/audit/dedupe_counts.csv`, `data/cleaned/customer_history.parquet`

### DQ-012 | Phase 2 | touchpoint | EXCLUSION
- What: Dropped duplicate `touchpoint_id` rows, keeping the latest `ingestion_ts_utc`.
- Rows affected: 700 of 372,960 (0.19%) → 372,260 rows.
- Why: **proved** first that all 26 non-lineage columns are identical inside every duplicate group (`columns_differing = none`). The rows differ only in `ingestion_ts_utc`.
- Impact: event counts, journey composition and attribution credit are no longer inflated. The proof is an assertion inside `dedupe_touchpoint`, so a future extract whose duplicates differ in, say, `order_value_inr` raises instead of silently discarding a purchase.
- Evidence: `outputs/audit/duplicate_proof.csv`, `outputs/audit/dedupe_counts.csv`, `data/cleaned/touchpoint.parquet`

### DQ-013 | Phase 2 | campaign_daily | EXCLUSION
- What: Dropped duplicate (`performance_date`, `campaign_id`) rows, keeping the latest `record_loaded_ts_utc`.
- Rows affected: 80 of 17,205 (0.46%) → 17,125 rows.
- Why: **proved** first that all 22 non-lineage columns are identical inside every duplicate pair, including the metrics.
- Impact: because the duplicates carried **identical** spend, the raw table was counting that spend twice. `actual_spend_inr` is corrected from INR 55,465,620.74 to **INR 55,197,366.08** (−268,254.66, 0.48%); `attributed_revenue_7d_inr` from INR 114,415,548.85 to **INR 113,903,777.72** (−511,771.13, 0.45%). Any channel spend, ROAS or budget baseline computed on the raw table would have been 0.48% too high and would have looked plausible. This is the concrete form of the P1.02 inflation warning.
- Evidence: `outputs/audit/duplicate_proof.csv`, `outputs/audit/dedupe_counts.csv`, `data/cleaned/campaign_day.parquet`

### DQ-014 | Phase 2 | touchpoint | DECISION
- What: The **business date** of an event is its **UTC** calendar date (`business_date = event_date_utc`). This supersedes the IST default in `config/settings.yaml` and closes the open question in DQ-008.
- Rows affected: all 372,260 touchpoints receive `event_ts_utc`, `event_ts_ist`, `event_date_utc`, `event_date_ist`, `business_date`. **85,839 events (23.06%)** fall on a different IST date than UTC date — every event between 18:30 and 23:59 UTC.
- Why: reconciliation, not preference. Purchase events match `channel_region_daily.total_orders` **exactly on UTC**: 30,660 of 30,660 cells, 20,343 vs 20,343 orders, absolute difference **0**, correlation **1.0000**. On IST only 23,601 cells match, absolute difference **7,802 orders (38.4%)**, correlation 0.8177, and 11 cells appear that do not exist in the platform table. The campaign-volume test agrees: UTC correlation is higher for clicks (0.688 vs 0.632), impressions (0.296 vs 0.268) and landing views (0.217 vs 0.192), with zero orphan event dates against 42/41/5 under IST.
- Impact: an IST rule would have misplaced 7,802 of 20,343 orders into the wrong channel-region-day. `timezone.business` is now `UTC` in `config/settings.yaml`. Note this is **separate** from the parse rule: offset-less `event_timestamp` values are still read as IST wall-clock (DQ-006) because that is the source's local clock, not the business date. `event_date_reported` is retained for audit only and is never used for joins.
- Evidence: `outputs/audit/business_date_reconciliation.csv`, `config/settings.yaml`, `data/cleaned/touchpoint.parquet`

### DQ-015 | Phase 2 | customer | DECISION
- What: Ages outside 18–80 are set to null in a **new** `age_clean` column. The original `age` column is unchanged and no customer is dropped. Negative contribution margin is kept as a real business outcome, not corrected.
- Rows affected: 896 customers have no age at source and 160 have an age outside 18–80, so `age_clean` is null for **1,056 of 75,000** rows. Across the raw 75,150 snapshots the counts are 897 null and 161 out of range; the one extra of each sits in `customer_history`, so `customer_dim` + `customer_history` conserve the raw totals exactly.
- Why: P2.07 and S3. Out-of-range age is a data-quality problem with a cheap, reversible fix that loses nothing; negative margin is not a defect but the arithmetic result of a discount deeper than the margin, and it is a guardrail input (S11).
- Impact: `age` remains the audit value and `age_clean` the usable one, so any age-based diagnostic must state which it used. `age` is **never** a model feature (S20). Loss-making orders stay in the data and are reported. All 13 implausible-value checks now carry a recorded decision in `implausible_policy.csv`.
- Evidence: `outputs/audit/implausible_policy.csv`, `data/cleaned/customer_dim.parquet`

### DQ-016 | Phase 2 | all clean tables | DECISION
- What: Every column containing nulls is classified as `structural`, `error` or `fill`, with a stated action. **No column is filled.** Three are `error` and gain an explicit flag; twenty are `structural`.
- Rows affected: 23 null columns across `customer_dim`, `customer_history`, `touchpoint`, `campaign_day` and `channel_region_daily`. Flagged gaps: `channel_region_daily.spend_inr` (92 rows, `is_spend_missing`), `campaign_day.actual_spend_inr` (67, `is_actual_spend_missing`), `campaign_day.attributed_revenue_7d_inr` (93, `is_attributed_revenue_missing`).
- Why: S3 forbids imputing outcomes and forbids zero-filling spend or attributed revenue. Phase 1 showed the missingness is concentrated and meaningful, not random: purchase-only fields (94.5% of touchpoint rows), `campaign_id` on Organic/Direct (30.6%), anonymous `customer_id` (4.2%), Paid-Search-only ad metrics (79.6% of campaign-days), test-cell-only incrementality, and never-purchaser attributes (6.0% of customers).
- Impact: the `fill` category is empty by design — nothing in this dataset justifies imputation at the cleaning stage. `missingness_policy` raises if a null column has no recorded policy, so a new column cannot enter the clean model unclassified. Any later imputation must happen inside a train-only pipeline (S8) and must never touch an outcome field.
- Evidence: `outputs/tables/missingness_policy.csv`, `data/cleaned/campaign_day.parquet`, `data/cleaned/channel_region_daily.parquet`

### DQ-017 | Phase 2 | touchpoint | CORRECTION
- What: The Phase 1 findings "**37 journeys with two purchase rows**" and "**234 journeys where last-touch credit sums to 2**" were artefacts of duplicated touchpoint rows, not properties of journeys. After the P2.03 dedupe, **both counts are 0**.
- Rows affected: 37 duplicate purchase rows of 20,380 (0.18%); 234 journeys for the last-touch credit count.
- Why: each of the 37 journeys contained the **same `touchpoint_id` and the same `order_id` twice**, differing only in `ingestion_ts_utc` — i.e. they were part of the 700 duplicates removed in P2.03. Drop the duplicate and the "second purchase" disappears.
- Impact: `n_orders` per journey is 0 or 1 only, so one converting journey is exactly one order and the order table has **no multi-order journeys**. The dictionary claim C20 must not be repeated as evidence that some journeys contain multiple purchases. Purchase rows now equal distinct orders exactly: 20,343 = 20,343.
- Evidence: `data/cleaned/order.parquet` (`orders_in_journey` ≡ 1), `outputs/audit/duplicate_proof.csv`

### DQ-018 | Phase 2 | channel_region_daily | DISCREPANCY
- What: `festival_period_flag` is **identical** to the `Festival Surge` `budget_scenario`: the same 104 dates, with no overlap with Baseline or Constrained. Separately, `weather_disruption_flag` is **not** a date-level fact — it varies across the 42 channel-region cells within a date.
- Rows affected: festival 104 of 730 dates (14.2%); weather varies on 239 of 730 dates, with 0–8 of 42 cells disrupted per date.
- Why: the two festival-related fields encode the same information twice; the weather field is a channel-region-day attribute that was never date-constant.
- Impact: (a) **festival and scenario are perfectly confounded** — no analysis may claim to separate a "festival effect" from a "Festival Surge scenario effect", and they must not be used as independent covariates; (b) the calendar stores `any_weather_disruption` and `n_weather_disrupted_cells` as explicit aggregates, and weather must be joined at the channel-region-day grain, never at the date grain. The calendar also records `scenario_interpretation` (Constrained = "conservative" analogue, Festival Surge = "festival surge") because the source labels do not state what they mean.
- Evidence: `data/cleaned/calendar.parquet`, `data/cleaned/channel_region_daily.parquet`

### DQ-019 | Phase 2 | journey + order + session + calendar | DECISION
- What: Built the four derived grains and declared the campaign -> region allocation rule.
- Rows affected: `journey` 120,000 (one per `journey_id`); `order` 20,343 (one per `order_id`); `session` 140,552 (one per `session_id`); `calendar` 730 (one per date). No rows added or removed relative to their key grain.
- Why / conventions declared:
  - **Journey money sums over orders, not event rows.** A journey with no purchase is a **true zero** (it has no order, so it has no order value), which is not the same as a missing value and is not imputed.
  - `festival_flag` = 1 if **any** event in the journey falls on a festival date, because journeys can span days.
  - `any_payment_failure` is read across **all** events, because the source records the flag on `checkout_start`, never on purchase rows.
  - `session.journey_converted` carries the journey-level outcome onto each session; session CVR and journey CVR use different denominators and are not interchangeable.
  - **Campaign -> region allocation:** a campaign with a specific `target_region` is assigned **fully** to that region; an `All India` campaign is split by each region's share of that campaign's **sessions** in the journey data. Shares are asserted to sum to exactly 1 per campaign, so no spend is created or lost. 10 of 60 campaigns are `All India`.
- Impact: these are the grains every later phase reads. Money is conserved across journey, order and session (INR 97,458,099.72 in all three), and the allocation shares are the declared basis for any campaign-day -> region split.
- Evidence: `data/cleaned/journey.parquet`, `order.parquet`, `session.parquet`, `calendar.parquet`, `outputs/audit/campaign_region_allocation.csv`

### DQ-020 | Phase 2 | touchpoint | DISCREPANCY
- What: 9 touchpoint rows carry a `campaign_id` but do not join to `campaign_day` on (`campaign_id`, `business_date`): 258,234 rows tested, 258,225 matched (99.9965%), 9 unmatched.
- Rows affected: 9 of 372,260 (0.0024%).
- Why: every one of the 9 is an **Organic or Direct** event dated exactly **one day after** its campaign's last active `performance_date` (e.g. CMP_SO_003 ends 2025-03-30, the events are dated 2025-03-31). This is residual campaign tagging on non-paid sessions after the campaign stopped running — the same pattern as DQ-004.
- Impact: these rows are excluded from campaign-day joins (campaign-level metrics only). They remain in all event, journey, session, order and channel-region analysis, where their channel is Organic/Direct. No rescaling or back-dating is applied (S19).
- Evidence: `outputs/audit/join_integrity.csv` (J02)

### DQ-021 | Phase 3 | order | DECISION
- What: Money definitions for the whole project, established empirically rather than assumed. `order_value_inr` is **gross** — the discount is **not** netted out.
- Rows affected: 20,343 orders. Margin is below `order_value_inr − discount_value_inr` on **20,341 of 20,343 (99.99%)**, with a median implied cost of 84.00% of net. If the order value already netted the discount, margin would have to exceed net for most orders — the opposite of what the data shows.
- Why: every revenue, ROAS and margin number in the report depends on this. Subtracting the discount from an already-net figure would understate revenue by 22.18%.
- Impact / declared definitions:
  - **Gross revenue** = `order_value_inr` as booked (INR 97,458,099.72 total). This is the default meaning of "revenue" throughout.
  - **Net order value** = `order_value_inr − discount_value_inr` (INR 75,844,149.41) — what the customer pays before cost of goods.
  - **Contribution margin** = `contribution_margin_inr` as given (INR 11,256,519.76; 11.55% of gross). May be negative; 2,395 orders are loss-making.
  - **Return-adjusted revenue** = gross revenue excluding orders with `returned_within_30d = 1` (INR 89,318,747.53; 1,875 returned orders).
  - Two orders (`ORD00007810`, `ORD00017318`) have margin above net, implying a negative cost. They are 1 in 10,000 and are kept, not corrected.
- Evidence: `notebooks/phase-3-funnel-cohort-segments.ipynb` (money-definition cell), `data/cleaned/order.parquet`

### DQ-022 | Phase 3 | customer | CORRECTION
- What: The never-purchaser count in the deduplicated customer dimension is **4,478 of 75,000 (5.97%)**, not the 4,485 quoted in the brief and in claim C12.
- Rows affected: 7 customers. 4,485 was counted on the 75,150-row raw snapshot; seven of those rows were duplicate snapshots of the same never-purchasing customer, so dedupe (DQ-011) reduces the count to 4,478. The share is unchanged at 5.97% because both numerator and denominator shrink together.
- Why: the brief pairs a numerator from the 75,150-row table with the 75,000-row denominator. After dedupe only the 4,478 figure is internally consistent.
- Impact: mean lifetime GMV must be quoted per population. Including never-purchasers gives **INR 26,225.32**; over purchasers only it is **INR 27,890.57 (+6.3%)**. Mean lifetime orders 7.07 vs 7.52. The 4,478 non-buyers are spread across all seven acquisition channels (366–845 each) and are treated as a conversion opportunity, not as missing data (S3).
- Evidence: `outputs/tables/phase3_never_purchasers.csv`, `data/cleaned/customer_dim.parquet`

### DQ-023 | Phase 4 | touchpoint | DECISION
- What: Credit rules for all attribution methods, declared before any credit was computed.
- Rows affected: 95,980 converted events, of which **75,637 are credit-eligible** (2–5 per converted journey) and 20,343 purchase events are excluded. Credit is allocated over **20,343 orders**.
- Why / rules declared:
  1. **Credit-eligible = every event in a converted journey except `purchase`.** The conversion is the outcome being explained, not a touch. In this data the last event before purchase is always `checkout_start`, and its channel equals the purchase channel in 20,343 of 20,343 orders, so including `purchase` would double-credit the closing channel and make last-touch identical to "the channel that sold".
  2. **Ordering and tie-break**: `event_ts_utc`, then `touchpoint_id`. Zero duplicate (timestamp, id) pairs, so the order is deterministic.
  3. **Organic and Direct are credit-eligible.** They are excluded from *paid* reporting only. Excluding them from attribution would not remove their credit; it would silently redistribute it to paid channels.
  4. **Anonymous journeys are included** (530 of 20,343 converted journeys): credit attaches to a channel, not a person. They are excluded only from customer-level effect estimates.
  5. **One order per journey** after deduplication (DQ-017), so "per order" and "per converted journey" are the same population.
  - Position-based is 40% first / 40% last / 20% over the middle, with 1 touch → 100% and 2 touches → 50/50 (PLAN.md P4.03).
- Impact: every attribution number in Phase 4 and every later use of channel credit is reproducible from these five rules plus the touchpoint table.
- Evidence: `src/shopsphere/attribution.py`, `notebooks/phase-4-attribution.ipynb`

### DQ-024 | Phase 4 | touchpoint | DISCREPANCY
- What: The provided `attribution_credit_linear` and `attribution_credit_last_touch` columns are **journey-position weights, not order credit**, and cannot be summed by channel as an attribution input.
- Rows affected: all 372,260 touchpoint rows (95,980 in converted journeys).
- Why — three independent defects:
  1. **Wrong population**: provided last-touch sums to **120,000** and linear to **119,999.98** — the number of journeys, not the 20,343 orders. Every journey, converted or not, distributes one unit of credit.
  2. **Wrong denominator**: linear divides by every event *including* the `purchase` event, so weights are 1/3…1/6 rather than the 1/2…1/5 implied by the eligible touches, and the conversion is credited for causing itself.
  3. **Rounding**: credits are stored to six decimals, so 6,114 converted journeys sum to 0.999999 or 1.000002.
- Impact: credit is recomputed from the deduplicated touchpoints for every method (P4.01). The provided columns are retained for audit only. Summing them naively would overstate channel credit by a factor of 120,000 / 20,343 ≈ **5.9×**.
- Evidence: `outputs/tables/phase4_provided_vs_recomputed.csv`, `src/shopsphere/attribution.py`

### DQ-025 | Phase 4 | campaign_daily | DISCREPANCY
- What: `view_through_conversions` is **not** a subset of `attributed_conversions_7d` for every channel. Display reports **4,806 view-through conversions against 3,490 attributed conversions** — impossible if the dictionary's description ("conversions credited without a click") is to be read as a subset.
- Rows affected: all Display campaign-days (3,489 rows). The other four channels nest correctly (view-through 771–2,840 against attributed 3,665–9,494).
- Why: the two fields are not internally consistent for Display. Either the view-through figure includes conversions outside the attributed window, or one of the two columns is misaligned for that channel. The dictionary does not say.
- Impact: the level-2 waterfall **does not subtract view-through as a step**. Doing so would have produced a click-based conversion count of **−1,316** for Display and made a headline reconciliation number negative. View-through is reported separately (11,355 conversions, 38.61% of platform claims) as an upper-bound explanation of the gap, and the waterfall carries a single labelled residual instead. Per-channel nesting is exposed in `phase4_platform_by_channel.csv` via `view_through_nested`.
- Evidence: `outputs/tables/phase4_platform_by_channel.csv`, `outputs/tables/phase4_waterfall.csv`

### DQ-026 | Phase 5 | customer | DECISION
- What: Analysis population and unit for the experiment estimates. The unit is the **customer** (one row per `customer_id` from `customer_dim`), and **all 75,000 assigned customers** are included.
- Rows affected: 75,000 customers; 16,263 have no journey at all and are retained as **non-converters with zero orders**; 530 orders (2.6%) are anonymous and sit outside the customer frame.
- Why / rules declared:
  1. **Customer, not journey, is the unit.** Assignment happens at customer level. Analysing journeys would treat one customer's several journeys as independent and understate standard errors.
  2. **Customers with no journey stay in.** They are 21.7% of customers and are non-converters by construction; dropping them would condition on an outcome and inflate every conversion rate. The no-journey share is flat across arms (78.2%–78.5% have a journey), so retaining them is also harmless.
  3. **Anonymous traffic is excluded and reported** (S18): 5,322 anonymous journeys (4.43%) and 530 anonymous orders cannot be assigned to an arm, because they have no customer.
  4. **Cohort is taken from `customer_dim`.** Journey-level `experiment_group` agrees with it on 114,678 of 114,678 journeys (100%), so the cohort is unambiguous.
  5. **Assignment is not random** (S17). `personalisation_consent` `No` (18,201) and `Unknown` (2,975) appear **only in Control**: 21,176 customers = 28.2% of all customers but **53.7% of the Control arm**. The naive comparison therefore mixes the treatment effect with the eligible/ineligible difference, and is reported as *biased, association only*. The primary estimate restricts to `Consent = Yes`, where all three arms are drawn from the same eligible population, with covariate adjustment as a second step.
- Impact: three estimates are reported for every contrast (naive, restricted, adjusted) and the naive-minus-restricted gap is named the **selection effect**. Balance is excellent on every measured covariate (worst |SMD| = 0.021 against a 0.1 threshold), so the selection effect is small here (+0.18pp) — but that is a property of this dataset, not a reason to prefer the naive estimate, because consent was never randomised.
- Evidence: `outputs/tables/phase5_consent_structure.csv`, `phase5_balance_summary.csv`, `phase5_estimate_ladder.csv`, `notebooks/phase-5-experiments.ipynb`

### DQ-027 | Phase 5 | customer | DECISION
- What: **Practical significance** assessed against a break-even delivery cost. Neither personalisation treatment is practically significant, despite converting better.
- Rows affected: 53,824 consenting customers (17,839 Offer, 17,701 Content, 18,284 Control).
- Why / findings:
  - Personalised Offer lifts conversion **+1.99pp** (restricted) / **+2.01pp** (adjusted) but its incremental contribution margin is **−INR 0.50 per customer (−10.59 to +7.95)**. The lift is bought with discounting: **+INR 91,900 of discount per 1,000 customers (+36.4%, CI +69,633 to +112,878)** and AOV down **INR 402 (−8.3%)**, while contribution margin per 1,000 is **−683 (−10,095 to +8,247)**.
  - Personalised Content lifts conversion **+1.16pp** / **+1.19pp** with incremental margin **+INR 8.26 (−2.02 to +16.76)**.
  - Break-even delivery cost therefore equals the incremental margin: **−INR 0.50** (Offer) and **+INR 8.26** (Content). **Neither interval clears a zero delivery cost**, so no plausible delivery cost is covered.
- Impact: the Phase 9 recommendation must not spend on personalisation on the basis of a conversion lift. Conversion-only reporting would have shown a 2pp win and hidden a margin loss; `contribution margin per customer` and `discount per order` are therefore carried forward as mandatory guardrails.
- Evidence: `outputs/tables/phase5_secondary_outcomes.csv`, `phase5_breakeven.csv`, `visualizations/phase5_secondary_outcomes.png`

### DQ-028 | Phase 5 | campaign_daily | DISCREPANCY
- What: The campaign `experiment_cell` groups (`Control Creative`, `Creative A`, `Creative B`, `Holdout`) are **not comparable** and cannot serve as a randomised creative test.
- Rows affected: all 17,125 campaign-days across four cells (Holdout 5,422; Creative A 5,100; Creative B 3,528; Control Creative 3,075).
- Why: cost per thousand impressions ranges **INR 428 (Creative B) to INR 724 (Holdout) — a 1.69× spread**; impression volumes differ by more than 2× (14.1m vs 31.2m); and the channel mix is heavily uneven (Holdout has 2,018 Paid Search campaign-days against Control Creative's 544, while Creative A is dominated by Email and Paid Social). Under randomisation these would be comparable.
- Impact: conversions per 1,000 impressions (0.232–0.360) and sessions per 1,000 impressions (20.0–28.8) are confounded with channel mix and CPM, so **no creative effect is claimed**. `incremental_conversions_estimate` is populated only for the test cells (3,528–5,422 rows, mean 0.19–0.65 per row) and is **positive for Holdout**, which is inconsistent with a clean holdout measure; its units are undocumented. These cells are reported because the brief requires them and are **not** used as evidence for the customer-level estimates.
- Evidence: `outputs/tables/phase5_campaign_cells.csv`

### DQ-029 | Phase 6 | journey | DISCREPANCY
- What: The modelling table's apparent predictive power (**0.9241 validation AUC** on allowed pre-point features) is largely an artefact of the **synthetic event template**, concentrated in one legitimate feature.
- Rows affected: 74,313 eligible journeys; 55,955 train and 9,083 validation rows used for the measurement.
- Why: `n_events_so_far` — the number of events up to and including the first `product_view` — is 3 for **100% of non-converting journeys** and 1, 2 or 3 for 31.4%, 46.4% and 22.3% of converting journeys respectively. The generator built the two outcomes from different event sequences, so the journey's position at the prediction point encodes the label by construction. Alone it gives **0.8937 AUC**.
- Impact: the feature is **legitimate under S7** — it counts only events at or before the prediction point — so it is retained rather than dropped on performance grounds. But the headline AUC must not be reported as predictive skill. The defensible figures are **0.7589 without the two structural features** (`n_events_so_far`, `time_since_first_event_minutes`) and 0.8965 from the structural pair alone. Both figures and this caveat travel into Phase 7 and the model card.
- Evidence: `outputs/tables/phase6_structural_decomposition.csv`, `phase6_event_position_by_label.csv`, `visualizations/phase6_structural_leakage.png`

### DQ-030 | Phase 6 | journey | DECISION
- What: The **prediction point** is declared as the journey's **first `product_view`**, ordered by `event_ts_utc` with `touchpoint_id` as the tie-break. Every feature in the model table is computed at or before it.
- Rows affected: 74,317 journeys have a `product_view` and therefore a prediction point (61.93% of 120,000). The `(prediction_ts, prediction_touchpoint_id)` pair is unique per journey, so ordering is deterministic.
- Why / eligibility rules: a journey is **eligible** when it has a `product_view` **and** no purchase at or before that point. That gives **74,313 rows**: 4 journeys are dropped because their purchase shares the first `product_view` timestamp, so the outcome is already observed when the prediction would be made.
- Impact:
  - **Exclusion is not neutral and is reported.** Eligible journeys convert at **24.63%**; the 45,687 excluded convert at **4.47%** — a 5.5× gap. Every prediction is therefore conditional on "journeys that reach a product page".
  - **No right-censoring exclusion.** Journeys in the final 7 days convert at **26.02%** against **24.78%** for journeys 180+ days from the end, so the label is not truncated at the end of the data. All eligible journeys are retained.
  - Splits by prediction-point business date (UTC, DQ-014): train 55,955 / validation 9,083 / test 9,275, prevalence 24.78% / 24.55% / 23.78%. Disjoint windows are asserted in code.
- Evidence: `data/cleaned/model_table.parquet`, `outputs/tables/phase6_eligibility.csv`, `phase6_censoring.csv`, `phase6_split_summary.csv`

### DQ-031 | Phase 6 | journey | DISCREPANCY
- What: **55.36% of test customers already appear in train or validation**, so the test period is only partly out-of-sample at the customer level.
- Rows affected: 4,639 of 8,379 identified test customers; 4,936 of 8,900 identified test journeys (55.5%). Validation is similar (51.96% of its customers seen in train).
- Why: customers repeat across the 24-month window, and the split is temporal rather than customer-based. A temporal split keeps the model honest about *time* but not about *identity*.
- Impact:
  - Confidence intervals are computed with a **customer-clustered bootstrap** (`grouped_bootstrap_auc`), not by resampling journeys, because journeys from one customer are dependent. Validation AUC 0.9241 with a clustered 95% CI of 0.9165–0.9325.
  - Phase 8 must report **new vs returning customers separately**. A blended AUC hides the difference between a model that generalises and a model that recognises.
  - The test score must not be described as out-of-sample performance without that split. The honest phrasing is "performance on a held-out period in which 55% of customers were already known".
- Evidence: `outputs/tables/phase6_repeat_customers.csv`, `phase6_auc_ci.csv`

### DQ-032 | Phase 7 | journey | DECISION
- What: P7.01 baseline specification. The **prevalence baseline** predicts the train conversion rate (24.78%) for every validation journey. The **logistic regression** reuses the Phase 6 pipeline (median impute + scale numerics; constant impute + one-hot with `min_frequency=50` for categoricals), fitted on train only.
- Rows affected: 55,955 train rows used to fit; 9,083 validation rows scored (2,230 positives, 24.55%).
- Why: Establish a floor and an honest linear benchmark before adding non-linearity. Validation contributes only labels for scoring; no baseline statistic is fitted on validation.
- Impact: prevalence baseline PR-AUC 0.2455, ROC-AUC 0.5000, Brier 0.1852. Logistic PR-AUC 0.9009, ROC-AUC 0.9241, Brier 0.0481. The logistic AUC matches the Phase 6 allowed-feature ablation (0.9241), so this is not a new leak. The headline is still inflated by the synthetic structural artefact (DQ-029): the defensible signal remains the no-structural-feature figure of 0.7589 and must travel into the model card.
- Evidence: `outputs/tables/phase7_baselines.csv`, `notebooks/phase-7-modelling.ipynb`

### DQ-033 | Phase 7 | journey | ASSUMPTION
- What: P7.02 uses one fixed, untuned configuration per family, all with seed 42: 400 trees and learning rate 0.05; LightGBM `num_leaves=31`, `min_child_samples=50`; XGBoost `max_depth=6`; HistGradientBoosting `max_leaf_nodes=31`, `min_samples_leaf=50`; Random Forest `min_samples_leaf=20`, `max_features="sqrt"`.
- Rows affected: 55,955 train rows per model; 9,083 validation rows scored; 4 model families.
- Why: P7.02 answers only "is non-linearity worth exploring?"; tuning is P7.04. Holding hyper-parameters constant isolates the family effect. No early stopping on validation, because that would fit on validation.
- Impact: HistGradientBoosting PR-AUC 0.8993 / ROC-AUC 0.9211 (best non-linear), LightGBM 0.8974 / 0.9199, Random Forest 0.8955 / 0.9171, XGBoost 0.8948 / 0.9175. None beats logistic (PR-AUC 0.9009, ROC-AUC 0.9241) at default settings. Random Forest is poorly calibrated (ECE 0.0584). P7.04 should tune HistGradientBoosting and LightGBM, keeping logistic as the benchmark.
- Evidence: `outputs/tables/phase7_nonlinear.csv`, `visualizations/phase7_model_comparison.png`

### DQ-034 | Phase 7 | journey | DECISION
- What: P7.03 imbalance comparison on LightGBM: (i) none, (ii) `scale_pos_weight = negatives/positives` (≈3.035), (iii) 1:1 random undersampling **inside train only**. Decision rule: treat PR-AUC differences below **0.002** as noise, then choose the best-calibrated variant (lowest ECE, then Brier).
- Rows affected: 55,955 train rows (13,867 positives, 42,088 negatives); undersampling keeps 27,734 rows (all positives plus an equal number of negatives); 9,083 validation rows are never resampled.
- Why: Class weighting and undersampling change the effective prior. They can raise recall at a fixed threshold while inflating predicted probabilities, so ranking and calibration must be read together. The 0.002 tolerance prevents a negligible PR-AUC edge from justifying a large probability distortion.
- Impact: PR-AUC none 0.8974 / class_weight 0.8975 / undersample 0.8963. Mean predicted probability 0.2475 / 0.3198 / 0.3386 against an observed validation rate of 0.2455. ECE 0.0073 / 0.0744 / 0.0933. **Chosen strategy: none.** Reweighting and undersampling are rejected for this dataset: no meaningful ranking lift, clear calibration cost, and undersampling discards half the train rows. If more recall is needed, move the calibrated threshold (P7.06) rather than reweighting. Calibration remains mandatory (P7.05).
- Evidence: `outputs/tables/phase7_imbalance.csv`, `visualizations/phase7_imbalance_calibration.png`, `tests/test_training.py`

### DQ-035 | Phase 7 | journey | CORRECTION
- What: Three corrections to the P7.01–P7.03 work merged as PR #1, found on review.
  1. **Break-even threshold.** `cost_curve` reported `theoretical_threshold = C / (C + M)`, but its own cost function (`C × intervened + M × missed_positives`) implies `C / M`. The two coincide when one term dominates, which is why the toy test could not catch it, but they diverge by orders of magnitude in the range P7.06 will use.
  2. **A test that could never pass.** `test_cost_curve_chooses_all_when_action_is_cheap` asserted that "intervene on all" is optimal when the action is cheap. With separable scores that is never true: dropping a negative saves the action cost for free. Replaced by a property test (cheap action ⇒ broad intervention and cost far below "none"), a constant-score case where "intervene on all" genuinely is optimal, and a regression test that pins `C / M` against `C / (C + M)`.
  3. **Two rounding errors.** Test-customer overlap written as 55.37% is 55.36% (4,639 / 8,379 = 55.3646%); `scale_pos_weight` written as ≈3.033 is ≈3.035 (42,088 / 13,867 = 3.0351).
  In addition, the classification metrics were moved from `src/shopsphere/modelling.py` to `src/shopsphere/metrics.py`, where `AGENTS.md` §4.5 requires every formula, and re-exported so callers are unaffected.
- Rows affected: none — no data changed. The break-even correction changes a **decision input**, not a row count.
- Why: at the P7.06 base case (action ₹50, assumed incremental effect 5%, observed contribution margin **₹553.34** per order ⇒ M = ₹27.67) the ratio `C/M` is **1.81**, i.e. no journey clears the bar and the correct rule is "intervene on nobody". The old formula reported **0.644**, which would have justified contacting ~36% of traffic. A wrong threshold here is not a cosmetic error; it is the recommendation.
- Impact: P7.06 must be evaluated with the corrected formula. Because `threshold_sensitivity` already reported the correct ratio in its `cost_ratio` column, the uncorrected table would have contradicted itself — evidence that the two columns measure the same quantity and must agree. The P7.01–P7.03 conclusions (logistic benchmark, non-linear models do not beat it, imbalance strategy `none`) are unaffected: none of them depends on the cost curve.
- Evidence: `src/shopsphere/modelling.py` (`cost_curve`, `structural_benchmark`), `src/shopsphere/metrics.py`, `tests/test_training.py`, `notebooks/phase-7-modelling.ipynb`

### DQ-036 | Phase 7 | journey | DECISION
- What: P7.01 now reports the **honest benchmark** next to the headline: the identical logistic specification with the two structural journey-position features removed (`n_events_so_far`, `time_since_first_event_minutes`), plus a customer-clustered interval.
- Rows affected: 9,083 validation journeys (2,230 positives, 24.55%) for both feature sets; no rows dropped.
- Why: `DQ-029` showed those two features encode the label by construction, and `DQ-031` showed that half the validation customers are already known from train. Phase 7 inherited neither caveat in its evidence, so a reader of P7.01–P7.03 would have concluded that ROC-AUC 0.9241 / PR-AUC 0.9009 is model skill.
- Impact: The defensible figures are **ROC-AUC 0.7589** and **PR-AUC 0.5054** (Brier 0.1546); the headline pair must never appear without them. The artefact costs **0.1652 ROC-AUC and 0.3955 PR-AUC**. The clustered interval on the headline is **[0.9165, 0.9325]** (300 customer-level draws). The P7.02 *ranking* survives — the artefact is in the feature matrix, so it inflates every family alike — but the *level* quoted in every downstream deliverable must be the honest one.
- Evidence: `outputs/tables/phase7_honest_benchmark.csv`, `notebooks/phase-7-modelling.ipynb`

### DQ-037 | Phase 7 | journey | DISCREPANCY
- What: Re-running the Phase 7 notebook on macOS / Python 3.14 changed the **XGBoost and Random Forest** validation metrics in the fourth decimal. LightGBM and HistGradientBoosting reproduced exactly, as did every P7.01 and P7.03 figure.
- Rows affected: none — 9,083 validation journeys, 2,230 positives for all four families. Only the model outputs moved.
- Measured drift (Windows run → macOS re-run): XGBoost ROC-AUC **0.9175 → 0.9159**, PR-AUC 0.8948 → 0.8948, Brier 0.04881 → 0.04883. Random Forest ROC-AUC **0.91706 → 0.91703**, PR-AUC 0.895517 → 0.895507, Brier 0.055222 → 0.055312, ECE 0.05837 → 0.05867.
- Why: both estimators sum tree outputs in thread-completion order, and the summation order depends on the library build and the platform's threading. Random Forest also drifts by ~3e-16 **within one process** at `n_jobs=-1`, which is enough to fail a bit-for-bit comparison but not enough to change a rounded report figure.
- Fix: Random Forest is pinned to `n_jobs=1` (8.8s against 1.8s — worth it for S9). XGBoost is left multi-threaded and the residual platform sensitivity is documented, because pinning it would not remove cross-platform float differences, only hide them. `tests/test_training.py::test_nonlinear_families_are_deterministic_on_re_run` now guards in-process reproducibility.
- Impact:
  - The artefacts carry **this run's** values, so `DQ-033`'s quoted XGBoost (0.9175) and Random Forest (0.9171) ROC-AUC figures are superseded by this entry. The ordering is unchanged, and now consistent between metrics: HistGradientBoosting 0.8993/0.9211 > LightGBM 0.8974/0.9199 > Random Forest 0.8955/0.9170 > XGBoost 0.8948/0.9159, with logistic still ahead at 0.9009 PR-AUC.
  - Numbers must never be compared **across platforms** in this project. Phase 8's test evaluation and the model card quote a single run each, regenerated from the manifest in `outputs/models/`.
  - It is a further argument for the primary model being one whose numbers a reviewer can regenerate exactly: `scikit-learn` HistGradientBoosting or LightGBM.
- Evidence: `outputs/tables/phase7_nonlinear.csv`, `src/shopsphere/modelling.py` (`make_classifier`), `tests/test_training.py`

### DQ-038 | Phase 7 | journey | DECISION
- What: P7.04's search design and the rule that picks the model to freeze, both declared **before** the trials were scored. 10 seeded random draws per family over HistGradientBoosting, LightGBM and XGBoost (30 trials), plus the untuned logistic regression as **trial 0**. Every trial is fitted on train (55,955 journeys) and scored on `val_tune`, the **earlier half** of validation (4,541 journeys, 1 Jan – 15 Feb 2026). The later half (`val_eval`, 4,542 journeys, 15 Feb – 31 Mar 2026) is never used by the search.
- Selection rule: highest `val_tune` PR-AUC, but any candidate within **0.002** of the best counts as tied (the same tolerance P7.03 used, `DQ-034`); ties break by declared simplicity `logistic_benchmark` < `hist_gradient_boosting` < `lightgbm` < `xgboost`, then by lowest ECE, then Brier.
- Rows affected: none — no data changed. 31 rows written to the tuning log.
- Why: the best trial was **XGBoost trial 24 at PR-AUC 0.90081**; the untuned logistic benchmark scored **0.90030**, a gap of **0.000509** — five parts in ten thousand, an order of magnitude inside the noise tolerance. **Nine** of 31 candidates fell inside the band. Selecting XGBoost on that margin would be selecting search noise, and would pay for it in explainability and in cross-platform reproducibility (`DQ-037`).
- Impact: the frozen model is the **logistic regression benchmark** (28 features), chosen by rule rather than preference. `tests/test_gate_p7.py` re-derives the selection from `tuning_log.csv` and fails if the manifest disagrees. Note that tuning cannot remove the generator artefact in `DQ-029`: it selects *within* the inflated feature space, so the honest ranking level remains ROC-AUC 0.7589 / PR-AUC 0.5054.
- Evidence: `outputs/models/tuning_log.csv`, `outputs/models/model_manifest.json`, `notebooks/phase-7-modelling.ipynb`

### DQ-039 | Phase 7 | journey | DECISION
- What: P7.05 calibrates on a **time-ordered half-split of validation**. The calibrator is fit on `val_fit` (4,541 journeys, 1 Jan – 15 Feb 2026) and measured on `val_eval` (4,542 journeys, 15 Feb – 31 Mar 2026). Two methods were compared: Platt scaling (sigmoid) and isotonic regression; selection is by holdout Brier, then ECE.
- Rows affected: 9,083 validation journeys split 4,541 / 4,542; no rows dropped.
- Why: fitting and measuring a calibrator on the same rows flatters it, and isotonic regression in particular can memorise a 4,541-row sample. The split is chronological rather than random so the calibration is tested on genuinely later traffic.
- Impact: raw holdout Brier **0.046377**, ECE **0.002914**, mean prediction **0.2417** against observed **0.2400** — the model was already calibrated to within 0.17 percentage points. **Sigmoid** was chosen: Brier 0.046377 → **0.046330**, ECE → **0.002662**, log-loss 0.18337 → 0.18326. Isotonic halves ECE (0.001573) but **worsens** Brier (0.046497) and inflates log-loss to 0.22034, i.e. it fits noise around an already-linear relationship. The **frozen calibrator is the one measured here** (fit on `val_fit` only), not a better one refit on all of validation once the numbers were known.
- Evidence: `outputs/tables/phase7_calibration.csv`, `visualizations/phase7_calibration.png`

### DQ-040 | Phase 7 | journey | ASSUMPTION
- What: P7.06's cost matrix, in INR, for the decision "intervene on this journey at its first product view, or not".
  - `C` = cost of intervening on one journey = **₹25.00** — **assumed** (message cost plus expected discount on redemption). It is not observed anywhere in the data.
  - `M` = contribution margin at stake on a would-be buyer = **₹27.9375** = observed train-period average contribution margin per order **₹558.7494** × **assumed incremental effect τ = 5%**. A missed would-be buyer costs the same `M`.
  - Break-even: intervene iff `p × M > C`, i.e. `p > C / M = 0.8949`.
- Rows affected: 4,542 holdout journeys (1,090 positives) for the cost curve; 15,405 of 20,343 orders for the margin basis.
- Why the train-period margin: the all-orders average is ₹553.34, but it includes 2026 orders that this phase may not look at (S8). Pricing a 2026 decision off train-period margin keeps the assumption inside the data the model was allowed to see.
- Why τ is declared rather than estimated (S6): no experiment in this dataset identifies the incremental effect of a targeted message on conversion. The cost curve is therefore a **decision rule conditional on τ**, not a causal estimate and not a forecast of incremental profit.
- Impact: at the base case the rule contacts **863 of 4,542 journeys (19.0%)**, precision **1.000**, recall **0.7917**, expected cost **₹27,916.81** against **₹30,451.84** for intervening on nobody and **₹113,550.00** for everybody — a saving of **₹2,535.04** (₹0.56 per journey) and ₹85,633.19 respectively. Two findings limit how far that can be pushed:
  1. **The threshold is a plateau.** Every threshold from **0.2550 to 0.9900** yields the identical cost, because the 863rd highest calibrated score is 0.9941 and the 864th is 0.2542 — no journey lies in between. The reported 0.8949 is the break-even used to pick a point inside the plateau, not a value the data identifies.
  2. **The recommendation flips rather than degrades.** Once `C / M ≥ 1` the optimum is "intervene on nobody" and the saving is exactly zero: at `C` = ₹50 with τ = 5% (ratio 1.79), at τ = 2.5% with `C` = ₹25 (ratio 1.79). At τ = 10% with `C` = ₹25 (ratio 0.4474) the saving is ₹26,645.07. The entire business case rests on two unmeasured numbers.
  Precision 1.000 is the generator artefact of `DQ-029`, not a real-world promise, so this table is an upper bound on the value of targeting.
- Evidence: `outputs/tables/phase7_cost_curve.csv`, `outputs/tables/phase7_cost_sensitivity.csv`, `visualizations/phase7_cost_curve.png`

### DQ-041 | Phase 7 | journey | DECISION
- What: P7.07 freezes model, calibrator, threshold, feature list, seed, package versions, config hash and data fingerprint into `outputs/models/`, with `model_manifest.json` as the entry point.
- Rows affected: none — the artefacts describe 55,955 train rows and 9,083 validation rows. **The test period was not read, scored or thresholded in Phase 7.**
- Why: S9 requires a re-run to reproduce the predictions, and a model card that cannot name its inputs is not auditable. Two data hashes are recorded on purpose — the parquet SHA-256 identifies the file that was used, and a content SHA-256 over (`journey_id`, label, split) survives a re-encode by a different pandas build, so "same data, different file" is distinguishable from "different data".
- Impact: `load_frozen_bundle` verifies the model hash and reproduces the saved validation predictions **bit for bit** (maximum absolute difference 0.0). `tests/test_gate_p7.py` additionally refits from the manifest alone and requires the raw probabilities to match exactly, so the manifest is sufficient to rebuild the model. Because the calibrator was fit on the earlier validation half, its probabilities for those 4,541 rows are in-sample; the predictions file flags them (`used_to_fit_calibrator`) and every reported metric is computed on the later half only.
- Evidence: `outputs/models/model_manifest.json`, `outputs/models/model.joblib`, `outputs/predictions/validation_predictions.parquet`, `tests/test_gate_p7.py`

### DQ-042 | Phase 8 | journey | DECISION
- What: **The test period is opened exactly once, through one script.** `scripts/score_frozen_test.py` is the only code in the project that reads the test split. It loads the frozen bundle from `outputs/models/`, verifies the model SHA-256 against `model_manifest.json`, refuses to run unless the test split is exactly 9,275 unique journeys, applies the manifest threshold unchanged, and writes `test_predictions.csv`, `test_predictions.parquet`, `decision_threshold.json` and a receipt containing the SHA-256 of every output.
- Rows affected: 9,275 test journeys scored; 2,206 positives; 8,379 customers; 1,687 flagged. No rows excluded, no rows imputed.
- Why: S8 says the test set is evaluated once, with a frozen model and threshold, in Phase 8. A notebook cell that calls the model directly can silently re-fit, re-tune or be re-run after a number is seen; a single script with a hash check cannot. `decision_threshold.json` records `"retuned_on_test": false` so the claim is auditable rather than asserted.
- Impact: the read is reproducible to the byte (`DQ-049`). The threshold 0.8948555550535277 is the Phase 7 break-even, asserted equal to the manifest value **before** any test cost is computed. No metric, threshold, feature or calibrator in this phase was chosen by looking at test performance; the honest ablation (`DQ-044`) was declared in Phases 6–7 as a diagnostic and is measured once.
- Evidence: `scripts/score_frozen_test.py`, `outputs/audit/phase8_scoring_receipt.json`, `outputs/predictions/decision_threshold.json`, `notebooks/phase-8-final-evaluation.ipynb`

### DQ-043 | Phase 8 | journey | ASSUMPTION
- What: Every Phase 8 interval is a **customer-clustered bootstrap** (300 draws, seed 42), not a row bootstrap. `cluster_key` returns `customer_id` when present and `anon:<journey_id>` for the 375 anonymous journeys, so each anonymous journey is its own cluster.
- Rows affected: 9,275 test rows collapsing to 8,754 clusters (8,379 customers + 375 anonymous journeys). Validation: 9,083 rows, 8,384 clusters.
- Why: **4,639 of 8,379 test customers (55.36%) already appear in train or validation**, and repeat customers contribute several journeys each, so rows are not independent. A row bootstrap would resample the same customer repeatedly and return intervals that are too narrow. Anonymous journeys must not be pooled into one `"anonymous"` block either: a 375-row block that is perfectly self-similar would understate the interval again, which is the same error in the opposite direction.
- Impact: reported 95% intervals are PR-AUC **0.8834 [0.8731, 0.8947]**, ROC-AUC **0.9107 [0.9035, 0.9196]**, Brier **0.0516 [0.0476, 0.0553]**, ECE **0.0054 [0.0019, 0.0097]**, calibration-in-the-large **−0.0030 [−0.0072, 0.0016]**. All 300 draws were usable for every metric. The intervals still do not correct for dependence between validation and test (the same customers appear in both); they correct within the test read only, and that limitation is stated in the model card.
- Evidence: `src/shopsphere/evaluation.py` (`cluster_key`, `clustered_bootstrap`), `outputs/tables/phase8_test_metrics.csv`, `tests/test_evaluation.py`

### DQ-044 | Phase 8 | journey | DECISION
- What: A **26-feature honest ablation** — the same logistic recipe without `n_events_so_far` and `time_since_first_event_minutes` — is fitted on train and measured on validation **and** test as a **pre-declared diagnostic**. It is **not** a second model selection, and its test result does not change which artefact is frozen.
- Rows affected: 55,955 train rows for fitting; 9,083 validation and 9,275 test rows for scoring.
- Why: `DQ-029` established that the two structural features encode the synthetic generator's event template. Phase 6 measured the ablation on validation only, because the test period was sealed. Quoting a headline that includes a known artefact without also quoting the artefact-free version would be a misleading deliverable; choosing the artefact-free version **after** seeing test would be a second selection on test, which S8 forbids. The diagnostic was therefore declared in Phases 6–7 and executed once here.
- Impact: honest test PR-AUC **0.4547 [0.4353, 0.4768]**, ROC-AUC **0.7289 [0.7184, 0.7406]**, Brier **0.1593**, ECE **0.0266** — against validation **0.5054 / 0.7589 / 0.1546 / 0.0058**. The honest model degrades more than the headline model (PR-AUC −0.0507, −10.0%; ROC-AUC −0.0300, −3.9%), which is the point: the headline's stability is partly the stability of the generator artefact. **Every downstream deliverable quotes the honest pair for planning** and may quote the headline only alongside it.
- Evidence: `outputs/tables/phase8_honest_ablation.csv`, `outputs/tables/phase8_model_comparison.csv`, `outputs/tables/phase8_permutation_honest.csv`

### DQ-045 | Phase 8 | journey | DISCREPANCY
- What: Covariate drift between train (reference) and test is **large in four used features** while performance drift is small: PSI `tenure_days` **3.2345**, `campaign_objective` **0.6896**, `creative_type` **0.3269** (all above the 0.25 material-shift line) and `bid_strategy` **0.1464** (0.10–0.25 investigate). The other **24 features are stable** (PSI < 0.10).
- Rows affected: 55,955 train rows as the reference distribution; 9,275 test rows scored against fixed train-derived bins and category shares. Binning is not re-estimated on test, so the index cannot adapt to the new period.
- Why this is a discrepancy and not an error: PSI measures inputs, not outcomes. The test quarter genuinely has a different tenure mix and a different campaign/creative mix, which is exactly what a calendar-forward test should expose. No reweighting, matching, rescaling or re-binning was applied to make the periods agree (S19).
- Impact: ranking degraded by a small, statistically unresolved amount (PR-AUC −0.0174, ROC-AUC −0.0133, both intervals overlapping at their edges) even though inputs moved materially. The four moving features are the **production watch-list** in the model card, with retrain triggers at PSI > 0.25 for two consecutive months. The finding also means the honest model, which leans on `n_campaigns_so_far` and `first_touch_channel`, is the one most exposed to this drift.
- Evidence: `outputs/tables/phase8_psi.csv`, `outputs/tables/phase8_drift.csv`, `visualizations/phase8_drift.png`

### DQ-046 | Phase 8 | journey | DECISION
- What: Subgroup diagnostics are reported for **26 cells** across five dimensions — region (7), device (4), gender (5), age band (7) and customer history (3: seen in development / new in test / anonymous) — each with n, positives, prevalence (Wilson interval), PR-AUC, ROC-AUC, Brier and calibration-in-the-large (customer-clustered bootstrap intervals), plus flagged count, precision, recall, FPR and FNR (Wilson intervals) at the frozen threshold.
- Rows affected: 9,275 test journeys; no rows dropped. 375 anonymous journeys sit in their own cell because they have no customer attributes.
- Why: S16 requires n, positives and an interval for every cell and an explicit flag when the evidence is thin. Gender and age are **diagnostics only** and are not model features (S20, `DQ-030`); they are reported so a fairness gap can be seen, not so the model can target on them. New vs returning customers (P6.09) is included because 55.36% of test customers were seen in development, so "new customer" performance is a materially different question from "repeat customer" performance.
- Impact: **two cells are `indicative_only`** — gender `Non-binary` (n = 131, 28 positives) and age `65+` (n = 19, 1 positive). Both are displayed, flagged and excluded from conclusions. Across the other 24 cells PR-AUC runs 0.8644 (iOS App) to 0.9247 (55-64, n = 228); every pair of intervals overlaps; calibration-in-the-large stays within ±0.0157; recall ranges 0.7255 to 0.8448. **FPR is 0.0000 in every cell** because no negative crosses 0.8949 — that is the `DQ-029` artefact, not evidence of equal treatment. The fairness question that this test can answer is therefore unequal **access** (recall), not unequal false accusation, and a 12pp recall spread is reported as a monitoring item rather than a proven gap.
- Evidence: `outputs/tables/phase8_subgroups.csv`, `visualizations/phase8_subgroups.png`, `tests/test_evaluation.py`

### DQ-047 | Phase 8 | journey | DISCREPANCY
- What: The explainability smell test fires, and the investigation finds a **decision rule, not a signal**. On test the frozen decision at 0.8949 is **exactly `n_events_so_far <= 2`**: every journey with one or two prior events converts and is flagged, every journey with four or five prior events does not, and all 519 missed converters have exactly three prior events. Asserted row by row.
- Rows affected: all 9,275 test rows. `n_events_so_far` takes only the values 1–5 on test; 1,687 rows have 1–2 events, 7,583 have 3, 3 have 4 and 2 have 5.
- Why: P8.05 requires that a dominant feature be investigated rather than reported. Permutation importance on the frozen pipeline gives `n_events_so_far` a **0.9154** share (0.3618 ROC-AUC); the top three features carry 0.9819. Exact linear SHAP agrees at **0.7607** mean-absolute share, with additivity holding to **1.78e-14**. A single count carrying three-quarters of the attribution would stop a real project; here it lands on the generator template already documented in `DQ-029`.
- Why it is **not** leakage in the S7 sense: the feature is known at the prediction point (it counts events strictly before the first `product_view`), it is not derived from `converted_within_7d`, and it is not a post-point field such as `touch_position` or `attribution_credit_*`. It is **label-equivalent by construction** in the synthetic generator: converters were generated with a shorter pre-product event sequence.
- Impact: the headline **0.8834 PR-AUC / 0.9107 ROC-AUC describes the frozen score, not deployable skill**, and the model card says so in the same sentence as the number. Precision 1.000 and the ₹4,955.51 saving become upper bounds (`DQ-049`). The SHAP explanations are descriptions of which side of the generator's template a journey falls on, not causal statements about browsing. No further feature was removed after seeing test — that would be a second selection on test; any such work belongs to a new development cycle with a new validation split.
- Evidence: `outputs/tables/phase8_permutation.csv`, `outputs/tables/phase8_shap_summary.csv`, `outputs/tables/phase8_shap_local.csv`, `visualizations/phase8_permutation_shap.png`, `visualizations/phase8_shap_dependence.png`, `tests/test_gate_p8.py::test_frozen_decision_is_the_event_count_rule`

### DQ-048 | Phase 8 | model card | DECISION
- What: `report/model_card.md` is **generated inside the Phase 8 notebook** from the tables the notebook computed, not written by hand. Nine required sections: intended use, what it is not for, data window and features, performance with intervals, calibration, subgroup findings, limitations, monitoring plan and ethics.
- Rows affected: none — the card is documentation over 9,275 test rows and 74,313 model-table rows.
- Why generated: a hand-written card drifts from the evidence the moment a number is corrected. Interpolating from `phase8_test_metrics.csv`, `phase8_honest_ablation.csv`, `phase8_subgroups.csv`, `phase8_cost_test.csv` and `phase8_psi.csv` means the card cannot disagree with the executed output. The monitoring plan is likewise parameterised on the PSI thresholds and S16 minimums imported from `src/shopsphere/evaluation.py`, so a change to the rule changes the card.
- Impact: 113 lines, inside the one-page limit (≤ 130 lines enforced by `tests/test_gate_p8.py`). The card states the artefact in the performance section, quotes the honest pair, records the repeat-customer share (55.36%), the coverage limit (61.93% of journeys reach a `product_view`), the false-positive budget (198), the four drifting features and the retrain triggers.
- Evidence: `report/model_card.md`, `notebooks/phase-8-final-evaluation.ipynb`, `tests/test_gate_p8.py`

### DQ-049 | Phase 8 | journey | ASSUMPTION
- What: The **₹4,955.51** test saving at the frozen threshold is an **upper bound**, not a forecast. It is computed as `C × contacted + M × missed_positives` with `C = ₹25.00` and `M = ₹27.9375` carried unchanged from `DQ-040`, and it inherits every assumption in that entry: `C` and τ = 5% are declared, not estimated (S6).
- Rows affected: 9,275 test journeys; 1,687 contacted, 519 missed positives, 0 false positives applied to the cost arithmetic.
- Why the bound: each false positive costs `C = ₹25`, so the whole saving is erased by **198 false positives**. A realistic 10% false-positive rate among 1,687 contacts would add about 169 false positives — roughly the entire margin. Precision 1.000 on test is the `DQ-029`/`DQ-047` artefact, so the zero cannot be carried into a real deployment.
- Impact: the cost table reports **₹56,674.55** at the frozen threshold against **₹61,630.06** for contacting nobody (**8.0%** lower) and **₹231,875.00** for contacting everybody. The break-even 0.8949 is a plateau point, not an identified optimum: Phase 7 found every threshold from 0.2550 to 0.9900 gave the same validation cost, and the test score distribution is empty between 0.4 and 0.9. The saving must be re-derived on real traffic before any spend decision rests on it, and Phase 9 must **not** use these probabilities as a response curve.
- Evidence: `outputs/tables/phase8_cost_test.csv`, `visualizations/phase8_cost_curve_test.png`, `outputs/predictions/decision_threshold.json`

### DQ-050 | Phase 9 | channel_region_daily | DECISION
- What: **Spend of record is the finance mart** (`channel_region_daily.spend_inr`), not the campaign ledger (`campaign_day.actual_spend_inr`). Reconciliation for the window is reported per channel, and the campaign ledger is kept as a sensitivity rather than as an alternative baseline.
- Rows affected: none dropped. Window spend of record **₹64,54,094.51**; raw finance mart **₹64,38,173.30**; campaign ledger **₹63,97,040.01**.
- Why: the finance mart is the ledger finance closes on, so the budget that must be held fixed (S10) is the one finance recognises. The campaign ledger is a plan-and-pacing view: it has no `channel` column of its own (derived from the `campaign_id` prefix, `outputs/audit/campaign_prefix_check.csv`) and aggregates four campaigns into a channel-day, so it is one removal away from the budget the business actually spent.
- Impact: the declared total is **+₹15,921.21 (+0.25%)** above the raw mart total and **+₹57,054.50 (+0.89%)** above the campaign ledger. The two sources agree within 1% on only **121 of 450 channel-days (26.9%)**, with a median channel-day gap of **1.86%**, so the difference is systematic rather than rounding. P9.11 re-solves under the ledger-only total so the effect on the allocation is visible.
- Evidence: `outputs/tables/phase9_spend_reconciliation.csv`, `outputs/tables/phase9_spend_sensitivity.csv`, `tests/test_optimisation.py::test_spend_of_record_preserves_the_channel_day_grain`

### DQ-051 | Phase 9 | channel_region_daily | CORRECTION
- What: **12 region cells in the window have a null `spend_inr`**, spread over **12 distinct channel-days** (Display 5, Email 3, Paid Search 2, Affiliate 1, Paid Social 1). Because `groupby.sum()` skips nulls, those channel-days were silently understating spend by the value of the missing cell. Each incomplete channel-day is cross-filled from the **campaign ledger for the same channel-day**.
- Rows affected: 12 of 2,700 window cells (0.44%); 0 rows dropped; 0 cells zero-filled.
- Why: S3 forbids zero-filling spend, and leaving a cell null inside an aggregation is the same error with a quieter symptom. The replacement is a **cross-source substitution for the same channel-day**, not an imputation of a business quantity, so the channel-day total comes from a real measurement in a second ledger rather than from a model.
- Impact: **+₹15,921.21 (+0.25%)** of window spend recovered. Without the fill the window total would be ₹64,38,173.30, which understates spend and therefore overstates every ROAS and CPA by 0.25%. The no-fill and ledger-only totals are both carried into the P9.11 sensitivity. No channel-day is missing from both sources (0 of 450).
- Evidence: `outputs/tables/phase9_spend_reconciliation.csv`, `outputs/tables/phase9_spend_sensitivity.csv`

### DQ-052 | Phase 9 | channel_region_daily | ASSUMPTION
- What: **Region-level spend of record** for the 12 cross-filled cells is allocated by splitting the residual `channel-day total − observed region cells` across the missing cells in proportion to their `allocated_budget_inr` (falling back to `impressions`, then to equal shares). Observed region cells are never altered.
- Rows affected: 12 region-days of 2,700 (0.44%). No cell is negative; the region cells are asserted to sum back to the channel-day total within ₹1.
- Why: P9.05 and P9.10 need a region-grain series, and the channel-day total alone does not say which region the recovered money belongs to. Planned budget is the closest observed signal of how the channel's money was intended to be spread across regions, and it is available for all 12 cells. The alternative — dropping the channel-day from the region analysis — would break the reconciliation between the region split and the channel budget.
- Impact: total spend at region grain equals the channel-day of record exactly (₹64,54,094.51 over 2,700 region-days), so the region split in P9.10 reconstructs each channel's budget with zero drift. This assumption moves at most ₹15,921.21 (0.25% of the window) and cannot change any channel total.
- Evidence: `outputs/tables/phase9_outcome_region.csv`, `tests/test_optimisation.py::test_region_spend_of_record_reconciles_to_the_channel_day`

### DQ-053 | Phase 9 | budget | ASSUMPTION
- What: **±30% is interpreted relative to each channel's own share** of paid spend, not as 30 percentage points of the total budget: `lower_c = max(0.08, 0.70 × s_c)` and `upper_c = 1.30 × s_c`.
- Rows affected: 5 paid channels. `Σ lower = 0.7743`, `Σ upper = 1.3210`, so the system is feasible with 0.2257 of share that must still be placed and 0.3210 of headroom.
- Why: a percentage-point reading would let a 4.5% channel move to 34.5% (a 7.6x increase) while a 45.8% channel could fall to 15.8% — the rule would be tighter for the large channels and almost absent for the small ones, which is the opposite of what a ±30% guard is for. The relative reading keeps every channel's permitted movement proportional to its current weight.
- Impact: in rupees the floors commit **₹49,97,275.40** of the ₹64,54,094.51 budget before any optimisation, and the ceilings could absorb **₹85,25,979.16** (1.32x the budget). Paid Search may move ₹20,67,173.90 to ₹38,39,037.24; Email's band is a single point (see `DQ-054`). Organic and Direct are excluded entirely because they are not paid media (S10).
- Evidence: `outputs/tables/phase9_budget_bounds.csv`, `tests/test_optimisation.py::test_bounds_formula_on_a_hand_checked_share_vector`

### DQ-054 | Phase 9 | budget | DECISION
- What: **The 8% floor takes precedence over the ±30% band when the two conflict.** For a channel whose `1.30 × s_c` is below 0.08 the band would give `lower > upper` — an empty box — so the box collapses to the floor itself: `lower = upper = 0.08`. These rows carry `band_conflict = True`.
- Rows affected: **1 of 5 channels — Email**, whose last-90-day share is **4.54%** so `1.30 × 4.54% = 5.90%`, below the floor. Email's box is the single value **₹5,16,327.56**.
- Why: a floor that can be undercut by a band is not a floor. The brief sets a hard minimum of 8%, so when the two rules cannot both hold the hard rule wins and the softer relative band is the one that gives way. The alternative — dropping the floor for small channels — would make the 8% rule apply only to channels that did not need it.
- Impact: **Email cannot be cut.** Its allocation rises **+₹2,23,503.51 (+76.3%)** and that money must come from the other four channels because the total is fixed. Email also has the highest credited contribution ROAS (0.4689), so the floor and the credited returns point the same way and the two effects cannot be separated by the optimiser alone — P9.12 therefore reports a per-channel uplift decomposition so the mechanical floor component is visible. Email's degenerate box also means its marginal return is identical at both ends, which P9.07 reports as non-increasing rather than falling.
- Evidence: `outputs/tables/phase9_budget_bounds.csv`, `outputs/tables/phase9_curve_support.csv`, `tests/test_optimisation.py::test_floor_wins_when_the_band_cannot_clear_it`

### DQ-055 | Phase 9 | response curve | DISCREPANCY
- What: The **free** log-log elasticities fitted to the data contradict diminishing returns. On 105 weekly observations per channel they are **Affiliate 1.0335, Display 1.1609, Email 1.8443, Paid Search 0.9908, Paid Social 1.4792** — four of five at or above 1. The week-resampling bootstrap gives a probability that the elasticity is at least 1 of **0.4800 to 0.9133**.
- Rows affected: 525 channel-weeks (5 channels × 105 weeks); 0 weeks dropped because every channel-week has positive credited margin.
- Why this happens: spend is a **planned** series with limited week-to-week variation, while credited margin is demand-driven and spiky. Marketing spends more in good weeks, so the spend–margin correlation mixes the effect of spend with the effect of the demand that caused the spend. Fit quality is correspondingly weak — **R² = 0.1202 (Display) to 0.5656 (Email)**. An elasticity above 1 implies *increasing* returns, which would justify an unbounded budget; that is the signature of confounding, not a finding.
- Impact: the curvature is **not identified from this data** and the notebook says so at the point of use rather than in a footnote. No elasticity in this range is presented as an estimate of a causal response, and `phase4_method_decision.csv` already forbids treating credited orders as a response curve. The consequence is that Phase 9's recommendation rests on an assumption about curvature (`DQ-056`) and P9.11 must show how much of the answer survives changing it.
- Evidence: `outputs/tables/phase9_response_curves.csv`, `visualizations/phase9_response_curves.png`

### DQ-056 | Phase 9 | response curve | ASSUMPTION
- What: The **declared elasticity used for planning** is the free estimate clipped into **[0.30, 0.85]**; the free value is reported unchanged beside it. The **ceiling binds for all five channels** and the floor binds for none. The curve is `f_c(S) = scale_k_c × S^e_c` with `scale_k_c = observed / S_observed^e`, so it passes exactly through the observed last-90-day point.
- Rows affected: 5 channels. Level error after calibration is **0.00e+00** on all five.
- Why: because `DQ-055` shows the data cannot identify curvature, a bound has to come from economics rather than from the fit. 0.85 says one more rupee of spend returns at most 0.85 rupees of margin, so returns fall and the optimisation is well posed; 0.30 is a lower bound that keeps the curve from being effectively flat. Because all five channels receive the same 0.85, the optimiser's answer is driven by the **levels** (the credited ROAS gaps) and by the **constraints** (the 8% floor), not by differences in curvature. This is declared, not smuggled in.
- Impact: the recommendation is a statement about a declared shape, and the share of the answer that survives a different shape is the headline of P9.11 rather than an appendix. The level is measured, so Phase 9 never argues about how much credited margin exists — only about how it moves.
- Evidence: `outputs/tables/phase9_response_curves.csv`, `tests/test_optimisation.py::test_declared_elasticity_is_concave_and_inside_the_declared_ceiling`

### DQ-057 | Phase 9 | response curve | DECISION
- What: Response curves are fitted on **weekly** channel panels (105 weeks per channel) rather than daily panels (730 channel-days per channel).
- Rows affected: 3,650 daily channel-days aggregated to 525 channel-weeks; 0 weeks lost.
- Why: at daily grain **196 of 3,650 channel-days (5.4%) have zero or negative credited return-adjusted contribution margin** — **118 exactly zero** and **78 negative**, because heavy discounting genuinely produces negative margin on some days. A log transform cannot take either, and a Tweedie or Poisson GLM rejects the negative response outright. Weekly aggregation makes **every one of the 525 channel-weeks positive**, which is the property the log-log fit needs.
- Impact: the cost is statistical power — 105 observations per channel instead of 730, and the low R² in `DQ-055` is partly a consequence. The benefit is that the fit is defined at all. Weekly is also the natural planning horizon for a quarterly budget, so the horizon used for calibration (90 days) and the horizon used for fitting (1 week) are at least commensurate.
- Evidence: `outputs/tables/phase9_response_curves.csv`, `outputs/tables/phase9_curve_holdout.csv`

### DQ-058 | Phase 9 | response curve | DISCREPANCY
- What: The last quarter's **weekly spend sits below every training week** for all five channels. `holdout_weeks_above_train_max = 0` everywhere, and `holdout_spend_min_inr < train_spend_min_inr` everywhere (Paid Social has 3 of its 13 holdout weeks below its training minimum).
- Rows affected: 13 holdout weeks per channel out of 105; 65 channel-weeks.
- Why: spend has been drifting down over the two years, so the 90-day window chosen as the baseline (`P9.01`) is at the **low edge** of the fitted support. This is a property of the data, not a defect in the fit.
- Impact: predicting below the training minimum is still extrapolation, and it is the live risk rather than the upper side. The curve's shape is least well supported exactly where next quarter's budget starts. Mitigating facts: the holdout level check lands within **±20%** (predicted/observed 0.8931 to 1.1778), and `P9.07` proves the **S10 band is inside the observed quarterly spend range on both sides for all five channels** — the band's lower edge is 1.30x to 3.76x the historical quarterly minimum and its upper edge is 56% to 73% of the historical maximum. So the optimiser cannot leave the data's support even though the calibration point sits low within it.
- Evidence: `outputs/tables/phase9_curve_holdout.csv`, `outputs/tables/phase9_curve_support.csv`, `visualizations/phase9_curve_support.png`

### DQ-059 | Phase 9 | response curve | DISCREPANCY
- What: On the holdout weeks the fitted curve ranks **Display** weeks slightly **backwards**: Spearman correlation **−0.1374** between predicted and observed weekly margin. The other four channels are positive (0.3626 to 0.7912).
- Rows affected: 13 holdout weeks for Display.
- Why: Display has the lowest training R² (**0.1202**) and the narrowest weekly spend range, so within a band where predicted margin varies by only a few percent the observed values are dominated by demand noise. With a near-constant predicted series, the rank correlation carries little information and its sign is not stable.
- Impact: Display is the channel whose curve is least supported, and its allocation moves to its **upper bound** in every scenario. That is a coincidence of the two weakest pieces of evidence in Phase 9, so the recommendation must not present Display's increase as curve-driven. P9.12 reports it as binding at the upper bound, and P9.11 reports the allocation's robustness under perturbed elasticities and levels. It is also why Display's shift is kept inside the ±30% band rather than being allowed to run to its high credited ROAS.
- Evidence: `outputs/tables/phase9_curve_holdout.csv`, `outputs/tables/phase9_response_curves.csv`

### DQ-060 | Phase 9 | budget | DECISION
- What: The **objective is expected next-quarter return-adjusted contribution margin**, `Σ_c f_c(spend_c)`, with **return-adjusted revenue** and **gross revenue** computed as alternatives for the P9.11 sensitivity. Total paid spend is fixed, so maximising it is equivalent to maximising the portfolio's contribution ROAS.
- Rows affected: 5 paid channels, ₹64,54,094.51 of window spend_inr, ₹7,19,726.53 of credited return-adjusted contribution margin.
- Why: contribution margin is the money the business keeps, and the return adjustment removes orders that came back within 30 days. Gross revenue ignores discounts and return-adjusted revenue ignores cost of goods, so either would make a channel look better simply for selling discounted or low-margin product. A recommendation that only survives on gross revenue is therefore rejected by construction.
- Impact: on the declared objective the portfolio contribution ROAS is **0.1115**, and **every one of the five paid channels is below 1.0**: Email 0.4689, Display 0.1388, Paid Social 0.0913, Paid Search 0.0908, Affiliate 0.0890. So the optimisation reallocates between channels that all lose money on this measure — it does not find a profitable channel. That is stated in the notebook and must survive into the executive recommendation (S6).
- Evidence: `outputs/tables/phase9_objectives.csv`, `outputs/tables/phase9_outcome_region.csv`

### DQ-061 | Phase 9 | budget | DECISION
- What: The constrained problem is solved with **SLSQP from 12 starting points** — today's mix plus 11 Dirichlet draws — using an analytic gradient, and every solution is audited by `constraint_report`, which **raises** rather than warns.
- Rows affected: 5 paid channels, ₹64,54,094.51 of spend_inr, 6 independent S10 checks per solve.
- Why multiple starts: the feasible set is a box intersected with a hyperplane, so the optimum sits on a face and a single start can stop on the wrong one. Taking the best of 12 makes the reported solution insensitive to where the search began.
- Impact: all six checks pass (`total` equals ₹64,54,094.51 to the rupee, paid channels only, every share ≥ 8%, every share inside its own band, shares and rupees agree, nothing negative). Expected return-adjusted contribution margin rises **₹7,19,726.53 → ₹7,93,269.77**, an uplift of **₹73,543.24 (10.22%)**. **Binding constraints are reported, not inferred**: Display sits at its upper bound (marginal return 0.113451) and Email at its single-point box (0.366034), while the three interior channels all equalise at **0.077851**. The equalisation is the proof that the interior is genuinely optimal; the two corners are the proof that the rules — not the curves — chose those numbers.
- Evidence: `outputs/tables/phase9_optimum.csv`, `outputs/tables/phase9_constraint_checks.csv`, `tests/test_optimisation.py::test_interior_channels_equalise_their_marginal_return`

### DQ-062 | Phase 9 | budget | DECISION
- What: **The current allocation is not feasible under the S10 rules it is measured against.** Email spends **4.54%** and Display **7.71%** of paid budget, and the declared floor is **8%**. A **compliant baseline** is therefore defined as the least-squares projection of today's shares onto the S10 box intersected with the simplex, and it is reported separately from the optimisation result.
- Rows affected: 5 paid channels; **2 of 5** start below the floor (`below_floor_at_baseline = True`).
- Why this matters more than it looks: every "uplift" quoted from this phase is measured against a baseline that breaks a rule. Conflating the mandatory correction with the discretionary reallocation would let a rule-driven correction be reported as an optimisation gain, which is exactly the kind of attribution error S6 forbids elsewhere.
- Impact: the compliant plan is **Email ₹2,92,824.05 → ₹5,16,327.56 (+₹2,23,503.51)**, **Display ₹4,97,527.21 → ₹5,16,327.56 (+₹18,800.35)**, and **−₹80,767.95 each** from Paid Search, Paid Social and Affiliate. It moves **₹2,42,303.86** of spend_inr and raises expected margin by **₹68,572.93 (9.53%)** — **93.2%** of the total modelled uplift of ₹73,543.24. The discretionary remainder moves a further ₹1,30,457.81 for **₹4,970.31 (3.8 paise per rupee)**. **More than half of Phase 9's "optimisation" is the floor correction**, and the report must say so in the same breath as the number.
- Evidence: `outputs/tables/phase9_compliant_baseline.csv`, `outputs/tables/phase9_staged_frontier.csv`, `tests/test_optimisation.py::test_the_current_mix_breaks_the_floor`

### DQ-063 | Phase 9 | calendar | DECISION
- What: The three scenarios are **defined numerically from the data's own `budget_scenario` partitions** rather than assumed: **Baseline** (508 days, identity multiplier 1.0000 by construction), **Conservative** (118 `Constrained` days), **Festival-surge** (104 `Festival Surge` days, every one a `festival_period_flag` day). Each scenario's assumption is a per-channel multiplier on credited margin per rupee, with a 300-draw day-resampling bootstrap interval.
- Rows affected: 730 calendar days; 450 paid channel-days in the window; 5 channels × 3 scenarios = 15 multipliers.
- Why: inventing scenario uplift factors would be an unlogged assumption. The data already contains the three environments and their observed returns, so the multipliers are **measured**. Where a channel's interval contains 1 the multiplier shrinks to the pooled ratio (`DQ-064`), so only differences that clear the noise move the allocation.
- Impact: observed per-channel multipliers range **0.8387** (Display, Festival-surge, interval excludes 1) to **1.0456** (Display, Conservative, shrunk). Expected uplift is **₹73,543.24 (10.22%)** Baseline, **₹72,677.58 (10.97%)** Conservative and **₹66,573.71 (10.27%)** Festival-surge, all at the identical total of ₹64,54,094.51. **Festival-surge is a what-if, not a forecast**: the next quarter may contain no festival days, and the report must say so wherever the number appears.
- Evidence: `outputs/tables/phase9_scenario_multipliers.csv`, `outputs/tables/phase9_scenario_comparison.csv`, `outputs/tables/phase9_scenario_allocations.csv`

### DQ-064 | Phase 9 | calendar | ASSUMPTION
- What: **Declared shrinkage rule for scenario multipliers.** If a channel's multiplier interval contains 1, the channel-level multiplier is replaced by the **pooled** multiplier across channels for that scenario; otherwise the channel's own ratio is used.
- Rows affected: 8 of 10 non-baseline multipliers are shrunk (Conservative 4 of 5, Festival-surge 4 of 5). Paid Search under Conservative (0.8742, interval [0.7890, 0.9716]) and Display and Paid Search under Festival-surge (0.8387 and 0.8935) keep their own values.
- Why: a channel with 118 or 104 scenario days and a noisy credited-margin series can produce a ratio that is indistinguishable from "no change" but numerically far from 1. Letting that ratio steer the budget would be fitting noise. Shrinking to the pooled ratio says "this channel behaves like the portfolio" until the data says otherwise, which is the conservative choice for a spending decision.
- Impact: the shrinkage is what makes the Conservative scenario move Paid Search (−29.3%) and Paid Social (+25.6%) rather than nudging everything slightly — the two channels that clear the noise carry the scenario's signal. It also keeps Festival-surge from over-reacting to Affiliate's wide interval [0.7646, 1.0203].
- Evidence: `outputs/tables/phase9_scenario_multipliers.csv`, `tests/test_optimisation.py::test_scenario_multipliers_carry_intervals_and_a_shrinkage_rule`

### DQ-065 | Phase 9 | channel_region_daily | DECISION
- What: **The customer-experience guardrail is tested, not thresholded.** A flat "1.25× the channel's median region" rule flagged **24 of 30** channel-regions on this data, which is noise rather than risk. The rule is replaced by one-sided tests against the channel's own pooled rate: exact **binomial** for `cancellation_rate`, upper-tail **Poisson** for `support_contacts_per_order`, **binomial** against the pooled cross-region rate for `payment_failure_rate` (a journey-level property, so it is attached by region not channel), and the 1.25× ratio rule kept only for `avg_page_load_seconds` and `app_crash_rate`, where no per-region variance is available.
- Rows affected: 30 channel-regions; flag count falls from **24 to 5**.
- Why: a guardrail that fires almost everywhere is decoration. With six regions per channel and a few dozen orders per region, a flat ratio cannot separate a real excess from sampling variation, and a rule that flags 80% of cells provides no protection and no information.
- Impact: **cancellations, payment failures, page load and app crash rate raise no flags at all.** The smallest one-sided binomial p-value for cancellations is 0.12; payment failures bottom out at p = 0.104 (South, 0.0291 vs a pooled 0.0254); page load varies by at most 5% across regions and crash rate by at most 12%. **Only support contacts clear the bar**, and they clear it clearly: Affiliate North-East takes **4.00 contacts per order** against a channel pooled 1.04. Three of the five flags sit in thin cells (fewer than 30 orders) and are marked `thin_cell` — they may block an increase but may never be used to justify one (S16).
- Evidence: `outputs/tables/phase9_region_guardrails.csv`, `tests/test_gate_p9.py::test_the_guardrail_is_not_a_blanket_threshold`

### DQ-066 | Phase 9 | channel_region_daily | ASSUMPTION
- What: **Region split rule (declared).** The desired within-channel share is proportional to the region's credited contribution margin per rupee; the delivered share is the feasible point closest to that desire inside a box of **[0.7, 1.3]×** the region's current within-channel share with `sum = 1`, solved as an explicit constrained least-squares projection. A guardrail-flagged region's **upper bound is lowered to its current rupees**, and where the guardrail and the region band disagree **the guardrail wins**, including on the lower bound.
- Rows affected: 30 channel-regions per plan; 5 capped by the guardrail.
- Why the solve rather than clip-and-renormalise: clip-then-renormalise silently pushes a capped region back above its cap, which is precisely what the guardrail exists to prevent. The first implementation did exactly that and moved **11 flagged regions up**; the projection fixes it. Why the cap is in **rupees** and not share: holding a share constant still hands a flagged region 30% more money when its channel budget grows, which is not what "do not increase" means.
- Impact: the region plan reconstructs the channel budgets to the rupee (total ₹64,54,094.51) and the largest increase among flagged regions is **₹0.00**. The split moves money toward East and West, which carry the highest credited returns inside most channels (Affiliate East 0.1237 vs Central 0.0266). The margin given up by freezing five regions is the price of not buying modelled margin with a worse customer experience, and it is a business judgement rather than an arithmetic result.
- Evidence: `outputs/tables/phase9_region_split.csv`, `outputs/tables/phase9_region_split_recommended.csv`, `tests/test_optimisation.py::test_no_flagged_region_receives_more_money`

### DQ-067 | Phase 9 | response curve | CORRECTION
- What: **The Monte Carlo must re-anchor each elasticity draw.** An earlier version drew the elasticity without recomputing the curve level, so `f_c(S_base)` no longer equalled the margin actually observed. Because `E[S**e] > S**E[e]` (Jensen), the mean simulated uplift came out **2.6× too large** and the 5th percentile strongly negative, which produced a **false "the plan is not robust, stage it"** conclusion.
- Rows affected: 1,000 draws × 3 scenarios × 5 channels per robustness run; the whole P9.11 conclusion.
- Why it was wrong: the uncertainty being modelled is about **curvature**, which the data cannot identify (`DQ-055`), not about the **level**, which was measured directly. Drawing the exponent while leaving the scale alone silently moved the level too, and the distortion grows with `ln S` — large for these channels.
- Impact: with each draw re-anchored so that `f_c(base_spend) = base_outcome` exactly, the simulated mean lands at **₹73,438** against a deterministic **₹73,543.24**, and the share of draws beating the current mix goes from ~79% to **100.0% in all three scenarios**, with a **positive** 5th percentile (**+₹49,031.70** Baseline, **+₹47,534.67** Conservative, **+₹43,917.58** Festival-surge). The recommendation changes from a staged subset to the **full constrained optimum**. This entry exists because the wrong version was already believed; a regression test now asserts that every draw reproduces the observed anchor.
- Evidence: `outputs/tables/phase9_monte_carlo.csv`, `outputs/tables/phase9_staged_frontier.csv`, `tests/test_optimisation.py::test_every_draw_reproduces_the_observed_margin_at_todays_spend`

### DQ-068 | Phase 9 | budget | DECISION
- What: **Declared staging rule**, fixed before the numbers were inspected: (1) take the largest fraction of the discretionary shift that reaches the **90% confidence target**; (2) if no fraction does, take the most efficient fraction whose 5th percentile beats the compliant plan's by at least **1% of that plan's own expected uplift**; (3) otherwise take **0** and recommend compliance only. Staging is measured **from the compliant baseline, not from today's mix**, because today's mix is not a legal starting point (`DQ-062`).
- Rows affected: 11 fractions (0.0 to 1.0) × 1,000 paired draws.
- Why: a rule chosen after seeing the frontier can be fitted to the answer. Committing to the order of precedence in advance — and to a materiality floor so a knife-edge bootstrap difference cannot decide a quarter's budget — is what makes the choice auditable. An earlier version without the materiality floor flipped between fraction 0.0 and 0.1 across scenarios on a ₹491 difference.
- Impact: **every fraction reaches the target (100% of draws), so the rule takes fraction 1.0** and the recommendation is the full constrained optimum. The frontier still earns its place because it prices the two halves of the plan: **93.2%** of the gain is the mandatory floor correction and **6.8%** is the actual reallocation. Efficiency falls monotonically with distance travelled (28.3 paise per rupee at compliance, 3.8 paise for the discretionary remainder), while the 5th percentile *rises* (+₹45,151 → +₹49,032), so there is no risk-versus-distance trade-off to make.
- Evidence: `outputs/tables/phase9_staged_frontier.csv`, `outputs/tables/phase9_recommended_plan.csv`, `tests/test_gate_p9.py::test_either_the_target_is_met_or_a_smaller_shift_is_chosen`

### DQ-069 | Phase 9 | response curve | ASSUMPTION
- What: **Alternative response-curve family for the sensitivity suite.** A logarithmic curve `f(S) = observed × (1 + e × ln(S / S_observed))` is compared with the power law. Both pass exactly through the observed last-90-day point and both have the **same local elasticity** there, so switching family changes **curvature only**.
- Rows affected: 5 channels; one of ten sensitivity variants.
- Why: P9.11 asks for a response-curve-family sensitivity, and a Hill or exponential-saturation curve would need parameters this data cannot identify on top of the elasticity it already cannot identify. A family with the same anchor and the same slope at the anchor isolates the one thing that differs — how fast returns fall away from today's spend — without smuggling in a second unidentified parameter.
- Impact: the logarithmic family lowers the modelled uplift from **10.22% to 7.21%** and moves shares by at most **0.014**, with **all five** channels keeping the base plan's direction. So the plan's shape survives a materially faster decay in returns, which is the useful statement; its magnitude does not, which is already known from `DQ-055`.
- Evidence: `outputs/tables/phase9_sensitivity_grid.csv`, `tests/test_optimisation.py::test_log_family_is_concave_and_passes_through_the_anchor`

### DQ-070 | Phase 9 | budget | DECISION
- What: **The recommendation is decomposed per channel, and the decomposition is exact.** For a separable objective the change is `Σ_c [f_c(proposed_c) − f_c(baseline_c)]`, so the parts sum to the total with no residual; the identity is asserted against `curve_value(proposed) − curve_value(baseline)` rather than assumed.
- Rows affected: 5 paid channels; total uplift ₹73,543.24.
- Why report a share that can exceed 100%: because the alternative hides the giveaway. Email contributes **₹85,049.41**, which is **116%** of the total, because the other four channels each give some back: **Display +₹17,256.23**, **Paid Social −₹2,711.02**, **Paid Search −₹12,354.61**, **Affiliate −₹13,696.76**. A normalised share column that never exceeded 1.0 would have to suppress or rescale one of those numbers.
- Impact: the table lets a reader see that **one channel carries the modelled gain and four pay for it**, which is the honest description of what the 8% floor plus a 0.4689 credited contribution ROAS does. It also shows Display is the only other gainer and that it gains because the **±30% band**, not the floor, is what stops it.
- Evidence: `outputs/tables/phase9_uplift_decomposition.csv`, `outputs/tables/phase9_recommendation.csv`, `tests/test_optimisation.py::test_uplift_decomposition_sums_exactly`

### DQ-071 | Phase 9 | budget | DECISION
- What: **Gate 9 is verified twice, by different code.** The notebook's final cell recomposes every check from the saved tables; `tests/test_gate_p9.py` **re-derives the S10 arithmetic independently** rather than calling `constraint_report`, so a shared bug between the optimiser and its own audit cannot pass both.
- Rows affected: 13 gate checks in the notebook table; 28 gate tests.
- Why independent recomputation: the audit inside the module and the optimiser share the same bounds frame and the same tolerance constants. A gate that called the same function would confirm that the function is self-consistent, not that the allocation is correct.
- Impact: the gate confirms three feasible scenario allocations with identical totals (₹64,54,094.51), a region plan that reconciles and gives no flagged region a rupee more, a sensitivity suite of ten re-solves that all keep the total and the box, a stated robustness position, an exact decomposition, and the record-keeping (13/13 notebook checks, DQ entries, progress lines, plan ticks, ledger rows).
- Evidence: `outputs/tables/phase9_gate_checks.csv`, `tests/test_gate_p9.py`

### DQ-072 | Phase 10 | recommendations | DECISION
- What: **Eight candidate interventions** were taken from Phases 3 to 9 for scoring, and **two were rejected before scoring** for being outside the brief: "raise total paid budget" (S10 fixes the total at the last 90 days, so it is not a legal decision) and "target high-fraud-risk customers with discounts" (S11 forbids it without a guardrail, and nothing in this data identifies a safe one).
- Rows affected: 10 candidate ideas, 8 scored, 3 selected.
- Why: the purpose of a long list is to make the rejects visible. A document that shows only the three chosen actions cannot be argued with, because the reader cannot see what was left out or why.
- Impact: the eight scored candidates are budget (P9), measurement (P4/P5), personalisation (P5), checkout friction (P3), region guardrails (P9), spend governance (P9), never-purchaser activation (P3) and the early-journey model (P7/P8). Two candidates carry an impact of exactly zero on purpose — the region guardrail is protective and the frozen model has no validated lift — rather than being dropped, so the zero is on the record.
- Evidence: `outputs/tables/phase10_candidate_scorecard.csv`, `outputs/tables/phase10_impact_bases.csv`

### DQ-073 | Phase 10 | recommendations | DECISION
- What: **Scoring weights and selection rule, declared before the ranking was inspected.** `score = impact_mid_inr × confidence × risk_defence ÷ effort`, with High/Medium/Low mapped to {1.0, 0.6, 0.3} for confidence, {1.0, 1.5, 2.5} for effort and {1.0, 0.85, 0.6} for risk. Selection takes the top three by score **but forces in the measurement candidate**, and **rank follows the score, not the order candidates were forced in**.
- Rows affected: 8 candidates; 3 selected, ranked budget 1, measurement 2, personalisation 3.
- Why: the weights are judgements, so they are printed in the document and the score is reproducible. Forcing measurement in is the mechanism that satisfies P10.04 without relying on memory. Ranking by score rather than by inclusion order matters because an earlier version put the forced candidate first, which would have told a reader that the control outranks the action it controls.
- Impact: budget scores **62,422**, measurement **48,959**, personalisation **23,896**; spend governance (21,449) is the highest-scoring reject. An earlier draft credited measurement with the *sum* of the other two recommendations' impacts, which put it first by double-counting a margin it cannot protect; scoping it to Recommendation 1 alone fixed both the rank and the logic.
- Evidence: `outputs/tables/phase10_candidate_scorecard.csv`, `visualizations/phase10_candidate_scores.png`, `tests/test_recommendations.py::test_forced_candidate_is_not_promoted_above_its_score`

### DQ-074 | Phase 10 | recommendations | ASSUMPTION
- What: **Every impact is quoted per quarter in INR, with its basis labelled.** Where the underlying figure is not margin — the measurement recommendation corrects *reported revenue*, and the spend-governance candidate measures *spend* — the basis column says so and the score uses the margin at stake instead. The three ranges are **never summed**.
- Rows affected: 3 recommendations, 8 candidates, 8 impact bases.
- Why: S4 requires every money value to carry its type, and the fastest way to break this phase is to add a revenue over-claim to a margin uplift and call it a total. The three recommendations measure a reallocation, a randomised margin lift and a control over the first; a total would count the same rupee twice.
- Impact: Recommendation 1 is ₹49,032 to ₹98,318 a quarter (midpoint ₹73,438); Recommendation 2 is ₹0 to ₹98,318 (midpoint ₹73,438, scoped to the margin at stake in Recommendation 1); Recommendation 3 is ₹4,354 to ₹1.20 lakh (midpoint ₹59,740). The document states explicitly that the ranges are not added together.
- Evidence: `report/recommendations.md`, `outputs/tables/phase10_impact_bases.csv`, `tests/test_gate_p10.py::test_ranges_are_not_summed`

### DQ-075 | Phase 10 | recommendations | ASSUMPTION
- What: **The personalisation effect is scaled from "per 1,000 consenting customers" to a quarter** using **6,728 consenting customers per quarter** (53,824 consenting customers across the 8 quarters the data covers). The extra discount the offer releases is reported separately and **excluded from the margin range**, because a discount saving is not margin.
- Rows affected: 53,824 consenting customers of 75,000; 71.8% consent.
- Why: the Phase 5 experiment is customer-level, so its effect is per customer. Quoting it per 1,000 customers is readable but not a budget number. Converting needs a denominator, and the honest one is the consenting base divided by the window length, because the effect is only valid for consenting customers.
- Impact: content-led personalisation is **+₹8,879.26 per 1,000 consenting customers** → **₹59,740 a quarter at midpoint** (₹4,354 to ₹1.20 lakh). The offer's **₹91,899.50 per 1,000** of extra discount is **₹6,18,299 a quarter**, reported as a discount item so it cannot be mistaken for margin. Because 28.2% of customers are `No` or `Unknown` and exist only in Control, none of this generalises to them.
- Evidence: `outputs/tables/phase10_impact_bases.csv`, `outputs/tables/phase5_secondary_outcomes.csv`, `tests/test_recommendations.py::test_personalisation_impact_scales_per_1000_to_per_quarter`

### DQ-076 | Phase 10 | recommendations | DECISION
- What: **Seven consistency checks** are run against the recommendations before the document is written: exactly three ranked (S12); every required field populated; the budget recommendation is a feasible S10 allocation; every recommendation names a guardrail and a stop condition (S11); a measurement recommendation is present (P10.04); every recommendation states what it cannot claim and the budget one disclaims causation (S6); consent bias and synthetic data are stated where they bite.
- Rows affected: 3 recommendations; 7 checks, all passing.
- Why: P10.04 asks for a consistency check, and the checks that matter are the ones that would catch a plausible but wrong document. The S6 check in particular asserts that the budget recommendation's *cannot claim* section names causation, because a 10.22% figure with an interval around it reads like a forecast.
- Impact: the budget recommendation is asserted against the Phase 9 Baseline allocation directly — total ₹64,54,094.51, every share inside its own ±30% band and at or above the 8% floor, paid channels only — so the document cannot recommend an allocation the optimiser would reject.
- Evidence: `outputs/tables/phase10_consistency_checks.csv`, `tests/test_gate_p10.py::test_consistency_checks_are_all_green`

### DQ-077 | Phase 10 | recommendations | CORRECTION
- What: **The first rendered document failed the S6 language audit** — not for banned causal phrases, of which there were none, but because it contained **none of the required qualifiers** (`association`, `not a causal`, `non-random`). The audit is a two-sided test and the first draft satisfied only one side.
- Rows affected: 1 document, 1 sentence amended.
- Why: the qualifier list exists so that a reader cannot mistake attribution for causation. A document that never uses the word "association" while quoting a credited ROAS ranking is exactly the failure mode the rule is aiming at, even without a single banned phrase.
- Impact: the attribution bullet now reads that the budget figure is **not a causal** estimate, applied to an **association** between spend and credited margin, and that the personalisation figure comes from a **randomised** experiment rather than a non-random comparison. Final audit: **0 banned phrases, 3 required qualifiers, PASS**. The document is audited **after** rendering and the verdict is written into the file, so the published copy always reports the audit of its own text.
- Evidence: `outputs/tables/phase10_language_audit.csv`, `report/recommendations.md`, `tests/test_gate_p10.py::test_required_qualifier_is_present`

### DQ-078 | Phase 10 | recommendations | DECISION
- What: **`report/recommendations.md` is generated inside the Phase 10 notebook** from the tables the notebook computed, in the same way the model card is generated in Phase 8 (`DQ-048`). It is not hand-edited afterwards; a correction to a number belongs in the phase that produced it, and regenerating is how it reaches the recommendation.
- Rows affected: 1 document, **193 lines**; 8 candidate rows and 3 recommendation blocks interpolated at run time.
- Why: a hand-written recommendation drifts from its evidence the first time a number is corrected. Every rupee figure in the document is now an interpolation of a Phase 3–9 artefact, and `tests/test_gate_p10.py` re-derives those figures from the same artefacts and fails if the document disagrees.
- Impact: the document carries the decision, the evidence with file-level citations, the impact range with its assumptions, the owner role, the risks with a stop condition, the dated success test and an explicit *cannot claim* section for each of the three. It states that the data is synthetic, that consent bias bounds the personalisation estimate, and that the three ranges are not additive.
- Evidence: `report/recommendations.md`, `notebooks/phase-10-recommendations.ipynb`, `tests/test_gate_p10.py::test_every_cited_source_file_exists`

### DQ-079 | Phase 11 | deliverables | DECISION
- What: The **analysis report is generated**, not written by hand. `scripts/build_deliverables.py` assembles it with reportlab from the Phase 1–10 artefacts, in the same spirit as the Phase 8 model card (`DQ-048`), and writes `outputs/deliverables/ShopSphere_Report.pdf`.
- Rows affected: none — documentation over 120,000 journeys, 20,343 orders and the Phase 9 budget tables. **28 pages in total, of which 9 are main body and 19 are appendix**, inside the 15-page main-body limit.
- Why generated: a hand-written report drifts from its evidence the first time a number is corrected. Every rupee figure and every percentage in the report is read from a CSV the earlier phases produced, so a correction to a phase propagates to the report by re-running the build.
- Impact: the report covers every section the brief prescribes — executive summary, data and quality (A), funnel/cohorts/segments (B), attribution and reconciliation (C), experiments (D), conversion model (E), budget (F), recommendations (G) and limitations and ethics — plus an appendix with the cleaned data dictionary, the full data-quality log, the extra tables behind sections F and G, and references. Nine charts, each with a title, stated units, a named money type and a one-line takeaway.
- Evidence: `outputs/deliverables/ShopSphere_Report.pdf`, `outputs/deliverables/report_page_limits.json`, `outputs/deliverables/figure_captions.json`

### DQ-080 | Phase 11 | deliverables | DECISION
- What: **`reportlab` 5.1.3 was added to the environment** to produce the report PDF, pinned in `requirements.txt` and declared in `pyproject.toml`. No PDF toolchain (pandoc, LaTeX, wkhtmltopdf) was available in the environment, and adding one would have made reproduction depend on a system install rather than on the Python environment.
- Rows affected: none — dependency change only.
- Why this is logged: AGENTS section 13.6 says to choose an equivalent that keeps reproducibility, record it in `requirements.txt` and note it. `reportlab` is pure Python, pinned, and installs from the same index as every other dependency, so a fresh environment reproduces the deliverable with `uv sync`.
- Impact: the build is a single command, `uv run python scripts/build_deliverables.py`, and it fails loudly if any size limit or ledger check fails. The base-14 PDF fonts have no rupee sign, so DejaVu is registered from the fonts matplotlib already ships — which is why the rupee figures render rather than showing a missing-glyph box.
- Evidence: `requirements.txt`, `pyproject.toml`, `tests/test_gate_p11.py::test_requirements_are_pinned`

### DQ-081 | Phase 11 | deliverables | CORRECTION
- What: **Ledger coverage of the report and deck went from 80% to 100%** across 130 money and percentage claims. Nineteen ledger rows were added for figures the analysis had published but never recorded, and one matcher gap was fixed.
- Rows affected: 19 new rows in `outputs/logs/numbers_ledger.csv` (N-0154 onwards); 0 claims in the documents were wrong on inspection.
- Why: `P11.08` requires every number in the report and deck to exist in the ledger with its source file. The missing rows were all **Phase 3–5** figures — Display and Paid Search spend, the add-to-cart share, the view-through share, the per-1,000 personalisation results, the zero-cost break-even, and the cost of contacting nobody — because the ledger had been built mainly from Phases 7–10.
- Impact: the matcher also had to learn Indian shorthand. A document that says "₹1.64 crore" is quoting 16,445,678 with rounding, so compact-unit claims are compared at a looser tolerance than exact rupee figures; without that, four correct figures failed as if they were invented.
- Evidence: `outputs/deliverables/ledger_gaps.csv` (empty), `outputs/deliverables/DELIVERABLES.md`, `tests/test_gate_p11.py::test_every_published_figure_is_in_the_ledger`

### DQ-082 | Phase 11 | deliverables | DISCREPANCY
- What: **Two defects in the report's prose were found by the ledger check and fixed.**
- Rows affected: two sentences; no numbers changed in any table.
- Why: (1) the executive summary described the platform gap as "a -58.5% over-claim", which contradicts itself — the over-claim is +58.5%, and 58.5% of the *claim* is unsupported; (2) the consenting share was computed as `53,824 / 150,000 = 35.9%` because the denominator summed the consent table's own Total row, so the correct 71.8% was understated by exactly the double count.
- Impact: both are exactly the class of error a generated document is supposed to prevent, and both were caught because the ledger carries the true value (0.7177 for consent, the over-claim figure for the gap) and refused to match the prose. The first sentence now reads that "58.5% of the claim is unsupported"; the second now reads 71.8%. The `consenting_share` helper excludes the Total row explicitly and is unit-tested through the gate.
- Evidence: `outputs/deliverables/report_text.txt`, `outputs/tables/phase5_consent_structure.csv`, `outputs/logs/numbers_ledger.csv`

### DQ-083 | Phase 11 | deliverables | DECISION
- What: The **executive deck is eight slides**, one message each, following the prescribed storyline: the decision and the answer; why platform numbers cannot be trusted; the attribution view; personalisation; the early-journey model; the budget recommendation across three scenarios; the three actions with owner, impact and success test; and risks with next steps.
- Rows affected: 8 slides, inside the 6-to-8 limit.
- Why eight and not six: the brief's suggested storyline names eight messages, and each of the three deletions that would have fitted six — dropping attribution, dropping the model caveat or dropping risks — removes either the evidence for the budget decision or the honesty about what the model is worth. The model slide exists specifically to stop the 0.8834 headline being quoted on its own.
- Impact: every slide states a claim rather than a label, and the three-action slide carries the owner, the rupee range and the success threshold in a single table so the deck can be read without the report. The deck's figures are the same artefacts as the report's, so the two cannot disagree.
- Evidence: `outputs/deliverables/ShopSphere_Deck.pptx`, `outputs/deliverables/deck_text.txt`, `tests/test_gate_p11.py::test_deck_has_one_message_per_slide`

### DQ-084 | Phase 11 | deliverables | DECISION
- What: The **predictions table is delivered with its schema and its threshold provenance**: `ShopSphere_Predictions.csv` (9,275 rows, one per test journey), `decision_threshold.json` and `PREDICTIONS_SCHEMA.md`.
- Rows affected: 9,275 rows; `journey_id` verified unique.
- Why a schema document: the predictions file is only useful to someone who did not build it. The schema lists every column with its dtype, null count and an example, states the frozen threshold and model version, and says how to use the file — threshold on `predicted_probability` at exactly the frozen value and do not re-tune.
- Impact: the schema also carries the limits that travel with the file: the frozen decision is equivalent to `n_events_so_far <= 2`, precision of 1.000 is a generator artefact, so any cost saving derived from the file is an upper bound, and the threshold sits on an identical-cost plateau. A reader cannot use the file without meeting those caveats.
- Evidence: `outputs/deliverables/ShopSphere_Predictions.csv`, `outputs/deliverables/decision_threshold.json`, `outputs/deliverables/PREDICTIONS_SCHEMA.md`

### DQ-085 | Phase 11 | deliverables | DECISION
- What: **Size limits are measured from the produced files, not asserted from a constant.** Page count is read from the PDF's page objects, slide count from the presentation object model, and model-card length from the file's lines. The build fails if any limit is exceeded.
- Rows affected: 3 limits checked per build — report main body ≤ 15 pages (measured 9), deck 6 to 8 slides (measured 8), model card ≤ 130 lines (measured 113).
- Why: a constant in a test proves only that someone typed it. Measuring the artefact proves the artefact. The report's main-body/additional split is recorded as the page on which the appendix marker is drawn during the build, so the boundary cannot drift from the document.
- Impact: the brief's page limit applies to the main body, and the appendix is 19 pages of data dictionary and full data-quality log. Quoting "28 pages" as the report length would be accurate but would misrepresent the limit, so both numbers are reported and only the main body is tested against 15.
- Evidence: `outputs/deliverables/report_page_limits.json`, `src/shopsphere/deliverables.py`, `tests/test_gate_p11.py::test_report_main_body_within_page_limit`

### DQ-086 | Phase 11 | deliverables | DECISION
- What: **All deliverables are written to `outputs/deliverables/`** as requested, with a manifest that names each of the six and the supporting files.
- Rows affected: 7 delivered files plus supporting artefacts (report text, deck text, figure captions, ledger gaps, page limits).
- Why a manifest: the brief asks for six deliverables and this phase produces them from a pipeline, so the reader needs one page that says what exists, where it is, how big it is and whether it met its limit — rather than inferring it from a directory listing.
- Impact: `DELIVERABLES.md` lists the six with paths and sizes, the three size checks with measured values and pass/fail, the ledger coverage result, and the supporting files. The gate re-checks all of it.
- Evidence: `outputs/deliverables/DELIVERABLES.md`, `tests/test_gate_p11.py::test_deliverables_manifest_lists_all_six`

### DQ-087 | Phase 11 | customer + order | DISCREPANCY
- What: **`customer_dim.lifetime_orders` cannot be reconciled with the two-year order file**, and the two must never be combined into one "loyalty" statistic. The customer snapshot reports **70,522 of 75,000 customers with at least one lifetime order** (mean 7.07, maximum 40). The order table contains **20,343 orders from only 17,294 distinct customer ids** across 2024-07-01 to 2026-06-30, with **530 orders carrying no customer id at all**.
- Rows affected: 75,000 customer rows; 20,343 orders of which 530 are anonymous; 17,294 distinct ordering customers.
- Why: the snapshot is a mid-2026 statement of lifetime history and was generated as an independent attribute in the synthetic data, so its scope is longer than the two-year order window. Neither field is wrong on its own terms; they answer different questions. This is the same snapshot that `DQ-016`/`S7` bans as a model feature, because `lifetime_*` describes customers *after* the 2024–2025 events being modelled.
- Impact: **every repeat-purchase claim in this project must cite the order file**, and every never-purchaser claim must cite the snapshot. On the order file, **2,278 of 17,294 buying customers (13.2%) place a second order**, and while **57.8% of customers make more than one journey**, buying twice is rare. Quoting the snapshot's 7.07 mean lifetime orders alongside a 17,294-customer order base would overstate loyalty by a factor of about four, so the two are reported separately and labelled by source. The executive summary and Section B of the report use the snapshot for the never-purchaser share (5.97%) and the order file for repeat purchasing, and say which is which.
- Evidence: `data/cleaned/customer_dim.parquet`, `data/cleaned/order.parquet`, `outputs/tables/phase3_never_purchasers.csv`, `outputs/tables/phase3_cohort_retention.csv`, `ANALYSIS.md`

### DQ-088 | Phase 11 | deliverables | DECISION
- What: A **markdown edition of the analysis report** is delivered as `REPORT-FINAL.MD` in the repository root, with figures referenced from `visualizations/` and a full appendix. It sits alongside the generated PDF (`outputs/deliverables/ShopSphere_Report.pdf`), not in place of it.
- Rows affected: none — documentation over the Phase 1–10 artefacts. **15 pages of main body** (at the 15-page limit), **3 pages of appendix**, 18 pages in total; 10 figures and 21 tables in the main body.
- Why a second report: markdown is reviewable in a pull request and diffable line by line, which the PDF is not. The PDF remains the presentation artefact; the markdown is the one a reviewer can comment on. Both are generated from the same Phase 1–10 tables, so they cannot disagree on a number.
- Impact: the page limit is **measured rather than asserted**. `scripts/render_markdown_report.py` converts the markdown to A4 PDF with reportlab, embeds every figure at page width, and counts the pages before the appendix heading; it writes `outputs/deliverables/report_final_page_limits.json` and fails if the body exceeds 15 pages. The appendix carries the data dictionary summary, an index of all 87 data-quality entries, the candidate scorecard, the sensitivity grid, the scenario allocations, the ledger extract and the size verification. The full text of every DQ entry remains in `ShopSphere_Data_Quality_Log.md` and in the PDF appendix rather than being duplicated a third time.
- Evidence: `REPORT-FINAL.MD`, `outputs/deliverables/REPORT-FINAL.pdf`, `outputs/deliverables/report_final_page_limits.json`, `scripts/render_markdown_report.py`
