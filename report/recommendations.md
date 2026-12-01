# ShopSphere India — three recommendations for next quarter

**What this document is.** Three actions, ranked, each with its evidence, its rupee range, an owner, a guardrail and a success test. It is generated from the executed notebooks, so every number below can be traced to a file in `outputs/`.

**Currency and period.** All money is **INR**. Impact is stated **per quarter**, measured against the last 90 observed days (2026-04-02 to 2026-06-30).

**Synthetic data.** ShopSphere India is a fictional marketplace built from synthetic data. Nothing here describes real customers, and no figure should be treated as a measurement of a real business.

**The one-sentence answer.** Obey the paid-media floor the current plan breaks, fix the measurement that makes the plan arguable, and stop paying for discount-led personalisation that does not lift margin.

**Two of the three move margin and the third decides whether the first one is right.**

- *Rebalance paid budget to the floor the current plan breaks* — **₹49,032 to ₹98,318** a quarter, midpoint **₹73,438**.
- *Stop paying for discount-led personalisation; keep the content-led version* — **₹4,354 to ₹1.20 lakh** a quarter, midpoint **₹59,740**.
- *One attribution of record, then a holdout test before the next reallocation* — **no margin of its own**; it protects the **₹73,438** at stake in Recommendation 1.

The ranges are not added together anywhere in this document: they measure a reallocation, a randomised margin lift and a control over the first, and summing them would count the same rupee twice.

## Summary

| # | Action | Owner | Impact per quarter (low – mid – high) | Confidence |
|---|---|---|---|---|
| 1 | **Rebalance paid budget to the floor the current plan breaks** | Head of Performance Marketing | ₹49,032 – ₹73,438 – ₹98,318 | High — 100% of draws positive |
| 2 | **One attribution of record, then a holdout test before the next reallocation** | Head of Finance Analytics (with the Head of Performance Marketing as co-owner) | ₹0 – ₹73,438 – ₹98,318 | High — protects Recommendation 1 |
| 3 | **Stop paying for discount-led personalisation; keep the content-led version** | Product Lead, Personalisation (with the CRM lead) | ₹4,354 – ₹59,740 – ₹1.20 lakh | Medium — consent-bounded |

The three ranges are **not additive into a single promise**: they measure different things (a reallocation, a reporting correction and a randomised margin lift) and they overlap in time. The table above is deliberately not summed.

## 1. Rebalance paid budget to the floor the current plan breaks

**Decision.** Move Email to the 8% floor and Display to the 8% floor, funded pro rata from Paid Search, Paid Social and Affiliate, and hold the total at the last quarter's paid spend. This is the S10-constrained optimum: Email 8.0%, Display 10.0%, Paid Search 43.3%, Paid Social 25.4%, Affiliate 13.3%.

**Evidence.**

- Total paid spend_inr of record for 2026-04-02 to 2026-06-30 is **₹64.54 lakh** (`outputs/tables/phase9_channel_shares.csv`).
- The current mix **breaks its own 8% floor**: Email is at 4.54% and Display at 7.71% (`phase9_budget_bounds.csv`). The compliant correction is therefore mandatory before any optimisation is discussed.
- The constrained optimum raises expected return-adjusted contribution margin from ₹7,19,726.53 to ₹7,93,269.77 at the deterministic solve — **₹73,543 a quarter**. The mean of 1,000 paired draws is **₹73,438**, of which **₹68,404 (93.1%) is the floor correction** and only the remainder is reallocation (`phase9_staged_frontier.csv`).
- The plan beats today's mix in **100% of 1,000 paired draws** under all three scenarios, with a positive 5th percentile (`phase9_monte_carlo.csv`).
- Every paid channel is below 1.0 credited contribution ROAS — Email 0.4689, Display 0.1388, Paid Social 0.0913, Paid Search 0.0908, Affiliate 0.0890 (`phase9_objectives.csv`). The reallocation moves money between channels that all lose money on this measure; it does not find a profitable one.

**Expected impact: ₹49,032 to ₹98,318 per quarter** (midpoint ₹73,438).

_Basis:_ Return-adjusted contribution margin per quarter, at the fixed total budget. Low and high are the 5th and 95th percentiles of 1,000 paired parameter draws. The midpoint is the mean of those draws, which sits about INR 100 below the deterministic solve of INR 73,543 — the two agree to within 0.2%.

_Assumptions:_

