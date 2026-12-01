# ShopSphere India — what we found, and what we recommend

*A plain-language walkthrough of the analysis, written for the board and the executive team.*

---

## How to read this document

This is the story of the work, not the work itself. It explains **what we were asked, what we did,
what came out, and why it matters** — in the order the work actually happened.

It deliberately avoids statistical shorthand. Where a technical idea is unavoidable, it is explained
once, with an everyday example, and then used plainly.

If you want the technical detail, it lives in three places:

| If you want… | Go to |
|---|---|
| The evidence, page by page, with charts | `outputs/deliverables/ShopSphere_Report.pdf` |
| The slides for a meeting | `outputs/deliverables/ShopSphere_Deck.pptx` |
| The three actions, one page each | `report/recommendations.md` |
| Every number, and where it came from | `outputs/logs/numbers_ledger.csv` |
| Every decision and correction we made | `outputs/logs/data_quality_log.md` |
| The working itself, step by step | `notebooks/phase-1` … `phase-10` |

**One thing to hold in mind throughout.** The data in this project is **synthetic** — a constructed
marketplace, not a real business. What is trustworthy here is the *method* and the *direction* of the
findings. The rupee amounts illustrate the scale of the decisions; they are not forecasts of a real
market.

---

# Part 1 — The situation

## 1.1 The business in one paragraph

ShopSphere India is an online marketplace — think of a smaller Flipkart or Amazon. It sells through
five paid channels: **Paid Search** (Google ads), **Paid Social** (Instagram and Facebook),
**Display** (banner ads), **Email**, and **Affiliate** (bloggers and coupon sites paid per sale). It
also gets free traffic from **Organic** (people finding it through search results) and **Direct**
(people typing the address).

Over two years — 1 July 2024 to 30 June 2026 — that produced about **496,000 rows** of data across
four files: customer profiles, a log of **120,000 shopping journeys**, a daily record per advertising
campaign, and a daily record per channel and region. Those journeys produced **20,343 orders**.

## 1.2 The two things that felt wrong

Leadership had two nagging doubts, and both turned out to be justified.

**Doubt one: the dashboards are too good to be true.**
Every advertising platform reports a healthy return. But when Finance counts real orders, the numbers
do not agree. Meta says it drove a thousand orders; Google says it drove nine hundred; Finance can
only find twelve hundred orders in total. Both platforms are taking credit for the same customers.

> **Think of it this way.** Four people each claim they cooked dinner. There was one dinner. The
> question is not "who is lying" — each genuinely contributed something — but "how do we split the
> credit in a way that is consistent, and how much of the claim is simply not true?"

**Doubt two: we do not know whether personalisation works.**
ShopSphere shows some customers a personalised offer and others personalised content. Those customers
do buy more. But would they have bought anyway? Customers who *agree* to personalisation are, almost
by definition, the more engaged ones. Comparing them to everyone else flatters the programme.

> **Think of it this way.** A gym offers free personal training to members who volunteer for it. The
> volunteers get fitter. Did the training do it, or were the volunteers already the kind of people who
> go to the gym? You cannot tell from the comparison alone — you need a fair test.

## 1.3 The one big decision

Everything in this project exists to support a single decision:

> **How should ShopSphere split next quarter's marketing budget across channels and regions, while
> protecting profit, customer experience, and trust in its own numbers?**

It is a *fixed-budget* decision. The total does not change. The question is only where it goes.

That constraint is what makes the problem interesting. If more money always bought more sales, the
answer would be "spend everything on the best channel". It does not, for two reasons:

- **Returns diminish.** The first advertisement shown to a new customer is worth a lot. The tenth
  advertisement shown to the same customer is worth almost nothing. Doubling a channel's budget
  rarely doubles its sales.
- **Rules bind.** The business imposes limits on how far any channel may move in one quarter. When
  the arithmetic wants to go further than the rules allow, the rules win.

## 1.4 Why this was genuinely hard

Four traps sat in the data, and each one is the kind of thing that makes an analysis confidently
wrong. We named them up front and checked for them throughout.

| The trap | What it looks like | Why it is dangerous |
|---|---|---|
| **Grain** | One journey has four "touchpoints" but one order. Sum the order value across touchpoints and you count the same ₹2,000 four times. | You report revenue that does not exist. |
| **Dates and time zones** | An event at 11 pm UTC is 4:30 am the next day in India. | Orders land on the wrong day, so advertising joins to the wrong spend. |
| **Spelling** | "Mumbai", "mumbai", "MUMBAI ", "Bombay". | Rows silently fail to match and vanish from totals. |
| **Leakage** | Using information from *after* the moment you are predicting. | The model looks brilliant in testing and is useless in production. |

