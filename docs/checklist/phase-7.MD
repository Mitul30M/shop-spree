<!-- Verbatim copy of the "PHASE 7" section of PLAN.md (source: docs/plan/plan.MD).
     Do not edit wording. Tick items in PLAN.md, not here.
     Path mapping: docs/decisions/ADR-001-repository-layout.md -->

## PHASE 7: Train, tune, calibrate, set threshold

**Goal:** a frozen model and threshold, chosen using train and validation only.

- [ ] **P7.01** **Reference baselines:** (a) predict train prevalence for everyone; (b) **logistic regression** (proper baseline). Record validation PR-AUC, ROC-AUC, Brier.
- [ ] **P7.02** **Non-linear model(s):** gradient boosting (LightGBM / XGBoost / HistGradientBoosting); optionally Random Forest. Fixed seed.
- [ ] **P7.03** **Imbalance handling:** report prevalence first. Compare (i) none, (ii) class weights, (iii) resampling **inside train only**. Pick by validation PR-AUC **and** calibration. Note that class weighting/resampling distort probabilities, so calibration is mandatory.
- [ ] **P7.04** **Tune on validation data only** (small random/Bayesian search). Log every trial in `outputs/models/tuning_log.csv`. Never look at test labels.
- [ ] **P7.05** **Calibration:** fit a calibrator (isotonic or Platt) on validation predictions (consider a time-ordered half-split of validation to avoid optimism). Report Brier before/after and reliability curve.
- [ ] **P7.06** **Business-cost threshold:** declare in ₹ a cost matrix, e.g. *cost of intervening on a journey* (offer/discount/message), *margin value of a converted journey × assumed incremental effect*, *margin lost by not intervening on a would-be-buyer*. Use observed average margin per order from data; if costs are assumed, say so and show **sensitivity to the cost ratio**. Choose the threshold that **minimises expected cost on validation**; plot the cost curve; compare against "intervene on none" and "intervene on all".
- [ ] **P7.07** **Freeze:** save model, calibrator, pipeline, threshold, feature list, seed, package versions, data hash into `outputs/models/` with a `model_manifest.json` and a hash of the config. Record in the progress log that the test set was **not** touched.
- [ ] **P7.08** `notebooks/07_modelling.ipynb` + `tests/test_gate_p7.py` (manifest exists; model reloads and reproduces validation predictions exactly).

**GATE 7:** frozen artifacts and threshold; validation-only evidence; test untouched.
