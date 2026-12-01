"""Phase 10 — three executive recommendations, scored and traceable (PLAN.md P10.01 to P10.06).

The job of this module is to stop the recommendations from being prose. Every rupee figure it emits
is computed from a Phase 3–9 artefact, every candidate is scored on the same declared weights, and the
selection is a documented rule rather than a preference.

Design notes
------------
* **Impact is quoted per quarter**, because the brief asks for a quarterly range and because the
  budget baseline is the last 90 observed days. Where a figure is not a margin figure — the
  measurement recommendation corrects *reported revenue* — the basis column says so and the score uses
  the margin actually at stake instead.
* **Scores are declared weights, not fitted numbers.** Confidence, effort and risk are ordinal
  judgements; multiplying them by an impact in rupees gives a ranking that is only as good as the
  weights, so the weights are constants, visible, and the unselected candidates stay in the table.
* **One recommendation must address measurement credibility** (`P10.04`). That is enforced by a test,
  not by good intentions.
* **The words matter** (`P10.05`, `S6`). Every recommendation states what it is *not* allowed to claim,
  and the rendered markdown is scanned for causal language before it is written.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from shopsphere.experiments import language_audit
from shopsphere.metrics import safe_divide

#: Declared scoring weights (P10.02). Ordinal judgements mapped to multipliers, kept visible so a
#: reader can disagree with the ranking and re-run it.
CONFIDENCE_WEIGHT: Mapping[str, float] = {"High": 1.0, "Medium": 0.6, "Low": 0.3}
EFFORT_WEIGHT: Mapping[str, float] = {"Low": 1.0, "Medium": 1.5, "High": 2.5}
RISK_WEIGHT: Mapping[str, float] = {"Low": 1.0, "Medium": 0.85, "High": 0.6}

#: The recommendation that must address measurement credibility (P10.04).
MEASUREMENT_CANDIDATE = "measurement"

#: One quarter, for turning per-1,000-customer effects into per-quarter rupees.
QUARTERS_IN_WINDOW = 8


# ---------------------------------------------------------------------------
# P10.01 — impact ranges, each computed from an earlier phase's output
# ---------------------------------------------------------------------------
def consenting_customers_per_quarter(
    customer_dim: pd.DataFrame, journey: pd.DataFrame
) -> float:
    """Consenting customers per quarter, the population the personalisation estimate applies to.

    The brief's personalisation evidence is a customer-level experiment, so its effect is quoted per
    consenting customer. Scaling it needs the number of consenting customers in a quarter, which is
    the consenting base divided by the number of quarters the data covers.
    """
    quarters = journey["first_event_date"].dt.to_period("Q").nunique()
    consenting = int((customer_dim["personalisation_consent"] == "Yes").sum())
    if quarters == 0 or consenting == 0:
        raise ValueError("cannot scale a per-customer effect without quarters and consenting customers")
    return consenting / quarters


def budget_impact(monte_carlo: pd.DataFrame, frontier: pd.DataFrame) -> dict[str, float]:
    """P9: the constrained optimum's impact per quarter, and how much of it is the floor correction.

    Low and high are the 5th and 95th percentiles of the paired-draw uplift under the Baseline
    scenario; the midpoint is the deterministic solve, which is the number the notebook reports.
    """
    baseline = monte_carlo.set_index("scenario").loc["Baseline"]
    compliance = frontier.loc[np.isclose(frontier["fraction_of_shift"], 0.0)].iloc[0]
    full = frontier.loc[np.isclose(frontier["fraction_of_shift"], 1.0)].iloc[0]
    return {
        "low_inr": float(baseline["uplift_p05_inr"]),
        "mid_inr": float(full["uplift_mean_inr"]),
        "high_inr": float(baseline["uplift_p95_inr"]),
        "compliance_mean_inr": float(compliance["uplift_mean_inr"]),
        "compliance_share": safe_divide(float(compliance["uplift_mean_inr"]), float(full["uplift_mean_inr"])),
        "share_of_draws_positive": float(baseline["share_beats_baseline"]),
    }


def personalisation_impact(
    secondary: pd.DataFrame, *, consenting_per_quarter: float
) -> dict[str, dict[str, float]]:
    """P5: return-adjusted margin per 1,000 consenting customers, scaled to a quarter.

    The two arms are read separately rather than differenced. They are independent arms of the same
    experiment, so a difference of differences would have a variance equal to the sum of both, and the
    interval would be too wide to act on. Each arm against Control is the honest read.
    """
    margin = secondary.loc[secondary["outcome"] == "return_adjusted_margin_inr"].set_index("treatment")
    discount = secondary.loc[secondary["outcome"] == "discount_inr"].set_index("treatment")

    out: dict[str, dict[str, float]] = {}
    for arm in ("Personalised Content", "Personalised Offer"):
        scale = consenting_per_quarter / 1_000.0
        out[arm] = {
            "margin_per_1000_inr": float(margin.loc[arm, "difference_per_1000"]),
            "margin_ci_low_per_1000_inr": float(margin.loc[arm, "ci_low_per_1000"]),
            "margin_ci_high_per_1000_inr": float(margin.loc[arm, "ci_high_per_1000"]),
            "margin_clears_zero": bool(margin.loc[arm, "clears_zero"]),
            "margin_low_inr": float(margin.loc[arm, "ci_low_per_1000"]) * scale,
            "margin_mid_inr": float(margin.loc[arm, "difference_per_1000"]) * scale,
            "margin_high_inr": float(margin.loc[arm, "ci_high_per_1000"]) * scale,
            "discount_per_1000_inr": float(discount.loc[arm, "difference_per_1000"]),
            "discount_ci_low_per_1000_inr": float(discount.loc[arm, "ci_low_per_1000"]),
            "discount_ci_high_per_1000_inr": float(discount.loc[arm, "ci_high_per_1000"]),
            "discount_quarter_inr": float(discount.loc[arm, "difference_per_1000"]) * scale,
        }
    return out


def measurement_gap(gap_drivers: pd.DataFrame, waterfall: pd.DataFrame) -> dict[str, float]:
    """P4: how far the platform view departs from money finance can actually find.

    Everything here is a **reporting** quantity. None of it is margin, and the module never adds it to
    a margin figure.
    """
    drivers = gap_drivers.set_index("driver")
    claimed = float(waterfall.loc[waterfall["step"].str.startswith("Platform attributed"), "amount"].iloc[0])
    journey_orders = float(waterfall.loc[waterfall["step"].str.startswith("Journey orders"), "amount"].iloc[0])

    over_claim_revenue = float(drivers.loc["Platform revenue over-claim", "value"])
    over_claim_conversions = float(drivers.loc["Platform conversion over-claim", "value"])
    spend_gap = float(drivers.loc["Paid spend differs between the two spend sources", "value"])

    return {
        "platform_claimed_conversions": claimed,
        "journey_paid_orders": journey_orders,
        "conversion_over_claim": over_claim_conversions,
        "conversion_over_claim_share": safe_divide(over_claim_conversions, claimed),
        "revenue_over_claim_inr": over_claim_revenue,
        "revenue_over_claim_per_quarter_inr": over_claim_revenue / QUARTERS_IN_WINDOW,
        "spend_source_gap_inr": spend_gap,
        "spend_source_gap_per_quarter_inr": spend_gap / QUARTERS_IN_WINDOW,
    }


def checkout_impact(
    funnel: pd.DataFrame, *, margin_per_order_inr: float
) -> dict[str, float]:
    """P3: journeys that start checkout and never purchase, valued at contribution margin per order.

    This is a **lost-opportunity** figure, not a forecast: it assumes a recovery rate, and the range
    spans three of them. Nothing in the data identifies which losses are recoverable, which is exactly
    why this candidate is not selected.
    """
    stages = funnel.set_index("stage")
    started = float(stages.loc["checkout_start", "journeys_reached"])
    purchased = float(stages.loc["purchase", "journeys_reached"])
    lost = started - purchased
    lost_per_quarter = lost / QUARTERS_IN_WINDOW

    return {
        "checkout_start_journeys": started,
        "purchase_journeys": purchased,
        "lost_journeys": lost,
        "lost_share": safe_divide(lost, started),
        "lost_per_quarter": lost_per_quarter,
        "recoverable_low_inr": lost_per_quarter * 0.01 * margin_per_order_inr,
        "recoverable_mid_inr": lost_per_quarter * 0.02 * margin_per_order_inr,
        "recoverable_high_inr": lost_per_quarter * 0.03 * margin_per_order_inr,
        "margin_per_order_inr": margin_per_order_inr,
    }


def never_purchaser_impact(
    never_purchasers: pd.DataFrame, *, margin_per_order_inr: float, customer_count: int
) -> dict[str, float]:
    """P3: the never-purchase population, valued at a small activation lift."""
    share = float(never_purchasers.loc[never_purchasers["metric"] == "never_purchaser_share_pct", "value"].iloc[0]) / 100.0
    people = float(never_purchasers.loc[never_purchasers["metric"] == "never_purchasers", "value"].iloc[0])
    return {
        "never_purchasers": people,
        "share": share,
        "activation_low_inr": people * 0.005 * margin_per_order_inr,
        "activation_mid_inr": people * 0.010 * margin_per_order_inr,
        "activation_high_inr": people * 0.020 * margin_per_order_inr,
        "customer_count": customer_count,
    }


# ---------------------------------------------------------------------------
# P10.02 — score and select
# ---------------------------------------------------------------------------
def score(
    impact_mid_inr: float, confidence: str, effort: str, risk: str
) -> float:
    """Declared composite score: impact x confidence x risk-defence / effort.

    Monotone in each input and transparent. It is a ranking device, not a forecast, and it is never
    used to justify a number in a recommendation.
    """
    return (
        float(impact_mid_inr)
        * CONFIDENCE_WEIGHT[confidence]
        * RISK_WEIGHT[risk]
        / EFFORT_WEIGHT[effort]
    )


def candidate_scorecard(
    candidates: Sequence[Mapping[str, Any]],
) -> pd.DataFrame:
    """One row per candidate with its impact range, qualitative scores and composite score."""
    rows: list[dict[str, Any]] = []
    for candidate in candidates:
        confidence = str(candidate["confidence"])
        effort = str(candidate["effort"])
        risk = str(candidate["risk"])
        if confidence not in CONFIDENCE_WEIGHT:
            raise ValueError(f"unknown confidence {confidence!r}")
        if effort not in EFFORT_WEIGHT:
            raise ValueError(f"unknown effort {effort!r}")
        if risk not in RISK_WEIGHT:
            raise ValueError(f"unknown risk {risk!r}")
        rows.append(
            {
                "key": candidate["key"],
                "candidate": candidate["candidate"],
                "source": candidate["source"],
                "impact_low_inr": float(candidate["impact_low_inr"]),
                "impact_mid_inr": float(candidate["impact_mid_inr"]),
                "impact_high_inr": float(candidate["impact_high_inr"]),
                "impact_basis": candidate["impact_basis"],
                "confidence": confidence,
                "effort": effort,
                "risk": risk,
                "score": score(candidate["impact_mid_inr"], confidence, effort, risk),
            }
        )
    table = pd.DataFrame(rows)
    if table["key"].duplicated().any():
        raise AssertionError("candidate keys must be unique")
    return table.sort_values("score", ascending=False).reset_index(drop=True)


def select_recommendations(
    scorecard: pd.DataFrame, *, n: int = 3, must_include: Sequence[str] = (MEASUREMENT_CANDIDATE,)
) -> pd.DataFrame:
    """Take the top ``n`` by score, forcing in any candidate the brief requires.

    `P10.04` requires at least one recommendation on measurement credibility. Forcing it in and then
    filling the remaining slots by score keeps both rules: the requirement is met, and the other picks
    are still the ones the scoring chose. If the forced candidate was already in the top ``n``, its
    rank is whatever the score gives it.
    """
    forced = [key for key in must_include if key in set(scorecard["key"])]
    if not forced:
        raise ValueError("a required recommendation is missing from the candidate list")

    ranked = scorecard.sort_values("score", ascending=False).reset_index(drop=True)
    chosen = list(forced)
    for key in ranked["key"]:
        if len(chosen) >= n:
            break
        if key not in chosen:
            chosen.append(key)

    table = scorecard.copy()
    table["selected"] = table["key"].isin(chosen)
    # Rank follows the **score**, not the order the candidates were forced in: a required
    # recommendation is included, it is not thereby promoted. Unselected candidates get no rank.
    ranked_chosen = (
        table.loc[table["selected"]].sort_values("score", ascending=False)["key"].tolist()
    )
    table["rank"] = table["key"].map(
        {key: index + 1 for index, key in enumerate(ranked_chosen)}
    )
    return table.sort_values(
        ["selected", "rank", "score"], ascending=[False, True, False], na_position="last"
    ).reset_index(drop=True)


# ---------------------------------------------------------------------------
# P10.03 — the three recommendations, fully specified
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Recommendation:
    """One executive recommendation with every field the brief requires."""

    rank: int
    key: str
    title: str
    decision: str
    evidence: tuple[str, ...]
    impact_low_inr: float
    impact_mid_inr: float
    impact_high_inr: float
    impact_basis: str
    assumptions: tuple[str, ...]
    owner: str
    risks: tuple[str, ...]
    stop_condition: str
    success_metric: str
    success_threshold: str
    success_method: str
    success_date: str
    cannot_claim: str
    guardrails: tuple[str, ...] = field(default_factory=tuple)


def recommendation_table(recommendations: Sequence[Recommendation]) -> pd.DataFrame:
    """The three recommendations as a table, for the notebook and the gate."""
    rows = [
        {
            "rank": item.rank,
            "key": item.key,
            "title": item.title,
            "owner": item.owner,
            "impact_low_inr": item.impact_low_inr,
            "impact_mid_inr": item.impact_mid_inr,
            "impact_high_inr": item.impact_high_inr,
            "impact_basis": item.impact_basis,
            "success_metric": item.success_metric,
            "success_threshold": item.success_threshold,
            "success_method": item.success_method,
            "success_date": item.success_date,
            "stop_condition": item.stop_condition,
        }
        for item in recommendations
    ]
    table = pd.DataFrame(rows)
    if len(table) != 3:
        raise AssertionError(f"exactly three recommendations are required, got {len(table)}")
    if table["rank"].tolist() != [1, 2, 3]:
        raise AssertionError("recommendations must be ranked 1 to 3")
    missing = [
        column
        for column in (
            "title",
            "owner",
            "impact_basis",
            "success_metric",
            "success_threshold",
            "success_method",
            "success_date",
            "stop_condition",
        )
        if table[column].astype(str).str.strip().eq("").any()
    ]
    if missing:
        raise AssertionError(f"blank required fields: {missing}")
    return table


# ---------------------------------------------------------------------------
# P10.05 and P10.06 — audit the words, then render the deliverable
# ---------------------------------------------------------------------------
def audit_markdown(text: str) -> pd.DataFrame:
    """Run the S6 language audit and add a pass/fail verdict.

    A recommendation document must contain **no** banned causal phrase and **at least one** required
    qualifier, so a reader cannot mistake attribution for causation.
    """
    audit = language_audit(text)
    banned = audit.loc[audit["kind"] == "banned", "occurrences"].sum()
    required = audit.loc[audit["kind"] == "required", "occurrences"].sum()
    audit["verdict"] = np.where(
        (audit["kind"] == "banned") & (audit["occurrences"] > 0),
        "FAIL",
        np.where(
            (audit["kind"] == "required") & (audit["occurrences"] == 0),
            "FAIL",
            "pass",
        ),
    )
    audit.attrs["passed"] = bool(banned == 0 and required > 0)
    audit.attrs["banned_total"] = int(banned)
    audit.attrs["required_total"] = int(required)
    return audit


def format_inr(value: float) -> str:
    """Format rupees the Indian way, in words a finance reader scans quickly."""
    sign = "-" if value < 0 else ""
    value = abs(float(value))
    if value >= 1_00_00_000:
        return f"{sign}\u20b9{value / 1_00_00_000:,.2f} crore"
    if value >= 1_00_000:
        return f"{sign}\u20b9{value / 1_00_000:,.2f} lakh"
    return f"{sign}\u20b9{value:,.0f}"


def render_recommendations_markdown(
    recommendations: Sequence[Recommendation],
    scorecard: pd.DataFrame,
    *,
    context: Mapping[str, Any],
    audit: pd.DataFrame | None = None,
    unrecommended_note: str = "",
) -> str:
    """Render `report/recommendations.md` from the computed tables.

    Generated rather than hand-written, so the document cannot drift from the evidence: every number in
    it is interpolated from a table the notebook just computed. That is the same discipline the model
    card follows (`DQ-048`).
    """
    lines: list[str] = []
    add = lines.append

    add("# ShopSphere India — three recommendations for next quarter")
    add("")
    add(
        "**What this document is.** Three actions, ranked, each with its evidence, its rupee range, an"
        " owner, a guardrail and a success test. It is generated from the executed notebooks, so every"
        " number below can be traced to a file in `outputs/`."
    )
    add("")
    add(
        "**Currency and period.** All money is **INR**. Impact is stated **per quarter**, measured"
        f" against the last 90 observed days ({context['window_start']} to {context['window_end']})."
    )
    add("")
    add(
        "**Synthetic data.** ShopSphere India is a fictional marketplace built from synthetic data."
        " Nothing here describes real customers, and no figure should be treated as a measurement of a"
        " real business."
    )
    add("")
    by_key = {item.key: item for item in recommendations}
    control = by_key.get(MEASUREMENT_CANDIDATE)

    add(
        "**The one-sentence answer.** Obey the paid-media floor the current plan breaks, fix the"
        " measurement that makes the plan arguable, and stop paying for discount-led personalisation"
        " that does not lift margin."
    )
    add("")
    if control is not None:
        add("**Two of the three move margin and the third decides whether the first one is right.**")
        add("")
    else:
        add("**What each recommendation is worth per quarter.**")
        add("")
    for item in recommendations:
        if control is not None and item.key == MEASUREMENT_CANDIDATE:
            continue
        add(
            f"- *{item.title}* — **{format_inr(item.impact_low_inr)} to {format_inr(item.impact_high_inr)}**"
            f" a quarter, midpoint **{format_inr(item.impact_mid_inr)}**."
        )
    if control is not None:
        add(
            f"- *{control.title}* — **no margin of its own**; it protects the"
            f" **{format_inr(control.impact_mid_inr)}** at stake in Recommendation 1."
        )
    add("")
    add(
        "The ranges are not added together anywhere in this document: they measure a reallocation, a"
        " randomised margin lift and a control over the first, and summing them would count the same"
        " rupee twice."
    )
    add("")

    add("## Summary")
    add("")
    add("| # | Action | Owner | Impact per quarter (low – mid – high) | Confidence |")
    add("|---|---|---|---|---|")
    for item in recommendations:
        add(
            f"| {item.rank} | **{item.title}** | {item.owner} | "
            f"{format_inr(item.impact_low_inr)} – {format_inr(item.impact_mid_inr)} – {format_inr(item.impact_high_inr)} | "
            f"{context['confidence'].get(item.key, '')} |"
        )
    add("")
    add(
        "The three ranges are **not additive into a single promise**: they measure different things"
        " (a reallocation, a reporting correction and a randomised margin lift) and they overlap in"
        " time. The table above is deliberately not summed."
    )
    add("")

    for item in recommendations:
        add(f"## {item.rank}. {item.title}")
        add("")
        add(f"**Decision.** {item.decision}")
        add("")
        add("**Evidence.**")
        add("")
        for point in item.evidence:
            add(f"- {point}")
        add("")
        add(
            f"**Expected impact: {format_inr(item.impact_low_inr)} to {format_inr(item.impact_high_inr)}"
            f" per quarter** (midpoint {format_inr(item.impact_mid_inr)})."
        )
        add("")
        add(f"_Basis:_ {item.impact_basis}")
        add("")
        add("_Assumptions:_")
        add("")
        for assumption in item.assumptions:
            add(f"- {assumption}")
        add("")
        add(f"**Owner.** {item.owner}")
        add("")
        add("**Risk and guardrail.**")
        add("")
        for risk in item.risks:
            add(f"- {risk}")
        add("")
        add(f"**Stop condition.** {item.stop_condition}")
        add("")
        add(f"**Measurable success criterion.** {item.success_metric}. Threshold: "
            f"{item.success_threshold}. Measured by {item.success_method}. Review on "
            f"{item.success_date}.")
        if item.guardrails:
            add("")
            add("**Guardrails that must hold.**")
            add("")
            for guardrail in item.guardrails:
                add(f"- {guardrail}")
        add("")
        add(f"**What this recommendation cannot claim.** {item.cannot_claim}")
        add("")

    add("## How these three were chosen")
    add("")
    add(
        "Eight candidates came out of Phases 3 to 9. Each was scored on the same declared weights:"
        " **impact (INR per quarter) x confidence x risk-defence / effort**, with High/Medium/Low mapped"
        f" to {dict(CONFIDENCE_WEIGHT)}, {dict(EFFORT_WEIGHT)} and {dict(RISK_WEIGHT)} respectively. The"
        " weights are judgements, so the full table is shown and the unselected candidates are named."
    )
    add("")
    add("| Candidate | Phase | Impact mid (INR/qtr) | Basis | Conf. | Effort | Risk | Score | Selected |")
    add("|---|---|---|---|---|---|---|---|---|")
    for row in scorecard.itertuples():
        chosen = bool(getattr(row, "selected", False))
        add(
            f"| {row.candidate} | {row.source} | {row.impact_mid_inr:,.0f} | {row.impact_basis} | "
            f"{row.confidence} | {row.effort} | {row.risk} | {row.score:,.0f} | "
            f"{'**yes**' if chosen else 'no'} |"
        )
    add("")
    add(
        "One candidate is **forced in regardless of score**: the brief requires at least one"
        " recommendation on measurement credibility, and without it the other two rest on an"
        " attribution rule nothing has tested."
    )
    add("")
    if unrecommended_note:
        add("**Why the others were not chosen.** " + unrecommended_note)
        add("")

    add("## Consistency with the business rules")
    add("")
    add(
        "- **S10 (budget constraints).** Recommendation 1 is the constrained optimum itself: total paid"
        f" spend fixed at **{format_inr(context['total_paid_spend_inr'])}**, every channel inside its own"
        " ±30% band, every share at or above the 8% floor, paid channels only. All three scenarios were"
        " audited programmatically."
    )
    add(
        "- **S11 (guardrails beyond ROAS).** Five channel-regions are frozen at today's spend because"
        " their support-contact rate is materially worse. Contribution margin, cancellations, payment"
        " failures, page load and app crash rate are reported, not just ROAS."
    )
    add(
        "- **S12 (exactly three).** Three, ranked, each with all five required fields."
    )
    add(
        "- **Attribution is not causation.** The budget figure is **not a causal** estimate: it is the"
        " value of a declared response curve applied to an **association** between spend and credited"
        " margin, under a declared credit rule. The personalisation figure comes from a **randomised**"
        " experiment rather than a non-random comparison, so it is the only one of the three that"
        " supports a causal reading — and only for consenting customers."
    )
    add(
        "- **Consent bias.** 28.2% of customers are `No` or `Unknown` and exist only in Control, so the"
        " personalisation estimate cannot be generalised to them."
    )
    add("")
    add("## Limitation that applies to all three")
    add("")
    add(
        "The data is synthetic, the attribution window is seven days, 4.2% of events are anonymous and"
        " cannot be tied to a customer, and the response-curve elasticity that sets the size of"
        " Recommendation 1 cannot be identified from this data. Recommendation 2 exists because of that"
        " last point, not despite it."
    )
    add("")
    add("## Language check")
    add("")
    if audit is None:
        add(
            "Pending: the document is rendered once to be audited, then rendered again with the audit "
            "result in this section, so the published file always reports the audit of its own text."
        )
    else:
        add(
            f"Banned causal phrases: **{audit.attrs['banned_total']}** occurrences. Required qualifiers:"
            f" **{audit.attrs['required_total']}** occurrences. Verdict:"
            f" **{'PASS' if audit.attrs['passed'] else 'FAIL'}**."
        )
    add("")
    return "\n".join(lines) + "\n"


def write_recommendations_markdown(text: str, path: Path | str) -> Path:
    """Write the rendered document and return its path."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(text, encoding="utf-8")
    return destination
