<!-- Verbatim copy of the "PHASE 9" section of PLAN.md (source: docs/plan/plan.MD).
     Do not edit wording. Tick items in PLAN.md, not here.
     Path mapping: docs/decisions/ADR-001-repository-layout.md -->

## PHASE 9: Budget optimisation and scenarios

**Goal:** a constrained, defensible next-quarter allocation. (Deliverable F.)

- [ ] **P9.01** **Baseline window:** the last 90 observed days (expected 2026-04-02 to 2026-06-30 inclusive, as confirmed in P1.10). Compute **total paid spend** and each paid channel's share `s_c` (**paid channels only**, S10).
- [ ] **P9.02** **Spend of record:** choose between channel-region `spend_inr` (finance mart) and campaign `actual_spend_inr`. Reconcile them for the window, and declare the choice. **Missing spend is not zero (S3):** fill from the other source for the same channel-day if possible, else keep missing, and run a sensitivity both ways. Log.
- [ ] **P9.03** **Compute bounds** (interpretation: ±30% is **relative to the channel's own share**; log this assumption):
  `lower_c = max(0.08, 0.70 × s_c)` and `upper_c = 1.30 × s_c`, with `Σ shares = 1`.
  Show a table. **Check feasibility** (`Σ lower ≤ 1 ≤ Σ upper`). Also compute the ₹ bounds from total spend.
- [ ] **P9.04** **Define the objective explicitly:** maximise **expected next-quarter return-adjusted contribution margin** across paid channels, `Σ_c f_c(spend_c)`, where `f_c` are response curves (total spend is fixed, so this is equivalent to maximising contribution ROAS). Also compute alternatives for sensitivity: return-adjusted revenue and gross revenue.
- [ ] **P9.05** **Outcome series per channel (and channel-region):** build return-adjusted contribution margin by (business purchase date, channel, region) from journey orders credited under the chosen attribution method (from P4.10), joined to channel-region-day spend. Declare the method; repeat with the other methods for sensitivity.
- [ ] **P9.06** **Response curves with diminishing returns** (e.g., power/log-log with elasticity < 1, or saturating Hill curve) per paid channel, with controls: festival flag, competitor intensity, weather flag, region, day-of-week/trend. Caveat **confounding** (spend tends to follow demand) and use holdout/incrementality evidence (P5.10) to temper platform-type claims. Report fit quality and parameter uncertainty (bootstrap).
- [ ] **P9.07** **Validate curves:** train on earlier data, test on the last 90 days; check concavity and non-negative marginal return; **do not extrapolate beyond the observed spend range** (cap any channel's shift to the range supported by data).
- [ ] **P9.08** **Solve the optimisation** (SLSQP/cvxpy, multiple starts). **Programmatic constraint checks** on the solution: total = baseline total (±₹1), every share within `[lower_c, upper_c]`, every share ≥ 8%, only paid channels. Report binding constraints.
- [ ] **P9.09** **Three scenarios** (total spend **identical** in all three): **Baseline**, **Conservative** (maps to the data's `Constrained` periods: lower demand/returns higher/response weaker), **Festival-surge** (anchored on observed `Festival Surge` days and `festival_period_flag`: higher demand and conversion, CPA pressure). Define each scenario's assumptions numerically from data. Output allocation, expected contribution margin, uplift vs the current allocation, with intervals. Note that the next quarter may not contain festivals, so festival-surge is a what-if.
- [ ] **P9.10** **Region split within channel:** declare a rule (e.g., proportional to regional marginal return within channel, subject to `[0.7×, 1.3×]` of the region's last-90-day share, or hold region mix). **Customer-experience guardrails (S11):** do not increase spend where page load, app crash rate, cancellations, support contacts or payment failures are materially worse; flag any region where the optimiser wants to.
- [ ] **P9.11** **Sensitivity analysis:** elasticity ±, margin ±, attribution method (last-touch/linear/position), spend-of-record choice, missing-spend treatment, objective choice, response-curve family. Use Monte Carlo/bootstrap draws and report **the share of draws in which the recommended allocation beats the current one**, plus a tornado chart. If the recommendation is not robust, recommend a **smaller, staged shift** and say why.
- [ ] **P9.12** **Recommendation table:** channel, current share and ₹, proposed share and ₹, change %, binding constraint (if any), expected contribution-margin impact range, confidence.
- [ ] **P9.13** `notebooks/09_budget_optimisation.ipynb` + `tests/test_gate_p9.py` (constraint checks pass for all three scenarios; totals identical).

**GATE 9:** feasible allocations for 3 scenarios; constraints verified by code; sensitivity shows robustness (or a staged plan).