> **Leakage, concretely.** Suppose you want to predict, at 10 am, whether a shopper will buy by
> tonight. If you let your model use "did they reach the payment page?" as an input, it will be
> extremely accurate — and completely pointless, because at 10 am you cannot know that yet. It is like
> predicting today's weather using tomorrow's newspaper.

---

# Part 2 — What we were asked to deliver

## 2.1 The required analysis

The brief asked for seven pieces of work. In plain words:

| | The ask | In plain words |
|---|---|---|
| **A** | Data audit, cleaning and integration | Check the data before trusting it, fix what is wrong, and be able to prove what you changed. |
| **B** | Funnel, cohort and segment analysis | Where do shoppers drop out, and do different kinds of shopper behave differently? |
| **C** | Attribution and reconciliation | When one order had several ads behind it, who gets the credit — and why do the sources disagree? |
| **D** | Experimentation | Did personalisation actually cause the extra sales, and was it worth the discount? |
| **E** | Early-journey conversion model | Can we spot a likely buyer early enough to do something about it? |
| **F** | Budget optimisation | Given the rules, where should next quarter's money go? |
| **G** | Executive recommendations | What are the three things we should actually do? |

## 2.2 The rules we had to work under

These came from the business, not from us. They are worth stating plainly because several of them
decide the answer more than the analysis does.

| Rule | In plain words |
|---|---|
| **Fixed budget** | Next quarter's total paid spend equals the last 90 days. Not a rupee more. |
| **±30% per channel** | Each channel may move up to 30% either way, measured against *its own share* of the budget. A channel with 30% of the budget may go to 21%–39%. |
| **8% floor** | No paid channel may fall below 8% of the budget. |
| **Paid media only** | Organic and Direct are excluded from the budget — they are not paid media. |
| **Never invent missing money** | If spend or revenue is missing, we say so. We never treat missing as zero. |
| **No hindsight in the model** | The model may only use what was known at the moment of prediction. |
| **Learn from the past, test on the future** | Train on 2024–2025, test on 2026. Never mix them. |
| **Keep attribution and causation apart** | "Channel X is credited with 20% of orders" is bookkeeping. "Channel X *caused* 20% more orders" is a much stronger claim, and needs a different kind of evidence. |
| **Exactly three recommendations** | Not two, not five. |

## 2.3 The six deliverables

| # | Deliverable | Where it is | Status |
|---|---|---|---|
| 1 | Reproducible notebooks and environment | `notebooks/`, `requirements.txt` | Complete (a single rebuild command is documented in `outputs/deliverables/DELIVERABLES.md`) |
| 2 | Analysis report, max 15 pages | `outputs/deliverables/ShopSphere_Report.pdf` | **9 pages** of main body, plus a 20-page appendix |
| 3 | Executive deck, 6–8 slides | `outputs/deliverables/ShopSphere_Deck.pptx` | **8 slides** |
| 4 | Predictions table + decision threshold | `outputs/deliverables/ShopSphere_Predictions.csv` | 9,275 rows, threshold included |
| 5 | Model card, one page | `outputs/deliverables/ShopSphere_Model_Card.md` | 113 lines |
| 6 | Data-quality log | `outputs/deliverables/ShopSphere_Data_Quality_Log.md` | 86 entries |

## 2.4 The executive questions we set out to answer

These are the questions a board would actually ask. Each is answered in the section shown, and the
short answer is given here.

| # | The question | Short answer | Answered in |
|---|---|---|---|
| **Q1** | Where does our marketing money actually go, and what does it return? | ₹64.54 lakh a quarter across five paid channels; **not one of them returns a rupee of margin per rupee spent** on our strictest measure. | Notebook 3, 9 |
| **Q2** | Why do the platforms and Finance disagree? | Platforms claim **58.5% more orders than exist**. About two-fifths of that is "view-through" credit — people who saw an ad but never clicked. | Notebook 4 |
| **Q3** | Which channel deserves credit for an order? | It depends on the rule you choose, and the rules disagree by up to a fifth for individual channels — but **the ranking barely moves**. Email first, Display second, and the other three effectively tied. | Notebook 4 |
| **Q4** | Is personalisation working? | **It depends which version.** Content-led personalisation adds profit. The discount-led offer sells more but earns no more, and gives away a large amount of discount. | Notebook 5 |
| **Q5** | Can we predict who will buy, early enough to act? | We can rank, but the impressive-looking version of the model is a **flaw built into the data**. The honest version is roughly half as good, and we do not recommend deploying it. | Notebooks 6–8 |
| **Q6** | How should we split next quarter's budget? | Obey the 8% floor we are currently breaking, then take the constrained optimum. Worth about **₹49,000 to ₹98,000 a quarter**, of which **93% is simply the required correction**. | Notebook 9 |
| **Q7** | How confident are you, and what would change your mind? | The *direction* is robust; the *size* rests on an assumption the data cannot verify. One test would settle it. | Notebook 9, 10 |
| **Q8** | What should we do on Monday? | Three things: rebalance to the floor, fix the measurement, and stop paying for discount-led personalisation. | Notebook 10 |