- Declared response elasticity 0.85 for all five channels (sensitivity range 0.50 to 0.95).
- Credited margin per channel within ±10% of the observed last-90-day level.
- Position-based attribution, which is the declared method; linear and last-touch give the same direction for four of five channels.
- Spend of record is the finance mart, with 12 incomplete channel-days cross-filled from the campaign ledger (+0.25% of window spend).
- No festival effect: the Budget figure is the Baseline scenario, not the Festival-surge what-if.

**Owner.** Head of Performance Marketing

**Risk and guardrail.**

- **The credited ROAS ranking is attribution, not causation.** Email's 0.4689 is the highest score on a position-based rule; if the rule is wrong, the plan follows it into the wrong channel. This is why Recommendation 2 exists.
- **The magnitude is an assumption.** The tornado shows that moving the declared elasticity between 0.50 and 0.90 moves the uplift from ₹37,537 to ₹79,473, so the 10.2% should never be quoted without its range.
- **Display is the weakest evidence in the plan.** It has the lowest curve fit (R² 0.1202), the only negative holdout rank correlation (−0.1374), and it is pushed to its upper bound. Its +30% comes from the band, not from the curve.
- **Execution risk on Email.** A 76% increase in one channel may not be deliverable at the same average price; the +30% band assumes it is.

**Stop condition.** If, after one quarter, Email's realised credited contribution ROAS falls below 0.30, or a channel's cancellation rate or support contacts per order rises more than 25% against its own trailing quarter, revert to the pre-quarter mix and re-fit the curves before moving again.

**Measurable success criterion.** Credited contribution ROAS by paid channel, from the finance mart joined to position-based credited margin. Threshold: Email at least 0.30, Display at least 0.10, and the portfolio at least 0.105 (its value at the current mix). Measured by Monthly from the finance mart and the attribution ledger; single read at quarter end. Review on 2027-04-15.

**Guardrails that must hold.**

- Freeze the five channel-regions with materially worse support-contact rates at today's spend (Recommendation 1 must not buy margin with customer experience).
- Hold total paid spend exactly at the last quarter's level; no scenario may raise it.
- Respect personalisation consent and never target High-fraud-risk customers with discounts.

**What this recommendation cannot claim.** That Email *causes* five times the margin per rupee of Affiliate, or that this move will produce ₹73,543 of additional margin at the deterministic solve. The figure is the value of a declared curve under a declared credit rule, and 93% of it is a correction the governance rule already required.

## 2. One attribution of record, then a holdout test before the next reallocation

**Decision.** Put a single attribution ledger in front of the budget committee — the finance mart for spend and position-based credited margin for outcomes — retire the platform-reported conversion counts from budget decisions, and run one geographic or holdout test that measures incremental orders for the two channels the plan moves money into. Do not repeat a reallocation of this size until that test reports.

**Evidence.**

- Platforms claim **29,412 conversions** against **12,209** paid-channel journey orders — a **58.5% over-claim** (`phase4_waterfall.csv`).
- Platform revenue over-claims by **₹1.64 crore**, about **₹20.56 lakh a quarter**, which is 16.87% above actual gross revenue (`phase4_gap_drivers.csv`).
- View-through credit alone accounts for 11,355 of the 29,412 claimed conversions (38.61%), and the platform-to-journey ratio ranges from 2.09x on Paid Search to 3.84x on Display (`phase4_platform_by_channel.csv`).
- The two spend ledgers disagree by ₹1.72 lakh over two years, and 159 spend rows are null and were never zero-filled (`phase4_gap_drivers.csv`).
- The declared elasticity cannot be identified from this data: free log-log estimates come out at 0.99 to 1.84, four of five at or above 1, with R² 0.12 to 0.57 (`phase9_response_curves.csv`). A holdout test is the only thing that turns a curve into a measurement.

**Expected impact: ₹0 to ₹98,318 per quarter** (midpoint ₹73,438).

_Basis:_ Margin at stake in Recommendation 1 per quarter — the value this control protects, not a gain of its own. It is scoped to the budget decision alone: Recommendation 3 comes from a randomised experiment and does not depend on the attribution rule, so counting it here would double-count a margin this work cannot protect. If the test confirms the current view the gain is zero; if it contradicts it, the value is avoiding a reallocation in the wrong direction.

_Assumptions:_

- A holdout or geographic test can be run with enough power to detect a 10% change in incremental orders; the Phase 5 design work shows the required sample size is achievable.
- The finance mart is accepted by finance as the ledger of record for spend.
- Two quarters of test data are available before the next full reallocation.

**Owner.** Head of Finance Analytics (with the Head of Performance Marketing as co-owner)

**Risk and guardrail.**

