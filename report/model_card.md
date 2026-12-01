# Model card — ShopSphere journey conversion model

**Version** `phase7-logistic_benchmark-311f72f4c6bd` · **Frozen** 2026-12-01 (Phase 7) · **Test evaluated** 2026-12-01 (Phase 8)
**Owner** Marketing Analytics · **Data** synthetic, ShopSphere India · **Currency** INR · **Seed** 42

## Intended use
At a journey's first `product_view`, estimate the probability of converting within 7 days and rank
journeys for a low-cost intervention (email, push, a small discount). It supports **who to contact**,
not how much a contact is worth. The frozen rule is: contact when the calibrated probability is at or
above **0.8949**, the break-even of an assumed ₹25 contact cost against
₹27.94 of margin at stake.

## What it is not for
- **Not causal.** No experiment measures the incremental effect of a contact; τ = 5% is assumed (S6).
- Not for pricing, credit, fraud, collections, or any decision that removes a benefit.
- Not for sensitive targeting. Gender and age are diagnostics only and are not features (S20).
- Not for journeys without a `product_view` (about 38% of all journeys), real customers, or dates
  outside 2024-07-01 to 2026-06-30.
- Not a revenue forecast. Probabilities are conversion probabilities; ₹ figures are expected costs
  conditional on `C` and τ.

## Data window and features
| Period | Window (UTC) | Journeys | Prevalence |
|---|---:|---:|---:|
| Train | 2024-07-01 to 2025-12-31 | 55,955 | 24.78% |
| Validation | 2026-01-01 to 2026-03-31 | 9,083 | 24.55% |
| Test | 2026-04-01 to 2026-06-30 | 9,275 | 23.78% |

Prediction point: first `product_view`, tie-break `touchpoint_id`. Label: `converted_within_7d`.
**28 features**, all known at the prediction point: prior event/session/channel/
campaign counts, time since first event, payment-failure history, first-touch channel, category,
device, platform, observed region, hour/day/festival flags, campaign objective/creative/bid strategy,
customer region, income band, language, preferred device, acquisition channel, app flag, tenure,
prior orders and anonymity. Excluded: outcomes, post-point fields, `touch_position`, attribution
credit, mid-2026 snapshot fields, gender and age (`tests/test_leakage.py`).

## Performance (test, 95% customer-clustered bootstrap)
| Metric | Validation | Test | Change |
|---|---:|---:|---:|
| PR-AUC | 0.9009 [0.8917, 0.9106] | **0.8834 [0.8731, 0.8947]** | -0.0174 |
| ROC-AUC | 0.9241 [0.9170, 0.9318] | **0.9107 [0.9035, 0.9196]** | -0.0133 |
| Brier | 0.0481 [0.0446, 0.0518] | **0.0516 [0.0476, 0.0553]** | +0.0035 |
| ECE (10 bins) | 0.0034 [0.0014, 0.0075] | **0.0054 [0.0019, 0.0097]** | +0.0020 |
| Calibration-in-the-large | 0.0010 [-0.0030, 0.0055] | **-0.0030 [-0.0072, 0.0016]** | -0.0040 |

**The headline is inflated.** `n_events_so_far` and `time_since_first_event_minutes` encode the
synthetic generator's event template (DQ-029). On test the frozen decision is exactly
`n_events_so_far <= 2`. Removing both structural features, the same logistic recipe scores
PR-AUC **0.4547 [0.4353, 0.4768]** and ROC-AUC **0.7289 [0.7184, 0.7406]**
(validation: 0.5054 [0.4832, 0.5293] / 0.7589 [0.7477, 0.7696]).
**Quote the honest pair for planning; the headline pair describes the frozen score, not real-world
lift.**

## Calibration
A sigmoid calibrator was fitted on the earlier validation half only. On test the mean prediction is
0.2348 against an observed 0.2378; Brier
0.0516, ECE 0.0054. 70.9% of journeys fall in [0, 0.1] and
18.2% in [0.9, 1.0]; no journey falls between 0.4 and 0.9. The score is a ranking device, not a
smooth risk gradient, and calibration in the empty middle is untested.

## Subgroups (S16)
26 cells across region, device, gender, age band and new-vs-returning. **Two are indicative only:**
gender `Non-binary` (n = 131, 28 positives) and age `65+` (n = 19, 1 positive). Across the other
cells: PR-AUC **0.864 (iOS App)** to
**0.925 (55-64)**; region
0.868 (South) to
0.911 (East); device
0.864 (iOS App) to
0.893 (Desktop Web); Female
0.886 vs Male 0.883;
new in test 0.888 vs seen in development
0.881. Recall at the threshold ranges
**0.725** to
**0.845**. Calibration-in-the-large
stays within ±0.016.
No material fairness gap is detected, but the test has little power for small groups, and FPR is 0
in every cell only because no negative crosses the threshold — a generator artefact, not a fairness
guarantee.

## Limitations
- **Synthetic data and a label-equivalent feature.** Real-traffic validation is required before any
  deployment; treat the frozen score as a demonstration of the pipeline.
- **Repeat customers.** 55.36% of test customers (4,639 of
  8,379) were seen in train or validation. Intervals are
  customer-clustered, but dependence remains.
- **Coverage.** Only the 61.93% of journeys with a `product_view` are eligible; excluded journeys
  convert at 4.47% vs 24.63%.
- **The cost saving is an upper bound.** Precision 1.000 on test is artificial. The ₹4,955.51
  saving is erased by 198 false positives at ₹25 each.
- **Drift.** PSI against train: `tenure_days` 3.23,
  `campaign_objective` 0.69, `creative_type`
  0.33, `bid_strategy` 0.15.
  Headline performance held this quarter; these are the watch-list.

## Monitoring plan
- **Monthly PSI** for all 28 features against the training reference. Investigate
  > 0.10; retrain trigger > 0.25 on a used feature for two consecutive months.
- **Monthly calibration:** ECE > 0.02 or |calibration-in-the-large| > 0.02 → recalibrate on recent
  labelled data.
- **Monthly subgroup tracking:** PR-AUC and recall by region/device/history; investigate a drop
  > 0.05 with n ≥ 200 and ≥ 30 positives.
- **Performance trigger:** headline PR-AUC < 0.85 or honest PR-AUC < 0.40 for a full quarter →
  retrain.
- **Champion/challenger:** 10% of eligible journeys held back for a challenger; pre-registered,
  margin guardrail, never tuned on the evaluation set.
- **Threshold review:** recalculate 0.8949 whenever `C` or τ changes; if `C / M >= 1`,
  contact nobody.
- **Cadence:** quarterly retrain on train + validation only; the test period stays sealed.

## Ethics
Synthetic data; no re-identification attempted. Gender and age are reported only as diagnostics.
The rule offers a benefit and never denies one. Any use that withholds service or varies price by
group is out of scope and must be reviewed separately.