---

# Part 3 — The story, notebook by notebook

The work ran in ten stages. Each stage answered a question the next stage depended on. Here is what
happened at each.

---

## Notebook 1 — Auditing the data before trusting it

**The question.** Can we believe what we have been given?

**What we did.** Before changing anything, we looked. We checked what one row of each file represents,
whether the identifiers are unique, what the column types really are, where the gaps are, what the
categories actually say, and whether the tables can be joined at all. We also checked every claim in
the data dictionary against the data — because a dictionary is a *claim*, not a fact.

**What we found.**

- **The dictionary was wrong in places.** Region appeared under **24 different spellings**, gender
  under **16**. Left alone, these simply fail to match and vanish from totals.
- **Dates were in three different formats.** Most timestamps ended in `Z` (UTC), about 30,000 ended in
  `+05:30` (India time), and **7,428 were Excel date cells with no time zone at all**. We proved those
  7,428 were India wall-clock times, not UTC.
- **Some rows are labelled one way and priced another.** **10,661 rows** are labelled "Organic" or
  "Direct" but carry a campaign belonging to a *paid* channel.
- **A large share of journeys never reach a product page.** **45,683 journeys (38%)** contain no
  product view at all — which matters later, because our prediction point is the first product view.
- **The customer table is a snapshot, not a history.** Every row was written between May and July
  2026. It describes customers as they are *now*, not as they were during the two years.
- **We identified the 90-day budget window**: 2 April to 30 June 2026.

**Why it mattered.** Every later number inherits these decisions. Getting the date basis wrong would
move **7,802 orders (38%)** onto the wrong day and mis-pair every advertising cost with its sales.

**An example of the grain trap, caught early.** Our first pass found "37 journeys with two purchase
rows" and "234 journeys where the credit summed to 2 instead of 1". Both looked like real business
oddities. Both were **artefacts of duplicated touchpoint rows** — the same event recorded twice. Once
we removed the duplicates, both counts collapsed. That is the trap in miniature: a duplicate row
quietly doubles a number, and nothing in the output warns you.

**What it produced.** A written audit of every table, and a list of decisions that later stages had to
follow.

---

## Notebook 2 — Cleaning, and building one version of the truth

**The question.** What is the smallest set of corrections that makes the data safe to use, and how do
we prove we made only those?

**What we did.** We built a clean, relational version of the data — customers, journeys, orders,
sessions, events, daily spend — and logged every single change with the number of rows touched. Where
we were unsure, we kept the original column *and* added a corrected one, so nothing was destroyed.

**What we found and decided.**

- **Duplicates were small but real.** 700 duplicate events (0.19%), 80 duplicate campaign-days
  (0.46%), and 150 customers with more than one profile snapshot. We kept the most recent of each and
  moved the superseded customer records to a separate history table.
- **The business day is the UTC day.** We tested both time zones against the finance record: UTC
  matched **30,660 out of 30,660** daily cells exactly. India time did not. So we use UTC, and we can
  prove why.
- **Missing money is missing, not zero.** There are **92 daily spend cells** and **67 campaign spend
  cells** with no value. We flagged them and left them empty. A missing spend of zero would make
  advertising look infinitely efficient.
- **Impossible ages are set aside, not deleted.** Ages outside 18–80 became blank in a *new* column;
  no customer was dropped.
- **Negative profit is real.** Some orders genuinely lose money after discounting. We kept them.

**Why it mattered.** This is the stage that makes everything else defensible. Without it, every later
percentage is built on a number nobody can trace.

**What it produced.** The clean tables, a data dictionary (213 columns), and the first 20 entries of
the data-quality log.

---

## Notebook 3 — Where customers drop out, and what each channel really returns

**The question.** Where in the shopping journey do we lose people, and which channels bring us
profitable customers rather than just traffic?

**What we did.** We built the funnel at the level that matters commercially — **one journey, not one
click** — and looked at it by channel, device, region and festival period. We also defined our money
terms once, so they mean the same thing everywhere afterwards.

**What we found.**

**The funnel leaks most at the checkout.**

| Stage | Journeys | Share of all journeys |
|---|---|---|
| Reached a product page | 74,317 | 61.9% |
| Added to cart | 48,190 | 40.2% |
| Started checkout | 29,342 | 24.5% |
| **Completed the order** | **20,343** | **17.0%** |

