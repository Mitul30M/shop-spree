"""Unit tests for attribution (PLAN.md P4.01–P4.06)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from shopsphere.attribution import (
    CREDIT_METHODS,
    DEFAULT_EXCLUSIONS,
    REQUIRED_METHODS,
    assign_credits,
    credit_by_channel,
    credit_weights,
    eligible_touches,
    method_comparison,
    provided_vs_recomputed,
    reconcile_journey_vs_channel_region,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"
ORDERS = 20_343
GROSS = 97_458_099.72


@pytest.fixture(scope="module")
def data():
    return {
        "touchpoint": pd.read_parquet(CLEAN / "touchpoint.parquet"),
        "orders": pd.read_parquet(CLEAN / "order.parquet"),
        "channel_region": pd.read_parquet(CLEAN / "channel_region_daily.parquet"),
    }


# ---------------------------------------------------------------------------
# Weights and edge cases
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("method", CREDIT_METHODS)
@pytest.mark.parametrize("n", [1, 2, 3, 4, 5])
def test_weights_sum_to_one(method: str, n: int) -> None:
    weights = credit_weights(method, pd.Series(range(n)), pd.Series([n] * n))
    assert weights.sum() == pytest.approx(1.0, abs=1e-12)
    assert (weights >= 0).all()


def test_position_based_edge_cases() -> None:
    one = credit_weights("position_based", pd.Series([0]), pd.Series([1]))
    assert np.allclose(one, [1.0])

    two = credit_weights("position_based", pd.Series([0, 1]), pd.Series([2, 2]))
    assert np.allclose(two, [0.5, 0.5])

    three = credit_weights("position_based", pd.Series([0, 1, 2]), pd.Series([3, 3, 3]))
    assert np.allclose(three, [0.4, 0.2, 0.4])

    four = credit_weights("position_based", pd.Series([0, 1, 2, 3]), pd.Series([4, 4, 4, 4]))
    assert np.allclose(four, [0.4, 0.1, 0.1, 0.4])


def test_linear_and_last_touch_weights() -> None:
    rank = pd.Series([0, 1, 2, 3])
    size = pd.Series([4, 4, 4, 4])
    assert np.allclose(credit_weights("linear", rank, size), 0.25)
    assert np.allclose(credit_weights("last_touch", rank, size), [0, 0, 0, 1])
    assert np.allclose(credit_weights("first_touch", rank, size), [1, 0, 0, 0])


def test_unknown_method_raises() -> None:
    with pytest.raises(ValueError, match="unknown credit method"):
        credit_weights("nope", pd.Series([0]), pd.Series([1]))


# ---------------------------------------------------------------------------
# Eligibility rules (P4.02)
# ---------------------------------------------------------------------------
def test_purchase_events_are_not_credit_eligible(data) -> None:
    eligible = eligible_touches(data["touchpoint"])

    assert "purchase" not in set(eligible["event_type"])
    assert set(DEFAULT_EXCLUSIONS) == {"purchase"}
    # every eligible row belongs to a converted journey
    assert (eligible["converted_within_7d"] == 1).all()
    assert len(eligible) == 75_637


def test_last_eligible_event_is_checkout_start(data) -> None:
    eligible = eligible_touches(data["touchpoint"]).sort_values(["event_ts_utc", "touchpoint_id"])
    last = eligible.groupby("journey_id").tail(1)

    assert set(last["event_type"]) == {"checkout_start"}


def test_anonymous_and_organic_are_included(data) -> None:
    eligible = eligible_touches(data["touchpoint"])

    assert eligible["customer_id"].isna().any()
    assert {"Organic", "Direct"}.issubset(set(eligible["channel"]))


# ---------------------------------------------------------------------------
# Conservation (P4.04)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("method", CREDIT_METHODS)
def test_every_method_credits_exactly_the_orders(data, method: str) -> None:
    credits = assign_credits(data["touchpoint"], data["orders"], method)

    assert credits["credited_orders"].sum() == pytest.approx(ORDERS, abs=1e-6)
    assert credits["credited_gross_inr"].sum() == pytest.approx(GROSS, abs=0.01)


@pytest.mark.parametrize("method", CREDIT_METHODS)
def test_every_method_preserves_revenue_and_margin(data, method: str) -> None:
    table = credit_by_channel(data["touchpoint"], data["orders"], method).set_index("channel")

    assert table["credited_orders"].sum() == pytest.approx(ORDERS, abs=1e-6)
    assert table["gross_revenue_inr"].sum() == pytest.approx(GROSS, abs=0.01)


# ---------------------------------------------------------------------------
# Method comparison (P4.05)
# ---------------------------------------------------------------------------
def test_method_comparison_covers_all_channels_and_methods(data) -> None:
    comparison = method_comparison(data["touchpoint"], data["orders"], REQUIRED_METHODS)

    assert len(comparison) == 7
    for method in REQUIRED_METHODS:
        assert comparison[f"{method}_orders"].sum() == pytest.approx(ORDERS, abs=1e-6)
        assert comparison[f"{method}_rank"].is_unique


def test_last_touch_under_credits_journey_openers(data) -> None:
    comparison = method_comparison(data["touchpoint"], data["orders"], REQUIRED_METHODS)
    by_channel = comparison.set_index("channel")

    # Documented finding: Display and Paid Social gain most under linear.
    assert by_channel.loc["Display", "linear_pct_shift"] > 20
    assert by_channel.loc["Paid Social", "linear_pct_shift"] > 5
    # ...and the closing channels lose.
    assert by_channel.loc["Direct", "linear_pct_shift"] < 0


# ---------------------------------------------------------------------------
# Provided columns (P4.01)
# ---------------------------------------------------------------------------
def test_provided_credit_is_not_order_credit(data) -> None:
    table = provided_vs_recomputed(data["touchpoint"], data["orders"]).set_index("measure")

    provided_lt = float(table.loc["provided last-touch credit, all rows", "value"])
    provided_linear = float(table.loc["provided linear credit, all rows", "value"])
    required = float(table.loc["orders requiring credit", "value"])

    assert provided_lt == pytest.approx(120_000, abs=1e-6)
    assert provided_linear == pytest.approx(120_000, abs=0.1)
    assert required == ORDERS
    assert provided_lt / required > 5


def test_provided_linear_has_rounding_drift(data) -> None:
    table = provided_vs_recomputed(data["touchpoint"], data["orders"]).set_index("measure")
    assert int(table.loc["converted journeys whose provided linear sum != 1", "value"]) > 0


# ---------------------------------------------------------------------------
# Reconciliation level 1 (P4.06)
# ---------------------------------------------------------------------------
def test_level1_reconciles_exactly_on_utc(data) -> None:
    summary, by_channel = reconcile_journey_vs_channel_region(data["orders"], data["channel_region"])

    row = summary.iloc[0]
    assert int(row["journey_orders"]) == ORDERS
    assert int(row["platform_orders"]) == ORDERS
    assert int(row["exact_cells"]) == int(row["cells"]) == 30_660
    assert int(row["abs_difference"]) == 0
    assert by_channel["abs_difference"].sum() == 0


def test_last_touch_channel_equals_purchase_channel(data) -> None:
    """Property of the data: the final touch is always checkout_start on the buying channel."""
    purchases = (
        data["touchpoint"]
        .loc[data["touchpoint"]["event_type"] == "purchase"]
        .set_index("order_id")["channel"]
    )
    order_channels = data["orders"].set_index("order_id")["channel"]

    assert (purchases.reindex(order_channels.index).to_numpy() == order_channels.to_numpy()).all()
