# Phase 3 — insights

Six to ten findings, each as **finding → number → so-what**. Every number is in
`outputs/logs/numbers_ledger.csv` with its source file. All figures are association or
attribution, never incremental impact (S6).

## 1. The declared funnel is not a funnel

**Finding.** The eight declared stages do not nest: journeys enter mid-funnel, so a
stage-by-stage conversion rate across all eight is meaningless.
**Number.** 74,317 journeys reach `product_view`
(61.93%) but only
31,319 reach `site_search`
(26.10%);
51,817 journeys reach `product_view` without it.
**So-what.** Quote only the two stages that nest: add_to_cart → checkout_start
(60.89%) and checkout_start → purchase
(69.33%). Any 8-stage funnel chart would be
describing a path customers do not take.

## 2. Gross revenue is not what the business keeps

**Finding.** `order_value_inr` is gross; the discount is 22.18% of it and margin is 11.55%.
**Number.** Gross revenue INR 97,458,100; discount INR 21,613,950; contribution
margin INR 11,256,520.
**So-what.** Presenting gross revenue as "revenue earned" overstates the business by about a fifth.
Budget decisions must be defended on contribution margin, not gross revenue.

## 3. ROAS and contribution ROAS tell different stories

**Finding.** The gap between gross ROAS and contribution ROAS is the whole margin structure.
**Number.** ROAS 1.460 versus contribution ROAS
0.1687.
**So-what.** A channel reporting ROAS near 1.0 is not break-even — at this margin rate it is
returning about 17 paise of contribution per rupee spent. Every channel comparison in Phase 4 and
Phase 9 must use the margin basis.

## 4. Channel changes volume, not basket quality

**Finding.** Conversion varies widely by acquisition channel, but AOV and margin per order are
almost flat.
**Number.** Conversion on first touch ranges from 9.02%
(Display) to 22.30%
(Direct); AOV ranges INR
4,576–5,155; margin per order INR
533–577.
**So-what.** Reallocating budget moves *how many* orders happen far more than *how profitable* each
one is. The margin guardrail will therefore be driven by volume and discount depth, not by channel
mix alone.

## 5. Paid channels look weak on operating session CVR — by construction

**Finding.** Every paid channel converts below the blended platform session CVR, while the two
unbuyable channels convert several times above it.
**Number.** Blended 0.72%;
`Direct` 4.04% and `Organic`
3.16% against `Paid Search`
0.65% and `Display`
0.21%.
**So-what.** This is a population difference before it is a performance difference: platform
sessions count every visit, including single-impression ones. It defines the question Phase 4 must
answer with attribution — session ratios cannot separate traffic quality from traffic intent.

## 6. Festival days convert better, and the effect is unidentifiable

**Finding.** Festival days show higher conversion with flat basket size and lower returns — but
festival dates and the `Festival Surge` scenario are the same 104 days.
**Number.** Conversion 20.33% versus 16.38%
(+24.1% relative), AOV INR 4,796 versus 4,790, return
rate 8.53% versus 9.36%.
**So-what.** Festival periods bring more buyers rather than bigger baskets, which is favourable —
but the effect cannot be separated from the budget scenario (DQ-018). Treat festivals as a period to
plan for, not a lever with a known causal effect.

## 7. There is no retention story to tell

**Finding.** Repeat purchase is flat at roughly one percent a month for a year, and churn barely
differs by acquisition channel.
**Number.** Repeat rate 1.13% in month 1 and
1.30% in month 12 across 24 first-order cohorts;
churn 16.84%–17.87% across seven
acquisition channels.
**So-what.** Customer lifetime value is not a growth lever available in this data. Growth has to
come from acquisition volume and acquisition cost, which is exactly what the budget decision
controls. No channel is buying stickier customers than any other.

## 8. Anonymous traffic is a measurement gap, not a segment

**Finding.** Journeys without a customer id convert far worse than identified ones.
**Number.** 9.96% conversion on
5,322 anonymous journeys versus
17.28% on 114,678 identified
journeys.
**So-what.** 4.4% of journeys cannot be attributed to a person. That widens every
customer-level confidence interval and forbids extrapolating identified-customer behaviour to all
traffic (S18). It is a data-collection gap with a measurable cost in analysis coverage.

## 9. Never-purchasers are 6% of the base and must be excluded from value averages

**Finding.** 4,478 customers (5.97%) have never ordered, so including them
in a lifetime-GMV average mixes two populations.
**Number.** Mean lifetime GMV INR 26,225 including them versus INR
27,891 over purchasers only (+6.3%).
**So-what.** Any customer-value statement must name its population. The 4,478 non-buyers are spread
across all seven acquisition channels, which makes them a conversion opportunity rather than a data
problem (DQ-022).

---

**What these nine findings have in common.** None of them is a causal claim. The channel
differences, the festival lift and the retention flatness are all descriptions of who arrived and
what they did. Phase 4 establishes what attribution can support before any of this becomes a budget
argument.