Of the 29,342 who start checkout, 69% complete it. That sounds reasonable — until you notice it means
**8,999 journeys abandon at the till**, the single biggest leak in the business. Payment failures run
at 2.5% of journeys.

**Channel economics look completely different depending on which measure you use.**

| Channel | Gross revenue per ₹1 spent | Profit per ₹1 spent |
|---|---|---|
| Email | ₹4.93 | ₹0.57 |
| Display | ₹1.07 | ₹0.12 |
| Paid Search | ₹0.92 | ₹0.11 |
| Paid Social | ₹0.76 | ₹0.09 |
| Affiliate | ₹0.76 | ₹0.09 |

*(Both columns cover the full two years, so they are directly comparable. The equivalent figures for
the last 90 days appear in Notebook 9 and are lower still.)*

> **Why the two columns differ so much.** Gross revenue counts everything that was sold, including
> orders that came back and orders sold at a heavy discount. Profit counts only what the business
> keeps after product cost, discount and returns. A channel can look excellent on the first column and
> poor on the second — and the second is the one that pays salaries.

**One more finding that changes how you read every per-customer average.** **4,478 customers (6%)** have
never bought anything. Include them in an "average customer value" and you understate the average for
actual buyers by about **6.3%**.

**And a finding about loyalty that surprised us — with a warning attached.** When we grouped customers by
the month of their first purchase and asked "did they buy again the following month?", the answer was
roughly **1 in 100**. Wider still, on the two-year order file: of the **17,294 customers who place an
order, only 2,278 (13%) place a second one** — even though **58% of visitors make more than one
journey**.

That distinction matters, and it is easy to get wrong. People *come back* to browse often; they *buy*
again rarely. This business is overwhelmingly powered by first purchases, and the loyalty story is much
weaker than the traffic story suggests. It also explains why the personalisation result in Notebook 5
matters so much: with almost no repeat purchasing to lean on, anything that lifts a first purchase is
the whole game.

> **Why we are careful with the word "loyalty".** The customer profile table carries a separate
> "lifetime orders" field, and it tells a quite different story — it says 70,522 of our 75,000 customers
> have bought at least once, with an average of seven orders each. That field describes a customer's
> whole history, which runs longer than our two-year window, so it cannot be added up against the order
> file. We report the two separately and always say which one a number comes from. (It is logged as
> DQ-087, because a reader comparing the two would otherwise assume one of them is broken.)

**Why it mattered.** This stage sets the honest baseline. It told us that no channel — on the strict
profit measure — returns more than it costs, and it located the biggest operational leak (checkout).

**What it produced.** The funnel, the channel comparison, the cohort view, and a reusable library of
metric definitions so the same word means the same thing in every later stage.

---

## Notebook 4 — Who gets credit for an order, and why the sources disagree

**The question.** When a shopper saw an Instagram ad, then searched on Google, then opened an email
before buying — which channel "won"?

**What we did.** We rebuilt the credit allocation from scratch, because the credit columns supplied in
the data are unusable (they spread credit across all 120,000 journeys instead of the 20,343 orders that
actually contain a purchase). We compared three common rules, then reconciled three sources of truth
against each other.

**The three rules, on one example.** A shopper sees an Instagram ad, clicks a Google ad, opens an email,
then buys.

| Rule | Instagram | Google | Email |
|---|---|---|---|
| Last click wins | 0% | 0% | **100%** |
| Every touch equally | 33% | 33% | 33% |
| **Position-based (our choice)** | **40%** | 20% | **40%** |

We chose **position-based**: the first and last touch each get 40%, and whatever is in between shares
the remaining 20%. The reasoning is simple — the channel that introduced the customer and the channel
that closed the sale both matter, and last-click-wins is clearly wrong because it gives the entire
credit to the final email that the customer may have opened out of habit.

> **Why not just use last click?** On this data it is degenerate: last click equals the purchase
> channel for **every single one of the 20,343 orders**. It would tell you that only the last channel
> ever matters, which is not a finding — it is a definition.

**The reconciliation — and this is the headline number of the whole project.**

Platforms claim **29,412 orders**. The paid channels actually have **12,209**. The gap is **17,203
orders**, so **58.5% of what the platforms claim cannot be matched to an order**. In money, platforms
report **₹1.64 crore more revenue than Finance can find** — about **16.87%** above actual gross
revenue.

Three things explain it, and we can size only two of them:

- **View-through credit: 11,355 orders (38.6% of the claim).** The platform takes credit for someone
  who *saw* an ad but never clicked it. It is like a shop counting everyone who walked past the window
  as a customer.
