# ShopSphere India
## Marketing attribution, experimentation and fixed-budget optimisation
### Analysis report

**Period:** 1 July 2024 – 30 June 2026 · **Currency:** INR throughout · **Data:** synthetic

> Every money figure in this report names its type — **gross revenue**, **return-adjusted revenue**,
> **contribution margin** or **spend**. The data is a constructed marketplace; no figure measures a real
> market, and no attempt has been made to identify anyone.

---

## Contents and page budget

| § | Section | Figures | Tables |
|---|---|---|---|
| — | Executive summary | — | 1 |
| A | Data and data quality | — | 2 |
| B | Funnel, cohorts and segments | 2 | 3 |
| C | Attribution and reconciliation | 2 | 3 |
| D | Experiments: does personalisation pay? | 2 | 4 |
| E | Conversion model | 1 | 2 |
| F | Fixed-budget optimisation | 3 | 4 |
| G | Three recommendations | — | 2 |
| — | Limitations and ethics | — | — |
| | **Main body** | **10** | **21** |
| A1–A5 | Appendix: data dictionary, data-quality log index, extra tables, ledger, references | — | 6 |

**A note on the page count.** This markdown file is written to fit **15 pages** of main body. The count is
not estimated — `scripts/render_markdown_report.py` converts this file to A4 PDF with reportlab, embedding
every figure at page width, and reports how many pages the body took before the appendix began. The
measured result is written to `outputs/deliverables/report_final_page_limits.json` and repeated at the end
of this document. **Last measured: 15 pages of main body (at the limit) and 3 pages of appendix.**

---

# Executive summary

ShopSphere spends on five paid channels and cannot reconcile what the advertising platforms report with
what Finance closes. Two questions follow from that: is the personalisation programme earning its
discount, and how should next quarter's fixed budget be split? This report answers both, and is explicit
about what the data cannot support.

| The answer at a glance | |
|---|---|
| **The measurement gap** | Platforms claim **58.5%** more orders than exist, and **₹1.64 crore** of revenue Finance cannot find |
| **Personalisation** | Content-led **earns** (+₹8,879 per 1,000 customers); the discount-led offer **sells more and earns no more** |
| **The budget** | **₹73,543 a quarter (10.22%)** available at the same total spend — but **93% of it is a required correction**, not optimisation |
| **The conversion model** | The headline performance is an artefact; the honest version is half as good and **should not be deployed** |
| **The three actions** | Rebalance to the floor · fix the attribution · stop paying for discount-led personalisation |

**The measurement gap is the first finding, and it is large.** Platforms claim **29,412** conversions
against **12,209** paid-channel journey orders, so **58.5% of the claim is unsupported**, and they report
**₹1.64 crore** of revenue that Finance cannot find — about **16.87%** above actual gross revenue.
View-through credit alone accounts for **11,355** of the claimed conversions (**38.6%**). Any budget
decision taken on platform numbers is taken on a number roughly **2.4 times** too large.

| Platform claim vs finance reality | Value |
|---|---|
| Conversions claimed by platforms | 29,412 |
| Paid-channel journey orders | 12,209 |
| Unsupported conversions | 17,203 (58.5% of the claim) |
| Revenue over-claimed | ₹1,64,45,678 (16.87% above gross revenue) |
| Of which view-through credit | 11,355 conversions (38.6%) |

**Personalisation is not one thing.** The content-led treatment lifts return-adjusted contribution
margin by **₹8,879 per 1,000 consenting customers**, an interval that excludes zero. The discount-led
offer converts more — **+2.01 percentage points** against content's **+1.19** — but is margin-neutral at
best (**−₹648** per 1,000) and gives away **₹91,899 per 1,000** customers in extra discount while
lowering average order value by **₹402**. It buys volume with price.

**The budget question has a mechanical answer with a small optimisation on top.** Total paid spend for
the last 90 observed days is **₹64,54,094.51**. The current split already breaches the **8% floor**:
Email sits at **4.54%** and Display at **7.71%**. Correcting that, then taking the constrained optimum,
is worth **₹73,543.24** a quarter in expected return-adjusted contribution margin (**10.22%**) — of
which **₹68,573 (93%)** is the mandatory floor correction rather than optimisation.

**Three actions follow:** rebalance paid budget to the floor the plan already breaks; put one attribution
ledger in front of the budget committee and run a holdout test before relying on the curves again; and
move the discount-led offer population to content-led personalisation.

**What this analysis does not establish.** Credited margin is attribution, not causation: no channel is
shown to *cause* the margin credited to it, and on the strictest measure **every paid channel returns
less than one rupee of contribution margin per rupee of spend**. The response-curve elasticity that sets
the size of the budget answer cannot be identified from this data — free estimates come out at or above
1, which would imply unlimited returns — so the magnitude is a declared assumption reported as a range.
The personalisation result is the only causal estimate here, and it holds only for the **71.8%** of
customers who consented.

---

# A. Data and data quality

Four source files, about **496,000 rows**, describe the same business at four different grains: a
customer snapshot, an event log of **120,000 journeys**, a campaign-by-day performance ledger and a
channel-by-region-by-day mart. Almost every error available in this project is a **grain** error — what a
single row is allowed to represent — so the grain of each table was declared first and row counts were
asserted before and after every join.

| Item | Count | Note |
|---|---|---|
| Source files | 4 | customer snapshot, touchpoints, campaign-day, channel-region-day |
| Raw rows | 496,035 | before any deduplication |
| Touchpoints after dedupe | 372,260 | 700 duplicate ids removed (0.19%) |
| Campaign-days after dedupe | 17,125 | 80 duplicate pairs removed (0.46%) |
| Customers | 75,000 | 150 duplicate snapshots folded into 75,000 (+ history) |
| Journeys / orders / sessions | 120,000 / 20,343 / 140,552 | one row per id in each |
| Anonymous events | 15,624 | 4.20% of events; kept in the funnel, excluded from customer effects |
| Null spend rows | 92 + 67 | channel-region and campaign; flagged, never zero-filled |

