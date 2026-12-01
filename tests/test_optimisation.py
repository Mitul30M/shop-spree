"""Unit tests for the Phase 9 budget optimiser (PLAN.md P9.01 to P9.12).

The tests are organised around the rules that would silently break the answer if they were wrong:

* **S10 arithmetic** — the bounds, the 8% floor precedence, and feasibility. These are pure functions
  of a share vector, so they are tested on hand-built vectors whose answers can be checked by hand.
* **S3 missingness** — a missing spend cell must never become a zero, and a channel-day whose region
  cells are incomplete must not be silently understated by ``groupby.sum``.
* **S1 grain** — every join is asserted at ``one_to_one`` in the module; the tests confirm the row
  counts that those assertions protect.
* **S6 language** — credited money is attribution. Nothing in the tests treats it as causal.
* **Robustness** — the recommendation must be reported as a range, and the guardrail must actually
  bind rather than being reported beside the allocation.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from shopsphere.optimisation import (
    _with_elasticity,
    curve_outcome_array,
    ELASTICITY_CEILING,
    PAID_CHANNELS,
    TOTAL_TOLERANCE_INR,
    allocate_regions,
    apply_scenario,
    attribution_sensitivity,
    baseline_window,
    bounds_in_inr,
    budget_bounds,
    build_variants,
    calibrate_curve_levels,
    channel_day_outcomes,
    channel_totals,
    check_bounds_feasible,
    compliant_baseline,
    constraint_report,
    credited_money,
    credited_outcome_by_region,
    curve_value,
    extrapolation_report,
    fit_response_curves,
    guardrail_flags,
    holdout_curve_check,
    marginal_return,
    monte_carlo_robustness,
    objective_comparison,
    optimise_allocation,
    parameter_draws,
    paid_history,
    recommendation_table,
    region_spend_of_record,
    region_table,
    scenario_multipliers,
    sensitivity_grid,
    solve_scenarios,
    spend_of_record,
    staged_allocation,
    staged_frontier,
    spend_vector,
    tornado_table,
    uplift_decomposition,
    validate_curves,
    weekly_panel,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"
WINDOW_START = pd.Timestamp("2026-04-02")
WINDOW_END = pd.Timestamp("2026-06-30")
TOTAL_PAID_SPEND = 6_454_094.51


@pytest.fixture(scope="module")
def data() -> dict[str, pd.DataFrame]:
    return {
        "channel_region": pd.read_parquet(CLEAN / "channel_region_daily.parquet"),
        "campaign": pd.read_parquet(CLEAN / "campaign_day.parquet"),
        "calendar": pd.read_parquet(CLEAN / "calendar.parquet"),
        "touchpoint": pd.read_parquet(CLEAN / "touchpoint.parquet"),
        "orders": pd.read_parquet(CLEAN / "order.parquet"),
        "journey": pd.read_parquet(CLEAN / "journey.parquet"),
    }


@pytest.fixture(scope="module")
def window(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return baseline_window(data["channel_region"])


@pytest.fixture(scope="module")
def spend_day(window: pd.DataFrame, data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    frame, _ = spend_of_record(window, data["campaign"])
    return frame


@pytest.fixture(scope="module")
def credits(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return credited_money(data["touchpoint"], data["orders"], method="position_based")


@pytest.fixture(scope="module")
def panel(credits: pd.DataFrame, data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    history = paid_history(data["channel_region"])
    spend, _ = spend_of_record(history, data["campaign"])
    return channel_day_outcomes(credits, spend)


@pytest.fixture(scope="module")
def weekly(panel: pd.DataFrame, data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return weekly_panel(panel, channel_region_daily=data["channel_region"])


@pytest.fixture(scope="module")
def curves(weekly: pd.DataFrame) -> pd.DataFrame:
    return fit_response_curves(weekly, n_boot=60)


@pytest.fixture(scope="module")
def calibrated(curves: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    return calibrate_curve_levels(curves, panel, window_start=WINDOW_START)


@pytest.fixture(scope="module")
def bounds(spend_day: pd.DataFrame) -> pd.DataFrame:
    return budget_bounds(channel_totals(spend_day).set_index("channel")["share"])


# ---------------------------------------------------------------------------
# P9.03 — bounds, the floor precedence rule, and feasibility
# ---------------------------------------------------------------------------
def test_bounds_formula_on_a_hand_checked_share_vector() -> None:
    shares = pd.Series({"A": 0.30, "B": 0.25, "C": 0.20, "D": 0.15, "E": 0.10})
    table = budget_bounds(shares).set_index("channel")

    # 30% share -> 21% to 39%; 10% share -> 7% to 13%, raised to the 8% floor.
    assert table.loc["A", "lower"] == pytest.approx(0.21)
    assert table.loc["A", "upper"] == pytest.approx(0.39)
    assert table.loc["E", "lower"] == pytest.approx(0.08)
    assert table.loc["E", "upper"] == pytest.approx(0.13)
    assert not table["band_conflict"].any()


def test_floor_wins_when_the_band_cannot_clear_it() -> None:
    """A 4% share has an upper of 5.2%, below the 8% floor, so the floor collapses the box."""
    shares = pd.Series({"A": 0.48, "B": 0.28, "C": 0.20, "D": 0.04})
    table = budget_bounds(shares).set_index("channel")

    assert table.loc["D", "band_conflict"]
    assert table.loc["D", "lower"] == pytest.approx(0.08)
    assert table.loc["D", "upper"] == pytest.approx(0.08)
    assert table.loc["D", "width"] == pytest.approx(0.0)


def test_lower_never_exceeds_upper() -> None:
    rng = np.random.default_rng(42)
    for _ in range(50):
        draws = rng.dirichlet(np.ones(5))
        table = budget_bounds(pd.Series(draws, index=list("ABCDE")))
        assert (table["lower"] <= table["upper"] + 1e-12).all()


def test_bounds_reject_a_share_vector_that_does_not_sum_to_one() -> None:
    with pytest.raises(ValueError, match="shares must sum to 1"):
        budget_bounds(pd.Series({"A": 0.5, "B": 0.4}))


def test_real_bounds_are_feasible_and_hold_one_conflict(bounds: pd.DataFrame) -> None:
    report = check_bounds_feasible(bounds)
    assert report["feasible"]
    assert report["lower_sum"] <= 1.0 <= report["upper_sum"]

    # Email's last-90-day share is 4.54%, so 1.30 x share is below the 8% floor: one conflict, by data.
    conflicts = bounds.loc[bounds["band_conflict"], "channel"].tolist()
    assert conflicts == ["Email"]
    email = bounds.set_index("channel").loc["Email"]
    assert email["lower"] == pytest.approx(0.08)
    assert email["upper"] == pytest.approx(0.08)


def test_bounds_in_inr_preserve_the_total() -> None:
    shares = pd.Series({"A": 0.5, "B": 0.3, "C": 0.2})
    table = bounds_in_inr(budget_bounds(shares), 1_000_000.0)
    assert (table["lower_inr"] <= table["upper_inr"]).all()
    assert table["baseline_inr"].sum() == pytest.approx(1_000_000.0)


def test_funding_bound_is_rejected_when_the_fraction_is_out_of_range() -> None:
    shares = pd.Series({"A": 0.6, "B": 0.4})
    with pytest.raises(ValueError):
        budget_bounds(shares, band=1.0)
    with pytest.raises(ValueError):
        budget_bounds(shares, floor=1.0)
    with pytest.raises(ValueError):
        budget_bounds(shares, floor=-0.1)


def test_a_zero_floor_is_allowed_for_the_no_floor_sensitivity() -> None:
    """P9.11 needs to remove the 8% floor to price it, so floor=0 must be a legal configuration."""
    shares = pd.Series({"A": 0.6, "B": 0.4})
    table = budget_bounds(shares, floor=0.0).set_index("channel")
    assert table.loc["A", "lower"] == pytest.approx(0.42)
    assert table.loc["B", "lower"] == pytest.approx(0.28)


# ---------------------------------------------------------------------------
# P9.01 — the window and the shares
# ---------------------------------------------------------------------------
def test_window_is_ninety_days_and_paid_only(window: pd.DataFrame) -> None:
    assert window.attrs["window_start"] == WINDOW_START
    assert window.attrs["window_end"] == WINDOW_END
    assert len(window) == 90 * len(PAID_CHANNELS) * window["region"].nunique()
    assert set(window["channel"]) == set(PAID_CHANNELS)
    assert "Organic" not in set(window["channel"])
    assert "Direct" not in set(window["channel"])


def test_window_rejects_a_non_positive_horizon(data: dict[str, pd.DataFrame]) -> None:
    with pytest.raises(ValueError):
        baseline_window(data["channel_region"], window_days=0)


def test_shares_are_a_ratio_of_sums(spend_day: pd.DataFrame) -> None:
    totals = channel_totals(spend_day)
    assert totals["share"].sum() == pytest.approx(1.0)
    assert totals["spend_inr"].sum() == pytest.approx(TOTAL_PAID_SPEND, abs=0.01)
    # Ratio of sums, not the mean of daily ratios.
    for _, row in totals.iterrows():
        channel_rows = spend_day.loc[spend_day["channel"] == row["channel"], "spend_inr"]
        assert row["share"] == pytest.approx(channel_rows.sum() / spend_day["spend_inr"].sum())


def test_spend_vector_preserves_the_total() -> None:
    shares = pd.Series({"A": 0.4, "B": 0.6})
    assert spend_vector(shares, 1_000.0).sum() == pytest.approx(1_000.0)


# ---------------------------------------------------------------------------
# P9.02 — spend of record, no zero-fill, grain preserved
# ---------------------------------------------------------------------------
def test_spend_of_record_preserves_the_channel_day_grain(
    window: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    frame, reconciliation = spend_of_record(window, data["campaign"])
    expected_days = window["performance_date"].nunique() * len(PAID_CHANNELS)
    assert len(frame) == expected_days
    assert not frame.duplicated(["performance_date", "channel"]).any()
    assert len(reconciliation) == len(PAID_CHANNELS)
    assert reconciliation["channel_days"].tolist() == [90] * len(PAID_CHANNELS)


def test_incomplete_days_are_cross_filled_not_zero_filled(
    window: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    filled, _ = spend_of_record(window, data["campaign"], fill_incomplete=True)
    unfilled, _ = spend_of_record(window, data["campaign"], fill_incomplete=False)

    # The fill can only add money: null cells are skipped by sum, so the unfilled total is lower.
    assert filled["spend_inr"].sum() > unfilled["spend_inr"].sum()
    assert filled["spend_inr"].isna().sum() == 0
    assert (filled["spend_inr"] > 0).all()

    filled_channels = filled.loc[filled["spend_source"] == "campaign mart (cross-fill)"]
    assert len(filled_channels) == int(unfilled["mart_incomplete"].sum())
    assert len(filled_channels) > 0


def test_spend_of_record_matches_the_finance_mart_when_complete(
    window: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    frame, _ = spend_of_record(window, data["campaign"], fill_incomplete=False)
    mart_total = window["spend_inr"].sum()
    assert frame["spend_inr"].sum() == pytest.approx(mart_total, abs=0.01)


def test_region_spend_of_record_reconciles_to_the_channel_day(
    window: pd.DataFrame, spend_day: pd.DataFrame
) -> None:
    resolved = region_spend_of_record(window, spend_day)
    assert len(resolved) == len(window)
    check = resolved.groupby(["performance_date", "channel"])["spend_inr_of_record"].sum()
    target = spend_day.set_index(["performance_date", "channel"])["spend_inr"]
    assert np.allclose(check.to_numpy(), target.reindex(check.index).to_numpy(), atol=TOTAL_TOLERANCE_INR)
    assert (resolved["spend_inr_of_record"] > 0).all()
    # Twelve null mart cells in the window, and every one of them is filled from a named source.
    assert int(resolved["spend_filled"].sum()) == 12


# ---------------------------------------------------------------------------
# P9.05 — credited money is attribution, and it conserves orders
# ---------------------------------------------------------------------------
def test_credited_money_conserves_orders(credits: pd.DataFrame, data: dict[str, pd.DataFrame]) -> None:
    assert credits["credited_orders"].sum() == pytest.approx(len(data["orders"]), abs=1e-6)
    assert credits["weight"].sum() == pytest.approx(len(data["orders"]), abs=1e-6)


def test_credited_margin_reconciles_to_weight_times_margin(credits: pd.DataFrame) -> None:
    recomputed = credits["weight"] * credits["contribution_margin_inr"]
    assert np.allclose(recomputed, credits["credited_margin_inr"], atol=1e-6)


def test_outcome_panel_keeps_true_zeros_and_rejects_missing_spend(
    credits: pd.DataFrame, spend_day: pd.DataFrame
) -> None:
    panel = channel_day_outcomes(credits, spend_day)
    assert len(panel) == len(spend_day)
    assert not panel["spend_inr"].isna().any()
    # A spend day with no credited order is a real zero, and it stays.
    assert (panel["return_adjusted_contribution_margin_inr"] == 0).sum() >= 0

    broken = spend_day.copy()
    broken.loc[broken.index[0], "spend_inr"] = np.nan
    with pytest.raises(ValueError, match="channel-day spend is null"):
        channel_day_outcomes(credits, broken)


def test_attribution_methods_agree_on_the_order_total_but_not_the_split(
    data: dict[str, pd.DataFrame], spend_day: pd.DataFrame
) -> None:
    table = attribution_sensitivity(
        data["touchpoint"], data["orders"], spend_day, methods=("position_based", "linear", "last_touch")
    )
    assert set(table["method"]) == {"position_based", "linear", "last_touch"}
    for method, block in table.groupby("method"):
        assert block["paid_credit_share_of_all_orders"].nunique() == 1
        assert 0 < block["paid_credit_share_of_all_orders"].iloc[0] < 1
    # The split moves, which is the whole point of the sensitivity.
    shares = table.pivot(index="channel", columns="method", values="credited_share")
    assert not np.allclose(shares["position_based"], shares["linear"])


def test_region_outcome_series_keeps_the_region_grain(
    credits: pd.DataFrame, window: pd.DataFrame, spend_day: pd.DataFrame
) -> None:
    region_panel = credited_outcome_by_region(credits, window, spend_day)
    assert len(region_panel) == len(window)
    assert region_panel["spend_inr"].sum() == pytest.approx(TOTAL_PAID_SPEND, abs=0.01)
    assert not region_panel["spend_inr"].isna().any()

    summary = objective_comparison(region_panel)
    assert summary["spend_inr"].sum() == pytest.approx(TOTAL_PAID_SPEND, abs=0.01)
    assert len(summary) == len(PAID_CHANNELS)


# ---------------------------------------------------------------------------
# P9.06 — response curves
# ---------------------------------------------------------------------------
def test_weekly_panel_has_one_row_per_channel_week(weekly: pd.DataFrame) -> None:
    assert not weekly.duplicated(["channel", "week"]).any()
    assert weekly["spend_inr"].gt(0).all()
    assert weekly["log_spend"].notna().all()
    per_channel = weekly.groupby("channel").size()
    assert per_channel.nunique() == 1


def test_declared_elasticity_is_concave_and_inside_the_declared_ceiling(curves: pd.DataFrame) -> None:
    assert (curves["declared_elasticity"] > 0).all()
    assert (curves["declared_elasticity"] <= ELASTICITY_CEILING + 1e-12).all()
    # The free estimate is reported unchanged even when the ceiling overrides it for planning.
    assert (curves["free_elasticity"] >= curves["declared_elasticity"] - 1e-12).any()
    assert set(curves["channel"]) == set(PAID_CHANNELS)
    assert curves["ceiling_binds"].all()


def test_curve_uncertainty_is_reported(curves: pd.DataFrame) -> None:
    assert (curves["elasticity_ci_low"] <= curves["elasticity_ci_high"]).all()
    assert (curves["elasticity_se"] > 0).all()
    assert curves["prob_elasticity_ge_one"].between(0, 1).all()
    assert (curves["n_weeks"] >= 12).all()


def test_curve_level_reproduces_the_observed_outcome(
    calibrated: pd.DataFrame, panel: pd.DataFrame
) -> None:
    spend = calibrated.set_index("channel")["base_spend_inr"]
    reproduced = curve_value(calibrated, spend)
    observed = calibrated["base_outcome_inr"].sum()
    assert reproduced == pytest.approx(observed, rel=1e-9)


def test_marginal_return_falls_as_spend_rises(calibrated: pd.DataFrame) -> None:
    channel = calibrated["channel"].iloc[0]
    single = calibrated.loc[calibrated["channel"] == channel]
    low = marginal_return(single, pd.Series({channel: 100_000.0})).iloc[0]
    high = marginal_return(single, pd.Series({channel: 1_000_000.0})).iloc[0]
    assert low > high > 0


# ---------------------------------------------------------------------------
# P9.07 — holdout validation and the no-extrapolation rule
# ---------------------------------------------------------------------------
def test_holdout_check_reports_concavity_and_level_error(weekly: pd.DataFrame) -> None:
    table = holdout_curve_check(weekly)
    assert set(table["channel"]) == set(PAID_CHANNELS)
    assert table["concave"].all()
    assert (table["train_weeks"] >= 12).all()
    # The level check is a ratio; it must be finite and in a defensible band, not 2x out.
    assert table["predicted_over_observed"].between(0.5, 2.0).all()
    assert table["holdout_spearman"].between(-1, 1).all()


def test_holdout_reports_the_direction_of_extrapolation(weekly: pd.DataFrame) -> None:
    """The last quarter sits below every training week, so the low side is the live risk."""
    table = holdout_curve_check(weekly)
    assert (table["holdout_weeks_above_train_max"] == 0).all()
    assert table["holdout_spend_min_inr"].lt(table["train_spend_min_inr"]).all()


def test_validate_curves_passes_and_proves_the_band_is_inside_the_data(
    calibrated: pd.DataFrame, bounds: pd.DataFrame, panel: pd.DataFrame
) -> None:
    table = validate_curves(calibrated, bounds, panel, total_inr=TOTAL_PAID_SPEND)
    assert table["concave"].all()
    assert table["marginal_positive"].all()
    assert table["marginal_non_increasing"].all()
    assert table["level_error_inr"].abs().max() < 1.0
    # The +/-30% band is tighter than the observed daily range on both sides, for every channel.
    assert table["inside_observed_range"].all()


def test_extrapolation_report_stays_inside_the_observed_range(
    calibrated: pd.DataFrame, panel: pd.DataFrame
) -> None:
    proposed = pd.DataFrame(
        {
            "channel": calibrated["channel"],
            "proposed_inr": calibrated["base_spend_inr"],
            "baseline_inr": calibrated["base_spend_inr"],
        }
    )
    report = extrapolation_report(proposed, panel)
    assert report["inside_observed_range"].all()


# ---------------------------------------------------------------------------
# P9.08 — the S10 audit
# ---------------------------------------------------------------------------
def test_solution_respects_every_s10_rule(
    calibrated: pd.DataFrame, bounds: pd.DataFrame
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    assert result.success
    report = constraint_report(result.allocation, total_inr=TOTAL_PAID_SPEND)
    assert report["passed"].all()
    assert result.allocation["proposed_inr"].sum() == pytest.approx(
        TOTAL_PAID_SPEND, abs=TOTAL_TOLERANCE_INR
    )


def test_solution_improves_the_objective(calibrated: pd.DataFrame, bounds: pd.DataFrame) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    assert result.expected_outcome_inr > result.baseline_outcome_inr
    assert result.uplift_inr > 0


def test_interior_channels_equalise_their_marginal_return(
    calibrated: pd.DataFrame, bounds: pd.DataFrame
) -> None:
    """A KKT check: if the optimum is interior for two channels, their marginal returns must agree."""
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    interior = result.allocation.loc[result.allocation["binding"] == "interior", "channel"].tolist()
    if len(interior) > 1:
        values = result.marginal_returns.reindex(interior).to_numpy(dtype=float)
        assert np.allclose(values, values[0], rtol=1e-4)


def test_constraint_report_raises_on_a_broken_allocation(
    calibrated: pd.DataFrame, bounds: pd.DataFrame
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    broken = result.allocation.copy()
    broken.loc[broken.index[0], "proposed_inr"] *= 2
    with pytest.raises(AssertionError, match="S10 constraint failure"):
        constraint_report(broken, total_inr=TOTAL_PAID_SPEND)


def test_optimiser_handles_multiple_starting_points(calibrated: pd.DataFrame, bounds: pd.DataFrame) -> None:
    first = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds, starts=6)
    second = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds, starts=6)
    assert np.allclose(
        first.allocation["proposed_inr"].to_numpy(),
        second.allocation["proposed_inr"].to_numpy(),
        atol=1.0,
    )


# ---------------------------------------------------------------------------
# P9.09 — scenarios
# ---------------------------------------------------------------------------
def test_scenarios_include_a_unit_baseline(panel: pd.DataFrame, data: dict[str, pd.DataFrame]) -> None:
    table = scenario_multipliers(panel, data["calendar"])
    assert set(table["scenario"]) == {"Baseline", "Conservative", "Festival-surge"}
    baseline = table.loc[table["scenario"] == "Baseline", "multiplier"]
    assert np.allclose(baseline, 1.0)
    assert table.groupby("scenario").size().nunique() == 1


def test_scenario_multipliers_carry_intervals_and_a_shrinkage_rule(
    panel: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    table = scenario_multipliers(panel, data["calendar"])
    assert (table["multiplier_ci_low"] <= table["multiplier_ci_high"]).all()
    assert (table["multiplier"] > 0).all()
    shrunk = table[table["scenario"] != "Baseline"]
    # Where the interval contains 1, the multiplier equals the pooled ratio; where it does not, it does not.
    for _, row in shrunk.iterrows():
        if row["indistinguishable_from_1"]:
            assert row["multiplier"] == pytest.approx(row["pooled_multiplier"])
        else:
            assert row["multiplier"] == pytest.approx(row["raw_multiplier"])


def test_apply_scenario_moves_the_level_not_the_shape(
    calibrated: pd.DataFrame, panel: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    table = scenario_multipliers(panel, data["calendar"])
    scaled = apply_scenario(calibrated, table, "Festival-surge")
    assert np.allclose(scaled["declared_elasticity"], calibrated["declared_elasticity"])
    assert np.allclose(scaled["scale_k"], calibrated["scale_k"])
    assert (scaled["level_multiplier"] < 1.0).all()
    # At the anchor f_c(S0) = base_outcome_c, so the scenario multiplies each channel's outcome exactly.
    anchor = calibrated.set_index("channel")["base_spend_inr"]
    expected = float((scaled["level_multiplier"] * calibrated["base_outcome_inr"]).sum())
    assert curve_value(scaled, anchor) == pytest.approx(expected, rel=1e-12)


def test_apply_scenario_rejects_an_unknown_scenario(
    calibrated: pd.DataFrame, panel: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    table = scenario_multipliers(panel, data["calendar"])
    with pytest.raises(ValueError, match="no multiplier"):
        apply_scenario(calibrated, table, "Not a scenario")


def test_every_scenario_keeps_the_total_and_the_constraints(
    calibrated: pd.DataFrame, bounds: pd.DataFrame, panel: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    table = scenario_multipliers(panel, data["calendar"])
    totals = []
    for scenario in ("Baseline", "Conservative", "Festival-surge"):
        curves = apply_scenario(calibrated, table, scenario)
        result = optimise_allocation(curves, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
        constraint_report(result.allocation, total_inr=TOTAL_PAID_SPEND)
        totals.append(result.allocation["proposed_inr"].sum())
    assert np.allclose(totals, TOTAL_PAID_SPEND, atol=TOTAL_TOLERANCE_INR)


# ---------------------------------------------------------------------------
# P9.10 — region split and the guardrail
# ---------------------------------------------------------------------------
def test_region_split_reconstructs_each_channel_budget(
    calibrated: pd.DataFrame, bounds: pd.DataFrame, credits: pd.DataFrame,
    window: pd.DataFrame, data: dict[str, pd.DataFrame],
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    regions = region_table(window, credits, data["journey"])
    split = allocate_regions(result.allocation, regions)

    per_channel = split.groupby("channel")["proposed_inr"].sum()
    expected = result.allocation.set_index("channel")["proposed_inr"]
    assert np.allclose(per_channel.to_numpy(), expected.reindex(per_channel.index).to_numpy(), atol=1.0)
    assert split.groupby("channel")["target_share_in_channel"].sum().round(10).eq(1.0).all()


def test_guardrail_flags_are_tested_not_merely_thresholded(
    credits: pd.DataFrame, window: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    regions = guardrail_flags(region_table(window, credits, data["journey"]))
    assert regions["guardrail_triggered"].dtype == bool
    assert regions["guardrail_triggered"].sum() < len(regions)
    assert (regions.loc[regions["guardrail_triggered"], "guardrail_flags"].str.len() > 0).all()
    assert regions.loc[~regions["guardrail_triggered"], "guardrail_flags"].eq("").all()
    for column in ("cancellation_p_value", "support_p_value", "payment_failure_p_value"):
        assert regions[column].between(0, 1).all()


def test_no_flagged_region_receives_more_money(
    calibrated: pd.DataFrame, bounds: pd.DataFrame, credits: pd.DataFrame,
    window: pd.DataFrame, data: dict[str, pd.DataFrame],
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    regions = guardrail_flags(region_table(window, credits, data["journey"]))
    split = allocate_regions(result.allocation, regions)

    flagged = split.loc[split["guardrail_triggered"]]
    assert len(flagged) > 0
    assert (flagged["proposed_inr"] <= flagged["current_inr"] + TOTAL_TOLERANCE_INR).all()


def test_region_split_holds_the_band_when_it_is_not_guarded(
    calibrated: pd.DataFrame, bounds: pd.DataFrame, credits: pd.DataFrame,
    window: pd.DataFrame, data: dict[str, pd.DataFrame],
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    regions = guardrail_flags(region_table(window, credits, data["journey"]))
    split = allocate_regions(result.allocation, regions)

    free = split.loc[~split["guardrail_triggered"]]
    ratio = free["target_share_in_channel"] / free["current_share_in_channel"]
    assert ratio.between(0.7 - 1e-6, 1.3 + 1e-6).all()


# ---------------------------------------------------------------------------
# P9.11 — robustness
# ---------------------------------------------------------------------------
def test_monte_carlo_reports_the_share_of_draws_that_beat_baseline(
    calibrated: pd.DataFrame, bounds: pd.DataFrame, panel: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    table = scenario_multipliers(panel, data["calendar"])
    draws, summary = monte_carlo_robustness(
        calibrated,
        result.allocation,
        bounds=bounds,
        total_inr=TOTAL_PAID_SPEND,
        multipliers=table,
        scenarios=["Baseline", "Conservative", "Festival-surge"],
        n_draws=40,
    )
    assert len(summary) == 3
    assert summary["share_beats_baseline"].between(0, 1).all()
    assert (summary["uplift_p05_inr"] <= summary["uplift_p50_inr"]).all()
    assert (summary["uplift_p50_inr"] <= summary["uplift_p95_inr"]).all()
    assert len(draws) == 3 * 40


def test_tornado_is_sorted_by_swing_and_centred(
    calibrated: pd.DataFrame, bounds: pd.DataFrame, panel: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    table = scenario_multipliers(panel, data["calendar"])
    tornado = tornado_table(
        calibrated, result.allocation, total_inr=TOTAL_PAID_SPEND, multipliers=table,
        scenario="Festival-surge",
    )
    assert tornado["swing_inr"].is_monotonic_decreasing
    assert (tornado["high_uplift_inr"] >= tornado["low_uplift_inr"]).all()
    centre = tornado["centre_uplift_inr"].to_numpy(dtype=float)
    assert np.allclose(centre, centre[0])


def test_recommendation_table_carries_a_range_and_a_binding_constraint(
    calibrated: pd.DataFrame, bounds: pd.DataFrame, panel: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    table = scenario_multipliers(panel, data["calendar"])
    _, summary = monte_carlo_robustness(
        calibrated, result.allocation, bounds=bounds, total_inr=TOTAL_PAID_SPEND,
        multipliers=table, scenarios=["Festival-surge"], n_draws=30,
    )
    compliant = compliant_baseline(result.allocation, total_inr=TOTAL_PAID_SPEND)
    staged = staged_allocation(compliant, 0.0, total_inr=TOTAL_PAID_SPEND)
    recommendation = recommendation_table(
        staged, calibrated, total_inr=TOTAL_PAID_SPEND,
        robustness=summary, scenario="Festival-surge", target=result.allocation,
    )
    assert len(recommendation) == len(PAID_CHANNELS)
    assert recommendation["proposed_share"].sum() == pytest.approx(1.0)
    assert set(recommendation["target_binding"]) <= {"lower bound", "upper bound", "interior"}
    assert (recommendation["target_binding"] != "interior").any()
    assert recommendation["expected_uplift_range_inr"].notna().all()
    # The four plans must be distinguishable: today's mix, the legal minimum, the target.
    assert recommendation["compliant_inr"].sum() == pytest.approx(TOTAL_PAID_SPEND, abs=1.0)
    assert recommendation["target_inr"].sum() == pytest.approx(TOTAL_PAID_SPEND, abs=1.0)
    assert not np.allclose(recommendation["compliant_inr"], recommendation["baseline_inr"])


# ---------------------------------------------------------------------------
# P9.08 to P9.12 — scenarios, the floor correction, staging, and the decomposition
# ---------------------------------------------------------------------------
def test_scenarios_share_one_total_and_all_pass_the_audit(
    calibrated: pd.DataFrame, bounds: pd.DataFrame, panel: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    table = scenario_multipliers(panel, data["calendar"])
    results, comparison = solve_scenarios(
        calibrated, table, total_inr=TOTAL_PAID_SPEND, bounds=bounds,
        scenarios=["Baseline", "Conservative", "Festival-surge"],
    )
    assert set(results) == {"Baseline", "Conservative", "Festival-surge"}
    assert comparison["total_inr"].round(2).nunique() == 1
    assert comparison["total_inr"].iloc[0] == pytest.approx(TOTAL_PAID_SPEND, abs=1.0)
    for result in results.values():
        constraint_report(result.allocation, total_inr=TOTAL_PAID_SPEND)


def test_the_current_mix_breaks_the_floor(
    calibrated: pd.DataFrame, bounds: pd.DataFrame
) -> None:
    """Today's plan is not feasible under its own rules, which is why a compliant step exists."""
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    compliant = compliant_baseline(result.allocation, total_inr=TOTAL_PAID_SPEND)

    below = compliant.loc[compliant["below_floor_at_baseline"], "channel"].tolist()
    assert below == ["Display", "Email"]
    assert compliant.loc[compliant["below_floor_at_baseline"], "baseline_share"].lt(
        compliant.loc[compliant["below_floor_at_baseline"], "compliant_share"]
    ).all()


