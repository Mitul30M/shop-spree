<!-- Verbatim copy of the "PHASE 4" section of PLAN.md (source: docs/plan/plan.MD).
     Do not edit wording. Tick items in PLAN.md, not here.
     Path mapping: docs/decisions/ADR-001-repository-layout.md -->

## PHASE 4: Attribution and source reconciliation

**Goal:** show how channel credit changes by method and why the three sources disagree. (Deliverable C.)

- [ ] **P4.01** **Recompute** last-touch and linear credit from the **deduplicated** touchpoints and compare with the provided `attribution_credit_*` columns. Explain differences (duplicates, 234 multi-purchase journeys). Never rely on the precomputed columns.
- [ ] **P4.02** **Declare credit rules** in the DQ log: which events are credit-eligible (all events vs exposure/click-type events); tie-breaking by timestamp then `touchpoint_id`; treatment of Organic/Direct; treatment of anonymous journeys; how journeys with 2 purchases are credited (per order).
- [ ] **P4.03** Implement **position-based (40% first / 40% last / 20% spread over middle)**. Edge cases: 1 touch → 100%; 2 touches → 50/50. Optional: time-decay as a sensitivity.
- [ ] **P4.04** **Credit orders, not rows (S1):** for each method, credited orders, gross revenue, return-adjusted revenue and contribution margin by channel. Check that credit sums to exactly the number of converted journeys/orders.
- [ ] **P4.05** **Comparison table:** channel × method (last-touch, linear, position-based) with absolute and % shift, and rank changes. Example insight: "Email wins under last-touch but Paid Social is undervalued, since it starts many journeys."
- [ ] **P4.06** **Reconciliation level 1 (journey ↔ channel-region):** journey orders by (business purchase date, channel, region) vs channel-region `total_orders`. Total should be 20,343. Quantify differences by channel and region; explain (date basis, last-touch channel assignment, region normalisation).
- [ ] **P4.07** **Reconciliation level 2 (journey ↔ platform):** by channel and month, compare journey orders (each method) with campaign `attributed_conversions_7d` and `view_through_conversions`. Build a **waterfall**: platform claimed → less view-through → less window differences → less duplicate credit (same order claimed by two platforms) → journey orders. Report the platform/journey ratio per channel.
- [ ] **P4.08** **Reconciliation level 3 (revenue):** channel-region `gross_revenue_inr` vs journey `order_value_inr` vs campaign `attributed_revenue_7d_inr`. Compute ROAS three ways (platform, journey-gross, journey-contribution) per channel.
- [ ] **P4.09** **Explain the gaps** with numbers where possible: timing (click-day vs purchase-day), view-through credit, anonymous traffic (4.2% events), grain effects, attribution-window differences (7d vs journey), nulls in spend/revenue.
- [ ] **P4.10** **Implication note:** attribution is **not** causal impact (S6). State which method will feed budget optimisation and how Phase 9 tests sensitivity to the choice.
- [ ] **P4.11** `notebooks/04_attribution.ipynb` + `tests/test_gate_p4.py` (credit sums to orders for each method; reconciliation tables exist; totals trace to 20,343).

**GATE 4:** three methods compared; three-level reconciliation done and gaps quantified and explained; gate tests pass.