**Three decisions shaped everything downstream.** First, the **business date is UTC**. Purchase events
match the channel-region mart on a UTC basis on **30,660 of 30,660** cells with zero difference, and do
not on an IST basis; under IST **7,802 orders (38.35%)** would land in the wrong channel-region-day.
Second, **missing spend is never zero-filled**: a null spend cell would make cost per acquisition look
infinitely good, so nulls are flagged and handled explicitly. Third, **gender and age are normalised for
reporting only** — 16 spellings of gender collapse to 4 categories — and are never model features.

Every correction is recorded with its row count in the data-quality log: **88 entries**. The log is the
audit trail for this report, and the appendix indexes all of it.

**Missingness was classified, not filled.** Every column containing nulls was labelled **structural**
(legitimately absent — a touchpoint that never became an order has no order value) or **error** (a real
measurement gap). **No column was filled.** The three `error` columns gained explicit flags so any
analysis can choose to exclude them:

| Column | Nulls | Share | Class | Action |
|---|---|---|---|---|
| `touchpoint.order_value_inr` (and four sibling purchase fields) | 351,917 | 94.54% | structural | keep null — most events are not purchases |
| `touchpoint.campaign_id` | 114,026 | 30.63% | structural | keep null — organic and direct traffic has no campaign |
| `touchpoint.customer_id` | 15,624 | 4.20% | structural | keep null — anonymous, kept in the funnel |
| `campaign_day.quality_score` | 13,626 | 79.57% | structural | keep null — paid-search-only field |
| `channel_region_daily.spend_inr` | 92 | 0.30% | **error** | flag `is_spend_missing`, never zero-fill |
| `campaign_day.actual_spend_inr` | 67 | 0.39% | **error** | flag `is_actual_spend_missing`, never zero-fill |
| `campaign_day.attributed_revenue_7d_inr` | 93 | 0.54% | **error** | flag `is_attributed_revenue_missing`, never zero-fill |

*Table A2. Missingness policy (23 structural columns and 3 error columns in total). Money type: none.
Takeaway: a null is information, and filling it would destroy that information.*

**Two traps worth naming.** The first pass reported "37 journeys with two purchase rows" and "234
journeys where credit summed to 2". Both looked like genuine business oddities; both were artefacts of
**duplicated event rows**, and both vanished once deduplication ran. A duplicate quietly doubles a number
and nothing in the output warns you. Separately, the customer table is a **mid-2026 snapshot**, not a
historical record: 70,522 of 75,000 customers show at least one lifetime order (mean 7.07), while only
**17,294 distinct customers** appear in the two-year order file. Those two describe different scopes and
are reported separately, never combined (DQ-087).

---

# B. Funnel, cohorts and segments

The funnel is measured on **journeys, not events**, because a journey with five touchpoints is still one
potential sale. Of 120,000 journeys, **20,343 (16.95%)** end in a purchase.

| Stage | Journeys | % of all journeys | % of previous stage |
|---|---|---|---|
| Impression | 70,857 | 59.05% | — |
| Click | 65,014 | 54.18% | — |
| Landing view | 32,878 | 27.40% | — |
| Product view | 74,317 | 61.93% | — |
| Add to cart | 48,190 | 40.16% | 64.84% |
| Checkout start | 29,342 | 24.45% | 60.89% |
| **Purchase** | **20,343** | **16.95%** | **69.33%** |

![Figure B1](visualizations/phase3_funnel.png)

*Figure B1. Journey funnel from impression to purchase over 120,000 journeys. Units: count of journeys;
no money. Takeaway: 8,999 of 29,342 checkouts never complete.*

**The largest single leak is checkout.** 29,342 journeys start checkout and 20,343 complete it —
**8,999 journeys are lost inside checkout**, more than the loss at any other step. Payment failures run
at **2.53%** of journeys. This is the strongest case in the report for a *diagnostic* project and the
weakest case for a *spend* decision, because nothing in the data says which of those losses were
recoverable.

**Channel economics look different depending on which measure you use.** Gross revenue counts everything
sold, including orders that came back and orders sold at heavy discount; contribution margin counts what
the business keeps.

| Channel | Sessions | Orders | Session CVR | Gross revenue (INR) | Spend (INR) | Gross ROAS | Contribution ROAS |
|---|---|---|---|---|---|---|---|
| Paid Search | 696,857 | 4,535 | 0.65% | 2,15,97,517 | 2,35,82,848 | 0.92 | 0.11 |
| Direct | 111,584 | 4,505 | 4.04% | 2,15,98,326 | 57,19,850 | 3.78 | 0.44 |
| Organic | 114,951 | 3,629 | 3.16% | 1,78,96,092 | 56,49,499 | 3.17 | 0.36 |
| Email | 470,559 | 2,826 | 0.60% | 1,28,57,993 | 26,08,841 | 4.93 | 0.57 |
| Paid Social | 643,622 | 2,495 | 0.39% | 1,17,24,052 | 1,54,82,820 | 0.76 | 0.09 |
| Affiliate | 366,418 | 1,445 | 0.39% | 71,77,813 | 93,99,954 | 0.76 | 0.09 |
| Display | 438,565 | 908 | 0.21% | 46,06,307 | 42,94,496 | 1.07 | 0.12 |

*Table B2. Channel operating metrics for the full period. Gross revenue is gross of discounts and
returns; spend is the mart's spend_inr. Gross ROAS is not contribution ROAS and must not be read as
profit.*

Display carries the lowest session conversion rate at **0.21%** and costs **₹42.94 lakh** for 908
orders, while Paid Search buys 4,535 orders for **₹2.36 crore**. On gross revenue Display looks
respectable at 1.07; on contribution margin it is **0.12**. Four readings of the same channel, four
different conclusions — which is why Section C exists.

**Segments are flatter than the usual story suggests, and that is itself a finding.** We expected the
familiar pattern — mobile converting badly, one region dragging the average down. The data does not
support it.

