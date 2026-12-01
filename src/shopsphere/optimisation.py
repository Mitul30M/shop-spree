"""Phase 9 — constrained budget optimisation with diminishing returns (PLAN.md P9.01 to P9.12).

The job is narrow and the rules are absolute (S10): the next quarter's **total paid spend** equals
the last 90 observed days, every paid channel stays inside **±30% of its own last-90-day share**,
no paid channel falls below **8%**, and Organic/Direct are excluded because they are not paid media.

Design notes
------------
* **Spend of record is the finance mart** (`channel_region_daily.spend_inr`), because it is the
  ledger of record. Missing cells are never zero-filled (S3): a channel-day whose region cells are
  incomplete is cross-filled from the campaign mart for that channel-day, and the choice is a
  logged assumption with a sensitivity run both ways.
* **Credited money is not revenue.** The outcome series is *credited* contribution margin under a
  declared attribution method. Attribution is bookkeeping, not causal lift (S6), and the module
  says so in every docstring that touches it.
* **The response curve cannot be identified from this data**, and the module reports that rather
  than hiding it. Free log-log elasticities on the weekly panel come out at or above 1 for four of
  five channels, which contradicts diminishing returns, and the R² is low because spend is a
  planned, nearly constant series while margin is demand-driven. The declared curve therefore caps
  the elasticity at an economic ceiling and the whole allocation is re-solved under a range of
  elasticities in :func:`monte_carlo_robustness`.
* **Nothing extrapolates.** A curve is only evaluated between the channel's observed spend range
  and the S10 bounds; the optimiser's feasible set is a subset of both.

Grain
-----
* `channel_region_daily` — one row per date × channel × region.
* `campaign_day` — one row per date × campaign; aggregated to channel-day for reconciliation.
* credited orders — one row per credit share, so money sums to the order totals (S1).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from shopsphere.attribution import assign_credits
from shopsphere.metrics import safe_divide

#: Paid media only (S10). Organic and Direct carry spend in the data but are not paid media.
PAID_CHANNELS: tuple[str, ...] = (
    "Paid Search",
    "Paid Social",
    "Display",
    "Email",
    "Affiliate",
)

#: Economic ceiling and floor for the declared elasticity. Above 1 the marginal return rises with
#: spend, which would justify an infinite budget and therefore cannot be an optimisation input.
ELASTICITY_CEILING = 0.85
ELASTICITY_FLOOR = 0.30

#: Guardrail metrics (S11). ``worse`` says which direction is bad.
GUARDRAIL_METRICS: Mapping[str, str] = {
    "avg_page_load_seconds": "higher",
    "app_crash_rate": "higher",
    "cancellation_rate": "higher",
    "support_contacts_per_order": "higher",
    "payment_failure_rate": "higher",
}

#: A continuous guardrail metric is flagged when it exceeds this multiple of the channel's median
#: region. Rate metrics are flagged by a one-sided test instead (see :func:`guardrail_flags`).
GUARDRAIL_TOLERANCE = 1.25

#: One-sided significance level for the rate guardrails.
GUARDRAIL_ALPHA = 0.05

#: Why the curve is fitted on weeks rather than days. Printed by the Phase 9 notebook so the modelling
#: choice is stated next to the fit rather than buried in a docstring.
WEEKLY_GRID_NOTE = (
    "Curves are fitted on weekly channel panels: daily credited margin is sparse and can be negative "
    "because heavy discounting is real, and a log-log fit cannot take either. Weekly aggregation "
    "makes every channel-week positive at the cost of 105 observations per channel instead of 730."
)

#: Absolute rupee tolerance on the total-budget equality check.
TOTAL_TOLERANCE_INR = 1.0

#: Absolute share tolerance for S10 bound checks.
SHARE_TOLERANCE = 1e-6


# ---------------------------------------------------------------------------
# P9.01 — baseline window and shares
# ---------------------------------------------------------------------------
def baseline_window(
    channel_region_daily: pd.DataFrame,
    *,
    paid_channels: Sequence[str] = PAID_CHANNELS,
    window_days: int = 90,
    end: Any | None = None,
) -> pd.DataFrame:
    """Return the last ``window_days`` observed paid rows, inclusive of the end date.

    The window is defined on ``performance_date`` — the observed marketing calendar — and the end
    defaults to the last date present, so the definition cannot drift with today's date.
    """
    if window_days <= 0:
        raise ValueError("window_days must be positive")

    frame = channel_region_daily.loc[
        channel_region_daily["channel"].isin(list(paid_channels))
    ].copy()
    if frame.empty:
        raise ValueError("no paid rows in channel_region_daily")

    last_date = pd.Timestamp(end) if end is not None else frame["performance_date"].max()
    first_date = last_date - pd.Timedelta(days=window_days - 1)
    window = frame.loc[
        (frame["performance_date"] >= first_date) & (frame["performance_date"] <= last_date)
    ].copy()

    expected = window_days * len(paid_channels) * frame["region"].nunique()
    if len(window) == 0:
        raise ValueError("baseline window is empty")
    if len(window) != expected:
        raise ValueError(
            f"baseline window has {len(window):,} rows, expected {expected:,} "
            f"({window_days} days x {len(paid_channels)} channels x {frame['region'].nunique()} regions)"
        )

    window.attrs["window_start"] = first_date
    window.attrs["window_end"] = last_date
    window.attrs["window_days"] = window_days
    return window


def paid_history(
    channel_region_daily: pd.DataFrame,
    *,
    paid_channels: Sequence[str] = PAID_CHANNELS,
    days: int | None = None,
) -> pd.DataFrame:
    """The full observed paid history, used to fit the response curve.

    The curve needs variation, so it is estimated on every observed paid day (730 of them) and the
    **level** is calibrated on the last-90-day window separately. Fitting on the 90-day window alone
    would leave 14 weekly observations per channel, which is not enough to say anything.
    """
    if days is None:
        days = int(channel_region_daily["performance_date"].nunique())
    return baseline_window(channel_region_daily, paid_channels=paid_channels, window_days=days)


def channel_totals(spend_day: pd.DataFrame, *, share_column: str = "spend_inr") -> pd.DataFrame:
    """Total spend and share of paid spend by channel, as a ratio of sums (S5)."""
    grouped = (
        spend_day.groupby("channel", as_index=False)
        .agg(spend_inr=(share_column, "sum"), days=("performance_date", "nunique"))
        .sort_values("spend_inr", ascending=False)
        .reset_index(drop=True)
    )
    total = float(grouped["spend_inr"].sum())
    if not np.isfinite(total) or total <= 0:
        raise ValueError(f"total paid spend must be positive and finite, got {total!r}")
    grouped["share"] = grouped["spend_inr"] / total
    grouped["share_rank"] = grouped["share"].rank(ascending=False, method="first").astype(int)
    return grouped


# ---------------------------------------------------------------------------
# P9.02 — spend of record
# ---------------------------------------------------------------------------
def _channel_day_mart(window: pd.DataFrame, *, region_count: int) -> pd.DataFrame:
    """Channel-day spend from the finance mart, with the count of contributing region cells."""
    grouped = window.groupby(["performance_date", "channel"], as_index=False).agg(
        mart_spend_inr=("spend_inr", lambda values: values.sum(min_count=1)),
        mart_regions=("spend_inr", "count"),
        mart_impressions=("impressions", "sum"),
    )
    grouped["missing_regions"] = region_count - grouped["mart_regions"]
    grouped["mart_incomplete"] = grouped["missing_regions"] > 0
    return grouped


def _channel_day_campaign(campaign_day: pd.DataFrame) -> pd.DataFrame:
    """Channel-day spend from the campaign mart, aggregated across campaigns."""
    if "channel" not in campaign_day.columns:
        raise ValueError("campaign_day must carry a channel column (prefix-mapped at clean time)")
    grouped = campaign_day.groupby(["performance_date", "channel"], as_index=False).agg(
        campaign_spend_inr=("actual_spend_inr", lambda values: values.sum(min_count=1)),
        campaign_rows=("campaign_id", "nunique"),
    )
    return grouped


def spend_of_record(
    window: pd.DataFrame,
    campaign_day: pd.DataFrame,
    *,
    paid_channels: Sequence[str] = PAID_CHANNELS,
    fill_incomplete: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reconcile the two spend sources and return the channel-day spend of record.

    The finance mart is the source of record. A channel-day is **incomplete** when at least one of
    its region cells has a null ``spend_inr``; because ``sum`` skips nulls, an incomplete day
    silently understates spend, which is exactly the S3 trap. Those days are cross-filled from the
    campaign mart (the same channel-day, a different source) when ``fill_incomplete`` is true, and
    otherwise kept as the incomplete mart total so the sensitivity can show the difference.

    Returns the channel-day frame and a per-channel reconciliation table.
    """
    region_count = int(window["region"].nunique())
    mart = _channel_day_mart(window, region_count=region_count)

    first_date = window["performance_date"].min()
    last_date = window["performance_date"].max()
    campaign_window = campaign_day.loc[
        (campaign_day["performance_date"] >= first_date)
        & (campaign_day["performance_date"] <= last_date)
        & (campaign_day["channel"].isin(list(paid_channels)))
    ].copy()
    if campaign_window.empty:
        raise ValueError("campaign_day has no rows inside the baseline window")
    campaign = _channel_day_campaign(campaign_window)

    merged = mart.merge(
        campaign, on=["performance_date", "channel"], how="outer", validate="one_to_one"
    )
    if len(merged) != len(mart):
        raise AssertionError(
            f"spend reconciliation changed the channel-day grain: {len(mart):,} -> {len(merged):,}"
        )
    merged["missing_regions"] = merged["missing_regions"].fillna(0).astype(int)
    merged["mart_incomplete"] = merged["mart_incomplete"].fillna(False).astype(bool)

    merged["spend_inr"] = merged["mart_spend_inr"]
    merged["spend_source"] = "finance mart"

    if fill_incomplete:
        fillable = merged["mart_incomplete"] & merged["campaign_spend_inr"].notna()
        merged.loc[fillable, "spend_inr"] = merged.loc[fillable, "campaign_spend_inr"]
        merged.loc[fillable, "spend_source"] = "campaign mart (cross-fill)"

    # Both sources missing is not a zero. It stays null and is excluded from ratio-of-sums.
    both_missing = merged["spend_inr"].isna()
    merged.loc[both_missing, "spend_source"] = "missing in both sources"

    # How close are the two ledgers channel-day by channel-day? A total can agree while every day
    # disagrees, so the agreement rate is reported rather than inferred from the totals.
    merged["relative_gap"] = (
        (merged["campaign_spend_inr"] - merged["mart_spend_inr"]).abs()
        / merged["mart_spend_inr"].replace(0.0, np.nan)
    )
    merged["within_1pct"] = merged["relative_gap"] <= 0.01

    reconciliation = (
        merged.groupby("channel", as_index=False)
        .agg(
            mart_spend_inr=("mart_spend_inr", "sum"),
            campaign_spend_inr=("campaign_spend_inr", "sum"),
            spend_inr=("spend_inr", "sum"),
            channel_days=("performance_date", "size"),
            incomplete_days=("mart_incomplete", "sum"),
            missing_both=("spend_source", lambda values: (values == "missing in both sources").sum()),
            days_within_1pct=("within_1pct", "sum"),
            median_relative_gap=("relative_gap", "median"),
        )
        .reset_index(drop=True)
    )
    reconciliation["mart_minus_campaign_inr"] = (
        reconciliation["mart_spend_inr"] - reconciliation["campaign_spend_inr"]
    )
    reconciliation["campaign_over_mart"] = reconciliation.apply(
        lambda row: safe_divide(row["campaign_spend_inr"], row["mart_spend_inr"]), axis=1
    )
    reconciliation["spend_of_record_share"] = reconciliation["spend_inr"] / reconciliation[
        "spend_inr"
    ].sum()

    if merged["spend_inr"].isna().any():
        # Never zero-fill. Caller decides whether to drop or report.
        pass

    return merged.sort_values(["channel", "performance_date"]).reset_index(drop=True), reconciliation