- **A test that cannot detect the effect is worse than no test.** The Phase 5 power analysis must be re-run for the channel-level question before the design is fixed.
- **Reporting will look worse before it looks better.** Retiring platform numbers lowers reported conversions by about 58%, and someone will be measured on the old number.
- **This recommendation produces no margin on its own.** It should be judged on whether it changes a decision, not on whether it produces a rupee.

**Stop condition.** If the holdout test cannot reach its pre-registered sample size by 2027-03-31, do not reallocate on the curve; hold the compliant position (Recommendation 1 unchanged) and extend the test rather than reading an underpowered result.

**Measurable success criterion.** Agreement between the attribution ledger and the finance close, plus a holdout estimate of incremental orders per rupee for Email and Display. Threshold: Reported revenue within 2% of the finance close (against 16.87% today), and a holdout estimate published with a confidence interval. Measured by Reconciliation of the two ledgers at each month end; holdout test read once at the end of the quarter. Review on 2027-04-15.

**Guardrails that must hold.**

- Publish the attribution method and its limits beside every reported number.
- Keep the anonymous 4.2% of events in funnel and attribution analysis, and report the gap rather than redistributing it.
- Never rescale one source to match another; show the difference and its drivers.

**What this recommendation cannot claim.** That the holdout will confirm the plan. The honest possibility is that it shows Email's credited advantage is largely view-through bookkeeping, in which case Recommendation 1 should be reduced to the mandatory compliance move.

## 3. Stop paying for discount-led personalisation; keep the content-led version

**Decision.** Retire the personalised-discount offer for consenting customers and move that population to the content-led personalisation treatment, which adds return-adjusted margin instead of spending it.

**Evidence.**

- **Content-led personalisation** lifts conversion by **+1.16pp** (95% CI +0.30 to +1.96) and return-adjusted contribution margin by **₹8,879 per 1,000 consenting customers** (CI +₹647 to +₹17,815) — an interval that excludes zero (`phase5_estimate_ladder.csv`, `phase5_secondary_outcomes.csv`).
- **The discount-led offer** lifts conversion by more — **+1.99pp** (CI +1.13 to +2.85) — but return-adjusted margin is **-₹648 per 1,000** (CI −₹9,166 to +₹8,156), and it gives away **₹91,899 per 1,000** in extra discount (CI ₹70,083 to ₹1,14,758) (`phase5_secondary_outcomes.csv`).
- The offer also lowers average order value by ₹401.97 (CI −₹688 to −₹126): it buys volume with price, which is the mechanism the margin result describes.
- Balance holds on the like-for-like comparison: the largest absolute standardised mean difference across twelve covariates is 0.028, well inside the 0.10 convention (`phase5_balance_summary.csv`).
- Contribution margin per consenting customer is ₹151.59 for content against ₹143.35 for control and ₹142.67 for offer — the two arms move in opposite directions (`phase5_descriptives.csv`).

**Expected impact: ₹4,354 to ₹1.20 lakh per quarter** (midpoint ₹59,740).

_Basis:_ Return-adjusted contribution margin per quarter for the consenting population (6,728 consenting customers per quarter). Low and high are the 95% bootstrap interval converted to rupees. It excludes the ₹6.18 lakh a quarter of discount the offer currently releases, because that is a discount saving rather than margin.

_Assumptions:_

- The content treatment can be delivered to the offer population at a comparable delivery cost.
- The effect measured on consenting customers holds for that population next quarter.
- No material change in assortment, pricing or seasonality between the experiment and the rollout quarter.

**Owner.** Product Lead, Personalisation (with the CRM lead)

**Risk and guardrail.**

- **Consent bias is structural, not incidental.** 28.2% of customers are `No` or `Unknown` and exist only in Control, so the estimate applies to consenting customers only and cannot be generalised to the rest.
- **Removing the offer loses conversion volume.** The offer genuinely lifts conversion by 2pp; if volume is the objective for a quarter, the margin case will not win the argument and that is a business choice, not a measurement one.
- **The effect is small in absolute rupees** and could be swamped by delivery cost. The Phase 5 break-even analysis shows the content arm clears its cost only at very low delivery cost (₹8,263 per 1,000 at zero cost, negative at ₹10 per customer).
- **Synthetic data.** The effect is a property of the generator, so the direction is the finding and the magnitude is illustrative.

**Stop condition.** If the consenting-only return-adjusted margin per customer for the content arm falls below the control level for two consecutive months, stop the rollout and re-randomise.

**Measurable success criterion.** Return-adjusted contribution margin per consenting customer, content arm versus control. Threshold: At least ₹139.01 per consenting customer (control ₹130.13 plus half the measured lift), with delivery cost below ₹9 per customer. Measured by Monthly read from the personalisation platform, restricted to personalisation_consent = Yes. Review on 2027-04-15.

