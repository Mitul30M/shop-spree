<!-- Verbatim copy of the "PHASE 5" section of PLAN.md (source: docs/plan/plan.MD).
     Do not edit wording. Tick items in PLAN.md, not here.
     Path mapping: docs/decisions/ADR-001-repository-layout.md -->

## PHASE 5: Experimentation and incremental impact

**Goal:** honest estimates of what Personalised Offer and Personalised Content really did. (Deliverable D.)

- [ ] **P5.01** **Define analysis units and outcomes.** Primary: **customer level** (one row per customer, deduplicated). Secondary: journey level with **customer-clustered** standard errors (journeys within a customer are not independent). Outcomes: conversion (any converted journey in window), orders per customer, order value, contribution margin per customer, return-adjusted margin, margin **net of discount**.
- [ ] **P5.02** **Cohort construction:** take `experiment_group` from the customer dimension; compare with the touchpoint `experiment_group` (check consistency). `Unassigned` (anonymous) are excluded from effect estimates and **reported** (S18).
- [ ] **P5.03** **Consent structure test:** crosstab `personalisation_consent × experiment_group`. Confirm No/Unknown appear only in Control. State plainly: assignment is **not** random (S17).
- [ ] **P5.04** **Balance diagnostics:** standardised mean differences (SMD) for age, income band, city tier, region, device, segment, loyalty tier, acquisition channel, signup date, `app_user_flag`, fraud band. Do it **twice**: (a) all Control vs each treatment; (b) **Consent = Yes only**. Show a Love plot; |SMD| > 0.1 = imbalance.
- [ ] **P5.05** **Naive estimates** (all Control vs treatments): conversion lift in percentage points with CI. Label clearly as **biased / association only**.
- [ ] **P5.06** **Primary like-for-like estimate:** Consent = Yes only, Control vs Personalised Offer and vs Personalised Content. Report difference in conversion rate (pp), relative lift, **95% CI** (bootstrap by customer). Add an **adjusted** estimate (regression with covariates and/or inverse-probability weighting or matching). Compare naive vs restricted vs adjusted and explain the gap (that gap is the selection effect).
- [ ] **P5.07** **Secondary outcomes** (same method): AOV, margin per customer, return-adjusted margin, margin net of discount cost, payment failures. Report in ₹ per 1,000 customers.
- [ ] **P5.08** **Practical significance:** declare a break-even (e.g., incremental margin per customer must exceed the cost of delivering the treatment; state the assumed cost). Say whether the **whole CI** clears the threshold. A statistically significant 0.2pp lift that costs more than it earns is **not** practically significant.
- [ ] **P5.09** **Heterogeneity (exploratory):** by segment, region, device, loyalty tier. Flag as exploratory, correct or caveat for multiple comparisons, and do not over-interpret small cells (S16).
- [ ] **P5.10** **Supporting evidence from campaign cells:** compare `Holdout` vs `Control Creative` and `Creative A/B` vs `Control Creative` on conversions per 1,000 impressions, landing sessions, platform `incremental_conversions_estimate`. Remember Holdout rows still carry spend/impressions. Caveat that cell assignment may not be randomised; show whether spend/impression levels are comparable.
- [ ] **P5.11** **Propose a better future experiment:** random assignment **within consenting customers**; a permanent holdout (5 to 10%); stratified randomisation (region, segment, device); sample-ratio-mismatch (SRM) check; pre-registered primary metric and guardrails (returns, payment failure, support contacts); **power calculation** (baseline conversion from data, MDE, sample size, duration); run-length and novelty-effect rules; analysis at customer level.
- [ ] **P5.12** **Language audit:** every sentence in this phase uses association / attribution / causal wording correctly (S6).
- [ ] **P5.13** `notebooks/05_experiments.ipynb` + `tests/test_gate_p5.py` (consent-only subset has no No/Unknown; CI columns present; bootstrap seed fixed).

**GATE 5:** naive vs like-for-like vs adjusted effects with CIs; balance shown; practical-significance judgement made; better design written.
