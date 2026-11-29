"""Gate 4 — attribution and source reconciliation (PLAN.md P4.11).

Gate 4 requires: three methods compared, three reconciliation levels done with the gaps
quantified and explained, and these tests passing.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from shopsphere.attribution import (
    CREDIT_METHODS,
    PAID_CHANNELS,
    REQUIRED_METHODS,
    assign_credits,
    platform_channel_summary,
    reconciliation_waterfall,
    revenue_roas_comparison,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"
TABLES = ROOT / "outputs" / "tables"
ORDERS = 20_343
GROSS = 97_458_099.72
PAID_ORDERS = 12_209

PHASE4_TABLES = [
    "phase4_provided_vs_recomputed.csv",
    "phase4_credit_by_channel.csv",
    "phase4_method_comparison.csv",
    "phase4_weight_examples.csv",
    "phase4_sensitivity_impressions.csv",
    "phase4_reconciliation_level1.csv",
    "phase4_reconciliation_by_channel.csv",
    "phase4_platform_by_channel.csv",
    "phase4_waterfall.csv",
    "phase4_platform_by_month.csv",
    "phase4_revenue_roas.csv",
    "phase4_gap_drivers.csv",
    "phase4_method_decision.csv",
]


@pytest.fixture(scope="module")
def data():
    return {
        "orders": pd.read_parquet(CLEAN / "order.parquet"),
        "campaign_day": pd.read_parquet(CLEAN / "campaign_day.parquet"),
        "channel_region": pd.read_parquet(CLEAN / "channel_region_daily.parquet"),
        "touchpoint": pd.read_parquet(CLEAN / "touchpoint.parquet"),
    }


# ---------------------------------------------------------------------------
# Artefacts
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name", PHASE4_TABLES)
def test_phase4_table_exists(name: str) -> None:
    path = TABLES / name
    assert path.exists(), f"run the Phase 4 notebook: {path}"
    assert len(pd.read_csv(path)) > 0


# ---------------------------------------------------------------------------
# Credit conservation (P4.04) — the core S1 check
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("method", CREDIT_METHODS)
def test_credit_sums_to_orders_for_every_method(data, method: str) -> None:
    credits = assign_credits(data["touchpoint"], data["orders"], method)

    assert credits["credited_orders"].sum() == pytest.approx(ORDERS, abs=1e-6)
    assert credits["credited_gross_inr"].sum() == pytest.approx(GROSS, abs=0.01)


def test_comparison_table_covers_three_methods() -> None:
    comparison = pd.read_csv(TABLES / "phase4_method_comparison.csv")

    assert len(comparison) == 7
    for method in REQUIRED_METHODS:
        assert f"{method}_orders" in comparison.columns
        assert comparison[f"{method}_orders"].sum() == pytest.approx(ORDERS, abs=1e-6)


def test_no_channel_changes_rank_between_methods() -> None:
    comparison = pd.read_csv(TABLES / "phase4_method_comparison.csv")

    assert (comparison["linear_rank_change"] == 0).all()
    assert (comparison["position_based_rank_change"] == 0).all()


# ---------------------------------------------------------------------------
# Level 1 — journeys vs channel-region (P4.06)
# ---------------------------------------------------------------------------
def test_level1_traces_to_the_order_count() -> None:
    level1 = pd.read_csv(TABLES / "phase4_reconciliation_level1.csv")
    utc = level1[level1["assignment"].str.contains("UTC")].iloc[0]

    assert int(utc["journey_orders"]) == ORDERS
    assert int(utc["platform_orders"]) == ORDERS
    assert int(utc["abs_difference"]) == 0
    assert int(utc["exact_cells"]) == int(utc["cells"]) == 30_660


def test_level1_header_shows_the_date_basis_cost() -> None:
    level1 = pd.read_csv(TABLES / "phase4_reconciliation_level1.csv")
    ist = level1[level1["assignment"].str.contains("IST")].iloc[0]

    assert int(ist["abs_difference"]) == 7_802


# ---------------------------------------------------------------------------
# Level 2 — platform waterfall (P4.07)
# ---------------------------------------------------------------------------
def test_waterfall_starts_at_platform_claims_and_ends_at_paid_orders(data) -> None:
    waterfall = reconciliation_waterfall(data["orders"], data["campaign_day"])

    assert float(waterfall.iloc[0]["running_total"]) == 29_412
    assert float(waterfall.iloc[-1]["running_total"]) == PAID_ORDERS
    # the deduction is a single labelled residual, not an invented split
    assert "residual" in waterfall.iloc[1]["source"]
    assert len(waterfall) == 3


def test_view_through_is_reported_but_not_nested_for_display(data) -> None:
    platform = platform_channel_summary(data["orders"], data["campaign_day"]).set_index("channel")

    assert bool(platform.loc["Display", "view_through_nested"]) is False
    assert platform.loc["Display", "view_through_conversions"] > platform.loc[
        "Display", "attributed_conversions_7d"
    ]
    # nested channels still allow the subtraction
    assert bool(platform.loc["Paid Search", "view_through_nested"]) is True


def test_platform_over_claims_by_roughly_two_and_a_half_times(data) -> None:
    platform = platform_channel_summary(data["orders"], data["campaign_day"])
    claimed = platform["attributed_conversions_7d"].sum()
    journey = platform["journey_orders"].sum()

    assert claimed == 29_412
    assert journey == ORDERS
    assert claimed / PAID_ORDERS == pytest.approx(2.409, abs=0.01)


# ---------------------------------------------------------------------------
# Level 3 — revenue and ROAS (P4.08)
# ---------------------------------------------------------------------------
def test_channel_region_revenue_equals_journey_revenue(data) -> None:
    revenue = revenue_roas_comparison(data["orders"], data["channel_region"], data["campaign_day"])

    assert revenue["channel_region_gross_inr"].sum() == pytest.approx(GROSS, abs=0.01)
    assert revenue["journey_gross_inr"].sum() == pytest.approx(GROSS, abs=0.01)


def test_platform_revenue_over_claims(data) -> None:
    revenue = revenue_roas_comparison(data["orders"], data["channel_region"], data["campaign_day"])
    claimed = revenue["attributed_revenue_7d_inr"].sum()
    actual = revenue["journey_gross_inr"].sum()

    assert claimed == pytest.approx(113_903_777.72, abs=0.01)
    assert claimed / actual - 1 == pytest.approx(0.1687, abs=1e-3)


def test_three_roas_definitions_are_ordered_sensibly(data) -> None:
    revenue = revenue_roas_comparison(data["orders"], data["channel_region"], data["campaign_day"])
    paid = revenue[revenue["channel"].isin(PAID_CHANNELS)].set_index("channel")

    # platform ROAS above journey-gross ROAS, which is above contribution ROAS
    assert (paid["platform_roas"] > paid["journey_gross_roas"]).all()
    assert (paid["journey_gross_roas"] > paid["journey_contribution_roas"]).all()
    # every paid channel is below 1.0 on the contribution basis
    assert (paid["journey_contribution_roas"] < 1.0).all()
    # ...and above 1.0 on the platform basis
    assert (paid["platform_roas"] > 1.0).all()


# ---------------------------------------------------------------------------
# Gap explanation and the causal boundary (P4.09, P4.10)
# ---------------------------------------------------------------------------
def test_gap_drivers_are_quantified() -> None:
    drivers = pd.read_csv(TABLES / "phase4_gap_drivers.csv")

    assert len(drivers) == 8
    assert drivers["value"].notna().all()
    by_driver = drivers.set_index("driver")["value"]

    assert float(by_driver["View-through credit included in platform conversions"]) == 11_355
    assert float(by_driver["Platform conversion over-claim"]) == 17_203
    assert float(by_driver["Orders misplaced if the date basis were IST"]) == 7_802


def test_method_decision_names_the_causal_boundary() -> None:
    decision = pd.read_csv(TABLES / "phase4_method_decision.csv").set_index("item")

    assert decision.loc["primary reporting method", "value"] == "position_based"
    assert "response curve" in decision.loc["what Phase 9 must not do", "value"]
    assert "stable" in decision.loc["ranking robustness", "value"]


def test_ledger_contains_phase4_numbers() -> None:
    ledger = pd.read_csv(ROOT / "outputs" / "logs" / "numbers_ledger.csv")
    assert int((ledger["phase"] == 4).sum()) >= 9
    assert ledger["number_id"].is_unique
