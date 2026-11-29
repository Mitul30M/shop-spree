# Data Dictionary — `shopsphere_touchpoint_conversion_data.xlsx`

| | |
|---|---|
| **Source file** | `data/raw/shopsphere_touchpoint_conversion_data.xlsx` (sheet `in`) |
| **Grain** | One row per touchpoint (event) within a journey — 372,960 events across 120,000 journeys (1–7 events each, mean 3.1) |
| **Rows × Columns** | 372,960 × 27 |
| **Period** | Event timestamps 2024-07-01 to 2026-07-01 (UTC); 732 distinct reported dates |
| **Primary key** | `touchpoint_id` (not unique — 700 duplicated ids, differing only in `ingestion_ts_utc`) |
| **Foreign keys** | `customer_id` → customer table (null for anonymous); `campaign_id` → campaign table (null for organic/direct) |
| **Role** | Journey-level event log: funnel stages, attribution credit, conversion target and order outcomes |

The measurement backbone of the case study. Every channel, device, region and attribution analysis is built from this event log, and `converted_within_7d` is the modelling target.

## Columns

| # | Column | Type | What it represents |
|---|---|---|---|
| 1 | `touchpoint_id` | string | Event identifier (`TP#########`); 700 ids repeat because the same event was ingested twice with a different load timestamp. |
| 2 | `journey_id` | string | Journey key (`JRN########`); the unit of analysis for attribution and conversion modelling (120,000 journeys). |
| 3 | `session_id` | string | Session key (`SES########_NN`); a journey spans 1–4 sessions, so session-level funnels need this key. |
| 4 | `customer_id` | string | Customer key; null for 15,655 events (4.2%) that are anonymous/unmatched, which is why `experiment_group` has an `Unassigned` level. |
| 5 | `event_timestamp` | string (ISO 8601 UTC) | Exact event time in UTC; stored as text, so parse before any time-based feature or join. |
| 6 | `event_date_reported` | date | Date the source system reported the event; matches the timestamp date for 99.1% of rows but is off by ±1–2 days for the rest (range 2024-06-30 to 2026-07-01). |
| 7 | `channel` | string | Channel that delivered the touchpoint: Paid Search, Paid Social, Display, Email, Affiliate, Organic, Direct. |
| 8 | `campaign_id` | string | Campaign that produced the touchpoint; null for 30.6% of rows, all Organic or Direct, which carry no campaign. |
| 9 | `event_type` | string | Funnel stage: `impression`, `click`, `landing_view`, `site_search`, `product_view`, `add_to_cart`, `checkout_start`, `purchase`. |
| 10 | `touch_position` | string | Position of the touchpoint in the journey: `First`, `Middle`, `Last`, or `Single` (journey of one event). |
| 11 | `device_type` | string | Device used: Android App, iOS App, Mobile Web, Desktop Web. |
| 12 | `platform` | string | Coarse platform grouping: `App` or `Web`. |
| 13 | `product_category` | string | Product category involved in the event (8 categories: Fashion, Electronics, Beauty, Grocery, etc.). |
| 14 | `region_observed` | string | Region observed at event time (6 clean regions); unlike the customer table, no case/whitespace cleaning is needed. |
| 15 | `experiment_group` | string | Treatment seen on the journey: Control, Personalised Offer, Personalised Content, or `Unassigned` for anonymous traffic. |
| 16 | `converted_within_7d` | int | Conversion target, propagated at **journey level**: 1 on every touchpoint of a journey that converted within 7 days (20,343 journeys, 96,139 rows). |
| 17 | `order_id` | string | Order key (`ORD########`); populated only on `purchase` rows (5.46%), null elsewhere. |
| 18 | `order_value_inr` | float | Order value in INR; populated only on `purchase` rows (131–110,088). |
| 19 | `discount_value_inr` | float | Discount applied to the order in INR; purchase rows only. |
| 20 | `contribution_margin_inr` | float | Contribution margin of the order in INR (−158 to 9,841); purchase rows only and can be negative on heavily discounted orders. |
| 21 | `payment_failure_flag` | int | 1 if the payment attempt failed (0.81% of events); a checkout friction signal. |
| 22 | `returned_within_30d` | float | 1 if the order was returned within 30 days (9.2% of purchase rows); null for non-purchase rows. |
| 23 | `fraud_review_flag` | int | 1 if the event/order was flagged for fraud review (0.04%). |
| 24 | `attribution_credit_linear` | float | Linear (equal-split) credit for the touchpoint = 1 / number of touchpoints in its journey; sums to 1 per journey. |
| 25 | `attribution_credit_last_touch` | int | 1 on the last touchpoint of a journey, 0 otherwise; the last-touch attribution baseline. |
| 26 | `source_system` | string | Origin export: Ad Server Log, Affiliate Network, CRM Campaign Log, Google Ads Export, Social Ads Export, Web Analytics. |
| 27 | `ingestion_ts_utc` | string (ISO 8601 UTC) | When the event was loaded; the only field that differs in the 700 duplicate touchpoint ids. |

## Notes for analysis

- **`converted_within_7d` is journey-level, not row-level.** Filter to one row per journey (or take `max`) before computing a conversion rate, otherwise converted journeys are over-weighted by their number of touchpoints.
- **Deduplicate on `touchpoint_id`**, keeping the latest `ingestion_ts_utc`; the 700 repeats are otherwise identical and will inflate event counts and attribution credit.
- **Use `event_timestamp`, not `event_date_reported`**, for time ordering and joins. The reported date drifts by ±1–2 days on ~0.9% of rows, which is exactly the kind of mismatch that breaks campaign-day joins.
- **Attribution columns are pre-computed:** linear credit is exactly `1/n` per journey and last-touch sums to 1 per journey (except 234 journeys with multiple purchases, where it sums to 2). Recompute them yourself if you filter or deduplicate rows.
- **Outcome fields are purchase-only:** `order_id`, `order_value_inr`, `discount_value_inr`, `contribution_margin_inr` and `returned_within_30d` are null on 94.5% of rows. Never impute them.
- **Anonymous traffic:** 15,655 rows have no `customer_id` and `experiment_group = Unassigned`; they cannot be joined to profiles and must be reported as a coverage gap rather than dropped silently.
- **`purchase` rows ≠ distinct orders:** there are 20,380 purchase rows for 20,343 orders because 37 journeys contain two purchases.
