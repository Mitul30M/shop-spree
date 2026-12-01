# Phase 7 insights — model development, calibration and the business threshold

All evidence is produced by `notebooks/phase-7-modelling.ipynb` and stored under `outputs/`.
Every model was fitted on the train period and scored on validation only; the test period
(2026-04-01 to 2026-06-30) remains sealed until Phase 8.

## 1. Non-linearity does not beat the linear benchmark

**Finding → number → so-what.** After 24 seeded trials over HistGradientBoosting, LightGBM
and XGBoost, the best tuned model (XGBoost) reaches validation tuning-half PR-AUC **0.9002**,
against the untuned logistic benchmark's **0.9003** — a gap of 0.0001, which is noise.
HistGradientBoosting peaks at **0.8989**. *So what:* the final model is the logistic
regression. Complexity is not justified on these 28 pre-point features, and a simpler model
is easier to explain and monitor.

- Evidence: `outputs/models/tuning_log.csv`, `outputs/models/phase7_best_config.json`.

## 2. The probabilities are already honest; sigmoid keeps them that way

**Finding → number → so-what.** On the later validation half the raw model has Brier
**0.0464**, ECE **0.0029**, and a mean predicted probability of **0.2417** against an observed
rate of **0.2400**. Sigmoid calibration improves Brier to **0.0463** and ECE to **0.0027**
without changing log-loss (0.1834 → 0.1833). Isotonic reaches a lower ECE (0.0016) but
worsens log-loss to **0.2203** by over-fitting the 4,541-row fit half. *So what:* **sigmoid**
is frozen. A rupee threshold is only meaningful on calibrated probabilities, and a flexible
calibrator on a small sample can flatter one metric while damaging another.

- Evidence: `outputs/tables/phase7_calibration.csv`, `outputs/tables/phase7_reliability.csv`,
  `visualizations/phase7_calibration.png`.

## 3. A cheap, targeted message clears the cost bar; an expensive one does not

**Finding → number → so-what.** The average return-adjusted contribution margin per order is
**₹504.71**. With a **₹10** targeted message and a **5%** assumed incremental conversion
effect, the cost-minimising threshold is **0.284**. It intervenes on **19%** of later-validation
journeys, captures **79%** of eventual buyers, and saves **₹13,148** versus intervening on no
one. The decision is sensitive to the cost ratio: at a 5% effect, an action cost of ₹50 or
more makes "intervene on no one" optimal; at a 2.5% effect, ₹25 or more does the same. *So
what:* recommend a **cheap message**, not a discount, and monitor the real action cost.

- Evidence: `outputs/models/phase7_threshold_summary.json`,
  `outputs/tables/phase7_cost_curve.csv`, `outputs/tables/phase7_threshold_sensitivity.csv`,
  `visualizations/phase7_cost_curve.png`.

## 4. The frozen bundle reproduces itself exactly

**Finding → number → so-what.** Reloading the saved pipeline and calibrator reproduces the
validation probabilities array-identically, and the manifest's prediction hash matches. The
manifest records seed 42, 28 features, package versions, the config hash and the model-table
hash. *So what:* Phase 8 can score the test set once from these files, and any silent data or
configuration drift changes a hash.

- Evidence: `outputs/models/model_manifest.json`,
  `outputs/models/validation_predictions.parquet`.

## Caveats that must travel into the model card

- **Synthetic structure (DQ-029).** The headline validation ROC-AUC (~0.924) is inflated by a
  generator artefact; the defensible no-structural-feature figure is **0.759**. Precision of
  1.00 at the chosen threshold is a symptom of the same artefact and must not be presented as
  production performance.
- **Repeat customers (DQ-031).** About 55% of test customers also appear in train/validation,
  so test performance is only partly out-of-sample; Phase 8 must report new vs returning
  customers separately and use customer-clustered intervals.
- **Assumed cost inputs (DQ-037).** The action cost and incremental effect are assumptions,
  not measured facts; the sensitivity grid is the honest presentation.
- **Test discipline.** The test labels have not been read. The first use is P8.01.

## Handoff to Phase 8

Frozen artefacts are in `outputs/models/`; the decision threshold is **0.2838**; the
calibration method is **sigmoid**; the selected model is the **logistic benchmark**. Phase 8
scores the test set once, reports PR-AUC/ROC-AUC/Brier/ECE with customer-clustered CIs,
subgroup diagnostics, explainability and the model card.