**Guardrails that must hold.**

- Respect `personalisation_consent`; never treat No or Unknown as consent.
- Do not target High-fraud-risk customers with any offer or discount.
- Report the gender and age subgroup gaps honestly, and use those fields for diagnostics only.

**What this recommendation cannot claim.** That the offer is unprofitable for every customer. It is margin-neutral on average with an interval that includes zero; the defensible claim is that it spends ₹91,899 per 1,000 customers of discount without a detectable margin return, which is a poor place to put the next rupee.

## How these three were chosen

Eight candidates came out of Phases 3 to 9. Each was scored on the same declared weights: **impact (INR per quarter) x confidence x risk-defence / effort**, with High/Medium/Low mapped to {'High': 1.0, 'Medium': 0.6, 'Low': 0.3}, {'Low': 1.0, 'Medium': 1.5, 'High': 2.5} and {'Low': 1.0, 'Medium': 0.85, 'High': 0.6} respectively. The weights are judgements, so the full table is shown and the unselected candidates are named.

| Candidate | Phase | Impact mid (INR/qtr) | Basis | Conf. | Effort | Risk | Score | Selected |
|---|---|---|---|---|---|---|---|---|
| Rebalance paid budget to the S10-constrained optimum (Email and Display to the 8% floor, funded pro rata) | P9 | 73,438 | return-adjusted contribution margin | High | Low | Medium | 62,422 | **yes** |
| One attribution of record plus a holdout experiment, before the next reallocation | P4, P5 | 73,438 | margin at stake in the budget recommendation, which depends on the attribution rule | High | Medium | Low | 48,959 | **yes** |
| Replace the discount-led personalised offer with content-led personalisation | P5 | 59,740 | return-adjusted contribution margin | Medium | Medium | Low | 23,896 | **yes** |
| Adopt one spend ledger as the source of record and ban zero-filling missing spend | P9 | 21,449 | spend_inr currently recorded inconsistently between two ledgers | High | Low | Low | 21,449 | no |
| Run an activation programme for the 4,478 never-purchasing customers | P3 | 24,778 | contribution margin at an assumed conversion lift | Low | Low | Medium | 6,318 | no |
| Reduce checkout and payment friction (8,999 lost at checkout, 3,030 payment failures) | P3 | 12,449 | contribution margin at an assumed recovery rate | Low | High | Medium | 1,270 | no |
| Freeze the five channel-regions with materially worse support-contact rates | P9 | 0 | protective; prevents an unpriced customer-experience loss | High | Low | Low | 0 | no |
| Deploy the frozen conversion model to triage early-journey visitors | P7, P8 | 0 | no validated lift; frozen decision is a generator artefact (honest PR-AUC 0.4547) | Low | Medium | High | 0 | no |

One candidate is **forced in regardless of score**: the brief requires at least one recommendation on measurement credibility, and without it the other two rest on an attribution rule nothing has tested.

**Why the others were not chosen.** Checkout friction is the largest funnel leak and should be investigated next, but nothing in this data identifies which lost checkouts were recoverable. The early-journey model is not deployable until it is rebuilt on features that are not a generator artefact.

## Consistency with the business rules

- **S10 (budget constraints).** Recommendation 1 is the constrained optimum itself: total paid spend fixed at **₹64.54 lakh**, every channel inside its own ±30% band, every share at or above the 8% floor, paid channels only. All three scenarios were audited programmatically.
- **S11 (guardrails beyond ROAS).** Five channel-regions are frozen at today's spend because their support-contact rate is materially worse. Contribution margin, cancellations, payment failures, page load and app crash rate are reported, not just ROAS.
- **S12 (exactly three).** Three, ranked, each with all five required fields.
- **Attribution is not causation.** The budget figure is **not a causal** estimate: it is the value of a declared response curve applied to an **association** between spend and credited margin, under a declared credit rule. The personalisation figure comes from a **randomised** experiment rather than a non-random comparison, so it is the only one of the three that supports a causal reading — and only for consenting customers.
- **Consent bias.** 28.2% of customers are `No` or `Unknown` and exist only in Control, so the personalisation estimate cannot be generalised to them.

## Limitation that applies to all three

The data is synthetic, the attribution window is seven days, 4.2% of events are anonymous and cannot be tied to a customer, and the response-curve elasticity that sets the size of Recommendation 1 cannot be identified from this data. Recommendation 2 exists because of that last point, not despite it.

## Language check

Banned causal phrases: **0** occurrences. Required qualifiers: **3** occurrences. Verdict: **PASS**.