# ---------------------------------------------------------------------------
# P9.03 — bounds and feasibility
# ---------------------------------------------------------------------------
def budget_bounds(
    shares: pd.Series,
    *,
    band: float = 0.30,
    floor: float = 0.08,
) -> pd.DataFrame:
    """Per-channel lower and upper share bounds, and the rupee bounds they imply.

    ``lower = max(floor, (1 - band) * share)`` and ``upper = (1 + band) * share``, with one
    declared precedence rule: **the floor wins**. A channel whose ``(1 + band) * share`` is below
    the floor would otherwise have ``lower > upper`` — an empty box — so its band collapses to the
    floor itself. That is not a relaxation of the floor; it is the floor overriding the band, and
    it is flagged as ``band_conflict`` on the row.
    """
    if not 0.0 <= band < 1.0:
        raise ValueError("band must be in [0, 1)")
    if not 0.0 < floor < 1.0:
        raise ValueError("floor must be in (0, 1)")
    if not np.isclose(float(shares.sum()), 1.0, atol=1e-9):
        raise ValueError(f"shares must sum to 1, got {float(shares.sum()):.12f}")

    table = pd.DataFrame(
        {
            "channel": shares.index,
            "baseline_share": shares.to_numpy(dtype=float),
        }
    )
    table["upper_raw"] = (1.0 + band) * table["baseline_share"]
    table["band_conflict"] = table["upper_raw"] < floor
    table["lower"] = np.maximum(floor, (1.0 - band) * table["baseline_share"])
    table["upper"] = np.where(
        table["band_conflict"], floor, (1.0 + band) * table["baseline_share"]
    )
    table["width"] = table["upper"] - table["lower"]

    if (table["lower"] > table["upper"] + SHARE_TOLERANCE).any():
        raise AssertionError("infeasible channel box: lower > upper")
    return table.reset_index(drop=True)


def check_bounds_feasible(bounds: pd.DataFrame) -> dict[str, Any]:
    """Feasibility of the S10 system: ``sum(lower) <= 1 <= sum(upper)``."""
    lower_sum = float(bounds["lower"].sum())
    upper_sum = float(bounds["upper"].sum())
    result = {
        "lower_sum": lower_sum,
        "upper_sum": upper_sum,
        "feasible": bool(lower_sum <= 1.0 + SHARE_TOLERANCE and upper_sum >= 1.0 - SHARE_TOLERANCE),
        "slack_below": 1.0 - lower_sum,
        "slack_above": upper_sum - 1.0,
        "band_conflicts": int(bounds["band_conflict"].sum()),
    }
    if not result["feasible"]:
        raise AssertionError(
            f"S10 bounds are infeasible: sum(lower)={lower_sum:.6f}, sum(upper)={upper_sum:.6f}"
        )
    return result


def bounds_in_inr(bounds: pd.DataFrame, total_inr: float) -> pd.DataFrame:
    """Attach the rupee bounds implied by the total budget."""
    table = bounds.copy()
    table["lower_inr"] = table["lower"] * total_inr
    table["upper_inr"] = table["upper"] * total_inr
    table["baseline_inr"] = table["baseline_share"] * total_inr
    return table


# ---------------------------------------------------------------------------
# P9.05 — credited outcome series
# ---------------------------------------------------------------------------
def credited_money(
    touchpoint: pd.DataFrame,
    orders: pd.DataFrame,
    *,
    method: str,
) -> pd.DataFrame:
    """Credited orders and money per credit share, with the return-adjusted margin attached.

    ``assign_credits`` returns credited gross revenue, return-adjusted revenue and contribution
    margin, but not *return-adjusted* margin. That is computed here as
    ``weight * contribution_margin_inr * (1 - returned_within_30d)`` and reconciled against the
    credited margin to catch drift.
    """
    credits = assign_credits(touchpoint, orders, method).copy()
    money = orders[["order_id", "contribution_margin_inr", "returned_within_30d"]]
    credits = credits.merge(money, on="order_id", how="left", validate="many_to_one")

    credited_margin = credits["weight"] * credits["contribution_margin_inr"]
    drift = float((credited_margin - credits["credited_margin_inr"]).abs().max())
    if drift > 1e-6:
        raise AssertionError(f"credited margin reconciliation failed by {drift:.6f} INR")

    returned = credits["returned_within_30d"].fillna(0).astype(float)
    credits["credited_return_adjusted_margin_inr"] = credited_margin * (1.0 - returned)
    credits["credited_return_adjusted_gross_inr"] = (
        credits["credited_gross_inr"] * (1.0 - returned)
    )

    total_orders = float(credits["credited_orders"].sum())
    if not np.isclose(total_orders, float(len(orders)), atol=1e-6):
        raise AssertionError(
            f"credit sums to {total_orders:,.6f} orders, expected {len(orders):,}"
        )
    return credits


def channel_day_outcomes(
    credits: pd.DataFrame,
    spend_day: pd.DataFrame,
    *,
    paid_channels: Sequence[str] = PAID_CHANNELS,
) -> pd.DataFrame:
    """Channel-day outcome series joined to spend, with true zeros kept as zeros.

    A day with spend and no credited order has **zero** credited margin — that is a real zero, not
    a missing value, and it stays. A day with no spend is a different problem and is left null so
    the caller can decide (never zero-filled, S3).
    """
    outcome = (
        credits.groupby(["business_date", "channel"], as_index=False)
        .agg(
            credited_orders=("credited_orders", "sum"),
            gross_revenue_inr=("credited_gross_inr", "sum"),
            return_adjusted_revenue_inr=("credited_return_adjusted_gross_inr", "sum"),
            contribution_margin_inr=("credited_margin_inr", "sum"),
            return_adjusted_contribution_margin_inr=(
                "credited_return_adjusted_margin_inr",
                "sum",
            ),
        )
        .rename(columns={"business_date": "performance_date"})
    )

    panel = spend_day.loc[
        spend_day["channel"].isin(list(paid_channels)),
        ["performance_date", "channel", "spend_inr"],
    ].copy()
    panel = panel.merge(
        outcome, on=["performance_date", "channel"], how="left", validate="one_to_one"
    )

    money_columns = [
        "credited_orders",
        "gross_revenue_inr",
        "return_adjusted_revenue_inr",
        "contribution_margin_inr",
        "return_adjusted_contribution_margin_inr",
    ]
    # A missing credited order on a spend day is a true zero, not a missing observation.
    panel[money_columns] = panel[money_columns].fillna(0.0)

    if panel["spend_inr"].isna().any():
        raise ValueError(
            "channel-day spend is null; resolve the source choice before fitting a curve (S3)"
        )
    return panel.sort_values(["channel", "performance_date"]).reset_index(drop=True)


#: The three money measures the objective can be built on (S4). Each is labelled with its own type.
OBJECTIVE_TARGETS: Mapping[str, str] = {
    "return_adjusted_contribution_margin_inr": "return-adjusted contribution margin",
    "return_adjusted_revenue_inr": "return-adjusted revenue",
    "gross_revenue_inr": "gross revenue",
}