- **Duplicate credit across a seven-day window.** The same order is claimed by more than one campaign.
- **Orders outside the paid journeys entirely.** The residual, which we cannot size separately.

**We did not force the sources to agree.** The brief was explicit, and it is right: rescaling one
source to match another hides the very problem the business needs to see.

**Why it mattered.** Every budget decision downstream depends on which channel is credited with what.
If the credit rule is wrong, the budget follows it into the wrong place. That is exactly why one of
our three recommendations is about measurement.

**What it produced.** The three-way reconciliation, the explanation of the gap by cause, and a declared,
documented credit rule that every later stage uses.

---

## Notebook 5 — Did personalisation actually cause anything?

**The question.** Customers who received personalised offers buy more. Did the personalisation do
that, or would they have bought anyway?

**What we did.** We treated this as the one genuinely causal question in the project, and used a
randomised experiment already present in the data: 75,000 customers split between a Control group, a
"Personalised Offer" group, and a "Personalised Content" group.

**The obstacle, and how we handled it.** Consent is not spread evenly. Customers who said **No** or
**Unknown** to personalisation exist *only* in the Control group.

> **Why that ruins a naive comparison.** Imagine testing a new gym class where only the keenest members
> agree to attend. Even if the class does nothing, the attendees would look better than the people who
> stayed home — because they were already different. Comparing them directly measures *who opted in*,
> not *what the class did*.

So the primary comparison is restricted to customers who **did** consent in all arms, then adjusted for
small remaining differences. Before doing that we checked the groups were comparable, and they were:
across twelve characteristics the largest difference was **0.028** on a scale where anything below
0.10 is considered balanced.

**What we found.** The corrections barely move the answer — which is reassuring, because it means the
selection bias was real but modest.

| Treatment | Extra orders | Extra profit per 1,000 customers | Extra discount per 1,000 customers |
|---|---|---|---|
| **Personalised Content** | +1.19 points | **+₹8,879** | +₹14,753 |
| **Personalised Offer** | +2.01 points | **−₹648** (no better than zero) | **+₹91,899** |

**Read those two rows together, because they are the finding.**

- **Content works.** It sells a little more and it earns more. The profit gain is outside the margin of
  error.
- **The offer sells more and earns nothing.** It converts twice as well as content, but the extra
  discount eats the gain entirely, and it also lowers the average order value by about ₹402. In plain
  terms: **it buys volume with price.**

**Why it mattered.** This is the only place in the whole project where we can say "X *caused* Y" without
qualification — because it came from a fair test. It also gave us a recommendation that costs nothing
to implement and stops a leak.

**What it produced.** The treatment estimates with honest error bars, the money-per-1,000-customer
conversion, a break-even analysis, and a proposed design for a better future experiment.

> **A useful side finding on the break-even.** Content only pays for itself while the cost of delivering
> it stays very low — it is profitable at zero delivery cost and loses money at ₹10 per customer. That
> is worth knowing before scaling it.

---

## Notebook 6 — Getting the prediction question right (and not cheating)

**The question.** Can we spot a likely buyer early enough to do something useful — and can we do it
without accidentally using the future?

**What we did.** We fixed a precise **prediction point**: the moment a shopper first views a product.
Everything the model may use must be known by then. Then we built the modelling table and hunted for
leakage.

**What we found, and why it was uncomfortable.**

- **Only 62% of journeys can be predicted at all** (74,317 of 120,000). The other **45,683 (38%)** never
  reach a product page, so there is no prediction point. Excluding them is itself a bias worth stating:
  the model can only ever speak about shoppers who got that far.
- **The customer snapshot leaks.** Many customer fields — lifetime orders, days since last purchase,
  return rate — describe the customer as of mid-2026. Using them to predict a 2024 journey is using the
  future to explain the past. We excluded them.
- **One feature looked too good.** The number of events a shopper had before reaching the product page
  turned out to be extraordinarily predictive. That is the classic smell of a shortcut rather than a
  signal, and we chased it rather than celebrating it.

**Why it mattered.** Notebooks 7 and 8 depend entirely on this stage being honest. It is much easier to
build an impressive model than a trustworthy one, and this stage chose trustworthy.

**What it produced.** The modelling table (74,313 usable journeys), a documented list of allowed and
banned features, a strict time split, and a preprocessing pipeline that cannot peek at the future.

---

## Notebook 7 — Building the model

**The question.** How good a model can we build, and where should we set the cut-off for acting on it?

**What we did.** We built a simple baseline (a straight-line style model) and two more flexible ones,
handled the fact that buyers are a minority, tuned only on the validation period, and then picked a
decision cut-off based on **money** rather than on statistical tidiness.

