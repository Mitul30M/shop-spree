<!-- Verbatim copy of the "PHASE 3" section of PLAN.md (source: docs/plan/plan.MD).
     Do not edit wording. Tick items in PLAN.md, not here.
     Path mapping: docs/decisions/ADR-001-repository-layout.md -->

## PHASE 3: Metrics library, funnel, cohort and segment analysis

**Goal:** a trustworthy funnel and clear behaviour differences by segment. (Deliverable B.)

- [ ] **P3.01** Implement `src/shopsphere/metrics.py`: CTR, session CVR, CPA, ROAS, return-adjusted revenue, contribution ROAS. Rules: denominators of 0 or `NaN` → `NaN`; group-level metrics = **ratio of sums**; unit tests with tiny hand-calculated examples.
- [ ] **P3.02** **Money definitions** (declare in DQ log): *gross revenue* = `order_value_inr` as booked (check whether it already nets out discount by examining `discount_value_inr` vs `contribution_margin_inr`; document); *return-adjusted revenue* = revenue excluding orders with `returned_within_30d = 1`; *contribution margin* = given field; *net order value* = state your definition. Label every table and chart accordingly (S4).
- [ ] **P3.03** **Journey-level funnel.** Stage order: impression → click → landing_view → site_search → product_view → add_to_cart → checkout_start → purchase. "Reached stage" = journey has ≥ 1 event of that type. Report non-monotonic cases (e.g., purchase without add_to_cart). Cut by: channel (first touch and last touch), device, platform, region, customer segment, festival vs non-festival, anonymous vs known.
- [ ] **P3.04** **Session-level funnel and session CVR** (orders/sessions) using the session table and, for operating view, channel-region `sessions`/`total_orders`.
- [ ] **P3.05** **Behaviour comparison** by the same cuts: conversion rate, AOV, margin per order, margin per journey, payment-failure rate, return rate (from touchpoint orders), and **cancellation rate** (channel-region `cancelled_orders / total_orders`, since cancellation is not in the touchpoint table). Add 95% CIs (Wilson or bootstrap) to key rates.
- [ ] **P3.06** **Festival effect:** festival vs non-festival conversion, AOV, margin, return rate, payment failure. Note festival days are only 104 of 730.
- [ ] **P3.07** **Cohort / retention view (at least one):** signup-month (or first-order-month) cohorts → % with an order in month 0, 1, 2 … from journey orders; add churn rate by acquisition channel from the customer table. State the caveat that retention from 120k journeys and snapshot churn labels come from different sources.
- [ ] **P3.08** Never-purchaser handling: report share (4,485 / 75,000 = 6%), keep them out of lifetime-GMV averages (S3, S1).
- [ ] **P3.09** Save tables to `outputs/tables/`, charts to `outputs/figures/`. Write 6 to 10 insights, each as: *finding → number → so-what for the business*, in `outputs/tables/phase3_insights.md`. Add numbers to `numbers_ledger.csv`.
- [ ] **P3.10** `notebooks/03_funnel_cohort_segments.ipynb` + `tests/test_gate_p3.py` (metric unit tests; funnel counts monotone-or-explained; journey counts sum to 120,000 per cut).

**GATE 3:** funnels by every required cut; cohort view; metric tests pass; insights written.
