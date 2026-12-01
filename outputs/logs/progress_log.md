# Progress log

Append-only record of checklist progress, blockers, backtracks and session handoffs.
Format: `AGENTS.md` §11 and `docs/decisions/ADR-002-working-conventions.md`.

Line format:

```
YYYY-MM-DD HH:MM | P2.03 | done | evidence: outputs/audit/row_reconciliation.csv | note
```

Special markers:

- `BACKTRACK` — an earlier phase was corrected and downstream artefacts re-ran.
- `BLOCKED` — an item cannot proceed; state the blocker and the next action.
- `TEST SET FIRST USED` — written once, in P8.01 only.

---

2026-11-29 12:50 | P0.01 | done | evidence: data/cols/*.md, Shopsphere_Marketing_Optimization_Case_Study.docx | read in full; no duplicate copies (DQ-001)
2026-11-29 12:50 | P0.02 | done | evidence: repo tree (config/, src/shopsphere/, tests/, outputs/, docs/reports/) | adapted layout per ADR-001; no empty folders
2026-11-29 12:50 | P0.03 | done | evidence: outputs/audit/raw_file_manifest.csv | 4 xlsx files, SHA-256 recorded and re-verified; shapes match brief
2026-11-29 12:50 | P0.04 | done | evidence: requirements.txt, pyproject.toml, uv.lock, README.md | Python 3.14.6; lightgbm 4.7.0, shap 0.54.1, cvxpy 1.9.4 all install
2026-11-29 12:50 | P0.05 | done | evidence: config/settings.yaml | seed 42, splits, IST placeholder, paid/non-paid channels, band/floor/window, paths
2026-11-29 13:20 | P0.06 | done | evidence: src/shopsphere/logging_utils.py | DQ/progress/row-count helpers + set_seed; unit-tested
2026-11-29 13:20 | P0.07 | done | evidence: src/shopsphere/io.py, data/interim/raw_*.parquet | 4 files read once, no cleaning; mixed timestamp serialised (DQ-002)
2026-11-29 13:20 | P0.08 | done | evidence: data/interim/raw_*.parquet | shapes 75150x25, 372960x27, 17205x23, 30660x23 match settings
2026-11-29 13:20 | P0.09 | done | evidence: outputs/logs/*, README.md | DQ log, progress log, ledger and run-order stub initialised
2026-11-29 13:20 | P0.10 | done | evidence: tests/test_gate_p0.py | 15 tests pass; Gate 0 satisfied
2026-11-29 13:43 | P1.01 | done | evidence: outputs/audit/schema_profile_<table>.csv, notebooks/phase-1-data-audit.ipynb | 4 profiles, 98 columns; 17 columns have nulls; structural vs real gaps separated
2026-11-29 13:43 | P1.02 | done | evidence: outputs/audit/key_uniqueness.csv | 150 dup customers, 700 dup touchpoint ids, 80 dup campaign-days; channel-region unique before AND after region normalisation (0 collisions)
2026-11-29 13:43 | P1.03 | done | evidence: outputs/audit/dictionary_claims_check.csv | 32 claims checked, 32 match, 0 mismatch
2026-11-29 13:43 | P1.04 | done | evidence: outputs/audit/categorical_inventory.csv, outputs/audit/campaign_prefix_check.csv | 16 gender spellings, 24 customer region variants, 18 channel-region variants; 5/5 campaign prefixes agree with channel (DQ-003)
2026-11-29 15:16 | P1.03 | BACKTRACK | evidence: outputs/audit/dictionary_claims_check.csv | re-ran after DQ-006; C26 observed 0.41% not 0.88%, match 31/32 not 32/32; dictionary 0.9% is an artefact of reading offset-less timestamps as UTC
2026-11-29 15:16 | P1.05 | done | evidence: outputs/audit/timestamp_audit.csv, naive_timestamp_zone_test.csv, reported_date_drift.csv, date_ranges.csv, business_date_basis.csv | 0 parse failures; offset-less cells are IST (99.64% vs 76.05%); 0 events outside 2024-07-01..2026-06-30 UTC (DQ-006, DQ-008)
2026-11-29 15:16 | P1.06 | done | evidence: outputs/audit/referential_integrity.csv | no orphans, no journey spans two customers, no session spans journeys; 10,661 Organic/Direct rows carry a paid campaign_id (DQ-004)
2026-11-29 15:16 | P1.07 | done | evidence: outputs/audit/outcome_structure.csv | converted_within_7d constant per journey; 0 purchase before first product_view (4 ties); 45,683 journeys have no product_view (DQ-005)
2026-11-29 15:16 | P1.08 | done | evidence: outputs/audit/implausible_values.csv | age 161 outside 18-80; 2,395 negative-margin orders; competitor_intensity_index mixed scale; 2,172 campaign-day overruns >1.05x
2026-11-29 15:48 | P1.09 | done | evidence: outputs/audit/spend_by_channel.csv | campaign table holds only the 5 paid channels; Organic+Direct carry INR 11,369,348 (17.04% of all spend), excluded from paid share
2026-11-29 15:48 | P1.10 | done | evidence: outputs/audit/budget_window.csv, budget_window_summary.csv | window 2026-04-02..2026-06-30 (90 dates), both tables end 2026-06-30, all Baseline; paid baseline INR 6,438,173.30 (DQ-009)
2026-11-29 15:48 | P1.11 | done | evidence: outputs/audit/data_audit_report.md | 11-section report generated from the audit tables (210 lines); no hand-written numbers
2026-11-29 15:48 | P1.12 | done | evidence: tests/test_gate_p1.py | 41 tests pass; includes parse-rule unit tests and the per-channel-vs-total reconciliation guard
2026-11-29 16:05 | P2.01 | done | evidence: config/mappings/gender_map.csv, config/mappings/region_map.csv, outputs/audit/mapping_application.csv | 16->4 genders, 24->6 regions over the union; 0 unmapped; apply_mapping raises on unknown
2026-11-29 16:05 | P2.02 | done | evidence: data/cleaned/customer_dim.parquet, customer_history.parquet | 75,150 -> 75,000; 150 superseded snapshots kept; CUST0050000 churn label 1->0 (DQ-011)
2026-11-29 16:05 | P2.03 | done | evidence: data/cleaned/touchpoint.parquet | 372,960 -> 372,260; proved identical across 26 columns except ingestion_ts_utc (DQ-012)
2026-11-29 16:05 | P2.04 | done | evidence: data/cleaned/campaign_day.parquet | 17,205 -> 17,125; identical across 22 columns; spend corrected by INR 268,254.66 (DQ-013)
2026-11-29 16:31 | P2.05 | done | evidence: data/cleaned/channel_region_daily.parquet | 30,660 rows, key unique after region normalisation; 92 null spends kept and flagged is_spend_missing (DQ-016)
2026-11-29 16:31 | P2.06 | done | evidence: outputs/audit/business_date_reconciliation.csv | business date = UTC: purchases match total_orders exactly on 30,660/30,660 cells (abs diff 0); IST misplaces 7,802 orders (DQ-014)
2026-11-29 16:31 | P2.07 | done | evidence: outputs/audit/implausible_policy.csv, data/cleaned/customer_dim.parquet | age_clean null for 1,056 rows (896 missing + 160 out of range), age unchanged, no customer dropped (DQ-015)
2026-11-29 16:31 | P2.08 | done | evidence: outputs/tables/missingness_policy.csv | 23 null columns classified: 20 structural, 3 error with flags, 0 fill (DQ-016)
2026-11-29 16:47 | P2.09 | done | evidence: data/cleaned/journey.parquet | 120,000 rows, unique journey_id; money INR 97,458,099.72 conserved with order table; 3,030 payment failures read from checkout events
2026-11-29 16:47 | P2.10 | done | evidence: data/cleaned/order.parquet | 20,343 rows, unique, all linked; 0 multi-order journeys — the Phase 1 "37" were duplicate rows (DQ-017)
2026-11-29 16:47 | P2.11 | done | evidence: data/cleaned/session.parquet | 140,552 sessions; funnel 52.88/34.29/20.88/14.47%; session CVR 14.47% vs journey CVR 16.95%
2026-11-29 16:47 | P2.12 | done | evidence: data/cleaned/calendar.parquet | 730 dates; festival flag identical to Festival Surge scenario; weather stored as cell-level aggregate (DQ-018)
2026-11-29 17:17 | P2.13 | done | evidence: outputs/audit/join_integrity.csv, campaign_region_allocation.csv | journey->customer 95.57% (rest anonymous), touchpoint->campaign-day 99.9965%, purchases->channel-region 100%; allocation shares sum to 1 per campaign (DQ-019, DQ-020)
2026-11-29 17:17 | P2.14 | done | evidence: outputs/audit/row_reconciliation.csv | 9 rows, every row has a reason and DQ id; dedupes balance 150/700/80; customer split accounts for all 75,150
2026-11-29 17:17 | P2.15 | done | evidence: outputs/tables/clean_data_dictionary.csv | 213 columns across 9 tables described; 18 distinct money columns labelled
2026-11-29 17:17 | P2.16 | done | evidence: tests/test_gate_p2.py | 35 tests pass; Gate 2 satisfied (all tables at grain, keys unique, no unexplained rows)
2026-11-29 17:34 | P3.01 | done | evidence: src/shopsphere/metrics.py, tests/test_metrics.py | 6 metrics + Wilson CI; zero/NaN denominator -> NaN; 18 hand-calculated unit tests
2026-11-29 17:34 | P3.02 | done | evidence: outputs/logs/data_quality_log.md (DQ-021) | order_value_inr is GROSS (margin < net on 99.99%, implied cost 84% of net); gross 97,458,099.72 / net 75,844,149.41 / margin 11,256,519.76 / return-adjusted 89,318,747.53
2026-11-29 17:34 | P3.03 | done | evidence: outputs/tables/phase3_funnel_overall.csv, phase3_non_monotonic.csv, phase3_funnel_by_cut.csv | 8-stage chain is NOT nested (51,817 reach product_view without site_search); only add_to_cart->checkout 60.89% and checkout->purchase 69.33% are true steps
2026-11-29 17:34 | P3.04 | done | evidence: outputs/tables/phase3_session_funnel.csv, phase3_channel_operating.csv | session funnel 52.88/34.29/20.88/14.47%; three CVRs 16.95% journey / 14.47% event-session / 0.72% platform-session
2026-11-29 17:34 | P3.05 | done | evidence: outputs/tables/phase3_behaviour_by_cut.csv | conversion 9.0%-22.3% by first touch with Wilson CIs; AOV 4,576-5,155 and margin/order 533-577 flat; anonymous 10.0% vs known 17.3%
2026-11-29 17:34 | P3.06 | done | evidence: outputs/tables/phase3_festival.csv | festival conversion 20.33% vs 16.38% (+24.1%, CIs disjoint), AOV flat, return rate lower 8.53% vs 9.36%; festival == Festival Surge scenario
2026-11-29 17:34 | P3.07 | done | evidence: outputs/tables/phase3_cohort_retention.csv, phase3_churn_by_acquisition.csv | 24 first-order cohorts; repeat purchase flat ~1.1%-1.3%/month with no decay; churn 16.8%-17.9% across all acquisition channels
2026-11-29 18:29 | P3.08 | done | evidence: outputs/tables/phase3_never_purchasers.csv | 4,478 never-purchasers of 75,000 (5.97%), not the brief's 4,485 (7 duplicate snapshots); purchaser-only lifetime GMV is +6.3% higher (DQ-022)
2026-11-29 18:29 | P3.09 | done | evidence: outputs/tables/phase3_insights.md, outputs/logs/numbers_ledger.csv | 9 insights as finding->number->so-what, generated from the tables; 25 numbers in the ledger (idempotent on re-run)
2026-11-29 18:29 | P3.10 | done | evidence: tests/test_gate_p3.py | 25 tests pass; Gate 3 satisfied (8 cuts with full funnels, cohort view, metric tests, insights written)
2026-11-29 18:46 | P4.01 | done | evidence: outputs/tables/phase4_provided_vs_recomputed.csv | provided credits allocate 120,000 journey-units not 20,343 orders; linear divisor includes the purchase event; 6,114 journeys round to !=1 (DQ-024)
2026-11-29 18:46 | P4.02 | done | evidence: outputs/logs/data_quality_log.md (DQ-023) | credit-eligible = all events except purchase (75,637 touches, 2-5 per journey); tie-break ts then id; Organic/Direct and anonymous included; per order
2026-11-29 18:46 | P4.03 | done | evidence: outputs/tables/phase4_weight_examples.csv, phase4_sensitivity_impressions.csv | position-based sums to 1.0 for 1-5 touches; 1->100%, 2->50/50, 3->40/20/40, 4->40/10/10/40; excluding impressions leaves last-touch unchanged
2026-11-29 18:46 | P4.04 | done | evidence: outputs/tables/phase4_credit_by_channel.csv | every method credits exactly 20,343 orders and INR 97,458,099.72 gross, INR 89,318,747.53 return-adjusted, INR 11,256,519.76 margin
2026-11-29 18:46 | P4.05 | done | evidence: outputs/tables/phase4_method_comparison.csv, visualizations/phase4_credit_by_method.png | last-touch under-credits journey openers: Display +20.9%, Paid Social +7.1% under linear; NO rank changes
2026-11-29 18:46 | P4.06 | done | evidence: outputs/tables/phase4_reconciliation_level1.csv, phase4_reconciliation_by_channel.csv | exact under UTC (30,660/30,660 cells, 0 difference); IST misplaces 7,802 orders, re-validating DQ-014
2026-11-29 20:11 | P4.07 | done | evidence: outputs/tables/phase4_waterfall.csv, phase4_platform_by_channel.csv, phase4_platform_by_month.csv | platform claims 29,412 conversions for 12,209 paid orders (2.409x); view-through 11,355 (38.61%) reported but NOT subtracted because Display's view-through exceeds its attributed count (DQ-025)
2026-11-29 20:11 | P4.08 | done | evidence: outputs/tables/phase4_revenue_roas.csv, visualizations/phase4_roas_comparison.png | channel-region revenue == journey revenue exactly (97,458,099.72); campaign attributed revenue 113,903,777.72 (+16.87%); contribution ROAS < 1.0 on every paid channel
2026-11-29 20:11 | P4.09 | done | evidence: outputs/tables/phase4_gap_drivers.csv | 8 drivers quantified: 17,203 conversion over-claim, 11,355 view-through, 16.4m revenue over-claim, 171,592 spend gap, 15,624 anonymous events, 7,802 IST misplacements, 159 null spend rows, 93 null revenue rows
2026-11-29 20:11 | P4.10 | done | evidence: outputs/tables/phase4_method_decision.csv, outputs/logs/numbers_ledger.csv | position_based is the primary reporting method with linear and last_touch as sensitivity; attribution declared non-causal; ranking stable; 9 ledger numbers added
2026-11-29 20:11 | P4.11 | done | evidence: tests/test_gate_p4.py | 30 tests pass; Gate 4 satisfied (three methods, three reconciliation levels, gaps quantified)
2026-11-29 20:59 | P5.01 | done | evidence: outputs/tables/phase5_descriptives.csv | customer is the unit; 75,000 customers, 17,294 converters, 19,813 customer orders (530 anonymous orders outside the frame); 16,263 no-journey customers retained as zero-outcome (DQ-026)
2026-11-29 20:59 | P5.02 | done | evidence: outputs/tables/phase5_assignment_consistency.csv, phase5_anonymous.csv | journey and customer experiment_group agree 100% (114,678/114,678); 5,322 anonymous journeys (4.43%) excluded and reported
2026-11-29 20:59 | P5.03 | done | evidence: outputs/tables/phase5_consent_structure.csv | No/Unknown consent appear only in Control: 21,176 customers = 28.2% of all customers, 53.7% of the Control arm; assignment is NOT random (S17, DQ-026)
2026-11-29 20:59 | P5.04 | done | evidence: outputs/tables/phase5_balance_summary.csv, visualizations/phase5_love_plot.png | 11 covariates balanced in both specifications; worst |SMD| 0.021 vs the 0.1 threshold
2026-11-29 20:59 | P5.05 | done | evidence: outputs/tables/phase5_naive_estimates.csv | naive lift Offer +1.81pp (1.08-2.56), Content +0.98pp (0.23-1.75), labelled biased
2026-11-29 20:59 | P5.06 | done | evidence: outputs/tables/phase5_estimate_ladder.csv, visualizations/phase5_estimate_ladder.png | restricted Offer +1.99pp, Content +1.16pp; adjusted +2.01pp / +1.19pp; selection effect +0.18pp; adjustment adds ~0.02pp; Offer and Content CIs overlap
2026-11-29 21:41 | P5.07 | done | evidence: outputs/tables/phase5_secondary_outcomes.csv, visualizations/phase5_secondary_outcomes.png | Offer: conversion +2pp but margin -683 per 1,000 and discount +91,900 (+36.4%), AOV -402; Content: positive but every CI includes zero (DQ-027)
2026-11-29 21:41 | P5.08 | done | evidence: outputs/tables/phase5_breakeven.csv | break-even delivery cost -INR 0.50 (Offer) and +INR 8.26 (Content); neither CI clears a zero delivery cost -> neither treatment is practically significant (DQ-027)
2026-11-29 21:41 | P5.09 | done | evidence: outputs/tables/phase5_heterogeneity.csv | 19 subgroups, -0.57pp to +4.38pp, 10 CIs exclude zero, 0 indicative-only; exploratory, uncorrected, and conversion heterogeneity is not margin heterogeneity
2026-11-29 21:41 | P5.10 | done | evidence: outputs/tables/phase5_campaign_cells.csv | cells not comparable: CPM 428-724 (1.69x), uneven channel mix, Holdout carries spend/impressions; no creative effect claimed (DQ-028)
2026-11-29 21:41 | P5.11 | done | evidence: outputs/tables/phase5_power_design.csv | 2pp MDE = 6,992 per arm and 4.2 months; 1pp = 27,555 per arm and 16.6 months; design specifies randomisation within consent, permanent holdout, SRM, margin guardrail
2026-11-29 21:41 | P5.12 | done | evidence: outputs/tables/phase5_language_audit.csv | 0 banned causal phrases; qualifiers present (association, non-random, not a causal); audit excludes its own quoting cell
2026-11-29 21:41 | P5.13 | done | evidence: tests/test_gate_p5.py | 29 tests pass; Gate 5 satisfied (naive/like-for-like/adjusted with CIs, balance shown, practical significance judged, better design written)
2026-11-29 22:02 | P6.01 | done | evidence: notebooks/phase-6-model-dataset.ipynb | prediction point = first product_view (ts then touchpoint_id); 74,317 journeys have one, pair unique, 0 duplicates
2026-11-29 22:02 | P6.02 | done | evidence: data/cleaned/model_table.parquet, outputs/tables/phase6_eligibility.csv | 74,313 eligible (61.93%); 45,687 excluded (45,683 no product_view + 4 pre-point purchases); eligible converts 24.63% vs 4.47% excluded - 5.5x gap disclosed
2026-11-29 22:02 | P6.03 | done | evidence: outputs/tables/phase6_censoring.csv | no censoring: last 7 days 26.02% vs 180+ days 24.78% (+1.23pp, opposite direction); all journeys retained
2026-11-29 22:02 | P6.04 | done | evidence: outputs/tables/phase6_split_summary.csv | train 55,955 (24.78%), validation 9,083 (24.55%), test 9,275 (23.78%); disjoint windows asserted; test labels sealed
2026-11-29 22:02 | P6.05 | done | evidence: outputs/tables/feature_catalogue.csv | 65 candidates: 28 include, 32 exclude (leakage), 3 diagnostics-only, 2 ablation-only; gender/age never model features
2026-11-29 22:02 | P6.06 | done | evidence: outputs/tables/phase6_leakage_ablation.csv, phase6_structural_decomposition.csv | whole-journey fields drive AUC to 1.0000; snapshot fields only +0.0055; headline 0.9241 is largely one generator artefact, defensible figure 0.7589 (DQ-029)
2026-11-29 22:16 | P6.07 | done | evidence: outputs/tables/phase6_sensitive_ablation.csv | adding gender/age/experiment_group/personalisation_consent moves validation AUC by <=0.0003, so excluding them costs nothing; gender/age reported as diagnostics only (S20)
2026-11-29 22:16 | P6.08 | done | evidence: notebooks/phase-6-model-dataset.ipynb | 3,081 anonymous journeys (4.15%) kept with is_anonymous; customer attributes 100% null by design; they convert at 15.22% vs 25.04% identified
2026-11-29 22:16 | P6.09 | done | evidence: outputs/tables/phase6_repeat_customers.csv, phase6_auc_ci.csv | 55.36% of test customers seen in train/val (4,936 of 8,900 test journeys); customer-clustered bootstrap CI 0.9165-0.9325; new-vs-returning split planned for Phase 8 (DQ-031)
2026-11-29 22:16 | P6.10 | done | evidence: src/shopsphere/modelling.py (fit_on_train, build_preprocessor) | median impute + scale, constant impute + one-hot with min_frequency=50; train-only fitting proved by perturbation (validation rows do not move statistics, train rows do)
2026-11-29 22:16 | P6.11 | done | evidence: tests/test_leakage.py | 18 leakage tests pass: banned columns absent, one row per journey, splits disjoint, pre-point features verified, pipeline fitted on train only
2026-11-29 22:16 | P6.12 | done | evidence: tests/test_gate_p6.py | Gate 6 satisfied (model table grain, declared prediction point, split counts, catalogue, leakage tests, no test labels used)
2026-11-30 13:45 | P7.01 | done | evidence: outputs/tables/phase7_baselines.csv, notebooks/phase-7-modelling.ipynb | prevalence baseline PR-AUC 0.2455 / ROC-AUC 0.5000 / Brier 0.1852; logistic PR-AUC 0.9009 / ROC-AUC 0.9241 / Brier 0.0481; matches Phase 6 allowed-feature AUC 0.9241, headline still inflated by DQ-029
2026-11-30 13:45 | P7.02 | done | evidence: outputs/tables/phase7_nonlinear.csv, visualizations/phase7_model_comparison.png | 4 families at fixed seed-42 defaults; best non-linear HistGradientBoosting PR-AUC 0.8993 / ROC-AUC 0.9211; logistic still ahead (0.9009); P7.04 tunes HistGB + LightGBM (DQ-033)
2026-11-30 13:45 | P7.03 | done | evidence: outputs/tables/phase7_imbalance.csv, visualizations/phase7_imbalance_calibration.png, tests/test_training.py | none vs class weights vs train-only 1:1 undersample; PR-AUC 0.896-0.898 all; class weights/undersample inflate mean predicted to 0.320/0.339 vs 0.247 and ECE to 0.074/0.093 vs 0.007; chosen none (DQ-034)
2026-12-01 17:05 | MERGE | done | evidence: git e756730 | merged PR #1 (Shivam-ds-web) after review: 16 files, +2275; artefacts reproduced to 1e-12/1e-9, every prose/DQ/ledger figure matched its source CSV, train-only guards are executable
2026-12-01 17:05 | P7.01 | corrected | evidence: src/shopsphere/modelling.py (cost_curve), tests/test_training.py | break-even was C/(C+M), its own cost function implies C/M: at C=INR 50 / M=INR 27.67 that is 1.81 (intervene on nobody) vs 0.644 (contact 36% of traffic). Regression test added (DQ-035)
2026-12-01 17:05 | P7.03 | corrected | evidence: tests/test_training.py | test_cost_curve_chooses_all_when_action_is_cheap asserted a rule that can never be optimal with separable scores; replaced with a property test, a constant-score case and a break-even regression test; 55.37%->55.36%, 3.033->3.035 (DQ-035)
2026-12-01 17:05 | P7.01 | corrected | evidence: outputs/tables/phase7_honest_benchmark.csv, notebooks/phase-7-modelling.ipynb | added the honest benchmark: ROC-AUC 0.7589 / PR-AUC 0.5054 without the 2 generator features, and the customer-clustered CI [0.9165, 0.9325]; the artefact costs 0.1652 AUC and 0.3955 PR-AUC (DQ-036)
2026-12-01 17:05 | P6.09 | corrected | evidence: src/shopsphere/modelling.py (grouped_bootstrap_auc) | indexed customer positions instead of rebuilding a boolean mask per drawn customer: 300 draws 2.6 min -> 0.57 s, output bit-identical to phase6_auc_ci.csv
2026-12-01 17:05 | P7.01 | corrected | evidence: src/shopsphere/metrics.py | classification metrics moved out of modelling.py into metrics.py (AGENTS.md 4.5) and re-exported; 4 unit tests added, including one asserting the re-export is the same object
2026-12-01 17:08 | P7.02 | corrected | evidence: src/shopsphere/modelling.py, outputs/tables/phase7_nonlinear.csv | re-run on macOS moved xgboost (ROC 0.9175->0.9159) and random_forest (3e-16 in-process) in the fourth decimal; RF pinned to n_jobs=1, determinism test added, DQ-033's xgboost/RF figures superseded (DQ-037)
2026-12-01 17:35 | P7.04 | done | evidence: outputs/models/tuning_log.csv | 30 seeded trials (3 families x 10) + untuned logistic benchmark, scored on val_tune (4,541 rows, earlier validation half); best xgboost trial 24 PR-AUC 0.90081 vs logistic 0.90030 (gap 0.000509); declared rule (0.002 tolerance, then simplicity) selects the logistic benchmark (DQ-038)
2026-12-01 17:35 | P7.05 | done | evidence: outputs/tables/phase7_calibration.csv, visualizations/phase7_calibration.png | calibrator fit on val_fit (4,541) and measured on val_eval (4,542); sigmoid chosen: Brier 0.046377 -> 0.046330, ECE 0.002914 -> 0.002662; isotonic worsens Brier and log-loss (DQ-039)
2026-12-01 17:35 | P7.06 | done | evidence: outputs/tables/phase7_cost_curve.csv, phase7_cost_sensitivity.csv, visualizations/phase7_cost_curve.png | C = INR 25 assumed, tau = 5% assumed, M = INR 27.94 from train-period margin INR 558.75; threshold 0.8949, 863/4,542 contacted (19.0%), cost INR 27,916.81 vs 30,451.84 none vs 113,550.00 all, saving INR 2,535.04 (DQ-040)
2026-12-01 17:35 | P7.07 | done | evidence: outputs/models/model_manifest.json, model.joblib, outputs/predictions/validation_predictions.parquet | frozen pipeline + calibrator + threshold + 28 features + seed + package versions + config hash + two data hashes; reload reproduces predictions bit for bit; test set not touched (DQ-041)
2026-12-01 17:35 | P7.08 | done | evidence: notebooks/phase-7-modelling.ipynb, tests/test_gate_p7.py | 34 cells, 16 executed, 0 errors; 28 gate tests; test set not touched — the first-use marker is still pending and belongs to Phase 8

## Handoff: 2026-12-01 17:38
- Phase / last completed item: P7.08 (Phase 7 complete, Gate 7 passed)
- Next item to do: P8.01 (single test read with the frozen artefacts)
- Files created/changed: outputs/models/tuning_log.csv, model_manifest.json, outputs/predictions/validation_predictions.parquet, outputs/tables/phase7_calibration.csv, phase7_cost_curve.csv, phase7_cost_sensitivity.csv, visualizations/phase7_calibration.png, phase7_cost_curve.png, tests/test_gate_p7.py, notebooks/phase-7-modelling.ipynb, src/shopsphere/modelling.py (freeze + selection helpers), .gitignore (track model_manifest.json and tuning_log.csv)
- Assumptions made (DQ IDs): DQ-038 selection rule, DQ-039 calibration split and method, DQ-040 cost matrix (C = INR 25, tau = 5%, M = INR 27.94), DQ-041 freeze contents. DQ-035 to DQ-037 from the PR review remain in force.
- Open risks / things to verify: (1) the frozen threshold 0.8949 sits on an identical-cost plateau 0.2550-0.9900, so it is a break-even choice rather than an identified optimum; (2) precision 1.000 in the cost table is the DQ-029 generator artefact, so the INR 2,535.04 saving is an upper bound; (3) the calibrator was fit on the earlier validation half, so those 4,541 rows carry in-sample probabilities (flagged in the predictions file) - Phase 8 must use the test period for an honest calibration read; (4) model.joblib is gitignored by design, so a fresh clone must run the notebook before tests/test_gate_p7.py can pass.
- Test status: 431 passed (31 in tests/test_gate_p7.py); scripts/build_phase_checklists.py --check OK