**What we found.**

- **The flexible models were not materially better than the simple one.** That is a useful result: a
  simpler model that performs the same is easier to explain and easier to trust.
- **The model needs to be "calibrated"**, meaning when it says 30% it should be right about 3 times in
  10. We checked this and it held.
- **The cut-off was set by cost, not by habit.** Missing a likely buyer costs lost margin; contacting
  someone who would have bought anyway costs a small incentive. Because the second is much cheaper than
  the first, the model should flag generously.
- **We froze the model**: the file, the calibration, the cut-off and the feature list were locked and
  recorded, so the later test could not be influenced by hindsight.

**Why it mattered.** Freezing is what makes Notebook 8's test a genuine test. If you are allowed to
adjust the model after seeing the result, the result means nothing.

---

## Notebook 8 — Testing it once, honestly

**The question.** Does it work on data it has never seen?

**What we did.** We opened the final quarter (April–June 2026) **once**, scored it, and reported what
we saw — including the parts that were unflattering.

**What we found — and this is the most important honest finding in the project.**

The headline results looked excellent: the model ranked buyers well and its probabilities were accurate.

**Then we asked why, and the answer was deflating.** The decision the model had actually learned was
essentially one rule:

> *"If this shopper has had one or two events before reaching the product page, they will buy. If they
> have three or more, they will not."*

**Every single one of the 519 buyers the model missed had exactly three prior events.** That is not a
pattern in customer behaviour; it is an artefact of how the synthetic data was generated.

> **Think of it as a shortcut in a practice exam.** A student scores 95% because the answer key always
> put "B" third. Impressive score, no understanding. The moment the exam changes, the student is lost.

When we removed the two features that encode this shortcut, performance **fell by roughly half** — from
a ranking score of 0.88 to **0.45**, against a "random guessing" baseline of about 0.24. That honest
number is the one to quote if anyone asks what the model is worth.

**The cost of acting on it.** At the frozen cut-off, acting on the model would cost **₹56,675** on the
test quarter, against **₹61,630** for doing nothing and **₹2,31,875** for contacting everybody. The
saving looks attractive — but the model made **zero false positives** on test, which is part of the same
artefact. A realistic error rate would erase the saving entirely.

**Why it mattered.** It would have been easy to present a 0.88 model and look clever. The board would
then have spent money on a rule about counting events.

**What it produced.** The one-time test results, the honest ablation, subgroup checks, drift checks, a
reproducibility proof, and a one-page model card with monitoring triggers.

---

## Notebook 9 — Where should next quarter's money go?

**The question.** Given fixed total spend and the movement rules, what is the best split — and how much
of the answer is the analysis versus the rules?

**What we did.** We took the last 90 observed days as the baseline, established which spend figure to
trust, computed each channel's permitted range, built a "response curve" per channel (how profit
responds as spend changes, with diminishing returns), and solved for the best split within the rules.
Then we stress-tested it.

**The starting point.** Total paid spend over 2 April – 30 June 2026 was **₹64,54,094.51**, split:

| Channel | Share | Spend |
|---|---|---|
| Paid Search | 45.8% | ₹29,53,105.57 |
| Paid Social | 25.9% | ₹16,73,673.12 |
| Affiliate | 16.1% | ₹10,36,964.56 |
| Display | 7.7% | ₹4,97,527.21 |
| Email | 4.5% | ₹2,92,824.05 |

**Then the first surprise.** **The current plan already breaks its own rule.** Email is at **4.5%** and
Display at **7.7%**; the floor is **8%**. So before any clever reallocation, there is a **mandatory
correction**. That is not an optimisation — it is compliance.

And because Email's floor (8%) is above what its ±30% band would allow (5.9%), the floor wins and
Email's range collapses to a single point. **Email cannot be cut this quarter.**

**The result.**

| | Amount |
|---|---|
| Expected profit at today's split | ₹7,19,726.53 |
| Expected profit at the best legal split | ₹7,93,269.77 |
| **Gain** | **₹73,543.24 a quarter (10.22%)** |

**But the breakdown is the story.** The mandatory floor correction alone is worth **₹68,573 — 93% of the
gain**. Only **₹4,970 (7%)** comes from genuine reallocation. In other words, most of the "optimisation"
is simply obeying a rule the business already had.

**The three scenarios.** We tested the same rules under three environments the data actually contains:
normal trading, a weaker `Constrained` period, and the 104 observed festival days.

| Scenario | Expected gain | Note |
|---|---|---|
| Baseline | ₹73,543 (10.22%) | The plan of record |
| Conservative | ₹72,678 (10.97%) | Anchored on 118 observed weaker days |
| Festival-surge | ₹66,574 (10.27%) | A **what-if**: next quarter may contain no festival days at all |

