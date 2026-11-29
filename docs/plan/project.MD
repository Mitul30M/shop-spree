# ShopSphere India: Marketing Attribution, Experimentation & Budget Optimisation

> Plain-language project brief. Based on the MSc Data Science case study document.
> All data is synthetic (fake). Period covered: **1 July 2024 to 30 June 2026**.

---

## 1. The scenario in one minute

**ShopSphere India** is a (fictional) online marketplace, like a mini Flipkart/Amazon. It spends money on marketing through:

- Paid search (Google ads)
- Paid social (Instagram/Facebook ads)
- Display (banner ads)
- Email
- Affiliate (bloggers/coupon sites paid per sale)

It also gets "free" traffic from **organic** (people finding the site via Google results) and **direct** (people typing the URL).

### The problem

1. **Ad platforms say everything is great.** Each platform's dashboard shows a high return on ad spend (ROAS). But when Finance counts real orders, the numbers don't match.
   - *Example:* Meta Ads says "we drove 1,000 orders." Google Ads says "we drove 900." The finance system only shows 1,200 orders in total. Both platforms are claiming credit for the same customers.
2. **Personalisation might not be working.** The team shows "Personalised Offers" and "Personalised Content" to some customers. Are those customers buying *because* of it, or would they have bought anyway?
   - *Example:* If we only personalise for customers who are already frequent buyers, of course they convert more. That doesn't prove the personalisation worked.

### Your role

You are the data-science team. You must build a **trustworthy, reproducible measurement framework** and then recommend how to **split next quarter's marketing budget** across channels and regions.

### The one big decision

> How should ShopSphere split a **fixed** next-quarter marketing budget across channels and regions, while protecting **profit (contribution margin)**, **customer experience**, and **trust in the measurement**?

---

## 2. What you are being tested on (learning outcomes)

| Skill | What it means in practice |
|---|---|
| Clean big relational data | Don't accidentally duplicate or lose rows when joining tables of different sizes |
| Build a trustworthy funnel | Reconcile sources that count conversions differently |
| Estimate treatment effects | Say how much a treatment *really* helped, with a confidence interval, and be honest about limits |
| Predict conversion | Build a model using only information available at the time, tested on future data |
| Optimise budget | Choose spend allocation under rules, and test how sensitive it is |
| Communicate | Turn all of this into 3 clear business actions |

---

## 3. The data (4 files, ~496k rows total)

| File | Rows | Cols | Grain (what one row means) | Used for |
|---|---|---|---|---|
| `shopsphere_customer_data.csv` | 75,150 | 25 | One customer profile **snapshot**. 75,000 unique customers, so ~150 are repeated updates | Customer segment, region, gender, age, consent |
| `shopsphere_touchpoint_conversion_data.csv` | 372,960 | 27 | One **event/touchpoint** (ad click, product view, etc.). 120,000 journeys | Funnel, attribution, conversion target, order outcomes |
| `shopsphere_campaign_daily_performance.csv` | 17,205 | 23 | One **campaign on one day** (60 campaigns) | Platform-reported spend, clicks, conversions, creative tests |
| `shopsphere_channel_region_daily_data.csv` | 30,660 | 23 | One **date + channel + region** | Budget, demand, service levels, external context |

Also: **20,343 distinct orders** across the package.

### Key concept: "grain"

Grain = *what one row represents*. Mixing grains causes silent errors.

> **Example:** A journey has 4 touchpoints (4 rows) and 1 order worth ₹2,000. If you join it carelessly and sum order value, you count ₹8,000. The grain of the order is "per journey," not "per touchpoint."

Rule: **never change the business grain without saying so and checking row counts before and after.**

### How the tables join