| Segment | Journeys | Orders | Conversion | AOV (INR) | Margin per order (INR) | Payment failure | Return rate |
|---|---|---|---|---|---|---|---|
| Android App | 58,580 | 10,192 | 17.40% | 4,700 | 546 | 2.42% | 8.95% |
| iOS App | 15,388 | 2,737 | 17.79% | 4,827 | 563 | 2.61% | 9.39% |
| Desktop Web | 18,352 | 3,158 | 17.21% | 4,877 | 555 | 2.46% | 9.56% |
| Mobile Web | 27,680 | 4,256 | **15.38%** | 4,922 | 564 | 2.73% | 9.49% |
| West | 28,811 | 4,901 | 17.01% | 4,751 | 546 | 2.59% | 9.18% |
| South | 26,325 | 4,480 | 17.02% | 4,648 | 538 | 2.53% | 9.11% |
| North | 25,064 | 4,185 | 16.70% | 4,902 | 566 | 2.55% | 8.53% |
| East | 19,480 | 3,295 | 16.91% | 4,908 | 563 | 2.51% | 9.95% |
| Central | 13,099 | 2,283 | 17.43% | 4,770 | 560 | 2.27% | 9.33% |
| North-East | 7,221 | 1,199 | 16.60% | 4,816 | 559 | 2.69% | 9.92% |

*Table B3. Behaviour by device and region. Money type: gross order value (AOV) and contribution margin.
Takeaway: conversion spans only 15.4% to 17.8%, so no device or region is the problem — the checkout step
in Table B1 is.*

The spread is **2.4 percentage points** across devices and **0.8 points** across regions, all inside
overlapping intervals. Mobile Web is the weakest at **15.38%** but has the *highest* average order value,
so the loss is in completing the purchase, not in the value of the basket. **The problem is the checkout
step itself, not the customer segment** — which is why the recommendation is a diagnostic project rather
than a targeting change.

**Segments and cohorts.** **4,478 customers (5.97%)** never purchase. Including them in an average
understates value for actual buyers by **6.3%**, so every per-customer metric states its denominator.

Repeat purchasing is rarer than traffic suggests. Customers grouped by the month of their first purchase
buy again the following month at roughly **1 in 100**. On the two-year order file, of **17,294 buying
customers only 2,278 (13.2%)** place a second order — even though **57.8% of customers make more than one
journey**. People come back to browse; they rarely come back to buy. This matters for Section D: with
almost no repeat purchasing to lean on, anything that lifts a first purchase is the whole game.

![Figure B2](visualizations/phase3_cohort_retention.png)

*Figure B2. Monthly cohort retention: share of a first-purchase cohort ordering again in each later
month. Units: share of cohort. Money type: none. Takeaway: retention decays to about 1% and stays
there, so the business is powered by acquisition, not by repeat purchase.*

**Festival periods behave differently.** Conversion is **20.33%** during festival days against
**16.38%** outside, and contribution margin per journey is **₹112** against **₹91** — but return rates
are similar (8.53% vs 9.36%). Demand rises at festivals; the orders are not materially weaker.

---

# C. Attribution and reconciliation

The brief's opening complaint is that every platform claims the same order. The data confirms it, and the
size of the gap is the most consequential number in the analysis.

![Figure C1](visualizations/phase4_waterfall.png)

*Figure C1. The platform-to-finance waterfall. Units: conversions (counts), no money. Takeaway: 58.5% of
what platforms claim does not correspond to a paid-channel order.*

| Step | Conversions | % of platform claim |
|---|---|---|
| Platform attributed conversions (7-day window) | 29,412 | 100.00% |
| Less claims beyond paid journey orders | −17,203 | −58.49% |
| Paid-channel journey orders | 12,209 | 41.51% |

*Table C1. Reconciliation waterfall. Money type: none (counts of conversions).*

The gap is **17,203 conversions**. Three mechanisms explain it, and the data can size only two:
**11,355** conversions are **view-through** — the platform claims an ad that was seen but never clicked,
like a shop counting everyone who walked past the window — and the remainder is duplicate credit across a
seven-day window plus orders that fall outside the paid journeys. The platform-to-journey ratio ranges
from **2.09** on Paid Search to **3.84** on Display.

**Nothing is rescaled to force agreement.** The report shows the difference and its drivers. The declared
reporting method is **position-based credit**: 40% to the first touch, 40% to the last, and 20% spread
over whatever sits in between, applied to the 20,343 orders.

| Rule, on one journey: Instagram → Google → Email → purchase | Instagram | Google | Email |
|---|---|---|---|
| Last click wins | 0% | 0% | **100%** |
| Every touch equally | 33% | 33% | 33% |
| **Position-based (declared)** | **40%** | 20% | **40%** |

Last-touch is degenerate here: it equals the purchase channel on **every one of the 20,343 orders**, so it
would report that only the final channel ever matters — a definition, not a finding. Linear and
last-touch are carried as sensitivities. They change no channel's rank, and move an individual channel by
at most **17.6%**.

![Figure C2](visualizations/phase4_roas_comparison.png)

*Figure C2. Platform ROAS against journey gross ROAS and journey contribution ROAS by channel. Units:
rupees of revenue or contribution margin per rupee of spend_inr. Takeaway: platform ROAS overstates every
channel, most of all Display.*

**Three definitions of the same word, and why only one of them is safe to budget on.**

| Channel | Platform ROAS | Journey gross ROAS | Journey contribution ROAS |
|---|---|---|---|
| Email | 8.78 | 4.93 | **0.57** |
| Display | 3.07 | 1.07 | **0.12** |
| Paid Search | 1.60 | 0.92 | **0.11** |
| Paid Social | 1.67 | 0.76 | **0.09** |
| Affiliate | 1.54 | 0.76 | **0.09** |

*Table C2. The three ROAS definitions per channel. Money type: gross revenue for the first two columns,
contribution margin for the third; all per rupee of spend_inr. Takeaway: the same channel is a hero, a
mediocrity or a loss-maker depending on which column you read.*

The first column is what the platform's dashboard shows. The second is what Finance can see in orders.
The third is what the business keeps after product cost, discount and returns. **A channel can be
profitable on the first and loss-making on the third** — Display is the clearest case, at 3.07 against
0.12. Every budget statement in this report uses the third column, and says so.