All three hold the total at exactly ₹64,54,094.51. They differ in where the money goes, never in how
much there is.

> **Why Conservative shows a bigger percentage but a smaller rupee gain.** A percentage needs a
> starting point, and in the Conservative world the business starts from a weaker base. Earning ₹72,678
> on a base of ₹6.63 lakh is a slightly larger *proportion* than earning ₹73,543 on a base of ₹7.20
> lakh. In rupees the plans are almost the same; the percentages differ because the denominators do. A
> board should read the rupee amounts, not the percentages.

**The region split, and the customer-experience guardrail.** Within each channel, money moves toward
regions with better credited returns — but five channel-regions are **frozen at today's spend** because
their customer-support contact rate is far above their channel's norm. Affiliate North-East, for
example, takes **4.0 support contacts per order** against 1.04 for the channel. Those regions get not
one extra rupee.

**The stress test — and this is where we had to be honest.** We re-ran the whole solve under ten
different defensible assumptions: a different profit measure, a different attribution rule, a different
spend source, dropping the incomplete days, a different curve shape, and elasticities pinned at 0.50 and
0.95.

- **The direction survived every time.** No assumption reversed more than one channel's direction.
- **The size did not.** Moving the elasticity assumption alone moves the gain between **₹37,438 and
  ₹79,473**. Removing the 8% floor cuts the apparent gain from **10.22% to 4.63%** — the clearest single
  statement of what the rule is worth.
- **Across 1,000 randomised re-runs, the plan beat the status quo in 100% of cases** under all three
  scenarios — but that tests only whether the ranking is stable, not whether the attribution rule is
  right.

> **What "elasticity" means here, without the jargon.** It is how much sales grow when you add 1% more
> budget. If it is 0.85, a 10% budget increase buys about 8.5% more. If it is above 1, every extra rupee
> buys more than a rupee of return — which would mean you should spend without limit, and no business
> works that way. **The data's own estimate came out above 1**, which is how we know the data cannot
> answer this question. So we declared a sensible ceiling and stress-tested it instead of pretending we
> had measured it.

**One correction worth flagging openly.** Our first version of the stress test produced a false alarm —
it said the plan was not robust. The bug was technical (the random re-runs drifted the model's baseline,
inflating the estimate 2.6 times). Once fixed, the plan was robust. The wrong version was already
believed for a few hours; we recorded the error in the log rather than quietly replacing the number.

**What it produced.** The constrained optimum, three scenario plans, a region split with guardrails, the
sensitivity suite, and a recommendation table.

---

## Notebook 10 — Turning analysis into three decisions

**The question.** Out of everything we found, what should the business actually *do*?

**What we did.** We listed **eight** candidate interventions from the earlier stages, scored each one on
a published formula — impact, confidence, effort, risk — and selected the top three, with one rule
forced in by the brief: **at least one must address measurement credibility.**

**Why we listed eight and recommended three.** Because a document that shows only the three chosen
actions cannot be argued with. The full scorecard is in the appendix, so a reader can see what was
rejected and why.

**What we did *not* recommend, and why.**

- **Checkout friction** is the biggest single leak in the business — 8,999 abandoned baskets. It ranked
  low because nothing in the data says *which* of those abandonments were recoverable. It should be the
  next diagnostic project, not a budget decision.
- **The early-journey model** is not deployable, for the reason in Notebook 8: its headline performance
  is an artefact. Recommending it would mean spending money on a rule about counting events.
- **Region guardrails** and **spend-ledger discipline** are protective rather than profitable, so they
  score zero on impact — but they are folded into the recommendations that do make the cut.

**The three recommendations** are set out in Part 4.

**What it produced.** `report/recommendations.md` — generated from the tables, not hand-written, so it
cannot drift from the evidence — plus a language audit confirming no casual causal claims slipped in.

---

# Part 4 — The answer

## 4.1 The three recommendations

| # | Action | Owner | Worth, per quarter | Success looks like |
|---|---|---|---|---|
| **1** | **Obey the 8% floor we are breaking** — move Email and Display to 8%, funded pro rata from the other three, total unchanged | Head of Performance Marketing | **₹49,032 to ₹98,318** | Email earns back at least ₹0.30 of profit per rupee; Display at least ₹0.10; no channel's cancellations or support contacts worsen by more than 25% |
| **2** | **One attribution of record, then a holdout test** — retire platform numbers from budget decisions and measure incremental orders for the two channels we are moving money into | Head of Finance Analytics | **no margin of its own**; it protects the ₹73,438 at stake in action 1 | Reported revenue within 2% of the finance close (it is 16.87% off today), plus a tested estimate of incremental orders |
| **3** | **Stop paying for discount-led personalisation; keep the content-led version** | Product Lead, Personalisation | **₹4,354 to ₹1.20 lakh** | Content arm keeps at least ₹139 of margin per consenting customer, with delivery cost under ₹9 |