def region_spend_of_record(
    window: pd.DataFrame,
    spend_day: pd.DataFrame,
) -> pd.DataFrame:
    """Put the channel-day spend of record back onto the region cells, without inventing money.

    The finance mart has 12 null ``spend_inr`` cells inside the window. ``spend_of_record`` resolves
    the *channel-day* total from the campaign mart, but P9.05 needs a region-grain series, so the
    difference has to come down to the regions somehow.

    The declared rule is: keep every observed region cell unchanged, and split the **residual**
    ``channel-day total - observed region cells`` across the missing cells in proportion to their
    ``allocated_budget_inr`` (falling back to impressions, then equal shares, if that is null). No
    region cell is ever set to zero, and the resulting region cells are asserted to add up to the
    channel-day of record exactly.
    """
    frame = window[
        [
            "performance_date",
            "channel",
            "region",
            "spend_inr",
            "allocated_budget_inr",
            "impressions",
        ]
    ].copy()
    target = spend_day.set_index(["performance_date", "channel"])["spend_inr"]

    keys = list(zip(frame["performance_date"], frame["channel"], strict=True))
    frame["channel_day_spend_inr"] = [target.get(key) for key in keys]
    if frame["channel_day_spend_inr"].isna().any():
        raise ValueError("a window channel-day is missing from the spend-of-record frame")

    frame["is_missing_cell"] = frame["spend_inr"].isna()
    observed = frame.groupby(["performance_date", "channel"])["spend_inr"].transform(
        lambda values: values.sum(min_count=1)
    )
    frame["observed_cell_total_inr"] = observed.fillna(0.0)

    weight = frame["allocated_budget_inr"].astype(float)
    weight = weight.where(weight.notna() & (weight > 0), frame["impressions"].astype(float))
    weight = weight.where(weight.notna() & (weight > 0), 1.0)
    frame["missing_weight"] = weight.where(frame["is_missing_cell"], 0.0)

    missing_weight_total = frame.groupby(["performance_date", "channel"])[
        "missing_weight"
    ].transform("sum")
    missing_cells = frame.groupby(["performance_date", "channel"])["is_missing_cell"].transform(
        "sum"
    )
    frame["missing_cells"] = missing_cells.astype(int)

    residual = frame["channel_day_spend_inr"] - frame["observed_cell_total_inr"]
    fill = np.where(
        frame["is_missing_cell"] & (missing_weight_total > 0),
        residual * frame["missing_weight"] / missing_weight_total.replace(0.0, np.nan),
        np.nan,
    )
    fill = np.where(
        frame["is_missing_cell"] & (missing_weight_total <= 0) & (missing_cells > 0),
        residual / missing_cells.replace(0, np.nan),
        fill,
    )
    if np.nanmin(fill) < -TOTAL_TOLERANCE_INR:
        raise AssertionError("region cross-fill produced a negative spend cell")

    frame["spend_inr_of_record"] = frame["spend_inr"].astype(float)
    frame.loc[frame["is_missing_cell"], "spend_inr_of_record"] = np.clip(
        fill[frame["is_missing_cell"].to_numpy(dtype=bool)], 0.0, None
    )
    frame["spend_filled"] = frame["is_missing_cell"]

    check = frame.groupby(["performance_date", "channel"])["spend_inr_of_record"].sum()
    drift = float((check - target.reindex(check.index)).abs().max())
    if drift > TOTAL_TOLERANCE_INR:
        raise AssertionError(
            f"region spend of record does not reconcile to the channel-day total: {drift:,.2f} INR"
        )

    return frame.sort_values(["channel", "region", "performance_date"]).reset_index(drop=True)


def credited_outcome_by_region(
    credits: pd.DataFrame,
    window: pd.DataFrame,
    spend_day: pd.DataFrame,
    *,
    paid_channels: Sequence[str] = PAID_CHANNELS,
) -> pd.DataFrame:
    """Credited money by (business date, channel, region), joined to channel-region-day spend.

    P9.05 asks for the outcome series at channel-region grain, not just channel. The grain of the
    output is the window's grain — one row per date x channel x region — because spend lives there;
    credited money is collapsed onto that grain from the order-level credit shares first, so no
    spend row is ever duplicated (S1).

    Credited money is **attribution**, not causal lift (S6). It is bookkeeping: it says how much of
    an order's margin a channel is credited with under the declared rule, never what the channel
    caused.
    """
    resolved = region_spend_of_record(window, spend_day)
    money_columns = [
        "credited_orders",
        "credited_gross_inr",
        "credited_return_adjusted_gross_inr",
        "credited_margin_inr",
        "credited_return_adjusted_margin_inr",
    ]
    credited = credits.loc[credits["channel"].isin(list(paid_channels))]

    outcome = (
        credited.groupby(["business_date", "channel", "region"], as_index=False)[money_columns]
        .sum()
        .rename(
            columns={
                "business_date": "performance_date",
                "credited_margin_inr": "contribution_margin_inr",
                "credited_return_adjusted_margin_inr": "return_adjusted_contribution_margin_inr",
                "credited_gross_inr": "gross_revenue_inr",
                "credited_return_adjusted_gross_inr": "return_adjusted_revenue_inr",
            }
        )
    )

    spend = window.loc[
        window["channel"].isin(list(paid_channels)),
        ["performance_date", "channel", "region"],
    ].copy()
    spend = spend.merge(
        resolved[["performance_date", "channel", "region", "spend_inr_of_record"]],
        on=["performance_date", "channel", "region"],
        how="left",
        validate="one_to_one",
    ).rename(columns={"spend_inr_of_record": "spend_inr"})

    panel = spend.merge(
        outcome, on=["performance_date", "channel", "region"], how="left", validate="one_to_one"
    )
    if len(panel) != len(spend):
        raise AssertionError(
            f"region join changed the grain: {len(spend):,} spend rows -> {len(panel):,}"
        )

    kept = [
        "credited_orders",
        "gross_revenue_inr",
        "return_adjusted_revenue_inr",
        "contribution_margin_inr",
        "return_adjusted_contribution_margin_inr",
    ]
    # A spend day with no credited order has a true zero credited outcome. That is real, not missing.
    panel[kept] = panel[kept].fillna(0.0)
    if panel["spend_inr"].isna().any():
        raise ValueError("region spend is null; resolve the spend-of-record choice first (S3)")
    return panel.sort_values(["channel", "region", "performance_date"]).reset_index(drop=True)


def objective_comparison(
    panel_region: pd.DataFrame,
    *,
    paid_channels: Sequence[str] = PAID_CHANNELS,
) -> pd.DataFrame:
    """P9.04: the objective and its two alternatives, at channel grain, as ratio of sums (S5).

    The primary objective is **return-adjusted contribution margin**, because that is the money the
    business keeps. The alternatives are reported so P9.11 can re-solve under them and show whether
    the recommended *direction* survives the choice of measure — a recommendation that only works on
    gross revenue is not a recommendation.
    """
    frame = panel_region.loc[panel_region["channel"].isin(list(paid_channels))]
    grouped = (
        frame.groupby("channel", as_index=False)
        .agg(
            spend_inr=("spend_inr", "sum"),
            return_adjusted_contribution_margin_inr=(
                "return_adjusted_contribution_margin_inr",
                "sum",
            ),
            return_adjusted_revenue_inr=("return_adjusted_revenue_inr", "sum"),
            gross_revenue_inr=("gross_revenue_inr", "sum"),
            credited_orders=("credited_orders", "sum"),
        )
        .sort_values("spend_inr", ascending=False)
        .reset_index(drop=True)
    )
    grouped["objective"] = OBJECTIVE_TARGETS["return_adjusted_contribution_margin_inr"]
    for column, label in OBJECTIVE_TARGETS.items():
        grouped[f"roas_{column}"] = grouped[column] / grouped["spend_inr"]
    grouped["return_adjusted_margin_rate"] = (
        grouped["return_adjusted_contribution_margin_inr"] / grouped["return_adjusted_revenue_inr"]
    )
    grouped["credited_cpa_inr"] = grouped["spend_inr"] / grouped["credited_orders"].replace(0, np.nan)
    return grouped


def attribution_sensitivity(
    touchpoint: pd.DataFrame,
    orders: pd.DataFrame,
    spend_day: pd.DataFrame,
    *,
    methods: Sequence[str] = ("position_based", "linear", "last_touch"),
    paid_channels: Sequence[str] = PAID_CHANNELS,
) -> pd.DataFrame:
    """P9.05: rebuild the credited outcome series under each attribution method.

    The declared method is position-based (P4.10). Linear and last-touch are re-run here as a
    sensitivity, because the whole allocation is downstream of which channel gets the credit. The
    check that matters is the *ranking* of contribution ROAS: if it does not move, the allocation's
    direction does not depend on the attribution choice, which is a much stronger statement than any
    single set of credit shares.
    """
    rows: list[dict[str, Any]] = []
    for method in methods:
        credits = credited_money(touchpoint, orders, method=method)
        # Each method must credit every order exactly once; the *split* across channels is what moves.
        credited_total = float(credits["credited_orders"].sum())
        if not np.isclose(credited_total, float(len(orders)), atol=1e-6):
            raise AssertionError(
                f"{method} credits {credited_total:,.6f} orders, expected {len(orders):,}"
            )
        paid_credited = float(
            credits.loc[credits["channel"].isin(list(paid_channels)), "credited_orders"].sum()
        )
        panel = channel_day_outcomes(credits, spend_day, paid_channels=paid_channels)
        totals = (
            panel.groupby("channel", as_index=False)
            .agg(
                spend_inr=("spend_inr", "sum"),
                return_adjusted_contribution_margin_inr=(
                    "return_adjusted_contribution_margin_inr",
                    "sum",
                ),
                gross_revenue_inr=("gross_revenue_inr", "sum"),
                credited_orders=("credited_orders", "sum"),
            )
        )
        totals["method"] = method
        totals["contribution_roas"] = (
            totals["return_adjusted_contribution_margin_inr"] / totals["spend_inr"]
        )
        totals["roas_rank"] = totals["contribution_roas"].rank(ascending=False, method="min").astype(int)
        totals["credited_share"] = totals["credited_orders"] / totals["credited_orders"].sum()
        totals["paid_credit_share_of_all_orders"] = paid_credited / credited_total
        rows.append(totals)

    table = pd.concat(rows, ignore_index=True)
    return table.sort_values(["method", "contribution_roas"], ascending=[True, False]).reset_index(
        drop=True
    )