**Spend is not agreed either.** The finance mart and the campaign ledger differ by **₹1,71,591.98** over
the period (**0.31%**), and agree within 1% on under a third of channel-days. The finance mart is declared
the ledger of record, with incomplete channel-days cross-filled from the campaign ledger and that choice
tested as a sensitivity.

---

# D. Experiments: does personalisation pay?

The personalisation question is causal, so it needs a design that supports a causal answer. **75,000**
customers were split across a Control and two treatments. The complication is that consent is not spread
evenly: customers who said **No** or **Unknown** exist **only** in Control, so a naive comparison is
biased by *who was eligible* rather than by *what the treatment did*.

| Consent | Control | Personalised Content | Personalised Offer | Total |
|---|---|---|---|---|
| Yes | 18,284 | 17,701 | 17,839 | 53,824 |
| No | 18,201 | 0 | 0 | 18,201 |
| Unknown | 2,975 | 0 | 0 | 2,975 |
| **Total** | **39,460** | **17,701** | **17,839** | **75,000** |

*Table D1. Experiment assignment by consent. Money type: none (counts of customers). The No and Unknown
rows sit entirely in Control, which is the source of the bias.*

The primary estimate is therefore restricted to consenting customers and then adjusted for covariates.
Balance holds on that comparison: the largest standardised difference across twelve characteristics is
**0.028**, well inside the 0.10 convention.

![Figure D1](visualizations/phase5_estimate_ladder.png)

*Figure D1. Conversion estimates as the consent and covariate corrections are applied, with 95%
intervals. Units: conversion rate (dimension-free); no money. Takeaway: the corrected estimates overlap
the naive ones, so the selection bias is real but smaller than the noise.*

**Both treatments convert. Only one earns.**

| Treatment | Conversion lift | 95% interval | Return-adjusted margin per 1,000 | Interval | Extra discount per 1,000 |
|---|---|---|---|---|---|
| Personalised Content | **+1.19pp** | +0.19 to +2.03 | **+₹8,879** | +₹647 to +₹17,815 | +₹14,753 |
| Personalised Offer | **+2.01pp** | +1.19 to +2.99 | **−₹648** | −₹9,166 to +₹8,156 | **+₹91,899** |

*Table D2. Conversion lift and money outcomes per 1,000 consenting customers, with 95% intervals.
Money type: return-adjusted contribution margin and discount. An interval that spans zero means the
effect has not been demonstrated.*

The offer converts twice as well as content and earns no more, because the extra discount consumes the
gain; it also lowers average order value by **₹402** (interval −₹688 to −₹126). Content's margin gain is
outside the margin of error. In plain terms: **the offer buys volume with price.**

![Figure D2](visualizations/phase5_secondary_outcomes.png)

*Figure D2. Secondary outcomes per 1,000 consenting customers with bootstrap intervals. Units: INR of
gross revenue, contribution margin, return-adjusted margin and discount. Takeaway: the offer raises
discount and lowers order value; content raises margin.*

**Break-even makes the practical consequence plain.** At zero delivery cost the content arm returns
**₹8,263** per 1,000 and turns negative at **₹10** per customer; the offer never clears its cost at any
price tested. Both are small effects on a synthetic generator, so the **direction** is the finding and the
magnitude is illustrative.

**Where the effect is stronger, and where it is not.** We cut the result by region and device, and label
those cuts **exploratory** — they are hypothesis-generating, not conclusions. The offer's lift looks
larger in North (**+4.38pp**) and West (**+2.61pp**) and is flat or negative in East (**−0.57pp**) and
South (**−0.08pp**). Android App (**+2.23pp**) outperforms Desktop Web (**+1.14pp**). With fifteen
comparisons at a 95% level, one or two would look significant by chance alone, so none of these should
drive a decision on its own.

**What a better experiment would look like.** The main design weakness is that consent, not
randomisation, decides who can be treated. The fix is straightforward and the power calculation is
reassuring:

| Smallest effect we want to detect | Customers per arm | Total customers | Months needed |
|---|---|---|---|
| 1.0 percentage point | 27,555 | 55,110 | 16.6 |
| 2.0 percentage points | 6,992 | 13,984 | 4.2 |
| 3.0 percentage points | 3,152 | 6,304 | 1.9 |

*Table D3. Sample size needed to detect a given conversion lift, at 80% power. Units: customers and
months. Takeaway: a 2-point effect is detectable in about four months with 14,000 customers, so a clean
test is affordable.*

The recommended design: randomise **within consenting customers only**, hold a true untreated holdout for
a full quarter, pre-register the primary metric and the decision rule, and report the margin outcome
alongside conversion — because this section shows that conversion alone can point the wrong way.

---

# E. Conversion model

The model ranks early-journey visitors, so it is built to a strict prediction point: **the first product
view** of a journey, using only information timestamped at or before that moment.

That point exists for **74,317 of 120,000 journeys (61.93%)**. The other **45,683 (38.07%)** never reach
a product view and are excluded rather than imputed — itself a bias, because the model can only ever speak
about shoppers who got that far. Splits are by time: **55,955** training journeys, **9,083** validation,
**9,275** test.

| Split | PR-AUC | ROC-AUC | Brier | Calibration error | Journeys |
|---|---|---|---|---|---|
| Validation | 0.9009 | 0.9241 | 0.0481 | 0.0034 | 9,083 |
| Test (frozen model) | **0.8834** | **0.9107** | 0.0516 | 0.0054 | 9,275 |
| Test (honest ablation) | **0.4547** | **0.7289** | 0.1593 | 0.0266 | 9,275 |

*Table E1. Model performance, with customer-clustered bootstrap intervals in phase8_test_metrics.csv.
Units: dimension-free. Probability metrics only; no money.*

**The headline is a generator artefact, and it must be said in the same breath as the number.** The
decision the frozen threshold actually makes on test is exactly *"the journey has one or two prior
events"*: every journey with one or two prior events converts, and **all 519 missed converters have
exactly three**. That is not customer behaviour; it is the shape of the synthetic data. Two structural
features alone recreate most of the headline performance.

