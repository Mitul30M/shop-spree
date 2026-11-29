# Data Dictionary — `shopsphere_channel_region_daily_data.xlsx`

| | |
|---|---|
| **Source file** | `data/raw/shopsphere_channel_region_daily_data.xlsx` (sheet `in`) |
| **Grain** | One row per date × channel × region (42 rows per date) |
| **Rows × Columns** | 30,660 × 23 |
| **Period** | 2024-07-01 to 2026-06-30 (730 dates, 7 channels, 6 regions) |
| **Primary key** | `performance_date` + `channel` + `region` (unique only after normalising region labels) |
| **Role** | Operating/finance view: budget, demand, service quality and external context by channel and region |

The "finance and operations" table. It is the only source with allocated budget, cancellations, returns, page load, crash rate and competitor/festival context, so it anchors the budget-optimisation and service-quality analysis.

## Columns

| # | Column | Type | What it represents |
|---|---|---|---|
| 1 | `performance_date` | date | Calendar date of the record; the daily grain. |
| 2 | `channel` | string | Marketing channel, including non-paid ones: Paid Search, Paid Social, Display, Email, Affiliate, Organic, Direct. |
| 3 | `region` | string | Sales region (North, South, East, West, Central, North-East); values are dirty — 18 variants from case and trailing-space differences that collapse to 6. |
| 4 | `allocated_budget_inr` | float | Budget allocated to that channel-region-day, in INR; the finance plan against which spend is compared. |
| 5 | `spend_inr` | float | Actual spend booked for the day, in INR; 92 nulls (0.3%) and never zero. |
| 6 | `reach` | int | Unique users reached that day. |
| 7 | `impressions` | int | Impressions delivered. |
| 8 | `clicks` | int | Clicks generated. |
| 9 | `sessions` | int | Sessions driven by the channel-region, the denominator for session CVR. |
| 10 | `new_customers` | int | First-time customers acquired that day. |
| 11 | `total_orders` | int | Orders attributed to the channel-region-day (0–8); summed across the table it matches the 20,343 distinct journey orders. |
| 12 | `gross_revenue_inr` | float | Gross order revenue in INR; zero whenever `total_orders` is zero (55.8% of rows). |
| 13 | `cancelled_orders` | int | Orders cancelled after placement; a service/quality signal, not a marketing success. |
| 14 | `returned_orders` | int | Orders returned; used to build return-adjusted revenue. |
| 15 | `customer_support_contacts` | int | Support contacts generated that day; a proxy for post-purchase friction and cost to serve. |
| 16 | `avg_page_load_seconds` | float | Average page load time (0.70–4.95s); a UX/technical guardrail. |
| 17 | `app_crash_rate` | float | Share of app sessions that crashed (0–0.16); an app-experience guardrail. |
| 18 | `competitor_intensity_index` | float | Index (1–100) of competitive pressure in the region; a control for demand context. |
| 19 | `festival_period_flag` | int | 1 if the date falls in a festival period, else 0; 104 flagged dates. |
| 20 | `weather_disruption_flag` | int | 1 if weather disruption affected the region that day, else 0; 239 flagged dates. |
| 21 | `budget_scenario` | string | Budget plan the date belongs to: `Baseline`, `Constrained`, or `Festival Surge`. Each date carries exactly one scenario, so scenarios partition the timeline rather than overlap. |
| 22 | `source_system` | string | Origin system for the row: `Marketing Finance Mart` or `Web Analytics Cost Model`. |
| 23 | `record_loaded_ts_utc` | string (ISO 8601 UTC) | Warehouse load timestamp, used for lineage and late-arriving-data checks. |

## Notes for analysis

- **Normalise `region` first:** `North `, `north`, `NORTH` are the same region. Without trimming/title-casing, the key is not unique and every regional roll-up is inflated.
- **Scenario, not duplicate:** 508 dates are `Baseline`, 118 `Constrained`, 104 `Festival Surge`. Do not treat the three as parallel versions of the same day; they are different periods of the plan.
- **Zero-revenue rows are real:** 55.8% of channel-region-days have no order. Zero-filling spend/revenue would corrupt CPA and ROAS — keep the zeros and handle the denominator explicitly.
- **Organic and Direct carry spend** (`~5.6M` and `~5.7M` INR) even though they are not paid media, so filter to paid channels before computing paid ROAS or applying the ±30% budget constraint.
- **Spend vs allocation:** `spend_inr / allocated_budget_inr` averages ~0.94 and never exceeds 1.05, so underspend is systematic rather than an error.
- **Revenue is gross:** use `gross_revenue_inr` minus cancellations/returns (and margin from the touchpoint table) to get contribution, per the case-study convention.