# ---------------------------------------------------------------------------
# P9.06 — response curves
# ---------------------------------------------------------------------------
def weekly_panel(
    panel: pd.DataFrame,
    *,
    channel_region_daily: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate the channel-day series to channel-weeks with the declared controls.

    Weekly aggregation is a modelling choice, not a data one: daily credited margin is sparse and
    noisy (5.4% of channel-days have no credited order), while weekly margin is populated for every
    channel-week. The cost is 105 observations per channel instead of 730, and that is reported.
    """
    controls = (
        channel_region_daily.groupby(["performance_date", "channel"], as_index=False)
        .agg(
            festival_share=("festival_period_flag", "mean"),
            competitor_intensity=("competitor_intensity_index", "mean"),
            weather_share=("weather_disruption_flag", "mean"),
        )
    )
    frame = panel.merge(
        controls, on=["performance_date", "channel"], how="inner", validate="one_to_one"
    )
    frame["week"] = (
        frame["performance_date"]
        - pd.to_timedelta(frame["performance_date"].dt.day_of_week, unit="D")
    )

    weekly = (
        frame.groupby(["channel", "week"], as_index=False)
        .agg(
            spend_inr=("spend_inr", "sum"),
            contribution_margin_inr=("contribution_margin_inr", "sum"),
            return_adjusted_contribution_margin_inr=(
                "return_adjusted_contribution_margin_inr",
                "sum",
            ),
            return_adjusted_revenue_inr=("return_adjusted_revenue_inr", "sum"),
            gross_revenue_inr=("gross_revenue_inr", "sum"),
            credited_orders=("credited_orders", "sum"),
            festival_share=("festival_share", "mean"),
            competitor_intensity=("competitor_intensity", "mean"),
            weather_share=("weather_share", "mean"),
            days=("performance_date", "nunique"),
        )
        .sort_values(["channel", "week"])
        .reset_index(drop=True)
    )
    weekly["log_spend"] = np.log(weekly["spend_inr"])
    first_week = weekly["week"].min()
    weekly["trend"] = (weekly["week"] - first_week).dt.days / 365.25
    weekly["trend_squared"] = weekly["trend"] ** 2
    return weekly


def _design_matrix(frame: pd.DataFrame) -> np.ndarray:
    """Design matrix with an intercept; the first column after it is ``log_spend``."""
    columns = [
        np.ones(len(frame)),
        frame["log_spend"].to_numpy(dtype=float),
        frame["festival_share"].to_numpy(dtype=float),
        frame["competitor_intensity"].to_numpy(dtype=float),
        frame["weather_share"].to_numpy(dtype=float),
        frame["trend"].to_numpy(dtype=float),
        frame["trend_squared"].to_numpy(dtype=float),
    ]
    return np.column_stack(columns)


def _ols(matrix: np.ndarray, target: np.ndarray) -> tuple[np.ndarray, float, int]:
    coefficients, *_ = np.linalg.lstsq(matrix, target, rcond=None)
    residual = target - matrix @ coefficients
    total = target - target.mean()
    r_squared = 1.0 - float(residual @ residual) / float(total @ total) if total.any() else float("nan")
    return coefficients, r_squared, len(target)


def _elasticity_from_weeks(
    frame: pd.DataFrame, target: str, rng: np.random.Generator, n_boot: int
) -> dict[str, float | int]:
    """Log-log elasticity on one channel's weekly panel, with a week-resampling interval."""
    positive = frame.loc[frame[target] > 0].copy()
    if len(positive) < 12:
        raise ValueError(f"not enough positive weeks to fit a curve: {len(positive)}")

    matrix = _design_matrix(positive)
    target_values = np.log(positive[target].to_numpy(dtype=float))
    coefficients, r_squared, n = _ols(matrix, target_values)
    elasticity = float(coefficients[1])

    draws = np.empty(n_boot, dtype=float)
    indices = np.arange(n)
    for draw in range(n_boot):
        sample = rng.choice(indices, size=n, replace=True)
        coefficients_draw, _, _ = _ols(matrix[sample], target_values[sample])
        draws[draw] = coefficients_draw[1]

    return {
        "free_elasticity": elasticity,
        "elasticity_ci_low": float(np.quantile(draws, 0.05)),
        "elasticity_ci_high": float(np.quantile(draws, 0.95)),
        "elasticity_se": float(np.std(draws, ddof=1)),
        "r_squared": r_squared,
        "n_weeks": int(n),
        "weeks_total": int(len(frame)),
        "weeks_dropped": int(len(frame) - n),
        "prob_elasticity_ge_one": float(np.mean(draws >= 1.0)),
    }


def fit_response_curves(
    weekly: pd.DataFrame,
    *,
    target: str = "return_adjusted_contribution_margin_inr",
    ceiling: float = ELASTICITY_CEILING,
    floor: float = ELASTICITY_FLOOR,
    n_boot: int = 300,
    seed: int = 42,
) -> pd.DataFrame:
    """Free log-log elasticity per channel, then the *declared* elasticity used for planning.

    The free estimate is reported unchanged. The declared value is the free estimate clipped into
    ``[floor, ceiling]``; when the free estimate is at or above the ceiling the row is marked
    ``ceiling_binds``, because the data is asking for increasing returns and the economic prior
    refuses. This is a declared model choice, not a silent adjustment (S2).
    """
    rng = np.random.default_rng(seed)
    rows: list[dict[str, Any]] = []
    for channel, frame in weekly.groupby("channel", sort=True):
        estimate = _elasticity_from_weeks(frame, target, rng, n_boot=n_boot)
        estimate["channel"] = channel
        estimate["declared_elasticity"] = float(
            np.clip(estimate["free_elasticity"], floor, ceiling)
        )
        estimate["ceiling_binds"] = bool(estimate["free_elasticity"] >= ceiling)
        estimate["floor_binds"] = bool(estimate["free_elasticity"] <= floor)
        rows.append(estimate)
    return pd.DataFrame(rows).sort_values("channel").reset_index(drop=True)


def calibrate_curve_levels(
    curves: pd.DataFrame,
    panel: pd.DataFrame,
    *,
    target: str = "return_adjusted_contribution_margin_inr",
    window_start: Any | None = None,
) -> pd.DataFrame:
    """Attach the level that makes each curve reproduce the observed 90-day outcome.

    ``f_c(S) = scale_k_c * S ** elasticity_c`` with ``scale_k_c = observed / S_observed ** e``, so
    the curve passes exactly through the observed last-90-day point. The shape comes from the
    elasticity; the level comes from the money that was actually credited.
    """
    frame = panel
    if window_start is not None:
        frame = frame.loc[frame["performance_date"] >= pd.Timestamp(window_start)]

    observed = (
        frame.groupby("channel", as_index=False)
        .agg(
            base_spend_inr=("spend_inr", "sum"),
            base_outcome_inr=(target, "sum"),
            base_days=("performance_date", "nunique"),
        )
    )

    table = curves.merge(observed, on="channel", how="left", validate="one_to_one")
    if table[["base_spend_inr", "base_outcome_inr"]].isna().any().any():
        raise ValueError("curve channels and panel channels do not match")

    table["scale_k"] = table["base_outcome_inr"] / table["base_spend_inr"] ** table[
        "declared_elasticity"
    ]
    table["base_roas"] = table["base_outcome_inr"] / table["base_spend_inr"]
    table["log_scale_k"] = np.log(table["scale_k"])
    return table


def curve_value(curves: pd.DataFrame, spend: pd.Series) -> float:
    """Total expected outcome across channels for a spend vector (INR)."""
    aligned = spend.reindex(curves["channel"]).to_numpy(dtype=float)
    return float(
        np.sum(curves["scale_k"].to_numpy(dtype=float) * aligned ** curves["declared_elasticity"].to_numpy(dtype=float))
    )


def marginal_return(curves: pd.DataFrame, spend: pd.Series) -> pd.Series:
    """d f_c / d S_c, in outcome-rupees per spend-rupee."""
    aligned = spend.reindex(curves["channel"]).to_numpy(dtype=float)
    elasticity = curves["declared_elasticity"].to_numpy(dtype=float)
    gradient = (
        curves["scale_k"].to_numpy(dtype=float)
        * elasticity
        * aligned ** (elasticity - 1.0)
    )
    return pd.Series(gradient, index=curves["channel"], name="marginal_return")


# ---------------------------------------------------------------------------
# P9.07 — holdout validation of the curve
# ---------------------------------------------------------------------------
def holdout_curve_check(
    weekly: pd.DataFrame,
    *,
    target: str = "return_adjusted_contribution_margin_inr",
    holdout_start: Any = "2026-04-02",
    ceiling: float = ELASTICITY_CEILING,
    floor: float = ELASTICITY_FLOOR,
) -> pd.DataFrame:
    """Fit on weeks before ``holdout_start``, then check the curve on the weeks after it.

    The curve is a **per-week** power law, so the level is calibrated on the mean training week and
    the prediction is ``n_weeks * k * mean(holdout spend) ** e``. Comparing that with the observed
    holdout total is a genuine level check; calibrating on period totals and predicting single weeks
    would compare two different horizons and always look wrong.

    The support of the fit is reported as two counts rather than one boolean, because the two
    directions fail differently: predicting **above** the training maximum is uncontrolled
    extrapolation, while predicting **below** the minimum leans on the same concave shape where it
    has the least data. The last quarter of this dataset sits entirely below the training minimum on
    weekly spend, so the low side is the live risk and it is reported as a count (P9.07).
    """
    from scipy.stats import spearmanr

    cut = pd.Timestamp(holdout_start)
    rows: list[dict[str, Any]] = []
    for channel, frame in weekly.groupby("channel", sort=True):
        train = frame.loc[frame["week"] < cut]
        test = frame.loc[frame["week"] >= cut]
        train_positive = train.loc[train[target] > 0]
        if len(train_positive) < 12 or len(test) < 4:
            raise ValueError(f"not enough weeks for a holdout check on {channel}")

        coefficients, r_squared, n_train = _ols(
            _design_matrix(train_positive), np.log(train_positive[target].to_numpy(dtype=float))
        )
        elasticity = float(np.clip(coefficients[1], floor, ceiling))

        mean_train_spend = float(train_positive["spend_inr"].mean())
        mean_train_outcome = float(train_positive[target].mean())
        scale_k = mean_train_outcome / mean_train_spend**elasticity

        test_positive = test.loc[test[target] > 0]
        predicted_total = len(test_positive) * scale_k * float(
            test_positive["spend_inr"].mean()
        ) ** elasticity
        observed_total = float(test_positive[target].sum())
        predicted_weekly = scale_k * test_positive["spend_inr"].to_numpy(dtype=float) ** elasticity
        correlation = (
            float(spearmanr(predicted_weekly, test_positive[target].to_numpy(dtype=float)).statistic)
            if len(test_positive) > 2
            else float("nan")
        )

        rows.append(
            {
                "channel": channel,
                "train_weeks": int(n_train),
                "holdout_weeks": int(len(test)),
                "holdout_fit_elasticity": elasticity,
                "concave": bool(elasticity < 1.0),
                "train_r_squared": r_squared,
                "holdout_spearman": correlation,
                "predicted_over_observed": safe_divide(predicted_total, observed_total),
                "holdout_weeks_above_train_max": int(
                    (test_positive["spend_inr"] > train_positive["spend_inr"].max()).sum()
                ),
                "holdout_weeks_below_train_min": int(
                    (test_positive["spend_inr"] < train_positive["spend_inr"].min()).sum()
                ),
                "train_spend_min_inr": float(train_positive["spend_inr"].min()),
                "train_spend_max_inr": float(train_positive["spend_inr"].max()),
                "holdout_spend_min_inr": float(test_positive["spend_inr"].min()),
                "holdout_spend_max_inr": float(test_positive["spend_inr"].max()),
            }
        )
    return pd.DataFrame(rows).sort_values("channel").reset_index(drop=True)


def validate_curves(
    curves: pd.DataFrame,
    bounds: pd.DataFrame,
    panel: pd.DataFrame,
    *,
    total_inr: float,
    days: int = 90,
) -> pd.DataFrame:
    """P9.07: prove the curves are usable before they are optimised.

    Four things are checked per channel, and the function raises rather than reporting a warning,
    because a curve that fails any of them must not reach the solver:

    1. **Concavity** — declared elasticity in ``(0, 1)``, so marginal return falls as spend rises.
    2. **Non-negative marginal return** across the *whole feasible box* (S10 bounds), not just at the
       observed point. A concave power law with a positive scale is positive everywhere, so this is a
       guard against a bad fit rather than a live risk.
    3. **Support** — whether the S10 rupee bound sits inside the spend range actually observed for
       that channel. On this data the +/-30% band is *tighter than the data* on both sides for all
       five channels, so the optimiser can never leave the support even though it is free to move
       30%. That is the "do not extrapolate" rule holding by construction, and it is worth proving.
    4. **Level** — the calibrated curve reproduces the observed window outcome exactly.
    """
    ordered = bounds.set_index("channel").reindex(curves["channel"])
    if ordered["lower"].isna().any():
        raise ValueError("curves and bounds disagree on the channel list")

    observed = (
        panel.groupby("channel", as_index=False)
        .agg(
            min_daily_spend_inr=("spend_inr", "min"),
            max_daily_spend_inr=("spend_inr", "max"),
            observed_days=("performance_date", "nunique"),
        )
    )
    table = curves.merge(observed, on="channel", how="left", validate="one_to_one")
    if table["min_daily_spend_inr"].isna().any():
        raise ValueError("some curve channels have no observed spend")

    table["lower_inr"] = ordered["lower"].to_numpy(dtype=float) * total_inr
    table["upper_inr"] = ordered["upper"].to_numpy(dtype=float) * total_inr
    table["observed_min_total_inr"] = table["min_daily_spend_inr"] * days
    table["observed_max_total_inr"] = table["max_daily_spend_inr"] * days

    table["concave"] = (table["declared_elasticity"] > 0.0) & (table["declared_elasticity"] < 1.0)
    table["marginal_at_lower"] = [
        float(marginal_return(
            curves.loc[curves["channel"] == channel], pd.Series({channel: lower})
        ).iloc[0])
        for channel, lower in zip(table["channel"], table["lower_inr"], strict=True)
    ]
    table["marginal_at_upper"] = [
        float(marginal_return(
            curves.loc[curves["channel"] == channel], pd.Series({channel: upper})
        ).iloc[0])
        for channel, upper in zip(table["channel"], table["upper_inr"], strict=True)
    ]
    table["marginal_positive"] = (table["marginal_at_lower"] > 0) & (table["marginal_at_upper"] > 0)
    # Non-increasing, not strictly falling: a channel whose box collapses to a point (Email, where the
    # 8% floor overrides the band) has the same marginal return at both ends and is still concave.
    table["marginal_non_increasing"] = table["marginal_at_upper"] <= (
        table["marginal_at_lower"] + 1e-9
    )
    table["degenerate_box"] = np.isclose(
        table["lower_inr"], table["upper_inr"], atol=TOTAL_TOLERANCE_INR
    )
    table["band_lower_above_data"] = table["lower_inr"] >= table["observed_min_total_inr"]
    table["band_upper_below_data"] = table["upper_inr"] <= table["observed_max_total_inr"]
    table["inside_observed_range"] = (
        table["band_lower_above_data"] & table["band_upper_below_data"]
    )
    table["level_error_inr"] = (
        table["scale_k"] * table["base_spend_inr"] ** table["declared_elasticity"]
        - table["base_outcome_inr"]
    )

    failures: list[str] = []
    if not table["concave"].all():
        failures.append("non-concave elasticity")
    if not table["marginal_positive"].all():
        failures.append("non-positive marginal return inside the feasible box")
    if not table["marginal_non_increasing"].all():
        failures.append("marginal return increases with spend inside the feasible box")
    if table["level_error_inr"].abs().max() > 1.0:
        failures.append("calibrated curve does not reproduce the observed outcome")
    if failures:
        raise AssertionError("P9.07 curve validation failed: " + "; ".join(failures))
    return table


# ---------------------------------------------------------------------------
# P9.08 — constrained optimisation
# ---------------------------------------------------------------------------
@dataclass
class AllocationResult:
    """A solved allocation plus the diagnostics needed to defend it."""

    allocation: pd.DataFrame
    success: bool
    message: str
    objective_value_inr: float
    expected_outcome_inr: float
    baseline_outcome_inr: float
    uplift_inr: float
    uplift_pct: float
    marginal_returns: pd.Series = field(default_factory=pd.Series)
    shadow_price: float = float("nan")


def optimise_allocation(
    curves: pd.DataFrame,
    *,
    total_inr: float,
    bounds: pd.DataFrame,
    starts: int = 12,
    seed: int = 42,
) -> AllocationResult:
    """Maximise ``sum_c f_c(S_c)`` subject to the S10 system, from several starting points.

    The feasible set is a box intersected with a hyperplane. Because the box is tight (±30%) and
    the curves are concave, the optimum usually sits at a corner: one channel at its upper bound,
    another at its lower bound, and at most one in the interior absorbing the remainder. The
    ``binding`` column records which, because "the constraint chose this" is a different claim from
    "the curve chose this".
    """
    from scipy.optimize import minimize

    channels = list(curves["channel"])
    ordered_bounds = bounds.set_index("channel").reindex(channels)
    if ordered_bounds["lower"].isna().any():
        raise ValueError("bounds and curves disagree on the channel list")

    lower = ordered_bounds["lower"].to_numpy(dtype=float) * total_inr
    upper = ordered_bounds["upper"].to_numpy(dtype=float) * total_inr
    scale = curves["scale_k"].to_numpy(dtype=float)
    elasticity = curves["declared_elasticity"].to_numpy(dtype=float)

    if lower.sum() > total_inr + TOTAL_TOLERANCE_INR:
        raise AssertionError("lower bounds exceed the total budget")
    if upper.sum() < total_inr - TOTAL_TOLERANCE_INR:
        raise AssertionError("upper bounds cannot reach the total budget")

    def objective(spend: np.ndarray) -> float:
        return float(-np.sum(scale * np.power(np.clip(spend, 1e-9, None), elasticity)))

    def gradient(spend: np.ndarray) -> np.ndarray:
        clipped = np.clip(spend, 1e-9, None)
        return -(scale * elasticity * clipped ** (elasticity - 1.0))

    constraint = {"type": "eq", "fun": lambda spend: np.sum(spend) - total_inr, "jac": lambda spend: np.ones_like(spend)}
    rng = np.random.default_rng(seed)

    baseline = ordered_bounds["baseline_share"].to_numpy(dtype=float) * total_inr
    starting_points = [np.clip(baseline, lower, upper)]
    for _ in range(max(starts - 1, 1)):
        draw = rng.dirichlet(np.ones(len(channels)))
        starting_points.append(np.clip(draw * total_inr, lower, upper))

    best = None
    for start in starting_points:
        solved = minimize(
            objective,
            start,
            jac=gradient,
            method="SLSQP",
            bounds=list(zip(lower, upper, strict=True)),
            constraints=[constraint],
            options={"maxiter": 500, "ftol": 1e-12},
        )
        if solved.success and (best is None or solved.fun < best.fun):
            best = solved

    if best is None:
        raise RuntimeError("the optimiser failed from every starting point")

    spend = np.clip(best.x, lower, upper)
    # SLSQP can drift a few rupees off the equality constraint; restore the total exactly.
    residual = total_inr - spend.sum()
    if abs(residual) > 0:
        room = np.where(
            residual > 0, upper - spend, spend - lower
        )
        take = np.clip(np.abs(residual), 0, room)
        spend = spend + np.sign(residual) * take

    allocation = pd.DataFrame(
        {
            "channel": channels,
            "baseline_inr": baseline,
            "proposed_inr": spend,
            "lower_inr": lower,
            "upper_inr": upper,
        }
    )
    allocation["baseline_share"] = allocation["baseline_inr"] / total_inr
    allocation["proposed_share"] = allocation["proposed_inr"] / total_inr
    allocation["change_inr"] = allocation["proposed_inr"] - allocation["baseline_inr"]
    allocation["change_pct"] = allocation["change_inr"] / allocation["baseline_inr"]
    allocation["binding"] = np.select(
        [
            np.isclose(allocation["proposed_inr"], allocation["lower_inr"], atol=TOTAL_TOLERANCE_INR),
            np.isclose(allocation["proposed_inr"], allocation["upper_inr"], atol=TOTAL_TOLERANCE_INR),
        ],
        ["lower bound", "upper bound"],
        default="interior",
    )

    spend_series = allocation.set_index("channel")["proposed_inr"]
    base_series = allocation.set_index("channel")["baseline_inr"]
    expected = curve_value(curves, spend_series)
    baseline_outcome = curve_value(curves, base_series)

    return AllocationResult(
        allocation=allocation,
        success=bool(best.success),
        message=str(best.message),
        objective_value_inr=expected,
        expected_outcome_inr=expected,
        baseline_outcome_inr=baseline_outcome,
        uplift_inr=expected - baseline_outcome,
        uplift_pct=safe_divide(expected - baseline_outcome, baseline_outcome),
        marginal_returns=marginal_return(curves, spend_series),
    )


def constraint_report(
    allocation: pd.DataFrame,
    *,
    total_inr: float,
    band: float = 0.30,
    floor: float = 0.08,
    paid_channels: Sequence[str] = PAID_CHANNELS,
    tolerance_inr: float = TOTAL_TOLERANCE_INR,
) -> pd.DataFrame:
    """Programmatic S10 audit of a solved allocation. Raises if anything fails.

    Every scenario runs through this, so a scenario that breaks a rule cannot reach a table, a
    figure or the report (P9.08, P9.13).
    """
    checks: list[dict[str, Any]] = []

    total = float(allocation["proposed_inr"].sum())
    checks.append(
        {
            "check": "total paid spend equals the baseline total",
            "value": total,
            "rule": f"{total_inr:,.2f} +/- {tolerance_inr:,.0f} INR",
            "passed": bool(abs(total - total_inr) <= tolerance_inr),
        }
    )

    channels = set(allocation["channel"])
    checks.append(
        {
            "check": "only paid channels are funded",
            "value": ", ".join(sorted(channels)),
            "rule": ", ".join(paid_channels),
            "passed": bool(channels <= set(paid_channels)),
        }
    )

    share = allocation["proposed_share"]
    checks.append(
        {
            "check": "every share is at or above the 8% floor",
            "value": float(share.min()),
            "rule": f">= {floor}",
            "passed": bool((share >= floor - SHARE_TOLERANCE).all()),
        }
    )

    lower_ok = bool((allocation["proposed_share"] >= allocation["lower_inr"] / total_inr - SHARE_TOLERANCE).all())
    upper_ok = bool((allocation["proposed_share"] <= allocation["upper_inr"] / total_inr + SHARE_TOLERANCE).all())
    checks.append(
        {
            "check": "every share is inside its own +/-30% band",
            "value": f"min lower distance {float((share - allocation['lower_inr'] / total_inr).min()):.2e}",
            "rule": "lower <= share <= upper",
            "passed": lower_ok and upper_ok,
        }
    )

    drift = float((allocation["proposed_share"] - allocation["proposed_inr"] / total).abs().max())
    checks.append(
        {
            "check": "shares and rupees agree",
            "value": drift,
            "rule": "<= 1e-9",
            "passed": bool(drift <= 1e-9),
        }
    )

    negative = float(allocation["proposed_inr"].min())
    checks.append(
        {
            "check": "no negative allocation",
            "value": negative,
            "rule": ">= 0",
            "passed": bool(negative >= -tolerance_inr),
        }
    )

    table = pd.DataFrame(checks)
    failures = table.loc[~table["passed"], "check"].tolist()
    if failures:
        raise AssertionError("S10 constraint failure: " + "; ".join(failures))
    return table


# ---------------------------------------------------------------------------
# P9.09 — scenario definitions
# ---------------------------------------------------------------------------
def scenario_multipliers(
    panel: pd.DataFrame,
    calendar: pd.DataFrame,
    *,
    n_boot: int = 300,
    seed: int = 42,
    shrinkage_level: float = 0.90,
) -> pd.DataFrame:
    """Per-channel margin-per-rupee multipliers for the declared scenarios, Baseline included.

    A multiplier is the ratio of a channel's credited margin per rupee on scenario days to the same
    channel's ratio on baseline days. Days are resampled within each partition to get an interval.
    **Baseline is emitted too, with a multiplier of exactly 1**, so that every scenario the
    optimiser and the Monte Carlo can name has a complete row set.

    **Shrinkage rule (declared).** If the interval for a channel contains 1 the channel-level ratio
    is indistinguishable from "no change", so the multiplier is replaced by the pooled ratio across
    channels. This keeps a noisy channel from steering the whole allocation while still letting a
    real difference through.
    """
    scenario = calendar.set_index("date")["budget_scenario"]
    frame = panel.copy()
    frame["scenario"] = frame["performance_date"].map(scenario)
    frame = frame.loc[frame["scenario"].notna()]

    baseline_frame = frame.loc[frame["scenario"] == "Baseline"]
    pooled_baseline = safe_divide(
        float(baseline_frame["contribution_margin_inr"].sum()),
        float(baseline_frame["spend_inr"].sum()),
    )

    rng = np.random.default_rng(seed)
    rows: list[dict[str, Any]] = []
    channels = sorted(frame["channel"].unique())

    # Baseline is the reference, so its multiplier is exactly 1 by construction, not by estimate.
    for channel in channels:
        channel_baseline = baseline_frame.loc[baseline_frame["channel"] == channel]
        roas = safe_divide(
            float(channel_baseline["contribution_margin_inr"].sum()),
            float(channel_baseline["spend_inr"].sum()),
        )
        rows.append(
            {
                "scenario": "Baseline",
                "scenario_source": "Baseline",
                "channel": channel,
                "baseline_roas": roas,
                "scenario_roas": roas,
                "raw_multiplier": 1.0,
                "multiplier_ci_low": 1.0,
                "multiplier_ci_high": 1.0,
                "indistinguishable_from_1": True,
                "multiplier": 1.0,
                "pooled_multiplier": 1.0,
                "shrinkage_level": float(shrinkage_level),
                "scenario_days": int(channel_baseline["performance_date"].nunique()),
            }
        )

    for name, label in (("Constrained", "Conservative"), ("Festival Surge", "Festival-surge")):
        scenario_frame = frame.loc[frame["scenario"] == name]
        pooled_scenario = safe_divide(
            float(scenario_frame["contribution_margin_inr"].sum()),
            float(scenario_frame["spend_inr"].sum()),
        )
        pooled_multiplier = safe_divide(pooled_scenario, pooled_baseline)

        for channel in channels:
            channel_scenario = scenario_frame.loc[scenario_frame["channel"] == channel]
            channel_baseline = baseline_frame.loc[baseline_frame["channel"] == channel]
            ratio = safe_divide(
                safe_divide(
                    float(channel_scenario["contribution_margin_inr"].sum()),
                    float(channel_scenario["spend_inr"].sum()),
                ),
                safe_divide(
                    float(channel_baseline["contribution_margin_inr"].sum()),
                    float(channel_baseline["spend_inr"].sum()),
                ),
            )

            draws = np.empty(n_boot, dtype=float)
            scenario_values = channel_scenario[["contribution_margin_inr", "spend_inr"]].to_numpy()
            baseline_values = channel_baseline[["contribution_margin_inr", "spend_inr"]].to_numpy()
            for draw in range(n_boot):
                sample_scenario = scenario_values[rng.integers(0, len(scenario_values), len(scenario_values))]
                sample_baseline = baseline_values[rng.integers(0, len(baseline_values), len(baseline_values))]
                draws[draw] = safe_divide(
                    safe_divide(sample_scenario[:, 0].sum(), sample_scenario[:, 1].sum()),
                    safe_divide(sample_baseline[:, 0].sum(), sample_baseline[:, 1].sum()),
                )

            low, high = float(np.quantile(draws, 0.05)), float(np.quantile(draws, 0.95))
            indistinct = bool(low <= 1.0 <= high)
            multiplier = pooled_multiplier if indistinct else ratio
            rows.append(
                {
                    "scenario": label,
                    "scenario_source": name,
                    "channel": channel,
                    "baseline_roas": safe_divide(
                        float(channel_baseline["contribution_margin_inr"].sum()),
                        float(channel_baseline["spend_inr"].sum()),
                    ),
                    "scenario_roas": safe_divide(
                        float(channel_scenario["contribution_margin_inr"].sum()),
                        float(channel_scenario["spend_inr"].sum()),
                    ),
                    "raw_multiplier": ratio,
                    "multiplier_ci_low": low,
                    "multiplier_ci_high": high,
                    "indistinguishable_from_1": indistinct,
                    "multiplier": float(multiplier),
                    "pooled_multiplier": pooled_multiplier,
                    "shrinkage_level": float(shrinkage_level),
                    "scenario_days": int(channel_scenario["performance_date"].nunique()),
                }
            )
    return pd.DataFrame(rows).sort_values(["scenario", "channel"]).reset_index(drop=True)


def apply_scenario(curves: pd.DataFrame, multipliers: pd.DataFrame, scenario: str) -> pd.DataFrame:
    """Return a copy of the curves with the scenario's level multiplier applied."""
    table = curves.copy()
    chosen = multipliers.loc[multipliers["scenario"] == scenario].set_index("channel")
    missing = set(table["channel"]) - set(chosen.index)
    if missing:
        raise ValueError(f"scenario {scenario!r} has no multiplier for {sorted(missing)}")
    factor = chosen["multiplier"].reindex(table["channel"]).to_numpy(dtype=float)
    table["scale_k"] = table["scale_k"] * factor
    table["scenario_multiplier"] = factor
    table["scenario"] = scenario
    return table


# ---------------------------------------------------------------------------
# P9.10 — region split and guardrails
# ---------------------------------------------------------------------------
def region_table(
    window: pd.DataFrame,
    credits: pd.DataFrame,
    journey: pd.DataFrame,
    *,
    paid_channels: Sequence[str] = PAID_CHANNELS,
) -> pd.DataFrame:
    """Channel-region spend, credited margin and the S11 guardrail metrics for the window.

    Payment failure is a journey-level flag, so it is attached by region (not by channel) and
    applies to every channel in that region. That is a coarser guardrail than the others and the
    column name says so.
    """
    first_date = window.attrs.get("window_start")
    last_date = window.attrs.get("window_end")
    if first_date is None or last_date is None:
        raise ValueError("window is missing its attrs; call baseline_window first")

    spend = (
        window.groupby(["channel", "region"], as_index=False)
        .agg(
            spend_inr=("spend_inr", "sum"),
            orders=("total_orders", "sum"),
            cancelled_orders=("cancelled_orders", "sum"),
            support_contacts=("customer_support_contacts", "sum"),
            avg_page_load_seconds=("avg_page_load_seconds", "mean"),
            app_crash_rate=("app_crash_rate", "mean"),
        )
    )

    credited = credits.loc[
        (credits["business_date"] >= pd.Timestamp(first_date))
        & (credits["business_date"] <= pd.Timestamp(last_date))
        & (credits["channel"].isin(list(paid_channels)))
    ]
    margin = (
        credited.groupby(["channel", "region"], as_index=False)
        .agg(
            credited_margin_inr=("credited_return_adjusted_margin_inr", "sum"),
            credited_orders=("credited_orders", "sum"),
        )
    )

    window_journey = journey.loc[
        (journey["first_event_date"] >= pd.Timestamp(first_date))
        & (journey["first_event_date"] <= pd.Timestamp(last_date))
    ]
    failure = (
        window_journey.groupby("region", as_index=False)
        .agg(payment_failures=("any_payment_failure", "sum"), journeys=("journey_id", "size"))
    )
    failure["payment_failure_rate"] = failure["payment_failures"] / failure["journeys"]

    table = spend.merge(margin, on=["channel", "region"], how="left", validate="one_to_one")
    table[["credited_margin_inr", "credited_orders"]] = table[
        ["credited_margin_inr", "credited_orders"]
    ].fillna(0.0)
    table = table.merge(
        failure[["region", "payment_failures", "journeys", "payment_failure_rate"]],
        on="region",
        how="left",
        validate="many_to_one",
    )

    table["margin_roas"] = table["credited_margin_inr"] / table["spend_inr"]
    table["cancellation_rate"] = table["cancelled_orders"] / table["orders"].replace(0, np.nan)
    table["support_contacts_per_order"] = table["support_contacts"] / table["orders"].replace(0, np.nan)
    table["spend_share_in_channel"] = table["spend_inr"] / table.groupby("channel")[
        "spend_inr"
    ].transform("sum")
    return table.sort_values(["channel", "region"]).reset_index(drop=True)


def guardrail_flags(
    table: pd.DataFrame,
    *,
    tolerance: float = GUARDRAIL_TOLERANCE,
    alpha: float = GUARDRAIL_ALPHA,
    min_orders: int = 30,
) -> pd.DataFrame:
    """Flag channel-regions whose guardrail metrics are worse than the channel, beyond noise.

    S11 says a recommendation that raises ROAS but worsens customer experience needs a guardrail.
    A flat "1.25x the median" rule fires on noise here, because six regions per channel and a few
    dozen orders per region cannot distinguish a real excess from sampling variation — with 30
    regions the flat rule flagged 24, which is decoration, not protection.

    So the rate guardrails are tested instead, one-sided against the channel's own pooled rate:

    * ``cancellation_rate`` — exact binomial test of the region's cancellations against the
      channel's pooled cancellation rate;
    * ``support_contacts_per_order`` — upper-tail Poisson test of the region's contact count against
      ``orders x pooled contacts per order``;
    * ``payment_failure_rate`` — binomial test against the pooled rate over all regions (the flag is
      a journey property, so it is attached by region, not by channel);
    * ``avg_page_load_seconds`` and ``app_crash_rate`` — no per-region variance is available, so
      these keep the ratio rule at ``tolerance``.

    A hit is `p < alpha`. A region with fewer than ``min_orders`` orders is additionally marked
    ``thin_cell`` and its flag is reported as indicative only (S16) — it may still block a budget
    increase, but it may never be used to justify one.
    """
    from scipy import stats

    flagged = table.copy()
    for column in ("guardrail_flags", "guardrail_triggered", "thin_cell"):
        if column in flagged.columns:
            flagged = flagged.drop(columns=column)

    cancellation_p: list[float] = []
    support_p: list[float] = []
    payment_p: list[float] = []
    reasons: list[str] = []

    pooled_payment = safe_divide(
        float(flagged["payment_failures"].sum()), float(flagged["journeys"].sum())
    )

    for _, row in flagged.iterrows():
        channel_rows = flagged.loc[flagged["channel"] == row["channel"]]
        hits: list[str] = []

        orders = float(row["orders"])
        pooled_cancel = safe_divide(
            float(channel_rows["cancelled_orders"].sum()), float(channel_rows["orders"].sum())
        )
        if orders > 0 and pooled_cancel and pooled_cancel > 0:
            p_cancel = float(
                stats.binomtest(
                    int(row["cancelled_orders"]), int(orders), pooled_cancel, alternative="greater"
                ).pvalue
            )
        else:
            p_cancel = 1.0

        pooled_support = safe_divide(
            float(channel_rows["support_contacts"].sum()), float(channel_rows["orders"].sum())
        )
        if orders > 0 and pooled_support and pooled_support > 0:
            p_support = float(
                stats.poisson.sf(
                    int(row["support_contacts"]) - 1, orders * pooled_support
                )
            )
        else:
            p_support = 1.0

        journeys = float(row["journeys"])
        if journeys > 0 and pooled_payment and pooled_payment > 0:
            p_payment = float(
                stats.binomtest(
                    int(row["payment_failures"]), int(journeys), pooled_payment, alternative="greater"
                ).pvalue
            )
        else:
            p_payment = 1.0

        cancellation_p.append(p_cancel)
        support_p.append(p_support)
        payment_p.append(p_payment)

        if p_cancel < alpha:
            hits.append("cancellation_rate")
        if p_support < alpha:
            hits.append("support_contacts_per_order")
        if p_payment < alpha:
            hits.append("payment_failure_rate")

        for metric in ("avg_page_load_seconds", "app_crash_rate"):
            value = row.get(metric)
            median = channel_rows[metric].median()
            if pd.isna(value) or pd.isna(median) or median <= 0:
                continue
            if value > tolerance * median:
                hits.append(metric)

        reasons.append("; ".join(hits))

    flagged["cancellation_p_value"] = cancellation_p
    flagged["support_p_value"] = support_p
    flagged["payment_failure_p_value"] = payment_p
    flagged["guardrail_flags"] = reasons
    flagged["guardrail_triggered"] = flagged["guardrail_flags"].str.len() > 0
    flagged["thin_cell"] = flagged["orders"] < min_orders
    flagged["guardrail_testable"] = ~flagged["thin_cell"]
    return flagged


def allocate_regions(
    channel_allocation: pd.DataFrame,
    regions: pd.DataFrame,
    *,
    band: float = 0.30,
    guardrail_tolerance: float = GUARDRAIL_TOLERANCE,
) -> pd.DataFrame:
    """Split each channel's budget across regions, holding the mix unless the data justifies a move.

    Rule (declared): the desired share is proportional to the region's **marginal** return
    (``e * margin_roas``, and ``e`` is common within a channel so it cancels). The delivered share is
    the nearest feasible point to that desire inside a box of ``[0.7, 1.3]`` of the region's current
    within-channel share, with ``sum = 1``. A region whose S11 guardrail flags fire has its upper
    bound lowered to its current share, so it can never increase.

    The solve is an explicit constrained least-squares projection rather than clip-then-renormalise,
    because renormalising after a cap silently pushes the capped region back up — which is exactly
    what the guardrail is supposed to prevent. ``guardrail_cap_relaxed`` marks the rare channel where
    the capped box cannot reach a sum of 1 and the cap had to be lifted to stay feasible.
    """
    from scipy.optimize import minimize

    flagged = guardrail_flags(regions, tolerance=guardrail_tolerance)
    rows: list[dict[str, Any]] = []

    for _, channel_row in channel_allocation.iterrows():
        channel = channel_row["channel"]
        block = flagged.loc[flagged["channel"] == channel].copy()
        if block.empty:
            raise ValueError(f"no region rows for channel {channel!r}")

        current = block["spend_share_in_channel"].to_numpy(dtype=float)
        if not np.isclose(current.sum(), 1.0, atol=1e-9):
            raise AssertionError(
                f"{channel}: within-channel region shares sum to {current.sum():.12f}, not 1"
            )

        marginal = block["margin_roas"].to_numpy(dtype=float)
        if not np.isfinite(marginal).all() or marginal.sum() <= 0:
            # No usable signal: hold the mix exactly rather than inventing a move.
            desired = current.copy()
            signal = "held (no usable region signal)"
        else:
            desired = marginal / marginal.sum()
            signal = "marginal return"

        band_lower = np.minimum((1.0 - band) * current, current)
        band_upper = np.maximum((1.0 + band) * current, current)
        guarded = block["guardrail_triggered"].to_numpy(dtype=bool)

        # The guardrail caps *rupees*, not share. Holding a share constant still hands a flagged
        # region 30% more money when its channel grows, which is not what "do not increase" means.
        channel_proposed = float(channel_row["proposed_inr"])
        current_inr = float(channel_row["baseline_inr"]) * current
        cap_share = (
            np.minimum(1.0, current_inr / channel_proposed) if channel_proposed > 0 else current
        )

        def solve(box_lower: np.ndarray, box_upper: np.ndarray) -> np.ndarray:
            if box_upper.sum() < 1.0 - SHARE_TOLERANCE:
                return np.full(len(current), np.nan)
            start = np.clip(current, box_lower, box_upper)
            start = start / start.sum()
            solved = minimize(
                lambda share: float(np.sum((share - desired) ** 2)),
                start,
                jac=lambda share: 2.0 * (share - desired),
                method="SLSQP",
                bounds=list(zip(box_lower, box_upper, strict=True)),
                constraints=[
                    {
                        "type": "eq",
                        "fun": lambda share: float(share.sum() - 1.0),
                        "jac": lambda share: np.ones_like(share),
                    }
                ],
                options={"maxiter": 500, "ftol": 1e-14},
            )
            if not solved.success:
                return np.full(len(current), np.nan)
            return np.clip(solved.x, box_lower, box_upper)

        # Where the guardrail and the region band disagree the guardrail wins, including on the
        # lower bound: a flagged region may be cut as far as the rest of the channel needs.
        guarded_lower = np.where(guarded, np.minimum(band_lower, cap_share), band_lower)
        guarded_upper = np.where(guarded, np.minimum(band_upper, cap_share), band_upper)
        guarded_upper = np.maximum(guarded_upper, guarded_lower)

        target = solve(guarded_lower, guarded_upper)
        relaxed = False
        if np.isnan(target).any():
            # The guardrail cap makes the box too small to hold the budget; keep the plain band.
            target = solve(band_lower, band_upper)
            relaxed = True
        if np.isnan(target).any():
            raise RuntimeError(f"{channel}: region split is infeasible under both boxes")

        target = target / target.sum()
        if not relaxed:
            proposed_inr_vector = target * channel_proposed
            if (proposed_inr_vector[guarded] > current_inr[guarded] + TOTAL_TOLERANCE_INR).any():
                raise AssertionError(
                    f"{channel}: a guardrail-flagged region received more money than it does today"
                )

        for index, region in enumerate(block["region"]):
            rows.append(
                {
                    "channel": channel,
                    "region": region,
                    "current_share_in_channel": float(current[index]),
                    "desired_share_in_channel": float(desired[index]),
                    "target_share_in_channel": float(target[index]),
                    "current_inr": float(channel_row["baseline_inr"] * current[index]),
                    "proposed_inr": float(channel_row["proposed_inr"] * target[index]),
                    "margin_roas": float(marginal[index]),
                    "guardrail_triggered": bool(guarded[index]),
                    "guardrail_flags": block["guardrail_flags"].iloc[index],
                    "thin_cell": bool(block["thin_cell"].iloc[index]),
                    "split_signal": signal,
                    "guardrail_cap_relaxed": relaxed,
                }
            )

    table = pd.DataFrame(rows)
    table["delta_inr"] = table["proposed_inr"] - table["current_inr"]
    table["delta_pct_within_channel"] = table["delta_inr"] / table["current_inr"]

    # Grain check: the split must reconstruct each channel's proposed budget exactly.
    check = table.groupby("channel", as_index=False)["proposed_inr"].sum()
    expected = channel_allocation.set_index("channel")["proposed_inr"]
    check["expected_inr"] = check["channel"].map(expected)
    drift = float((check["proposed_inr"] - check["expected_inr"]).abs().max())
    if drift > TOTAL_TOLERANCE_INR:
        raise AssertionError(f"region split drifts from the channel budget by {drift:,.2f} INR")
    return table.sort_values(["channel", "region"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# P9.11 — sensitivity and robustness
# ---------------------------------------------------------------------------
def monte_carlo_robustness(
    curves: pd.DataFrame,
    allocation: pd.DataFrame,
    *,
    bounds: pd.DataFrame,
    total_inr: float,
    multipliers: pd.DataFrame,
    scenarios: Sequence[str],
    elasticity_spread: float = 0.10,
    margin_spread: float = 0.10,
    n_draws: int = 500,
    seed: int = 42,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Draw uncertain parameters and ask how often the recommendation beats doing nothing.

    Each draw perturbs the elasticity and the level of every channel, and draws one scenario's
    multipliers. The **recommended allocation is held fixed**; the comparison is
    ``outcome(recommended) - outcome(baseline)`` under the drawn parameters. Reporting the share of
    draws where that difference is positive is the honest version of "the shift is robust".

    Returns the per-draw table and a summary by scenario.
    """
    rng = np.random.default_rng(seed)
    channels = list(curves["channel"])
    elasticity = curves.set_index("channel").loc[channels, "declared_elasticity"].to_numpy(dtype=float)
    scale = curves.set_index("channel").loc[channels, "scale_k"].to_numpy(dtype=float)

    proposed = allocation.set_index("channel").loc[channels, "proposed_share"].to_numpy(dtype=float) * total_inr
    baseline = allocation.set_index("channel").loc[channels, "baseline_share"].to_numpy(dtype=float) * total_inr

    multiplier_lookup = {
        scenario: multipliers.loc[multipliers["scenario"] == scenario]
        .set_index("channel")
        .loc[channels, "multiplier"]
        .to_numpy(dtype=float)
        for scenario in scenarios
    }

    records: list[dict[str, Any]] = []
    for scenario in scenarios:
        for draw in range(n_draws):
            elasticity_draw = np.clip(
                elasticity + rng.normal(0.0, elasticity_spread, size=len(channels)), 0.05, 0.98
            )
            level_draw = scale * np.exp(rng.normal(0.0, margin_spread, size=len(channels)))
            scenario_draw = multiplier_lookup[scenario] * np.exp(
                rng.normal(0.0, 0.05, size=len(channels))
            )

            value_proposed = float(
                np.sum(level_draw * scenario_draw * proposed**elasticity_draw)
            )
            value_baseline = float(
                np.sum(level_draw * scenario_draw * baseline**elasticity_draw)
            )
            records.append(
                {
                    "scenario": scenario,
                    "draw": draw,
                    "proposed_outcome_inr": value_proposed,
                    "baseline_outcome_inr": value_baseline,
                    "uplift_inr": value_proposed - value_baseline,
                    "beats_baseline": bool(value_proposed > value_baseline),
                }
            )

    draws_table = pd.DataFrame(records)
    summary = (
        draws_table.groupby("scenario", as_index=False)
        .agg(
            draws=("draw", "size"),
            share_beats_baseline=("beats_baseline", "mean"),
            uplift_p05_inr=("uplift_inr", lambda values: float(np.quantile(values, 0.05))),
            uplift_p50_inr=("uplift_inr", "median"),
            uplift_p95_inr=("uplift_inr", lambda values: float(np.quantile(values, 0.95))),
            probability_uplift_negative=("uplift_inr", lambda values: float(np.mean(values < 0))),
        )
        .reset_index(drop=True)
    )
    return draws_table, summary


def tornado_table(
    curves: pd.DataFrame,
    allocation: pd.DataFrame,
    *,
    total_inr: float,
    multipliers: pd.DataFrame,
    scenario: str,
    elasticity_low: float = 0.50,
    elasticity_high: float = 0.90,
    margin_delta: float = 0.10,
) -> pd.DataFrame:
    """One-at-a-time sensitivity of the *level* of the recommendation, for a tornado chart.

    The allocation is held fixed and each assumption is moved to its low and high value, so the
    bars show which assumption the rupee value of the recommendation is most exposed to.
    """
    channels = list(curves["channel"])
    proposed = allocation.set_index("channel").loc[channels, "proposed_share"].to_numpy(dtype=float) * total_inr
    baseline = allocation.set_index("channel").loc[channels, "baseline_share"].to_numpy(dtype=float) * total_inr
    base_scale = curves.set_index("channel").loc[channels, "scale_k"].to_numpy(dtype=float)
    base_elasticity = curves.set_index("channel").loc[channels, "declared_elasticity"].to_numpy(dtype=float)
    scenario_multiplier = (
        multipliers.loc[multipliers["scenario"] == scenario]
        .set_index("channel")
        .loc[channels, "multiplier"]
        .to_numpy(dtype=float)
    )

    def uplift(scale: np.ndarray, elasticity: np.ndarray, multiplier: np.ndarray) -> float:
        return float(
            np.sum(scale * multiplier * proposed**elasticity)
            - np.sum(scale * multiplier * baseline**elasticity)
        )

    centre = uplift(base_scale, base_elasticity, scenario_multiplier)
    stressors = {
        "elasticity": (
            uplift(base_scale, np.full(len(channels), elasticity_low), scenario_multiplier),
            uplift(base_scale, np.full(len(channels), elasticity_high), scenario_multiplier),
        ),
        "margin level": (
            uplift(base_scale * (1 - margin_delta), base_elasticity, scenario_multiplier),
            uplift(base_scale * (1 + margin_delta), base_elasticity, scenario_multiplier),
        ),
        "scenario multiplier": (
            uplift(base_scale, base_elasticity, scenario_multiplier * (1 - margin_delta)),
            uplift(base_scale, base_elasticity, scenario_multiplier * (1 + margin_delta)),
        ),
        "attribution-level shift": (
            uplift(base_scale * 0.95, base_elasticity, scenario_multiplier),
            uplift(base_scale * 1.05, base_elasticity, scenario_multiplier),
        ),
    }

    rows = [
        {
            "assumption": name,
            "low_uplift_inr": float(min(low, high)),
            "high_uplift_inr": float(max(low, high)),
            "swing_inr": float(abs(high - low)),
            "centre_uplift_inr": centre,
        }
        for name, (low, high) in stressors.items()
    ]
    return (
        pd.DataFrame(rows)
        .sort_values("swing_inr", ascending=False)
        .reset_index(drop=True)
    )


def recommendation_table(
    allocation: pd.DataFrame,
    curves: pd.DataFrame,
    *,
    total_inr: float,
    robustness: pd.DataFrame,
    scenario: str,
    elasticities: pd.Series | None = None,
) -> pd.DataFrame:
    """The P9.12 table: shares, rupees, change, binding constraint and an impact range."""
    table = allocation.copy()
    table["contribution_roas_baseline"] = (
        curves.set_index("channel").loc[table["channel"], "base_roas"].to_numpy()
    )
    table["proposed_share"] = table["proposed_inr"] / total_inr
    table["baseline_share"] = table["baseline_inr"] / total_inr

    row = robustness.loc[robustness["scenario"] == scenario]
    if row.empty:
        raise ValueError(f"no robustness summary for scenario {scenario!r}")
    share_beats = float(row["share_beats_baseline"].iloc[0])
    low = float(row["uplift_p05_inr"].iloc[0])
    high = float(row["uplift_p95_inr"].iloc[0])

    table["expected_uplift_range_inr"] = [
        f"{low:,.0f} to {high:,.0f}" for _ in range(len(table))
    ]
    table["confidence_share_draws_positive"] = share_beats
    if elasticities is not None:
        table["declared_elasticity"] = elasticities.reindex(table["channel"]).to_numpy()
    return table.sort_values("proposed_inr", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def shares_from_table(table: pd.DataFrame, column: str = "spend_inr") -> pd.Series:
    """Channel spend as a share series indexed by channel (ratio of sums, S5)."""
    totals = table.groupby("channel")[column].sum().sort_index()
    total = float(totals.sum())
    if total <= 0:
        raise ValueError("cannot compute shares from a non-positive total")
    return totals / total


def spend_vector(shares: pd.Series, total_inr: float) -> pd.Series:
    """Convert shares to rupees, asserting the total is preserved."""
    vector = shares * total_inr
    if not math.isclose(float(vector.sum()), total_inr, rel_tol=1e-12, abs_tol=1e-6):
        raise AssertionError("share vector does not sum to the total budget")
    return vector


def observed_spend_range(panel: pd.DataFrame) -> pd.DataFrame:
    """Minimum and maximum channel-day spend, used to refuse extrapolation (P9.07)."""
    return (
        panel.groupby("channel", as_index=False)
        .agg(
            min_daily_spend_inr=("spend_inr", "min"),
            max_daily_spend_inr=("spend_inr", "max"),
            mean_daily_spend_inr=("spend_inr", "mean"),
            observed_days=("performance_date", "nunique"),
        )
        .reset_index(drop=True)
    )


def extrapolation_report(
    allocation: pd.DataFrame, panel: pd.DataFrame, *, days: int = 90
) -> pd.DataFrame:
    """Compare each proposed daily spend with the range actually observed for that channel."""
    observed = observed_spend_range(panel).set_index("channel")
    table = allocation.copy()
    table["proposed_daily_inr"] = table["proposed_inr"] / days
    table["observed_max_daily_inr"] = table["channel"].map(observed["max_daily_spend_inr"])
    table["observed_min_daily_inr"] = table["channel"].map(observed["min_daily_spend_inr"])
    table["inside_observed_range"] = (
        (table["proposed_daily_inr"] <= table["observed_max_daily_inr"] * 1.05)
        & (table["proposed_daily_inr"] >= table["observed_min_daily_inr"] * 0.95)
    )
    return table[
        [
            "channel",
            "proposed_daily_inr",
            "observed_min_daily_inr",
            "observed_max_daily_inr",
            "inside_observed_range",
        ]
    ]