> **Think of it as a shortcut in a practice exam.** A student scores 95% because the answer key always put
> "B" third. Impressive score, no understanding. Change the exam and the student is lost.

Removing those two features drops test performance to PR-AUC **0.4547** and ROC-AUC **0.7289**, against a
"know nothing" baseline of about **0.24**. **That pair is the honest planning range for this model.**

![Figure E1](visualizations/phase8_drift.png)

*Figure E1. Feature drift between development and test, with PSI alert thresholds. Units: population
stability index (dimension-free); no money. Takeaway: four used features moved materially even though
ranking held.*

**Drift is live.** Four used features shifted beyond the alert threshold between development and test —
customer tenure (PSI **3.23**) and campaign objective, creative type and bid strategy. Ranking held, but a
model whose inputs are moving needs monitoring, not a one-off validation.

**What the model is actually using.** Permutation importance — how much ranking quality falls when a
feature is scrambled — puts **91.5%** of the model's power on a single feature, the count of prior events,
and **4.6%** on the number of channels seen. Everything else is below 2%. That concentration is the
explainability smell test firing, and it is what led us to the artefact in the first place.

| Feature | Share of model power |
|---|---|
| `n_events_so_far` | **91.5%** |
| `n_channels_so_far` | 4.6% |
| `first_touch_channel` | 2.0% |
| All 25 remaining features combined | 1.9% |

*Table E2. Permutation importance on the frozen pipeline. Units: share of ROC-AUC lost when the feature
is scrambled. Takeaway: one count carries almost the whole model, which is a warning rather than a
finding.*

**Subgroup behaviour, for completeness.** We report performance across 26 cells — region, device, gender,
age band and customer history — with n, positives and intervals for each. Ranking is consistent (PR-AUC
0.864 to 0.925, all intervals overlapping) and calibration is within ±0.016 everywhere. Two cells are
**indicative only** under the project's rule of at least 200 rows and 30 positives: gender Non-binary
(n = 131, 28 positives) and age 65+ (n = 19, 1 positive). False-positive rates are **0.000 in every
cell** for the same artefact reason, so the fairness question this test can answer is unequal *access*
(recall ranges 0.726 to 0.845), not unequal false accusation.

**The cost of acting on it.** At the frozen threshold the test-quarter cost is **₹56,675**, against
**₹61,630** for contacting nobody and **₹2,31,875** for contacting everybody. The saving looks attractive
— but precision was **1.000** on test, part of the same artefact, and each false positive costs
**₹25**, so **198 false positives would erase the whole saving**. The saving is an upper bound.

**Recommendation: do not deploy this model in its current form.** It is a useful worked example of
leakage control and calibration; the honest ablation is the number to quote when someone asks what it is
worth.

---

# F. Fixed-budget optimisation

The decision is how to split a fixed budget. Total paid spend for the last 90 observed days
(2 April – 30 June 2026) is **₹64,54,094.51** across five paid channels. Organic and Direct carry spend in
the data but are excluded because they are not paid media.

**The current plan already breaks its own rule.** Email is at **4.54%** and Display at **7.71%**; the
floor is **8%**. Because Email's floor exceeds what its ±30% band allows (5.90%), the floor wins and
Email's box collapses to a single point: **Email cannot be cut this quarter**.

| Channel | Current share | Lower bound | Upper bound | Proposed share | Current spend_inr | Proposed spend_inr | Binding |
|---|---|---|---|---|---|---|---|
| Paid Search | 45.76% | 32.03% | 59.48% | 43.29% | 29,53,106 | 27,93,742 | interior |
| Paid Social | 25.93% | 18.15% | 33.71% | 25.39% | 16,73,673 | 16,38,795 | interior |
| Affiliate | 16.07% | 11.25% | 20.89% | 13.30% | 10,36,965 | 8,58,444 | interior |
| Display | 7.71% | 8.00% | 10.02% | 10.02% | 4,97,527 | 6,46,785 | upper bound |
| Email | 4.54% | 8.00% | 8.00% | 8.00% | 2,92,824 | 5,16,328 | floor: both bounds |

*Table F1. The movement rules and the constrained optimum. Money type: spend_inr. Bounds are ±30% of each
channel's own share with a floor of 8%. Where the floor exceeds the band, the floor wins.*

**The constraints decide more than the curves do.** Display is stopped by its upper bound and Email by
the floor, while the three interior channels equalise their marginal return at **0.077851** — the
signature of an interior optimum. Expected return-adjusted contribution margin rises from
**₹7,19,726.53** to **₹7,93,269.77**, an uplift of **₹73,543.24 (10.22%)** at the same total spend.

> **Why the number is smaller than it looks.** ₹68,573 of that — **93%** — is the mandatory floor
> correction. Only **₹4,970** comes from genuine reallocation. Most of the "optimisation" is simply
> obeying a rule the business already had.

**The response curves cannot be identified from this data, and the report says so at the point of use.**
Free log-log elasticities come out at **Affiliate 1.03, Display 1.16, Email 1.84, Paid Search 0.99, Paid
Social 1.48** — four of five at or above 1, which implies increasing returns and would justify an
unlimited budget. Fit is weak (R² 0.12 to 0.57) because spend is planned while margin is demand-driven.
The declared planning elasticity is therefore clipped to **0.85** for all five channels, with the ceiling
binding everywhere, and the level calibrated so the curve passes exactly through the observed quarter.

**The curves were validated before use, and the check is reported rather than hidden.** Fitting on
everything before April 2026 and predicting the last 13 weeks gives a predicted-to-observed ratio of
**0.89 to 1.18** — a one-parameter curve landing within a fifth of a quarter it never saw. Rank
correlation is positive for four of five channels (**0.36 to 0.79**), but **Display is −0.14**: the curve
gets Display's ordering of weeks slightly backwards, consistent with it having the weakest fit (R² 0.12).
Display is therefore the channel whose numbers deserve the most scepticism, even though it is the one the
optimiser pushes hardest.

One structural safeguard is worth stating because it removes a whole class of error: **the ±30% band is
narrower than the spend range the data actually contains**, on both sides, for all five channels. So the
optimiser cannot extrapolate even though it is free to move 30% — "do not go beyond the observed range"
holds by construction rather than by a special rule.

