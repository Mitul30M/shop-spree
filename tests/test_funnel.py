"""Unit tests for the funnel, segment and cohort logic (PLAN.md P3.03–P3.07)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from shopsphere.funnel import (
    FUNNEL_STAGES,
    attach_customer_segment,
    cohort_retention,
    enrich_orders,
    first_order_cohort_retention,
    funnel_by_cut,
    funnel_counts,
    journey_stage_matrix,
    non_monotonic_counts,
    segment_behaviour,
    session_funnel,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"


# ---------------------------------------------------------------------------
# Funnel structure
# ---------------------------------------------------------------------------
def _toy_matrix() -> pd.DataFrame:
    """Three journeys: one complete, one that clicks without an impression."""
    return pd.DataFrame(
        {
            "a": [True, True, False],
            "b": [True, False, True],
            "c": [True, False, False],
        },
        index=pd.Index(["j1", "j2", "j3"], name="journey_id"),
    )


def test_funnel_counts_flags_a_non_nested_stage() -> None:
    counts = funnel_counts(_toy_matrix(), stages=("a", "b", "c"))

    assert counts.loc[counts.stage == "a", "journeys_reached"].iloc[0] == 2
    # j3 reaches b without a
    assert counts.loc[counts.stage == "b", "reached_without_previous"].iloc[0] == 1
    assert not bool(counts.loc[counts.stage == "b", "nested_in_previous"].iloc[0])
    # c nests inside b
    assert counts.loc[counts.stage == "c", "reached_without_previous"].iloc[0] == 0
    assert bool(counts.loc[counts.stage == "c", "nested_in_previous"].iloc[0])


def test_step_conversion_is_nan_when_not_nested() -> None:
    counts = funnel_counts(_toy_matrix(), stages=("a", "b", "c")).set_index("stage")

    assert np.isnan(counts.loc["b", "pct_of_previous_stage"])
    assert counts.loc["c", "pct_of_previous_stage"] == pytest.approx(50.0)


def test_non_monotonic_counts() -> None:
    skips = non_monotonic_counts(_toy_matrix(), stages=("a", "b", "c")).set_index("later_stage")

    assert skips.loc["b", "journeys_skipping"] == 1
    assert skips.loc["c", "journeys_skipping"] == 0


def test_funnel_by_cut_reports_every_cut_value() -> None:
    matrix = _toy_matrix()
    meta = pd.DataFrame(
        {"journey_id": ["j1", "j2", "j3"], "segment": ["X", "X", "Y"]}
    )
    out = funnel_by_cut(matrix, meta, "segment", stages=("a", "b", "c"))

    assert set(out["cut_value"]) == {"X", "Y"}
    assert out.groupby("cut_value")["journeys"].first().to_dict() == {"X": 2, "Y": 1}


# ---------------------------------------------------------------------------
# Real data invariants
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def tables():
    return {
        "journeys": pd.read_parquet(CLEAN / "journey.parquet"),
        "orders": pd.read_parquet(CLEAN / "order.parquet"),
        "customers": pd.read_parquet(CLEAN / "customer_dim.parquet"),
        "sessions": pd.read_parquet(CLEAN / "session.parquet"),
        "touchpoint": pd.read_parquet(
            CLEAN / "touchpoint.parquet", columns=["journey_id", "event_type"]
        ),
    }


def test_stage_matrix_has_one_row_per_journey_and_all_stages(tables) -> None:
    matrix = journey_stage_matrix(tables["touchpoint"])

    assert len(matrix) == 120_000
    assert list(matrix.columns) == list(FUNNEL_STAGES)
    assert int(matrix["purchase"].sum()) == 20_343


def test_purchase_reach_equals_the_conversion_flag(tables) -> None:
    """A journey that converts is exactly a journey that reached purchase."""
    matrix = journey_stage_matrix(tables["touchpoint"])
    converted = int(tables["journeys"]["converted_within_7d"].sum())

    assert int(matrix["purchase"].sum()) == converted


def test_bottom_of_funnel_is_strictly_nested(tables) -> None:
    skips = non_monotonic_counts(journey_stage_matrix(tables["touchpoint"])).set_index("later_stage")

    assert skips.loc["checkout_start", "journeys_skipping"] == 0
    assert skips.loc["purchase", "journeys_skipping"] == 0
    # the upper funnel is not
    assert skips.loc["product_view", "journeys_skipping"] > 0


def test_session_funnel_is_monotone(tables) -> None:
    funnel = session_funnel(tables["sessions"])
    counts = funnel["sessions_reached"].tolist()

    assert counts == sorted(counts, reverse=True)
    assert counts[-1] == 20_343


def test_segment_behaviour_conserves_the_population(tables) -> None:
    meta = attach_customer_segment(tables["journeys"], tables["customers"])
    enriched = enrich_orders(tables["orders"], meta, ["first_touch_channel"])
    behaviour = segment_behaviour(meta, enriched, "first_touch_channel")

    assert int(behaviour["journeys"].sum()) == 120_000
    assert int(behaviour["conversions"].sum()) == 20_343
    assert int(behaviour["orders"].sum()) == 20_343
    assert behaviour["conversion_rate"].between(0, 1).all()


def test_enrich_orders_uses_journey_attributes_not_order_attributes(tables) -> None:
    meta = attach_customer_segment(tables["journeys"], tables["customers"])
    enriched = enrich_orders(tables["orders"], meta, ["device_type"])

    merged = enriched[["journey_id", "device_type"]].merge(
        meta[["journey_id", "device_type"]], on="journey_id", suffixes=("", "_journey")
    )
    assert (merged["device_type"] == merged["device_type_journey"]).all()


# ---------------------------------------------------------------------------
# Cohorts
# ---------------------------------------------------------------------------
def test_first_order_cohort_month_zero_is_complete(tables) -> None:
    cohorts = first_order_cohort_retention(tables["orders"], max_month=6)
    month_zero = cohorts[(cohorts["month_index"] == 0) & cohorts["observable"]]

    assert len(month_zero) > 0
    assert (month_zero["retention_rate"] == 1.0).all()


def test_unobservable_cohort_months_are_nan_not_zero(tables) -> None:
    cohorts = first_order_cohort_retention(tables["orders"], max_month=12)
    hidden = cohorts[~cohorts["observable"]]

    assert len(hidden) > 0
    assert hidden["retention_rate"].isna().all()


def test_signup_cohorts_are_mostly_unobservable_by_design(tables) -> None:
    """Signups precede the order window, so month 0 is observable for very few cohorts."""
    cohorts = cohort_retention(tables["customers"], tables["orders"], max_month=6)
    observable_month_zero = cohorts[(cohorts["month_index"] == 0) & cohorts["observable"]]

    assert len(observable_month_zero) <= 3
