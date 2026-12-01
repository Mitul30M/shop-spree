# Predictions table and decision threshold

One row per **test-period journey** scored once by the frozen Phase 7 model. The test period is
2026-04-01 to 2026-06-30 and the file is produced by `scripts/score_frozen_test.py`.

- Rows: **9,275**
- Columns: **11**
- Frozen decision threshold: **None**
- Model version: `phase7-logistic_benchmark-311f72f4c6bd`
- Seed: **42**, retuned on test: **False**

## Schema

| Column | dtype | nulls | example |
|---|---|---|---|
| `journey_id` | str | 0 | `JRN00000014` |
| `customer_id` | str | 375 | `CUST0049257` |
| `prediction_ts` | str | 0 | `2026-04-19 07:21:58+00:00` |
| `split` | str | 0 | `test` |
| `predicted_probability` | float64 | 0 | `0.997947933` |
| `raw_score` | float64 | 0 | `0.9992565313` |
| `predicted_label` | int64 | 0 | `1` |
| `decision_threshold` | float64 | 0 | `0.8948555551` |
| `actual_converted_within_7d` | int64 | 0 | `1` |
| `model_version` | str | 0 | `phase7-logistic_benchmark-311f72f4c6bd` |
| `seed` | int64 | 0 | `42` |

## How to use it

1. Sort or threshold on `predicted_probability` at exactly the frozen threshold; do not re-tune.
2. Treat `predicted_label` as the frozen decision, and `is_contacted` as the resulting action.
3. Join on `journey_id` (unique) to the journey table for any further analysis.

## Limits that travel with this file

- The frozen decision on test is equivalent to `n_events_so_far <= 2`, a property of the synthetic
  generator. The honest 26-feature ablation reaches PR-AUC 0.4547, not the headline 0.8834.
- Precision of 1.000 on test is an artefact, so any cost saving derived from this file is an
  upper bound.
- The threshold sits on an identical-cost plateau, so it is a break-even choice rather than an
  identified optimum.

Full detail: `report/model_card.md` and the Phase 8 section of the analysis report.