![Figure F1](visualizations/phase9_response_curves.png)

*Figure F1. Weekly spend_inr against weekly credited return-adjusted contribution margin, with the
declared curve. Units: thousand INR per week on both axes. Takeaway: the declared curve is nearly
straight because the data cannot support a curvature estimate.*

**Three scenarios, one budget.** Baseline, Conservative (anchored on the data's 118 Constrained days) and
Festival-surge (anchored on its 104 observed festival days) all hold the total at **₹64,54,094.51**.

| Scenario | Expected gain | % of that scenario's base | Note |
|---|---|---|---|
| Baseline | ₹73,543 | 10.22% | The plan of record |
| Conservative | ₹72,678 | 10.97% | Weaker demand |
| Festival-surge | ₹66,574 | 10.27% | A what-if: next quarter may contain no festivals |

*Table F2. Expected uplift by scenario at the identical total budget. Money type: return-adjusted
contribution margin.*

The percentages differ because the starting points do: earning ₹72,678 on a weaker base is a slightly
larger proportion than earning ₹73,543 on a stronger one. **Read the rupee amounts, not the percentages.**

![Figure F2](visualizations/phase9_scenarios.png)

*Figure F2. Proposed share and change against today's mix, by scenario. Units: share of spend_inr and
percentage change in spend_inr. Takeaway: the rules fix the top of the plan; the scenarios move the
middle.*

**Regions and the customer-experience guardrail.** Within each channel the split follows credited margin
per rupee, capped at 0.7× to 1.3× of the region's current share. **Five of thirty channel-regions** are
flagged by a one-sided test of support contacts per order and frozen at today's spend.

| Channel | Region | Credited margin per rupee | Current spend_inr | Proposed spend_inr | Change | Status |
|---|---|---|---|---|---|---|
| Affiliate | East | 0.1237 | 1,57,286 | 1,69,271 | +₹11,985 | moves up |
| Affiliate | North-East | 0.1274 | 64,806 | 64,806 | **₹0** | **frozen — support contacts** |
| Affiliate | North | 0.0428 | 2,18,764 | 1,26,772 | −₹91,992 | moves down |
| Display | West | 0.2105 | 1,21,519 | 1,81,316 | +₹59,797 | moves up |
| Display | North-East | 0.0522 | 31,571 | 31,571 | **₹0** | **frozen — support contacts** |
| Email | Central | 0.5439 | 32,239 | 73,901 | +₹41,661 | moves up |
| Email | East | 0.4856 | 41,926 | 41,926 | **₹0** | **frozen — support contacts** |
| Paid Search | West | 0.0852 | 7,09,655 | 5,15,650 | −₹1,94,005 | moves down |

*Table F3. A selection of the 30 channel-regions (full table in phase9_region_split.csv). Money type:
spend_inr. Takeaway: money follows credited return, except in five regions frozen by the guardrail.*

Affiliate North-East takes **4.0 support contacts per order** against 1.04 for its channel. A flat
"1.25× the median" rule would have flagged twenty-four of thirty, which is noise rather than protection;
cancellations, payment failures, page load and app crash rate produced no flags at all. The largest
increase granted to any flagged region is **₹0.00**.

**Sensitivity decides how the answer is presented.** Ten re-solves across seven assumption families move
the plan's shares by at most **0.072** and never reverse more than one channel's direction. Removing the
8% floor cuts the uplift from **10.22% to 4.63%** — the clearest statement of what the constraint is
worth. The tornado shows the elasticity alone moves the uplift between **₹37,438 and ₹79,473**. Across
**1,000 paired draws** the plan beats the current mix in **100%** of cases under every scenario, with a
positive 5th percentile.

![Figure F3](visualizations/phase9_staged_frontier.png)

*Figure F3. Uplift against how far the plan travels from the compliant minimum, and the share of draws
beating today's mix. Units: thousand INR of return-adjusted contribution margin. Takeaway: 93% of the
value arrives with the mandatory floor correction.*

---

# G. Three recommendations

Eight candidates were scored on a declared composite of impact, confidence, effort and risk; the full
scorecard is in the appendix. Three are recommended, and one is required by the brief to address
measurement credibility.

| # | Action | Owner | Impact per quarter | Success test |
|---|---|---|---|---|
| 1 | **Rebalance paid budget to the floor the current plan breaks** — Email and Display to 8%, funded pro rata, total unchanged | Head of Performance Marketing | ₹49,032 – ₹73,438 – ₹98,318 | Email earns ≥ ₹0.30 per rupee, Display ≥ ₹0.10, portfolio ≥ 0.105 |
| 2 | **One attribution of record, then a holdout test** — retire platform numbers from budget decisions and measure incremental orders for the two channels receiving money | Head of Finance Analytics | ₹0 – ₹73,438 (margin protected, not gained) | Reported revenue within 2% of the finance close (16.87% today) |
| 3 | **Stop paying for discount-led personalisation; keep the content-led version** | Product Lead, Personalisation | ₹4,354 – ₹59,740 – ₹1.20 lakh | Content arm ≥ ₹139 margin per consenting customer, delivery cost < ₹9 |

*Table G1. The three recommendations. Ranges are low–midpoint–high per quarter and are not additive:
they measure a reallocation, a randomised margin gain, and a control over the first.*

**Recommendation 1 needs no new information.** It is an instruction: obey a floor already being broken,
then take the rest of the constrained optimum. A sceptic who trusts none of the curves should still accept
it, because it is what the governance rule says.

**Recommendation 2 produces no margin and is the most important of the three.** Platforms claim 58.5% more
conversions than Finance can find, and the case for Recommendation 1 rests on a credited ranking that no
experiment has tested.

**Recommendation 3 is the only causally identified one.** It comes from a randomised, balanced experiment,
so a causal reading is licensed — but only for consenting customers, and about a small rupee amount. It is
included because it stops a leak that is currently costing more in discount than it returns in margin.

**Each recommendation carries a stop condition and guardrails**, because a recommendation without a
trigger to abandon it is not a decision.

| # | Stop condition | Guardrails that must hold |
|---|---|---|
| 1 | Email's realised credited contribution ROAS below **0.30**, or a channel's cancellation rate or support contacts rising more than **25%** against its own trailing quarter → revert and re-fit before moving again | Freeze the five support-heavy regions; hold total spend exactly at last quarter's; respect personalisation consent |
| 2 | If the holdout cannot reach its pre-registered sample size by **2027-03-31**, do not reallocate on the curves — hold the compliant position and extend the test | Publish the attribution method beside every number; keep the anonymous 4.2% and report the gap; never rescale one source to match another |
| 3 | Consenting-customer margin in the content arm below control for **two consecutive months** → stop and re-randomise | Never treat No or Unknown as consent; no offers or discounts to High-fraud-risk customers |

*Table G2. Stop conditions and guardrails. Takeaway: every recommendation has a defined way to fail
safely.*

**Implementation window.** The first quarter of 2027 (1 January – 31 March), with a review on
**2027-04-15**. The data ends on 30 June 2026, so these are forward commitments rather than a backtest.

---

# Limitations and ethics

- **The data is synthetic.** Directions and mechanisms transfer; magnitudes do not. Nothing here is a
  forecast for a real market.
- **Attribution is not causation.** Credited margin says which channel the declared rule credits, not what
  a channel caused. Every paid channel returns less than one rupee of credited contribution margin per
  rupee spent.
- **The elasticity is an assumption.** Free estimates contradict diminishing returns and fit is poor; the
  0.85 ceiling is an economic prior, declared and stress-tested, not measured.
- **Consent bias bounds the personalisation result.** 28.2% of customers said No or Unknown and exist only
  in Control, so the causal estimate applies to consenting customers alone.
- **Anonymous traffic is kept and reported.** 15,624 events (4.20%) carry no customer id and sit outside
  customer-level estimates; they are never redistributed.
- **Gender and age are diagnostics only.** Reported as subgroup gaps, never model features. No attempt has
  been made to re-identify anyone, and none is possible on synthetic data.
- **The loyalty figure depends on its source.** The customer snapshot's lifetime-orders field and the
  two-year order file describe different scopes (DQ-087) and are never combined.
- **Drift is live.** Four used model features moved beyond the alert threshold, which is why the model card
  carries retraining triggers rather than a one-off validation.

---

# Appendix

## A1. Data dictionary (cleaned model)

The full dictionary covers **213 columns** across nine tables and is delivered as
`outputs/tables/clean_data_dictionary.csv`. Summary by table:

| Table | Rows | Grain | Money columns |
|---|---|---|---|
| `customer_dim` | 75,000 | one row per customer (latest snapshot) | `lifetime_gmv_inr` |
| `customer_history` | 150 | superseded snapshots | `lifetime_gmv_inr` |
| `journey` | 120,000 | one row per journey | order value, discount, margin summaries |
| `order` | 20,343 | one row per order | `order_value_inr`, `discount_value_inr`, `contribution_margin_inr` |
| `session` | 140,552 | one row per session | — |
| `touchpoint` | 372,260 | one row per event | — |
| `campaign_day` | 17,125 | one row per campaign-day | `planned_budget_inr`, `actual_spend_inr`, `attributed_revenue_7d_inr` |
| `channel_region_daily` | 30,660 | one row per date × channel × region | `budget`, `spend_inr`, revenue, margin |
| `calendar` | 730 | one row per date | — |

Null policy is recorded per column in `outputs/tables/missingness_policy.csv`: 3 columns classified
`error` and flagged, 20 `structural`, none filled.

## A2. Data-quality log — index of all 88 entries

Full text of every entry is delivered as `outputs/deliverables/ShopSphere_Data_Quality_Log.md` and
reproduced in the PDF appendix. Each entry carries its id, phase, table, type, rows affected, rationale,
impact and evidence.

| Phase | Entries | The decisions that matter most |
|---|---|---|
| 0–1 | DQ-001 – DQ-009 | Three timestamp formats; 7,428 Excel date cells proven to be IST wall-clock; 24 region and 16 gender spellings found; the 90-day budget window identified |
| 2 | DQ-010 – DQ-020 | Explicit mapping files; dedupe of 700 events, 80 campaign-days and 150 snapshots; **UTC declared the business date** on 30,660/30,660 reconciliation; no column filled; two apparent business oddities shown to be duplicate artefacts |
| 3 | DQ-021 – DQ-022 | Money definitions fixed empirically (`order_value_inr` is gross); never-purchasers corrected from 4,485 to **4,478** |
| 4 | DQ-023 – DQ-029 | Position-based credit declared; supplied credit columns shown unusable; the 58.5% platform over-claim sized; view-through separated |
| 5 | DQ-030 – DQ-037 | Consent structure and selection bias; restricted and adjusted estimates; balance check; exploratory heterogeneity labelled as such |
| 6 | DQ-038 – DQ-041 | Prediction point at first product view; snapshot fields banned for leakage; temporal split; repeat-customer dependence declared |
| 7 | DQ-042 – DQ-044 | Model selected on validation only; calibration method; cost matrix `C = ₹25`, `τ = 5%`, `M = ₹27.94` |
| 8 | DQ-045 – DQ-049 | One test read; the event-count artefact exposed; subgroup flags; cost saving recorded as an upper bound |
| 9 | DQ-050 – DQ-071 | Spend of record; the 8% floor overriding the band; elasticity unidentified; region guardrail tested rather than thresholded; the Monte Carlo re-anchoring correction |
| 10 | DQ-072 – DQ-078 | Eight candidates scored on declared weights; the measurement recommendation forced in; per-quarter impact convention; the generated recommendations document |
| 11 | DQ-079 – DQ-088 | Report generated from artefacts; `reportlab` added and pinned; ledger coverage to 100%; two prose defects found and fixed; size limits measured; the lifetime-orders discrepancy; this markdown edition and its measured page count |

## A3. Additional tables

**Candidate scorecard (Section G).** Nine columns: candidate, source phase, impact midpoint per quarter,
basis, confidence, effort, risk, composite score, selected.

| Candidate | Phase | Impact mid (₹/qtr) | Confidence | Effort | Risk | Score | Selected |
|---|---|---|---|---|---|---|---|
| Rebalance to the S10-constrained optimum | P9 | 73,438 | High | Low | Medium | 62,422 | **yes** |
| One attribution of record + holdout test | P4, P5 | 73,438 | High | Medium | Low | 48,959 | **yes** |
| Replace discount offer with content | P5 | 59,740 | Medium | Medium | Low | 23,896 | **yes** |
| One spend ledger, ban zero-fill | P9 | 21,449 | High | Low | Low | 21,449 | no |
| Never-purchaser activation | P3 | 24,778 | Low | Low | Medium | 6,318 | no |
| Checkout and payment friction | P3 | 12,449 | Low | High | Medium | 1,270 | no |
| Freeze support-heavy regions | P9 | 0 | High | Low | Low | 0 | no |
| Deploy the frozen conversion model | P7, P8 | 0 | Low | Medium | High | 0 | no |

**Sensitivity grid (Section F).** Ten re-solves across seven assumption families.

| Group | Variant | Uplift (₹) | Uplift % | Largest share move | Channels keeping direction |
|---|---|---|---|---|---|
| objective | return-adjusted revenue | 6,46,851 | 10.29% | 0.044 | 4 of 5 |
| objective | gross revenue | 7,29,395 | 10.61% | 0.072 | 4 of 5 |
| attribution | linear | 75,821 | 10.46% | 0.016 | 5 of 5 |
| attribution | last touch | 71,713 | 10.13% | 0.061 | 4 of 5 |
| spend of record | no cross-fill | 74,123 | 10.27% | 0.001 | 5 of 5 |
| missing spend | drop incomplete days | 73,557 | 10.18% | 0.003 | 5 of 5 |
| curve family | logarithmic | 51,902 | 7.21% | 0.014 | 5 of 5 |
| elasticity | pinned at 0.50 | 37,537 | 5.22% | 0.012 | 5 of 5 |
| elasticity | pinned at 0.95 | 85,733 | 11.91% | 0.021 | 4 of 5 |
| constraint | no 8% floor | 33,336 | 4.63% | 0.021 | 4 of 5 |

**Scenario allocations (Section F).** Every scenario holds the total at ₹64,54,094.51.

| Channel | Baseline | Conservative | Festival-surge |
|---|---|---|---|
| Paid Search | 43.29% | 32.34% | 39.76% |
| Paid Social | 25.39% | 32.57% | 27.70% |
| Affiliate | 13.30% | 17.06% | 14.51% |
| Display | 10.02% | 10.02% | 10.02% |
| Email | 8.00% | 8.00% | 8.00% |

## A4. Numbers ledger — the figures this report quotes

Every money and percentage figure here is recorded in `outputs/logs/numbers_ledger.csv` with its source
file. The build checks coverage and refuses to publish a report that quotes an unrecorded number; the
current coverage is **100% of 130 claims**.

| Figure | Value | Source |
|---|---|---|
| Total paid spend_inr, last 90 days | ₹64,54,094.51 | `phase9_channel_shares.csv` |
| Platform conversion over-claim | 17,203 (58.5%) | `phase4_gap_drivers.csv` |
| Platform revenue over-claim | ₹1,64,45,678 | `phase4_gap_drivers.csv` |
| View-through share of claims | 38.61% | `phase4_gap_drivers.csv` |
| Content margin per 1,000 | ₹8,879.26 | `phase5_secondary_outcomes.csv` |
| Offer margin per 1,000 | −₹647.58 | `phase5_secondary_outcomes.csv` |
| Offer discount per 1,000 | ₹91,899.50 | `phase5_secondary_outcomes.csv` |
| Test PR-AUC, frozen / honest | 0.8834 / 0.4547 | `phase8_test_metrics.csv`, `phase8_honest_ablation.csv` |
| Budget uplift per quarter | ₹73,543.24 (10.22%) | `phase9_scenario_comparison.csv` |
| Floor correction share of uplift | 93.2% | `phase9_staged_frontier.csv` |
| Elasticity tornado range | ₹37,438 – ₹79,473 | `phase9_tornado.csv` |
| Draws beating status quo | 100% | `phase9_monte_carlo.csv` |

## A5. References and reproducibility

- **Code.** Reusable logic in `src/shopsphere/`, executed by `notebooks/phase-1` … `phase-10`. Seed **42**
  from `config/settings.yaml`; every estimator, splitter, sampler and bootstrap receives it explicitly.
- **Frozen artefacts.** Model, calibrator, threshold, feature list and package versions recorded in
  `outputs/models/model_manifest.json`; test predictions and threshold delivered alongside this report.
- **Rebuild.** `uv run python scripts/build_deliverables.py` regenerates every deliverable and fails if a
  size limit or ledger check is breached.
- **Methods.** Position-based multi-touch attribution; g-computation for covariate adjustment;
  customer-clustered bootstrap for uncertainty; constrained SLSQP for the budget allocation; paired Monte
  Carlo for robustness. Where an assumption is violated, the report says so rather than quoting the number
  unqualified.
- **Prior research relied on.** Standard multi-touch attribution practice for the credit rules; the
  potential-outcomes framing for the experiment; and the economic prior of diminishing returns, which is
  what makes the declared elasticity ceiling a defensible choice rather than an arbitrary one.

## A6. Size verification

Measured, not asserted:

| Item | Measured | Limit | Result |
|---|---|---|---|
| Main body pages | **15** | ≤ 15 | Pass |
| Appendix pages | 3 | no limit | — |
| Total pages | 18 | — | — |
| Words, main body | 6,620 | — | — |
| Figures / tables, main body | 10 / 21 | — | — |

Reproduce with `uv run python scripts/render_markdown_report.py`, which writes
`outputs/deliverables/REPORT-FINAL.pdf` and `outputs/deliverables/report_final_page_limits.json`.

---

*End of report. Data is synthetic. Every figure is traceable to `outputs/logs/numbers_ledger.csv`.*