| Link | Join path |
|---|---|
| Customer → touchpoints | `customer_id` (**left join from journeys**, so journeys without a customer profile aren't lost) |
| Touchpoints → campaign-day | `campaign_id` + a **correctly normalised event date** |
| Campaign-day → channel-region-day | `performance_date` + `channel`. Region needs a **declared allocation rule** (campaign data has no region, so you must state how you split it, e.g. proportional to region sessions) |
| Journey outcomes → channel-region-day | purchase date + channel + **normalised region** |

---

## 4. Metrics (define them once, use them consistently)

| Metric | Formula | Meaning |
|---|---|---|
| CTR | clicks / impressions | Of people who saw the ad, how many clicked |
| Session CVR | orders / sessions | Of visits, how many ended in an order |
| CPA | spend / conversions | Cost to get one conversion |
| ROAS | revenue / spend | Revenue per ₹1 of ad spend |
| Return-adjusted revenue | revenue minus returned orders | Revenue you actually keep |
| **Contribution ROAS** | contribution margin / spend | **Profit** per ₹1 of ad spend (the real test) |

**Things you must decide and document:**

- What happens when a denominator is **zero or missing** (e.g. 0 impressions → CTR undefined, not 0).
- Reconcile finance vs platform vs journey numbers. **Explain the gaps, don't force them to match.**

> **Why contribution ROAS matters:** A channel with ROAS 5.0 sounds amazing. But if its customers return 40% of orders and the products have thin margins, its contribution ROAS could be below 1, meaning it loses money.

---

## 5. Required analysis (A to G)

### A. Data audit, cleaning and integration

Produce a **reproducible data-quality report** covering:

- Schema (column types), grain, key uniqueness
- Missing values
- Messy categories (e.g. "Mumbai", "mumbai", "MUMBAI ", "Bombay" → one value)
- Timestamp conversion (time zones, mixed formats; the data is in India, so watch for UTC vs IST shifting dates)
- Duplicates
- Referential integrity (does every `customer_id` in touchpoints exist in customers? does every `campaign_id` exist in campaign data?)

Then build an **analysis-ready relational model** and **count rows kept vs excluded**, with reasons.

> **Example:** "Removed 340 exact duplicate touchpoint rows (0.09%). Kept the latest profile snapshot for 150 repeated customers. 212 journeys had no matching customer, so we kept them and flagged `customer_unknown`."

### B. Funnel, cohort and segment analysis

- Build **journey-level** and **session-level** funnels (e.g. ad click → session → product view → add to cart → checkout → order).
- Break down by: channel, device, region, customer segment, festival vs non-festival period.
- Compare: conversion, order value, margin, **payment failure**, **cancellation**, **returns**.
- Include **at least one cohort/retention view**.

> **Example:** "Mobile users from Tier-2 cities drop most at checkout, driven by payment failures. Diwali-period orders have higher value but also a higher return rate."
>
> **Cohort example:** Group customers by first-purchase month. What % buy again in month 1, 2, 3...?

### C. Attribution and source reconciliation

Compare **last-touch** with **at least one multi-touch** method (linear or position-based).

> **Example journey:** Instagram ad → Google search ad → email → **order**.
>
> | Method | Instagram | Google | Email |
> |---|---|---|---|
> | Last-touch | 0% | 0% | **100%** |
> | Linear | 33% | 33% | 33% |
> | Position-based (40/20/40) | 40% | 20% | 40% |
>
> Same order, three different stories about which channel "worked."

Then **reconcile three sources** (journey orders vs campaign-attributed conversions vs channel-region totals) and **quantify the disagreement**. Explain the causes:

| Cause | Plain meaning |
|---|---|
| Timing | Platform counts conversion on click day; finance counts on purchase day |
| View-through credit | Platform credits a conversion to someone who only *saw* an ad and never clicked |
| Anonymous traffic | Visitors with no customer ID can't be linked across sources |
| Grain effects | Row-per-touchpoint vs row-per-order double counting |
| Attribution windows | One platform uses a 7-day window, another 30-day |

### D. Experimentation and incremental impact

Compare **Personalised Offer** and **Personalised Content** vs **Control** (customer or journey level).

Report:

- **Effect size** (e.g. conversion lift in percentage points)
- **Confidence interval** (the plausible range of the true effect)
- **Practical significance** (is it big enough to matter in ₹ terms, not just statistically significant?)

**Key issue: consent creates selection bias.** Only customers who consented to personalisation can be treated, so treated and control groups aren't comparable.

> **Example:** Consenting customers are younger, more engaged, and buy more *even without* personalisation. A naive comparison says "Personalised Offer lifts conversion by 8 points!" but part of that is just who opted in.

You must:

1. **Check balance** (are groups similar on age, region, past orders, device?).
2. **Adjust or caveat** (e.g. matching, weighting, regression adjustment, and be clear this still isn't a true causal proof).
3. **Propose a better future design** (e.g. randomly assign among consenting customers, keep a true holdout group, pre-register the metric).
4. Use **campaign holdout / creative test cells** as supporting evidence where appropriate.

### E. Early-journey conversion modelling

**Goal:** Predict `converted_within_7d` (will this journey end in a purchase within 7 days?) **early in the journey.**

- **Prediction unit:** one row per journey.
- **Prediction point:** declare it. Recommended: the **first `product_view` event**.
- **Only use information available at or before that point.**

> **Leakage example (don't do this):** Using `order_value`, `payment_status` or "number of touchpoints in the full journey" as features. These are only known *after* the conversion, so your model looks amazing in testing and is useless in real life.

**Models required:**

- 1 **baseline** (e.g. logistic regression)
- 1+ **non-linear classifier** (e.g. random forest, XGBoost, LightGBM)

**Must include:**

| Item | Detail |
|---|---|
| Imbalance handling | Few journeys convert (about 20k orders / 120k journeys). Use class weights, resampling (training data only), etc. |
| Tuning | On the **validation** set only |
| Metrics | **PR-AUC**, **ROC-AUC**, **calibration + Brier score** |
| Business-cost threshold | Pick a cut-off using ₹ costs (see example below) |
| Subgroup diagnostics | Calibration and error rates by region, device, gender, age band |
| Explainability | e.g. SHAP or permutation importance |

> **Threshold example:** Missing a likely buyer costs ₹150 in lost margin. Sending a discount to someone who'd buy anyway costs ₹40. So we should flag more users (lower threshold) than the default 0.5. Pick the threshold that minimises total expected cost.

> **Calibration example:** If the model says "30% chance" for 1,000 journeys, about 300 should actually convert. If 500 do, the model is badly calibrated even if its ranking (AUC) looks fine.

### F. Budget optimisation and scenarios

Recommend next-quarter allocation across channels (and regions).

**Hard constraints:**

1. Total paid-media spend = **same as the last 90 observed days** (the 90 days up to 30 June 2026).
2. Each channel stays within **±30% of its last-90-day share**.
3. **No paid channel gets less than 8%.**

> **Worked example (assuming the ±30% is relative to the channel's share):**
> Last-90-day total = ₹9 crore. Paid search had 30% (₹2.7 cr).
> Allowed range = 30% × 0.7 to 30% × 1.3 = **21% to 39%** (₹1.89 cr to ₹3.51 cr).
> A small channel with 10% share → 7% to 13%, but the 8% floor lifts the minimum to **8% to 13%**.
> The final shares across all channels must sum to 100%.

**You must:**

- Define your **objective explicitly** (e.g. maximise expected contribution margin, or return-adjusted revenue). Don't leave it vague.
- Use a response curve / diminishing returns idea (doubling spend rarely doubles sales).
- Test **three scenarios:** **Baseline**, **Conservative** (e.g. lower demand/ROAS), **Festival-surge** (e.g. Diwali/Big Sale demand spike).
- Run **sensitivity checks** (does the recommendation hold if assumptions change?).

### G. Executive recommendations

**Exactly three** prioritised interventions. For each:

| Field | Example |
|---|---|
| Evidence | "Contribution ROAS of affiliate is 0.8 vs 2.1 for search" |
| Expected impact range | "+₹40 to ₹65 lakh contribution margin per quarter" |
| Owner | Head of Performance Marketing |
| Risk / guardrail | "Don't cut below 8%; pause the change if CVR drops >5%" |
| Success criterion | "Contribution ROAS ≥ 1.6 on shifted spend after 6 weeks" |

---

## 6. Modelling protocol and leakage controls

**Time-based split (do not shuffle randomly):**

| Set | Window |
|---|---|
| Train | 1 Jul 2024 to 31 Dec 2025 |
| Validation | 1 Jan 2026 to 31 Mar 2026 |
| Final test | 1 Apr 2026 to 30 Jun 2026 |

Rules:

- **Fit** imputation, encoding, resampling and feature selection on **training data only**, then apply to validation/test.
- **Repeat customers** can appear in more than one period, so train and test rows aren't fully independent. Discuss this in the report.
- Report small subgroups **with uncertainty**, don't over-interpret them.
- Use a **fixed random seed** and make the final test predictions reproducible.

> **Why a time split?** In real life you train on the past and predict the future. A random split lets the model "peek" at the future (e.g. seeing a festival-season pattern during training that it wouldn't have known).

---

## 7. Deliverables checklist

| # | Deliverable | Requirement |
|---|---|---|
| 1 | Reproducible notebook(s)/scripts | + environment/package file (`requirements.txt` or `environment.yml`) + clear run order |
| 2 | Analysis report | **Max 15 pages** (excluding appendix, data dictionary, references) |
| 3 | Executive presentation | **6 to 8 slides** for marketing, finance and analytics leadership |
| 4 | Predictions table | One **machine-readable** file (CSV/Parquet) with **journey-level test predictions** + the **chosen decision threshold** |
| 5 | Model card | **One page**: intended use, data window, performance, calibration, limitations, monitoring |
| 6 | Data-quality log | Every material correction, exclusion and assumption |

---

## 8. Constraints and rules (quick reference)

**Modelling**
- Predict only from information available at the prediction point.
- Temporal split as above; training-only fitting of preprocessing.
- Fixed seed.

**Budget**
- Total spend = last-90-day total.
- Each channel ±30% of its share; floor of 8% for any paid channel.

**Data handling**
- Don't impute **outcome variables** (e.g. `converted_within_7d`, order value of actual orders).
- Don't silently replace missing spend/revenue with 0. Missing ≠ zero.
- Don't change grain without checking row counts.

**Reporting**
- Use **INR** everywhere.
- Label every money value: **gross revenue**, **net order value**, or **contribution margin**.
- Keep **association vs attribution vs causal impact** separate in your wording.

> **Wording example:**
> - Association: "Customers who got Personalised Offer converted 6 points more."
> - Attribution: "Under linear credit, email drove 22% of orders."
> - Causal: "Personalised Offer *caused* a 2-point lift (95% CI 0.8 to 3.2), after adjusting for opt-in bias, with remaining uncertainty due to non-random assignment."

---

## 9. Things to watch out for (common traps)

| Trap | Why it hurts |
|---|---|
| Joining touchpoints to orders and summing revenue | Double counting (grain error) |
| Region/channel spelling variants | Rows silently drop out of joins |
| Date in UTC vs IST | Orders land on the wrong day, so campaign joins break |
| Using post-conversion fields as features | Data leakage, fake high accuracy |
| Random train/test split | Future information leaks into training |
| Reporting only ROAS | Ignores returns, cancellations and margin |
| Treating a significant p-value as a big effect | Tiny lift may not cover the discount cost |
| Comparing opted-in vs not-opted-in directly | Selection bias |
| Optimising budget with no diminishing returns | Model just pours everything into the "best" channel |
| Forcing sources to reconcile exactly | Hides real measurement differences. Explain them instead |

---

## 10. Suggested workflow and folder structure

**Run order**

1. `01_data_audit_cleaning` → clean tables, data-quality log
2. `02_funnel_cohort_segments` → funnels, cohort view
3. `03_attribution_reconciliation` → last-touch vs multi-touch, source gaps
4. `04_experiment_incrementality` → treatment effects, balance checks
5. `05_conversion_model` → baseline + non-linear model, calibration, threshold, subgroups, explainability
6. `06_budget_optimisation` → constrained allocation, 3 scenarios, sensitivity
7. `07_report_and_deck_assets` → figures/tables for the report, slides and model card

```
shopsphere/
├── data/
│   ├── raw/              # original CSVs (never edited)
│   └── clean/            # analysis-ready tables
├── notebooks/            # 01 to 07 above
├── src/                  # reusable functions (cleaning, metrics, etc.)
├── outputs/
│   ├── predictions_test.csv
│   ├── figures/
│   └── data_quality_log.md
├── report/               # report, slides, model card
├── requirements.txt
└── README.md             # run order and seed
```

---

## 11. Final self-check before submitting

- [ ] Row counts before and after every join are documented
- [ ] Every exclusion and assumption is in the data-quality log
- [ ] Metrics defined once, including zero/missing denominator handling
- [ ] Money values are labelled (gross / net / margin) and in INR
- [ ] Last-touch vs multi-touch comparison done, gaps vs campaign and channel-region totals quantified
- [ ] Treatment effects have CIs, a practical-significance comment and a consent-bias discussion
- [ ] Prediction point declared; no leakage features
- [ ] Preprocessing fit on train only; temporal split respected; seed fixed
- [ ] PR-AUC, ROC-AUC, Brier, calibration and cost-based threshold reported
- [ ] Subgroup diagnostics included with uncertainty
- [ ] Budget meets all constraints (total equal, ±30%, ≥8%), 3 scenarios tested
- [ ] Exactly **3** recommendations, each with evidence, impact range, owner, guardrail, success criterion
- [ ] Report ≤ 15 pages, 6 to 8 slides, 1-page model card, predictions file with threshold

---

## 12. Open points to settle once we see the column details

1. Exact **date/time columns** and their formats (to normalise timestamps).
2. How **region** appears in each file (to build the normalisation map).
3. Which columns are **outcomes** (can't be used as features) vs **pre-prediction features**.
4. How **treatment group** and **consent** are recorded.
5. Whether **spend** exists at region level or only campaign level (this decides the allocation rule in the join).
6. What "**festival period**" flag exists, or whether we need to derive it from dates.
7. How the "±30%" is read: relative to each channel's share (the assumption used above). Worth stating this assumption explicitly in the report.