"""Gate 3 — metrics, funnel, cohorts and insights (PLAN.md P3.10).

Gate 3 requires: funnels by every required cut, a cohort view, passing metric tests,
and written insights. These tests assert the invariants behind those claims — that a
funnel accounts for the whole population, that non-monotonicity is *explained* rather
than hidden, and that every reported number is in the ledger.
"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import pytest

from shopsphere import metrics
from shopsphere.funnel import FUNNEL_STAGES, JOURNEY_CUTS

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "outputs" / "tables"
LEDGER = ROOT / "outputs" / "logs" / "numbers_ledger.csv"
INSIGHTS = TABLES / "phase3_insights.md"

PHASE3_TABLES = [
    "phase3_funnel_overall.csv",
    "phase3_funnel_by_cut.csv",
    "phase3_non_monotonic.csv",
    "phase3_session_funnel.csv",
    "phase3_channel_operating.csv",
    "phase3_behaviour_by_cut.csv",
    "phase3_festival.csv",
    "phase3_cohort_retention.csv",
    "phase3_churn_by_acquisition.csv",
    "phase3_never_purchasers.csv",
]


# ---------------------------------------------------------------------------
# Artefacts
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name", PHASE3_TABLES)
def test_phase3_table_exists(name: str) -> None:
    path = TABLES / name
    assert path.exists(), f"run the Phase 3 notebook: {path}"
    assert len(pd.read_csv(path)) > 0


def test_insights_written_with_six_to_ten_findings() -> None:
    assert INSIGHTS.exists()
    text = INSIGHTS.read_text(encoding="utf-8")
    findings = text.count("\n## ")
    assert 6 <= findings <= 10, f"expected 6-10 insights, found {findings}"
    # each insight must carry a number and a business implication
    assert text.count("**Finding.**") == findings
    assert text.count("**Number.**") == findings
    assert text.count("**So-what.**") == findings


# ---------------------------------------------------------------------------
# Numbers ledger
# ---------------------------------------------------------------------------
def test_ledger_has_phase3_numbers_and_valid_schema() -> None:
    ledger = pd.read_csv(LEDGER)

    assert list(ledger.columns) == [
        "number_id", "value", "unit", "description", "source_file", "phase", "date",
    ]
    assert ledger["number_id"].is_unique
    assert ledger["description"].notna().all()
    assert ledger["source_file"].notna().all()
    assert int((ledger["phase"] == 3).sum()) >= 20


def test_every_ledger_number_points_at_a_real_file() -> None:
    ledger = pd.read_csv(LEDGER)
    phase3 = ledger[ledger["phase"] == 3]

    missing = [
        source
        for source in phase3["source_file"].unique()
        if not (ROOT / source).exists()
    ]
    assert not missing, f"ledger references missing files: {missing}"


# ---------------------------------------------------------------------------
# Funnel completeness by cut
# ---------------------------------------------------------------------------
def test_every_required_cut_has_a_full_funnel() -> None:
    by_cut = pd.read_csv(TABLES / "phase3_funnel_by_cut.csv")

    assert set(by_cut["cut"].unique()) == set(JOURNEY_CUTS)
    for cut, group in by_cut.groupby("cut"):
        stages = group["stage"].unique().tolist()
        assert stages == list(FUNNEL_STAGES), f"{cut} missing stages"


def test_journeys_sum_to_population_for_every_cut() -> None:
    by_cut = pd.read_csv(TABLES / "phase3_funnel_by_cut.csv")

    for cut, group in by_cut.groupby("cut"):
        per_value = group.groupby("cut_value")["journeys"].first()
        assert int(per_value.sum()) == 120_000, f"{cut} totals {per_value.sum()}"


def test_funnel_is_monotone_or_explicitly_explained() -> None:
    """A stage that does not nest must report how many journeys skipped it."""
    overall = pd.read_csv(TABLES / "phase3_funnel_overall.csv").set_index("stage")

    for stage, row in overall.iterrows():
        if bool(row["nested_in_previous"]):
            assert row["reached_without_previous"] == 0, stage
        else:
            assert row["reached_without_previous"] > 0, f"{stage} flagged non-nested but no skips"
            # a non-nested step conversion is meaningless and must not be reported
            assert math.isnan(row["pct_of_previous_stage"]), stage


def test_purchase_reach_equals_the_conversion_rate() -> None:
    by_cut = pd.read_csv(TABLES / "phase3_funnel_by_cut.csv")
    behaviour = pd.read_csv(TABLES / "phase3_behaviour_by_cut.csv")

    reach = (
        by_cut[(by_cut["cut"] == "first_touch_channel") & (by_cut["stage"] == "purchase")]
        .set_index("cut_value")["pct_of_cut"]
        / 100
    )
    conversion = (
        behaviour[behaviour["cut"] == "first_touch_channel"]
        .set_index("cut_value")["conversion_rate"]
    )
    assert (reach - conversion).abs().max() < 1e-9


def test_session_funnel_is_monotone() -> None:
    funnel = pd.read_csv(TABLES / "phase3_session_funnel.csv")
    reached = funnel["sessions_reached"].tolist()

    assert reached == sorted(reached, reverse=True)
    assert reached[-1] == 20_343


# ---------------------------------------------------------------------------
# Money definitions (P3.02, DQ-021)
# ---------------------------------------------------------------------------
def test_money_definitions_are_ordered_correctly() -> None:
    never = pd.read_csv(TABLES / "phase3_never_purchasers.csv").set_index("metric")["value"]
    gross = float(never.loc["lifetime_gmv_mean_all_inr"])
    purchasers = float(never.loc["lifetime_gmv_mean_purchasers_inr"])

    ledger = pd.read_csv(LEDGER).set_index("description")
    gross_revenue = float(ledger.loc["Gross revenue across all orders (order_value_inr, discount not netted)", "value"])
    net = float(ledger.loc["Net order value across all orders (gross less discount)", "value"])
    margin = float(ledger.loc["Contribution margin across all orders", "value"])

    assert gross_revenue > net > margin > 0
    # excluding never-purchasers must raise the average
    assert purchasers > gross


def test_contribution_roas_is_below_roas() -> None:
    ledger = pd.read_csv(LEDGER).set_index("description")
    roas = float(ledger.loc["Blended ROAS on gross revenue", "value"])
    contribution = float(ledger.loc["Blended contribution ROAS", "value"])

    assert roas > contribution > 0


# ---------------------------------------------------------------------------
# Cohorts (P3.07)
# ---------------------------------------------------------------------------
def test_cohort_view_is_complete_and_honest() -> None:
    cohorts = pd.read_csv(TABLES / "phase3_cohort_retention.csv")

    assert cohorts["cohort_month"].nunique() >= 12
    month_zero = cohorts[(cohorts["month_index"] == 0) & cohorts["observable"]]
    assert (month_zero["retention_rate"] == 1.0).all()

    hidden = cohorts[~cohorts["observable"]]
    assert len(hidden) > 0
    assert hidden["retention_rate"].isna().all(), "unobservable months must be NaN, not zero"


def test_churn_by_acquisition_has_cis() -> None:
    churn = pd.read_csv(TABLES / "phase3_churn_by_acquisition.csv")

    assert len(churn) == 7
    assert churn["churn_rate_ci_low"].lt(churn["churn_rate"]).all()
    assert churn["churn_rate_ci_high"].gt(churn["churn_rate"]).all()


# ---------------------------------------------------------------------------
# P3.08 — never-purchasers
# ---------------------------------------------------------------------------
def test_never_purchasers_are_counted_and_excluded_from_value_averages() -> None:
    never = pd.read_csv(TABLES / "phase3_never_purchasers.csv").set_index("metric")["value"]

    assert int(never.loc["customers"]) == 75_000
    assert int(never.loc["never_purchasers"]) == 4_478
    assert int(never.loc["raw_snapshot_never_purchasers"]) == 4_485
    assert float(never.loc["never_purchaser_share_pct"]) == pytest.approx(5.9707, abs=1e-3)
    assert float(never.loc["lifetime_gmv_mean_purchasers_inr"]) > float(
        never.loc["lifetime_gmv_mean_all_inr"]
    )


# ---------------------------------------------------------------------------
# Metric primitives (P3.01) — the gate re-checks the two core rules
# ---------------------------------------------------------------------------
def test_zero_denominator_is_nan_not_zero_or_inf() -> None:
    assert math.isnan(metrics.roas(1000, 0))
    assert math.isnan(metrics.session_cvr(10, 0))
    assert math.isnan(metrics.contribution_roas(10, 0))
    assert not math.isinf(metrics.roas(1000, 0))


def test_group_metrics_are_ratio_of_sums() -> None:
    numerator = pd.Series([1.0, 1.0])
    denominator = pd.Series([2.0, 100.0])

    assert metrics.safe_divide(numerator.sum(), denominator.sum()) == pytest.approx(2 / 102)
    assert metrics.safe_divide(numerator.sum(), denominator.sum()) != pytest.approx(
        (numerator / denominator).mean()
    )