**Why these three, and not something more exciting.** Because they are what the evidence supports. One
is a correction the rules require, one is a control that stops us repeating a mistake, and one is the
only action backed by a fair test.

**The three numbers are not added together, deliberately.** They measure a reallocation, a randomised
margin gain, and a control over the first. Adding them would count the same rupee twice.

## 4.2 The one-sentence answer

> **Obey the 8% floor the current plan breaks, fix the attribution that makes the plan arguable before
> relying on it again, and stop paying nearly ₹92,000 per thousand customers in discount for
> personalisation that does not lift profit.**

---

# Part 5 — What we cannot claim

Being clear about this is part of the deliverable, not an apology for it.

| Claim we are **not** making | Why not |
|---|---|
| "Channel X *caused* the extra profit." | Outside Notebook 5, everything is **credited** or **associated**, not proven causal. Attribution is bookkeeping. |
| "We will make ₹73,543 next quarter." | That is the value of a model under a declared assumption. The stress test moves it between roughly ₹37,000 and ₹79,000. It should always be quoted as a range. |
| "One channel is profitable." | On the strict measure, **every paid channel returns less than ₹1 of profit per ₹1 spent**. We are reallocating among channels that all look expensive, not finding a winner. |
| "The model can predict buyers." | The headline version relies on a quirk of the synthetic data. The honest version is roughly half as good and we do not recommend deploying it. |
| "This tells us about real customers." | The data is synthetic. Directions and mechanisms transfer; magnitudes do not. |
| "The personalisation result applies to everyone." | It applies only to the **71.8% of customers who consented**. The rest exist only in the control group, so we cannot generalise. |

**And one honest caveat about the biggest number in the report.** The platform-versus-finance gap is
measured; the *explanation* of it is partly inferred. We can size view-through credit precisely (38.6%
of the claim). The rest is a residual — real, but not individually attributable.

---

# Part 6 — Where everything lives

| What | Where |
|---|---|
| This document | `ANALYSIS.md` |
| The analysis, stage by stage | `notebooks/phase-1-data-audit.ipynb` … `phase-10-recommendations.ipynb` |
| Reusable logic, all tested | `src/shopsphere/` |
| The report (9 pages + appendix) | `outputs/deliverables/ShopSphere_Report.pdf` |
| The deck (8 slides) | `outputs/deliverables/ShopSphere_Deck.pptx` |
| The three actions | `report/recommendations.md` |
| Predictions and threshold | `outputs/deliverables/ShopSphere_Predictions.csv` + `decision_threshold.json` |
| Model card | `outputs/deliverables/ShopSphere_Model_Card.md` |
| Data-quality log (86 entries) | `outputs/deliverables/ShopSphere_Data_Quality_Log.md` |
| Every published number and its source | `outputs/logs/numbers_ledger.csv` |
| Tables and charts | `outputs/tables/`, `visualizations/` |

To rebuild every deliverable from the clean data in one command:

```
uv run python scripts/build_deliverables.py
```

The build fails loudly if a page or slide limit is exceeded, or if the report quotes a number the
ledger cannot account for.

---

# Part 7 — The few terms we had to use

| Term | What it actually means |
|---|---|
| **Grain** | What one row of a table represents. One order, or one click? Mixing the two is the most common source of wrong numbers. |
| **Attribution** | A rule for splitting credit between the channels that touched an order. It is a bookkeeping convention, not proof of cause. |
| **Contribution ROAS** | Profit per ₹1 of advertising spend — the honest version of the return-on-ad-spend headline. |
| **View-through credit** | A platform counting a sale because someone *saw* an ad, without ever clicking it. |
| **Elasticity** | How much sales grow when budget grows by 1%. Above 1 means "spend without limit", which is why we cap it. |
| **Calibration** | When the model says 30%, does it happen about 30% of the time? |
| **Leakage** | Accidentally using information from after the moment of prediction, making a model look better than it can ever be. |
| **Confidence interval** | The plausible range for a number, given the noise in the data. A result whose range includes zero has not been demonstrated. |
| **Selection bias** | Comparing two groups that were already different before the treatment. Here: customers who opted into personalisation versus those who did not. |

---

*Prepared from the Phase 1–10 notebooks. All money in INR, all figures traceable to
`outputs/logs/numbers_ledger.csv`. Data is synthetic.*
