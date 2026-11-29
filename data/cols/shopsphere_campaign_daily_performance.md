# Data Dictionary — `shopsphere_campaign_daily_performance.xlsx`

| | |
|---|---|
| **Source file** | `data/raw/shopsphere_campaign_daily_performance.xlsx` (sheet `in`) |
| **Grain** | One row per campaign per calendar day (campaign-day) |
| **Rows × Columns** | 17,205 × 23 |
| **Period** | 2024-07-01 to 2026-06-30 (730 distinct dates) |
| **Primary key** | `performance_date` + `campaign_id` (80 duplicate pairs exist, differing only in load timestamp) |
| **Role** | Paid-media platform reporting: spend, delivery, platform-attributed conversions and creative tests |

Platform-reported economics for the 60 paid campaigns. This is the "what the ad platforms claim" side of the measurement problem, so it is the natural comparison point for journey-based attribution.

## Columns

| # | Column | Type | What it represents |
|---|---|---|---|
| 1 | `performance_date` | date | Calendar date the campaign metrics belong to; the daily grain of the table. |
| 2 | `campaign_id` | string | Unique campaign identifier; the prefix encodes the channel (`CMP_PS` = Paid Search, `CMP_SO` = Paid Social, `CMP_DI` = Display, `CMP_EM` = Email, `CMP_AF` = Affiliate). |
| 3 | `channel` | string | Paid media channel the campaign runs in: Paid Search, Paid Social, Display, Email, Affiliate. |
| 4 | `campaign_objective` | string | Platform objective the campaign is optimised for (Acquisition, App Install, Category Growth, Conversion, Retention). |
| 5 | `target_segment` | string | Customer segment the campaign targets (e.g. Premium Digital, Value Seekers, Lapsed Customers, All Customers). |
| 6 | `target_region` | string | Geographic target of the campaign, including `All India` when not region-specific. |
| 7 | `bid_strategy` | string | Bidding method in use (CPC, CPM, Target CPA, Target ROAS, Maximise Conversions). |
| 8 | `creative_type` | string | Ad format served (Native, Static, Video, Carousel, Text, Dynamic Product Ad). |
| 9 | `experiment_cell` | string | Creative-test assignment: `Control Creative`, `Creative A`, `Creative B`, or `Holdout` (campaign switched off for the test). |
| 10 | `planned_budget_inr` | float | Budget planned for the campaign-day, in INR; the intended spend before pacing. |
| 11 | `actual_spend_inr` | float | Actual media spend for the day, in INR; 67 nulls (0.39%) that must not be silently replaced with zero. |
| 12 | `impressions` | int | Ad impressions served that day. |
| 13 | `clicks` | int | Clicks recorded by the platform that day. |
| 14 | `landing_page_sessions` | int | Sessions that reached the landing page after a click; slightly below clicks due to drop-off. |
| 15 | `attributed_conversions_7d` | int | Conversions the platform credits to the campaign within a 7-day attribution window. |
| 16 | `view_through_conversions` | int | Conversions credited without a click (view-through), i.e. users who only saw the ad. |
| 17 | `attributed_revenue_7d_inr` | float | Revenue the platform attributes to the campaign within 7 days, in INR; 93 nulls (0.54%). |
| 18 | `incremental_conversions_estimate` | float | Modelled incremental conversions for the campaign-day; populated only for test cells (Creative A/B, Holdout) and null for `Control Creative`. |
| 19 | `quality_score` | float | Ad quality score (4.5–9.8); present only for Paid Search, null for all other channels. |
| 20 | `avg_ad_position` | float | Average ad position (1.1–4.8, lower is better); present only for Paid Search. |
| 21 | `currency` | string | Currency of all monetary columns; constant `INR`. |
| 22 | `ingestion_batch_id` | string | Monthly load batch identifier (e.g. `BATCH_202407_PS`), used to trace a row back to its source extract. |
| 23 | `record_loaded_ts_utc` | string (ISO 8601 UTC) | Timestamp the row was loaded into the warehouse; the only field that differs in the duplicate campaign-day rows. |

## Notes for analysis

- **Grain risk:** `performance_date` + `campaign_id` is not perfectly unique — 80 pairs are repeated with identical metrics but a different `record_loaded_ts_utc`. Deduplicate on the key, keeping the latest load.
- **Platform vs journey:** `attributed_conversions_7d` is a platform claim and will not reconcile exactly with journey orders; keep both and quantify the gap rather than forcing agreement.
- **Holdout rows** (`experiment_cell = Holdout`) still carry spend and impressions — they represent suppressed/withheld delivery and are the basis for incrementality checks.
- **Missingness is informative:** `quality_score`/`avg_ad_position` are Paid Search-only, and `incremental_conversions_estimate` is test-cell-only. Treat nulls as "not applicable", not as zero.
- **Budget pacing:** `actual_spend_inr / planned_budget_inr` centres on ~0.96 and exceeds 1 on ~30% of days, so over-delivery is normal.
- **Date range:** all five channels cover the full 730-day window, but each campaign runs only part of it (132–388 campaign-days).