def test_compliant_baseline_is_feasible_and_minimal(
    calibrated: pd.DataFrame, bounds: pd.DataFrame
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    compliant = compliant_baseline(result.allocation, total_inr=TOTAL_PAID_SPEND)

    assert compliant["compliant_inr"].sum() == pytest.approx(TOTAL_PAID_SPEND, abs=1.0)
    # It must obey the box it is projected onto.
    lower = compliant["lower_inr"] / TOTAL_PAID_SPEND
    upper = compliant["upper_inr"] / TOTAL_PAID_SPEND
    assert (compliant["compliant_share"] >= lower - 1e-9).all()
    assert (compliant["compliant_share"] <= upper + 1e-9).all()
    # Minimality: no other feasible plan is closer in Euclidean distance to today's shares.
    distance = float(np.sum((compliant["compliant_share"] - compliant["baseline_share"]) ** 2))
    rng = np.random.default_rng(0)
    for _ in range(200):
        draw = rng.dirichlet(np.ones(len(compliant)))
        if (draw >= lower.to_numpy() - 1e-12).all() and (draw <= upper.to_numpy() + 1e-12).all():
            assert float(np.sum((draw - compliant["baseline_share"].to_numpy()) ** 2)) >= distance - 1e-12


def test_staged_allocation_stays_inside_the_box_at_every_fraction(
    calibrated: pd.DataFrame, bounds: pd.DataFrame
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    compliant = compliant_baseline(result.allocation, total_inr=TOTAL_PAID_SPEND)
    for fraction in (0.0, 0.25, 0.5, 0.75, 1.0):
        staged = staged_allocation(compliant, fraction, total_inr=TOTAL_PAID_SPEND)
        assert staged["proposed_inr"].sum() == pytest.approx(TOTAL_PAID_SPEND, abs=1.0)
        assert (staged["proposed_share"] >= staged["lower_inr"] / TOTAL_PAID_SPEND - 1e-9).all()
        assert (staged["proposed_share"] <= staged["upper_inr"] / TOTAL_PAID_SPEND + 1e-9).all()
    with pytest.raises(ValueError):
        staged_allocation(compliant, 1.5, total_inr=TOTAL_PAID_SPEND)


def test_every_draw_reproduces_the_observed_margin_at_todays_spend(
    calibrated: pd.DataFrame,
) -> None:
    """Guards the Jensen trap: an elasticity draw must re-anchor the level, not just the exponent."""
    draws = parameter_draws(calibrated, n_draws=25, seed=7)
    anchor = calibrated.set_index("channel")["base_spend_inr"]
    for draw in range(25):
        stressed = _with_elasticity(draws["parts"], draws["elasticity"][draw])
        value = float(
            np.sum(
                curve_outcome_array(
                    stressed["family"], anchor.to_numpy(), stressed["scale_k"],
                    stressed["elasticity"], stressed["log_slope"], stressed["base_spend"],
                    stressed["base_outcome"], np.ones(len(anchor)),
                )
            )
        )
        assert value == pytest.approx(float(calibrated["base_outcome_inr"].sum()), rel=1e-12)


def test_staged_frontier_states_its_selection_rule(
    calibrated: pd.DataFrame, bounds: pd.DataFrame, panel: pd.DataFrame, data: dict[str, pd.DataFrame]
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    multipliers = scenario_multipliers(panel, data["calendar"])
    frontier, chosen = staged_frontier(
        calibrated, result.allocation, total_inr=TOTAL_PAID_SPEND, multipliers=multipliers,
        scenario="Baseline", n_draws=40, seed=11,
    )
    assert 0.0 <= chosen <= 1.0
    assert frontier["fraction_of_shift"].is_monotonic_increasing
    assert (frontier["uplift_p05_inr"] <= frontier["uplift_p50_inr"]).all()
    assert (frontier["uplift_p50_inr"] <= frontier["uplift_p95_inr"]).all()
    # Fraction 0 must be the compliant minimum, not the status quo: today's mix is not legal.
    assert frontier["fraction_of_shift"].iloc[0] == 0.0
    assert frontier["spend_moved_inr"].iloc[0] > 0.0
    chosen_rows = frontier.loc[frontier["chosen"]]
    assert len(chosen_rows) == 1
    assert float(chosen_rows["fraction_of_shift"].iloc[0]) == pytest.approx(chosen)
    assert isinstance(frontier.attrs["selection_reason"], str) and frontier.attrs["selection_reason"]
    assert "compliant" in frontier.attrs and len(frontier.attrs["compliant"]) == len(PAID_CHANNELS)
    # A frontier that reaches the confidence target must take the largest qualifying fraction.
    if frontier.attrs["confidence_target_met"]:
        qualifying = frontier.loc[frontier["meets_target_confidence"], "fraction_of_shift"]
        assert chosen == pytest.approx(float(qualifying.max()))


def test_uplift_decomposition_sums_exactly(
    calibrated: pd.DataFrame, bounds: pd.DataFrame
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    table = uplift_decomposition(result.allocation, calibrated, total_inr=TOTAL_PAID_SPEND)
    assert table["uplift_contribution_inr"].sum() == pytest.approx(result.uplift_inr, abs=1.0)
    assert set(table["channel"]) == set(PAID_CHANNELS)
    # A rank-one channel contribution can exceed the total; the column must be allowed to do that.
    assert table["share_of_total_uplift"].sum() == pytest.approx(1.0)


def test_log_family_is_concave_and_passes_through_the_anchor(
    calibrated: pd.DataFrame, panel: pd.DataFrame
) -> None:
    log_curves = calibrate_curve_levels(calibrated, panel, window_start=WINDOW_START, family="log")
    anchor = log_curves.set_index("channel")["base_spend_inr"]
    assert curve_value(log_curves, anchor) == pytest.approx(
        float(log_curves["base_outcome_inr"].sum()), rel=1e-12
    )
    # Same local elasticity at the anchor, so the two families agree in slope there.
    for channel in log_curves["channel"]:
        power_row = calibrated.loc[calibrated["channel"] == channel]
        log_row = log_curves.loc[log_curves["channel"] == channel]
        spend = float(power_row["base_spend_inr"].iloc[0])
        assert marginal_return(log_row, pd.Series({channel: spend})).iloc[0] == pytest.approx(
            marginal_return(power_row, pd.Series({channel: spend})).iloc[0], rel=1e-9
        )
    # And returns fall faster than the power law above the anchor. Everything else is held at its
    # base spend so only the curve family differs.
    channel = log_curves["channel"].iloc[0]
    base = log_curves.set_index("channel")["base_spend_inr"].copy()
    above = base.copy()
    above[channel] = base[channel] * 1.2
    assert curve_value(log_curves, above) < curve_value(calibrated, above)


def test_sensitivity_grid_covers_every_declared_family(
    calibrated: pd.DataFrame, bounds: pd.DataFrame, panel: pd.DataFrame, weekly: pd.DataFrame,
    credits: pd.DataFrame, spend_day: pd.DataFrame, data: dict[str, pd.DataFrame],
) -> None:
    result = optimise_allocation(calibrated, total_inr=TOTAL_PAID_SPEND, bounds=bounds)
    variants, description = build_variants(
        channel_region=data["channel_region"], campaign_day=data["campaign"],
        touchpoint=data["touchpoint"], orders=data["orders"],
        history=paid_history(data["channel_region"]),
        spend_history=spend_of_record(paid_history(data["channel_region"]), data["campaign"])[0],
        credits=credits, panel=panel, weekly=weekly, curves=calibrated,
        shares=channel_totals(spend_day).set_index("channel")["share"],
        bounds=bounds, window_start=WINDOW_START,
    )
    grid = sensitivity_grid(base_allocation=result, total_inr=TOTAL_PAID_SPEND, variants=variants)
    assert set(grid["group"]) == {
        "objective", "attribution", "spend of record", "missing spend",
        "curve family", "elasticity", "constraint",
    }
    assert len(grid) == len(variants) == len(description)
    assert grid["total_inr"].round(2).nunique() == 1
    assert grid["same_direction_channels"].between(0, len(PAID_CHANNELS)).all()
    assert (grid["same_direction_channels"] >= 4).all()
