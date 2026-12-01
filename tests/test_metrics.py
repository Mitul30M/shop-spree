"""Unit tests for the metric primitives (PLAN.md P3.01).

Every case is a hand-calculated example so the tests document the definitions rather
than merely restating the implementation.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from shopsphere.metrics import (
    add_wilson_ci,
    average_order_value,
    classification_metrics,
    contribution_roas,
    cpa,
    ctr,
    expected_calibration_error,
    margin_per_journey,
    margin_per_order,
    net_order_value,
    rate,
    reliability_table,
    return_adjusted_revenue,
    roas,
    safe_divide,
    safe_divide_series,
    session_cvr,
    wilson_interval,
)


# ---------------------------------------------------------------------------
# The division rule
# ---------------------------------------------------------------------------
def test_safe_divide_basic() -> None:
    assert safe_divide(50, 1000) == 0.05
    assert safe_divide(-200, 10) == -20.0


def test_zero_denominator_returns_nan_never_zero_or_inf() -> None:
    result = safe_divide(10, 0)
    assert math.isnan(result)
    assert result != 0
    assert not math.isinf(result)


def test_missing_denominator_returns_nan() -> None:
    assert math.isnan(safe_divide(10, None))
    assert math.isnan(safe_divide(10, float("nan")))
    assert math.isnan(safe_divide(None, 10))


def test_safe_divide_series_masks_invalid_denominators() -> None:
    numerator = pd.Series([10.0, 10.0, 10.0, float("nan")])
    denominator = pd.Series([2.0, 0.0, float("nan"), 5.0])
    result = safe_divide_series(numerator, denominator)

    assert result.iloc[0] == 5.0
    assert result.iloc[1:].isna().all()


def test_group_metric_is_ratio_of_sums_not_mean_of_ratios() -> None:
    """Two rows: 1/2 and 1/100. The group rate is 2/102, not the average of 0.5 and 0.01."""
    numerator = pd.Series([1.0, 1.0])
    denominator = pd.Series([2.0, 100.0])

    ratio_of_sums = safe_divide(numerator.sum(), denominator.sum())
    mean_of_ratios = (numerator / denominator).mean()

    assert ratio_of_sums == pytest.approx(2 / 102)
    assert ratio_of_sums != pytest.approx(mean_of_ratios)
    assert mean_of_ratios == pytest.approx(0.255)


# ---------------------------------------------------------------------------
# Named metrics
# ---------------------------------------------------------------------------
def test_ctr() -> None:
    assert ctr(50, 1000) == pytest.approx(0.05)
    assert ctr(0, 1000) == 0.0
    assert math.isnan(ctr(10, 0))


def test_session_cvr() -> None:
    assert session_cvr(20, 200) == pytest.approx(0.10)
    assert math.isnan(session_cvr(20, 0))


def test_cpa() -> None:
    # INR 1000 spend for 10 acquisitions is INR 100 each.
    assert cpa(1000, 10) == pytest.approx(100.0)
    assert math.isnan(cpa(1000, 0))


def test_roas() -> None:
    # INR 5000 revenue on INR 2000 spend is 2.5x.
    assert roas(5000, 2000) == pytest.approx(2.5)
    assert math.isnan(roas(5000, 0))


def test_contribution_roas_allows_negative_margin() -> None:
    assert contribution_roas(800, 2000) == pytest.approx(0.4)
    assert contribution_roas(-100, 2000) == pytest.approx(-0.05)
    assert math.isnan(contribution_roas(800, 0))


def test_return_adjusted_revenue_excludes_returned_orders() -> None:
    assert return_adjusted_revenue(100_000, 12_000) == pytest.approx(88_000)
    # A zero return value is legitimate, not missing.
    assert return_adjusted_revenue(100_000, 0) == pytest.approx(100_000)
    assert math.isnan(return_adjusted_revenue(100_000, None))


def test_net_order_value_nets_the_discount() -> None:
    assert net_order_value(1962.34, 500.00) == pytest.approx(1462.34)
    assert net_order_value(100.0, 0.0) == pytest.approx(100.0)


def test_average_order_value_and_margins() -> None:
    assert average_order_value(1000, 4) == pytest.approx(250)
    assert margin_per_order(-200, 10) == pytest.approx(-20)
    assert margin_per_journey(1000, 100) == pytest.approx(10)
    assert math.isnan(average_order_value(1000, 0))
    assert math.isnan(margin_per_order(1000, 0))
    assert math.isnan(margin_per_journey(1000, 0))


def test_rate_is_generic_proportion() -> None:
    assert rate(1875, 20343) == pytest.approx(0.09217, abs=1e-5)


# ---------------------------------------------------------------------------
# Wilson interval
# ---------------------------------------------------------------------------
def test_wilson_interval_known_value() -> None:
    """50 successes in 100 trials gives the standard Wilson 95% bounds."""
    low, high = wilson_interval(50, 100)
    assert low == pytest.approx(0.4038, abs=1e-4)
    assert high == pytest.approx(0.5962, abs=1e-4)


def test_wilson_interval_bounds_are_inside_zero_one() -> None:
    low, high = wilson_interval(0, 10)
    assert low == 0.0
    assert high == pytest.approx(0.2775, abs=1e-4)

    low, high = wilson_interval(10, 10)
    assert low == pytest.approx(0.7225, abs=1e-4)
    assert high == 1.0


def test_wilson_interval_degenerate_inputs() -> None:
    low, high = wilson_interval(5, 0)
    assert math.isnan(low) and math.isnan(high)
    low, high = wilson_interval(None, 10)
    assert math.isnan(low) and math.isnan(high)


def test_add_wilson_ci_columns() -> None:
    frame = pd.DataFrame({"successes": [50, 0], "trials": [100, 0]})
    out = add_wilson_ci(frame, success_column="successes", trial_column="trials", rate_column="rate")

    assert out["rate_ci_low"].iloc[0] == pytest.approx(0.4038, abs=1e-4)
    assert out["rate_ci_high"].iloc[0] == pytest.approx(0.5962, abs=1e-4)
    assert math.isnan(out["rate_ci_low"].iloc[1])


# ---------------------------------------------------------------------------
# Classification metrics (P7.01) — these live here, not in the modelling module
# ---------------------------------------------------------------------------
def test_classification_metrics_have_a_hand_checkable_case() -> None:
    metrics = classification_metrics([0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8])

    assert metrics["n"] == 4
    assert metrics["positives"] == 2
    assert metrics["prevalence"] == pytest.approx(0.5)
    assert metrics["roc_auc"] == pytest.approx(0.75)
    assert metrics["brier"] == pytest.approx(0.158125)


def test_classification_metrics_return_nan_not_zero_for_a_single_class() -> None:
    metrics = classification_metrics([0, 0, 0], [0.1, 0.2, 0.3])

    assert math.isnan(metrics["pr_auc"])
    assert math.isnan(metrics["roc_auc"])
    assert metrics["brier"] > 0


def test_reliability_table_weights_sum_to_one_and_ece_is_bounded() -> None:
    rng = np.random.default_rng(42)
    y = rng.integers(0, 2, size=500)
    p = rng.uniform(0.0, 1.0, size=500)

    table = reliability_table(y, p)

    assert table["weight"].sum() == pytest.approx(1.0)
    assert 0.0 <= expected_calibration_error(y, p) <= 1.0


def test_metric_formulas_are_exported_from_the_metrics_module() -> None:
    """S5: metric formulas live in ``metrics.py``; the modelling module only re-exports."""
    import shopsphere.metrics as metrics_module
    import shopsphere.modelling as modelling_module

    for name in ("classification_metrics", "reliability_table", "expected_calibration_error"):
        assert hasattr(metrics_module, name), name
        # the re-export must be the same object, not a second implementation
        assert getattr(modelling_module, name) is getattr(metrics_module, name), name
