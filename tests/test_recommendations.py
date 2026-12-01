"""Unit tests for the Phase 10 recommendation machinery (PLAN.md P10.01 to P10.06).

The tests defend four things that would quietly break the deliverable:

* **C12 / S12 arithmetic** — exactly three recommendations, ranked, every required field present.
* **P10.04 discipline** — a measurement-credibility recommendation is present, and its presence is
  enforced by the selection rule rather than by memory.
* **Traceability** — every impact figure is derived from a phase artefact, so a change to an earlier
  phase moves the recommendation instead of leaving a stale number in the report.
* **S6 language** — the rendered document contains no banned causal phrase and at least one required
  qualifier, checked on the actual text that gets written.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from shopsphere.recommendations import (
    CONFIDENCE_WEIGHT,
    EFFORT_WEIGHT,
    MEASUREMENT_CANDIDATE,
    RISK_WEIGHT,
    Recommendation,
    audit_markdown,
    budget_impact,
    candidate_scorecard,
    checkout_impact,
    consenting_customers_per_quarter,
    format_inr,
    measurement_gap,
    personalisation_impact,
    recommendation_table,
    render_recommendations_markdown,
    score,
    select_recommendations,
    write_recommendations_markdown,
)

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "outputs" / "tables"


def read(name: str) -> pd.DataFrame:
    return pd.read_csv(TABLES / name)


# ---------------------------------------------------------------------------
# Scoring and selection
# ---------------------------------------------------------------------------
def test_score_is_monotone_in_every_input() -> None:
    base = score(100_000.0, "High", "Low", "Low")
    assert score(200_000.0, "High", "Low", "Low") > base
    assert score(100_000.0, "Medium", "Low", "Low") < base
    assert score(100_000.0, "High", "High", "Low") < base
    assert score(100_000.0, "High", "Low", "High") < base


def test_score_uses_the_declared_weights() -> None:
    expected = 1_000.0 * CONFIDENCE_WEIGHT["Medium"] * RISK_WEIGHT["Medium"] / EFFORT_WEIGHT["High"]
    assert score(1_000.0, "Medium", "High", "Medium") == pytest.approx(expected)


def test_unknown_qualitative_levels_are_rejected() -> None:
    candidates = [
        {
            "key": "x", "candidate": "x", "source": "P1",
            "impact_low_inr": 1.0, "impact_mid_inr": 1.0, "impact_high_inr": 1.0,
            "impact_basis": "test", "confidence": "Certain", "effort": "Low", "risk": "Low",
        }
    ]
    with pytest.raises(ValueError, match="unknown confidence"):
        candidate_scorecard(candidates)


def test_scorecard_rejects_duplicate_keys() -> None:
    row = {
        "key": "dup", "candidate": "x", "source": "P1",
        "impact_low_inr": 1.0, "impact_mid_inr": 1.0, "impact_high_inr": 1.0,
        "impact_basis": "test", "confidence": "High", "effort": "Low", "risk": "Low",
    }
    with pytest.raises(AssertionError, match="unique"):
        candidate_scorecard([row, dict(row)])


def _toy_scorecard() -> pd.DataFrame:
    rows = [
        ("big", 100_000.0, "High", "Low", "Low"),
        ("measurement", 60_000.0, "High", "Medium", "Low"),
        ("medium", 90_000.0, "Low", "Low", "Low"),
        ("small", 1_000.0, "Low", "High", "High"),
    ]
    return candidate_scorecard(
        [
            {
                "key": key, "candidate": key, "source": "P1",
                "impact_low_inr": impact, "impact_mid_inr": impact, "impact_high_inr": impact,
                "impact_basis": "test", "confidence": confidence, "effort": effort, "risk": risk,
            }
            for key, impact, confidence, effort, risk in rows
        ]
    )


def test_selection_takes_three_and_forces_measurement() -> None:
    selected = select_recommendations(_toy_scorecard(), n=3)
    chosen = selected.loc[selected["selected"], "key"].tolist()
    assert len(chosen) == 3
    assert MEASUREMENT_CANDIDATE in chosen


def test_forced_candidate_is_not_promoted_above_its_score() -> None:
    """Inclusion is not promotion: rank must follow the score, not the order it was forced in."""
    selected = select_recommendations(_toy_scorecard(), n=3)
    ranks = (
        selected.loc[selected["selected"], ["key", "rank", "score"]]
        .sort_values("rank")
    )
    assert ranks["score"].is_monotonic_decreasing
    assert ranks["key"].iloc[0] == "big"


def test_rank_is_absent_for_unselected_candidates() -> None:
    selected = select_recommendations(_toy_scorecard(), n=3)
    assert selected.loc[~selected["selected"], "rank"].isna().all()
    assert sorted(selected.loc[selected["selected"], "rank"].tolist()) == [1, 2, 3]


def test_measurement_is_required_even_when_it_scores_last() -> None:
    weakly_scoring = candidate_scorecard(
        [
            {"key": k, "candidate": k, "source": "P1", "impact_low_inr": v, "impact_mid_inr": v,
             "impact_high_inr": v, "impact_basis": "test", "confidence": "High", "effort": "Low",
             "risk": "Low"}
            for k, v in (("a", 100_000.0), ("b", 90_000.0), ("c", 80_000.0), ("measurement", 0.1))
        ]
    )
    chosen = select_recommendations(weakly_scoring, n=3)
    assert MEASUREMENT_CANDIDATE in chosen.loc[chosen["selected"], "key"].tolist()
    assert chosen.loc[chosen["key"] == MEASUREMENT_CANDIDATE, "rank"].iloc[0] == 3


def test_selection_requires_the_measurement_candidate_to_exist() -> None:
    table = candidate_scorecard(
        [
            {"key": k, "candidate": k, "source": "P1", "impact_low_inr": 1.0, "impact_mid_inr": 1.0,
             "impact_high_inr": 1.0, "impact_basis": "test", "confidence": "High", "effort": "Low",
             "risk": "Low"}
            for k in ("a", "b", "c")
        ]
    )
    with pytest.raises(ValueError, match="required recommendation is missing"):
        select_recommendations(table, n=3)


# ---------------------------------------------------------------------------
# Impact derivation — each number must come from an artefact
# ---------------------------------------------------------------------------
def test_budget_impact_reads_the_phase9_tables() -> None:
    impact = budget_impact(read("phase9_monte_carlo.csv"), read("phase9_staged_frontier.csv"))
    comparison = read("phase9_scenario_comparison.csv").set_index("scenario").loc["Baseline"]
    assert impact["low_inr"] < impact["mid_inr"] < impact["high_inr"]
    assert impact["mid_inr"] == pytest.approx(
        read("phase9_staged_frontier.csv")
        .loc[lambda frame: np.isclose(frame["fraction_of_shift"], 1.0), "uplift_mean_inr"]
        .iloc[0]
    )
    assert impact["share_of_draws_positive"] > 0.5
    # The compliance share must be a fraction and must dominate, which is the finding, not a bug.
    assert 0.5 < impact["compliance_share"] < 1.0
    assert comparison["uplift_inr"] > impact["low_inr"]


def test_personalisation_impact_scales_per_1000_to_per_quarter() -> None:
    secondary = read("phase5_secondary_outcomes.csv")
    per_quarter = 5_000.0
    impact = personalisation_impact(secondary, consenting_per_quarter=per_quarter)
    content = impact["Personalised Content"]
    assert content["margin_low_inr"] == pytest.approx(
        content["margin_ci_low_per_1000_inr"] * per_quarter / 1_000.0
    )
    assert content["margin_mid_inr"] == pytest.approx(
        content["margin_per_1000_inr"] * per_quarter / 1_000.0
    )
    assert content["margin_clears_zero"]
    offer = impact["Personalised Offer"]
    assert not offer["margin_clears_zero"]
    assert offer["discount_per_1000_inr"] > 0


def test_consenting_per_quarter_is_bounded_by_the_customer_base() -> None:
    customer_dim = pd.read_parquet(ROOT / "data" / "cleaned" / "customer_dim.parquet")
    journey = pd.read_parquet(ROOT / "data" / "cleaned" / "journey.parquet")
    per_quarter = consenting_customers_per_quarter(customer_dim, journey)
    assert 0 < per_quarter < len(customer_dim)
    quarters = journey["first_event_date"].dt.to_period("Q").nunique()
    consenting = int((customer_dim["personalisation_consent"] == "Yes").sum())
    assert per_quarter == pytest.approx(consenting / quarters)


def test_measurement_gap_separates_reporting_from_margin() -> None:
    gap = measurement_gap(read("phase4_gap_drivers.csv"), read("phase4_waterfall.csv"))
    assert gap["platform_claimed_conversions"] > gap["journey_paid_orders"]
    assert gap["revenue_over_claim_inr"] > 0
    assert gap["revenue_over_claim_per_quarter_inr"] == pytest.approx(
        gap["revenue_over_claim_inr"] / 8
    )
    assert 0 < gap["conversion_over_claim_share"] < 1


def test_checkout_impact_spans_the_declared_recovery_rates() -> None:
    impact = checkout_impact(read("phase3_funnel_overall.csv"), margin_per_order_inr=500.0)
    assert impact["lost_journeys"] == pytest.approx(
        impact["checkout_start_journeys"] - impact["purchase_journeys"]
    )
    assert impact["recoverable_low_inr"] < impact["recoverable_mid_inr"] < impact["recoverable_high_inr"]
    assert impact["recoverable_mid_inr"] == pytest.approx(
        impact["lost_per_quarter"] * 0.02 * 500.0
    )


# ---------------------------------------------------------------------------
# The recommendation objects
# ---------------------------------------------------------------------------
def _recommendation(rank: int, key: str) -> Recommendation:
    return Recommendation(
        rank=rank,
        key=key,
        title=f"Title {rank}",
        decision="Do the thing.",
        evidence=("A source, with a number.",),
        impact_low_inr=1.0,
        impact_mid_inr=2.0,
        impact_high_inr=3.0,
        impact_basis="basis",
        assumptions=("an assumption",),
        owner="Head of Something",
        risks=("a risk",),
        stop_condition="stop when bad",
        success_metric="metric",
        success_threshold="threshold",
        success_method="method",
        success_date="2027-04-15",
        cannot_claim="not a causal claim",
        guardrails=("a guardrail",),
    )


def test_recommendation_table_enforces_exactly_three_ranked() -> None:
    table = recommendation_table([_recommendation(i, k) for i, k in enumerate(("a", "b", "c"), start=1)])
    assert len(table) == 3
    assert table["rank"].tolist() == [1, 2, 3]
    with pytest.raises(AssertionError, match="exactly three"):
        recommendation_table([_recommendation(1, "a")])
    with pytest.raises(AssertionError, match="ranked 1 to 3"):
        recommendation_table([_recommendation(1, "a"), _recommendation(3, "b"), _recommendation(2, "c")])


def test_recommendation_table_rejects_a_blank_required_field() -> None:
    broken = _recommendation(1, "a")
    object.__setattr__(broken, "owner", "   ")
    with pytest.raises(AssertionError, match="blank required fields"):
        recommendation_table([broken, _recommendation(2, "b"), _recommendation(3, "c")])


# ---------------------------------------------------------------------------
# Language audit and rendering
# ---------------------------------------------------------------------------
def test_audit_flags_a_banned_phrase() -> None:
    audit = audit_markdown("The offer caused the lift, and this is not a causal claim.")
    assert audit.attrs["banned_total"] >= 1
    assert audit.attrs["passed"] is False


def test_audit_requires_a_qualifier_even_with_no_banned_phrase() -> None:
    audit = audit_markdown("The spend rose and the margin rose.")
    assert audit.attrs["banned_total"] == 0
    assert audit.attrs["passed"] is False


def test_audit_passes_on_qualified_language() -> None:
    audit = audit_markdown(
        "This is an association, not a causal estimate, and the design was randomised rather than "
        "a non-random comparison."
    )
    assert audit.attrs["passed"] is True
    assert audit.attrs["required_total"] >= 1


def test_render_omits_the_verdict_until_it_is_audited(tmp_path: Path) -> None:
    text = render_recommendations_markdown(
        [_recommendation(i, k) for i, k in enumerate(("a", "b", "c"), start=1)],
        _toy_scorecard(),
        context={
            "window_start": "2026-04-02",
            "window_end": "2026-06-30",
            "total_paid_spend_inr": 1.0,
            "confidence": {},
        },
        audit=None,
    )
    assert "Pending" in text
    assert "## Language check" in text


def test_render_never_sums_the_three_ranges() -> None:
    """Adding the three impacts would count the same rupee twice; the document must say so."""
    text = render_recommendations_markdown(
        [_recommendation(i, k) for i, k in enumerate(("a", "b", "c"), start=1)],
        _toy_scorecard(),
        context={
            "window_start": "2026-04-02",
            "window_end": "2026-06-30",
            "total_paid_spend_inr": 1.0,
            "confidence": {},
        },
    )
    assert "not added together" in text
    assert "count the same rupee twice" in text


def test_write_round_trips_exactly(tmp_path: Path) -> None:
    text = "# title\n\nbody\n"
    path = write_recommendations_markdown(text, tmp_path / "nested" / "recommendations.md")
    assert path.read_text(encoding="utf-8") == text


def test_format_inr_uses_indian_units() -> None:
    assert format_inr(73_543.24) == "\u20b973,543"
    assert format_inr(20_55_710.0) == "\u20b920.56 lakh"
    assert format_inr(2_16_13_950.31) == "\u20b92.16 crore"
    assert format_inr(-647.58) == "-\u20b9648"
