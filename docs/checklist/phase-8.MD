<!-- Verbatim copy of the "PHASE 8" section of PLAN.md (source: docs/plan/plan.MD).
     Do not edit wording. Tick items in PLAN.md, not here.
     Path mapping: docs/decisions/ADR-001-repository-layout.md -->

## PHASE 8: Final test evaluation, subgroups, explainability

**Goal:** one honest, final evaluation. (Deliverable E, part 2; model card; predictions table.)

- [ ] **P8.01** Score the **test set once** with the frozen model. Metrics: **PR-AUC, ROC-AUC, Brier, calibration curve and ECE**, with bootstrap 95% CIs (resample **customers**, not rows).
- [ ] **P8.02** Compare against baseline and prevalence baseline; compare validation vs test to show **time drift**; comment on degradation.
- [ ] **P8.03** **Cost at the frozen threshold on test:** confusion matrix, precision, recall, expected ₹ cost vs "none" and "all". Do **not** re-tune the threshold on test.
- [ ] **P8.04** **Subgroup diagnostics** by **region, device, gender, age band**: n, positives, prevalence, PR-AUC, ROC-AUC, Brier, calibration-in-the-large, FPR, FNR at threshold, each with CI. Flag groups with n < 200 or positives < 30 as **indicative only** (S16). Add new vs returning customers (P6.09). Comment on any material gaps and what they would mean for fairness.
- [ ] **P8.05** **Explainability:** permutation importance (on validation or test) + SHAP (global summary, a few dependence plots, 2 to 3 local examples). **Leakage smell test:** if one feature dominates implausibly, stop and investigate.
- [ ] **P8.06** **Predictions table** `outputs/predictions/test_predictions.csv` (+ parquet): `journey_id, customer_id, prediction_ts, split, predicted_probability (calibrated), raw_score, predicted_label, decision_threshold, actual_converted_within_7d, model_version, seed`. Also write the threshold to `outputs/predictions/decision_threshold.json`.
- [ ] **P8.07** **Reproducibility proof:** re-run the scoring script from saved artifacts; the predictions file hash must match.
- [ ] **P8.08** **Model card (one page)** `report/model_card.md`: intended use, who/what it is **not** for, data window, features used, performance (with CIs), calibration, subgroup findings, limitations (repeat customers, snapshot features excluded, synthetic data, drift), monitoring plan (PSI drift, monthly calibration check, subgroup tracking, retrain triggers, champion/challenger).
- [ ] **P8.09** `notebooks/08_final_evaluation.ipynb` + `tests/test_gate_p8.py` (predictions table has all test journeys exactly once; threshold present; hash matches).

**GATE 8:** test evaluated once; subgroup and explainability done; predictions table and model card produced.
