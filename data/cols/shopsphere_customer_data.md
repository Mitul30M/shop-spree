# Data Dictionary — `shopsphere_customer_data.xlsx`

| | |
|---|---|
| **Source file** | `data/raw/shopsphere_customer_data.xlsx` (sheet `in`) |
| **Grain** | One row per customer **snapshot** — 75,150 rows for 75,000 distinct customers (150 customers have 2 versions) |
| **Rows × Columns** | 75,150 × 25 |
| **Period** | Signups 2021-01-28 to 2024-07-01; snapshot refreshed 2026-05-16 to 2026-07-03 |
| **Primary key** | `customer_id` (not unique — deduplicate to latest `record_updated_ts_utc`) |
| **Role** | Customer profile and segment attributes; the dimension table for joins and for the experiment/personalisation analysis |

Profile attributes, lifetime value and churn label per customer. Use it to segment journeys, balance experiment groups and test for selection effects in personalisation consent.

## Columns

| # | Column | Type | What it represents |
|---|---|---|---|
| 1 | `customer_id` | string | Customer key (`CUST#######`); appears twice for 150 customers, once per snapshot update. |
| 2 | `signup_date` | date | Date the customer registered; the anchor for cohort analysis. |
| 3 | `age` | float | Self-reported age in years (15–99); 897 nulls (1.19%), plus a few implausible values below 18 and above 80. |
| 4 | `gender` | string | Self-reported gender; 16 raw spellings/casings (e.g. `female`, ` Female`, `FEMALE`) that collapse to Male, Female, Non-binary, Prefer not to say. |
| 5 | `region` | string | Customer region; 24 raw variants from case/whitespace issues that collapse to the 6 operating regions. |
| 6 | `state` | string | Indian state of the customer; 22 values, nested within `region`. |
| 7 | `city_tier` | string | City classification: Tier 1, Tier 2, Tier 3. |
| 8 | `annual_income_band` | string | Household income band in INR lakhs (`<3L`, `3-6L`, `6-10L`, `10-20L`, `20L+`); 1,475 nulls (1.96%). |
| 9 | `preferred_language` | string | Preferred interface/communication language (8 Indian languages, English). |
| 10 | `preferred_device` | string | Primary device: Android App, iOS App, Mobile Web, Desktop Web. |
| 11 | `acquisition_channel` | string | Channel through which the customer was first acquired; the basis for channel-level cohort quality. |
| 12 | `loyalty_tier` | string | Loyalty programme tier: New, Silver, Gold, Platinum. |
| 13 | `customer_segment` | string | Behavioural segment: Value Seekers, Convenience First, Premium Digital, Category Loyalists, Occasional Shoppers. |
| 14 | `personalisation_consent` | string | Whether the customer consented to personalisation (Yes / No / Unknown); `No` and `Unknown` appear **only** in the Control group, which is the core selection problem for the experiment. |
| 15 | `app_user_flag` | int | 1 if the customer uses the app, else 0. |
| 16 | `experiment_group` | string | Assigned treatment: `Control`, `Personalised Offer`, `Personalised Content`. |
| 17 | `first_order_date` | date | Date of the first order; null (4,485 rows) exactly when `lifetime_orders = 0`, i.e. signed up but never purchased. |
| 18 | `lifetime_orders` | int | Total orders placed to date (0–40); 0 identifies never-purchasers. |
| 19 | `lifetime_gmv_inr` | float | Lifetime gross merchandise value in INR; 0 for never-purchasers, so it should not be used as an average denominator without care. |
| 20 | `return_rate_12m` | float | Share of the last 12 months' orders returned (0.0001–0.696); drives return-adjusted value. |
| 21 | `avg_discount_pct` | float | Average discount availed (0–0.537), a proxy for price sensitivity and margin leakage. |
| 22 | `days_since_last_purchase` | float | Recency in days (0–900); null for never-purchasers (same 4,485 rows). |
| 23 | `churn_180d_label` | int | Churn target: 1 if the customer has gone ~180 days without an order, else 0; never-purchasers are all 1. Base rate 17.3%. |
| 24 | `fraud_risk_band` | string | Risk classification: Low, Medium, High; a guardrail for offer/personalisation targeting. |
| 25 | `record_updated_ts_utc` | string (ISO 8601 UTC) | When this snapshot version was written; the tie-breaker for the 150 duplicated customers. |

## Notes for analysis

- **Deduplicate before joining:** keep the latest `record_updated_ts_utc` per `customer_id`, otherwise 150 customers double-count in every aggregate.
- **Selection bias is built in:** every `No`/`Unknown` consent customer sits in Control, so Control and treatment differ by construction. Report this rather than treating the groups as randomised.
- **Nulls are structural:** `first_order_date`, `days_since_last_purchase` and `lifetime_gmv_inr = 0` all mark the same 4,485 never-purchasers — do not impute them.
- **Normalise before use:** `gender` and `region` need case/whitespace normalisation; `region` must match the 6 regions used in the channel-region table.
- **Snapshot, not event log:** `record_updated_ts_utc` is a refresh date, not a change history — the table cannot tell you when a customer's tier or segment changed.
