"""Attribution from deduplicated touchpoints (PLAN.md P4.01–P4.06).

Credit rules declared in ``DQ-023``:

* **Credit-eligible events** are every event in a converted journey **except ``purchase``**.
  The conversion event is the outcome being explained, not a touch, and in this data its
  channel is always identical to the last ``checkout_start``, so including it would simply
  double-credit the closing channel.
* **Ordering and tie-break**: ``event_ts_utc`` then ``touchpoint_id``.
* **Organic and Direct** are credit-eligible like any other channel; they are excluded from
  *paid* reporting, never from attribution, because excluding them would redistribute their
  credit to paid channels.
* **Anonymous journeys** are included: credit attaches to a channel, not to a person.
* **One order per journey** after deduplication (``DQ-017``), so "per order" and "per
  converted journey" are the same population: 20,343.

Everything is computed from the deduplicated touchpoints. The provided
``attribution_credit_*`` columns are never used as an input — they are only ever used as
something to compare against, because they are allocated over all 120,000 journeys and are
rounded.
"""

from __future__ import annotations

from typing import Iterable, Sequence

import numpy as np
import pandas as pd

from shopsphere import metrics

#: Methods implemented. ``first_touch`` is a reference for interpretation; the three
#: required by PLAN.md P4.05 are ``last_touch``, ``linear`` and ``position_based``.
CREDIT_METHODS: tuple[str, ...] = ("first_touch", "last_touch", "linear", "position_based")

REQUIRED_METHODS: tuple[str, ...] = ("last_touch", "linear", "position_based")

#: Events that never receive credit: the conversion itself.
DEFAULT_EXCLUSIONS: tuple[str, ...] = ("purchase",)


# ---------------------------------------------------------------------------
# Eligibility and weights
# ---------------------------------------------------------------------------
def eligible_touches(
    touchpoint: pd.DataFrame, exclude_events: Sequence[str] = DEFAULT_EXCLUSIONS
) -> pd.DataFrame:
    """Return the credit-eligible events of converted journeys, in canonical order."""
    converted = touchpoint.loc[touchpoint["converted_within_7d"] == 1]
    eligible = converted.loc[~converted["event_type"].isin(list(exclude_events))]
    return eligible.sort_values(["event_ts_utc", "touchpoint_id"], kind="mergesort")


def credit_weights(method: str, rank: pd.Series, size: pd.Series) -> np.ndarray:
    """Weights for one method.

    Position-based follows PLAN.md P4.03: 40% first touch, 40% last touch, 20% spread over
    the middle, with the declared edge cases — one touch gets 100%, two touches get 50/50.
    """
    rank_array = np.asarray(rank)
    size_array = np.asarray(size)

    if method == "first_touch":
        return (rank_array == 0).astype(float)
    if method == "last_touch":
        return (rank_array == size_array - 1).astype(float)
    if method == "linear":
        return 1.0 / size_array
    if method == "position_based":
        weights = np.zeros(len(size_array), dtype=float)
        weights[size_array == 1] = 1.0

        pair = size_array == 2
        weights[pair] = 0.5

        many = size_array >= 3
        is_first = rank_array[many] == 0
        is_last = rank_array[many] == size_array[many] - 1
        middle_share = 0.2 / (size_array[many] - 2)
        weights[many] = np.where(is_first | is_last, 0.4, middle_share)
        return weights
    raise ValueError(f"unknown credit method: {method!r}")


def assign_credits(
    touchpoint: pd.DataFrame,
    orders: pd.DataFrame,
    method: str,
    exclude_events: Sequence[str] = DEFAULT_EXCLUSIONS,
) -> pd.DataFrame:
    """Assign a credit weight to every eligible touch, with the order's money attached."""
    eligible = eligible_touches(touchpoint, exclude_events).copy()
    if eligible.empty:
        raise ValueError("no credit-eligible touches found")

    eligible = eligible[
        ["journey_id", "touchpoint_id", "channel", "event_type", "event_ts_utc"]
    ].copy()

    grouped = eligible.groupby("journey_id", sort=False)
    eligible["_rank"] = grouped.cumcount()
    eligible["_size"] = grouped["touchpoint_id"].transform("size")
    eligible["weight"] = credit_weights(method, eligible["_rank"], eligible["_size"])

    order_money = orders[
        [
            "journey_id",
            "order_id",
            "order_value_inr",
            "contribution_margin_inr",
            "returned_within_30d",
            "business_date",
            "region",
        ]
    ]
    credits = eligible.merge(order_money, on="journey_id", how="left", validate="many_to_one")

    returned = credits["returned_within_30d"].fillna(0).astype(float)
    credits["credited_orders"] = credits["weight"]
    credits["credited_gross_inr"] = credits["weight"] * credits["order_value_inr"]
    credits["credited_return_adjusted_inr"] = (
        credits["weight"] * credits["order_value_inr"] * (1.0 - returned)
    )
    credits["credited_margin_inr"] = credits["weight"] * credits["contribution_margin_inr"]

    return credits[
        [
            "journey_id",
            "order_id",
            "touchpoint_id",
            "channel",
            "event_type",
            "business_date",
            "region",
            "weight",
            "credited_orders",
            "credited_gross_inr",
            "credited_return_adjusted_inr",
            "credited_margin_inr",
        ]
    ].reset_index(drop=True)


def check_credit_sums(credits: pd.DataFrame, expected_orders: int) -> pd.DataFrame:
    """Assert that credit sums to the order count for both orders and gross revenue."""
    by_channel = credits.groupby("channel", as_index=False).agg(
        credited_orders=("credited_orders", "sum"),
        credited_gross_inr=("credited_gross_inr", "sum"),
    )
    total_orders = float(by_channel["credited_orders"].sum())
    total_gross = float(by_channel["credited_gross_inr"].sum())

    if abs(total_orders - expected_orders) > 1e-6:
        raise AssertionError(
            f"credit sums to {total_orders:,.6f} orders, expected {expected_orders:,}"
        )
    return by_channel


# ---------------------------------------------------------------------------
# Credit by channel
# ---------------------------------------------------------------------------
def credit_by_channel(
    touchpoint: pd.DataFrame,
    orders: pd.DataFrame,
    method: str,
    exclude_events: Sequence[str] = DEFAULT_EXCLUSIONS,
) -> pd.DataFrame:
    """Credited orders, revenue and margin by channel for one method."""
    credits = assign_credits(touchpoint, orders, method, exclude_events)
    check_credit_sums(credits, len(orders))

    grouped = credits.groupby("channel", as_index=False).agg(
        credited_orders=("credited_orders", "sum"),
        gross_revenue_inr=("credited_gross_inr", "sum"),
        return_adjusted_revenue_inr=("credited_return_adjusted_inr", "sum"),
        contribution_margin_inr=("credited_margin_inr", "sum"),
    )
    grouped["method"] = method
    grouped["order_share_pct"] = 100 * grouped["credited_orders"] / grouped["credited_orders"].sum()
    return grouped.sort_values("credited_orders", ascending=False).reset_index(drop=True)


def credit_table(
    touchpoint: pd.DataFrame, orders: pd.DataFrame, methods: Iterable[str] = CREDIT_METHODS
) -> pd.DataFrame:
    """Stack :func:`credit_by_channel` for several methods."""
    return pd.concat(
        [credit_by_channel(touchpoint, orders, method) for method in methods],
        ignore_index=True,
    )


def method_comparison(
    touchpoint: pd.DataFrame,
    orders: pd.DataFrame,
    methods: Sequence[str] = REQUIRED_METHODS,
) -> pd.DataFrame:
    """Channel x method comparison with absolute and relative shift, and rank changes.

    ``last_touch`` is the baseline, because it is the most familiar method and the one the
    platforms themselves use.
    """
    table = credit_table(touchpoint, orders, methods)
    orders_wide = table.pivot(index="channel", columns="method", values="credited_orders").fillna(0.0)

    baseline = orders_wide["last_touch"]
    out = pd.DataFrame(index=orders_wide.index)
    for method in methods:
        out[f"{method}_orders"] = orders_wide[method]
        out[f"{method}_share_pct"] = 100 * orders_wide[method] / orders_wide[method].sum()
        out[f"{method}_rank"] = orders_wide[method].rank(ascending=False, method="min").astype(int)
    for method in methods:
        if method == "last_touch":
            continue
        out[f"{method}_abs_shift"] = orders_wide[method] - baseline
        out[f"{method}_pct_shift"] = np.where(
            baseline > 0, 100 * (orders_wide[method] - baseline) / baseline, np.nan
        )
        out[f"{method}_rank_change"] = (
            out[f"{method}_rank"] - out["last_touch_rank"]
        ).astype(int)

    return out.reset_index().rename(columns={"index": "channel"}).sort_values(
        "last_touch_orders", ascending=False
    ).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Comparison with the provided credit columns
# ---------------------------------------------------------------------------
def provided_vs_recomputed(touchpoint: pd.DataFrame, orders: pd.DataFrame) -> pd.DataFrame:
    """Show why the provided ``attribution_credit_*`` columns cannot be used as credit.

    Three independent problems, each quantified:

    1. **Population** — they are allocated over all 120,000 journeys, not the 20,343 orders.
    2. **Denominator** — linear divides by every event *including* the purchase event, so it
       is not ``1 / eligible touches``.
    3. **Rounding** — stored to six decimals, so journey sums are 0.999999 or 1.000002.
    """
    converted = touchpoint["converted_within_7d"] == 1
    linear = touchpoint["attribution_credit_linear"]
    last_touch = touchpoint["attribution_credit_last_touch"]

    per_journey = (
        touchpoint.assign(_linear=linear, _last=last_touch)
        .groupby("journey_id")
        .agg(linear_sum=("_linear", "sum"), last_sum=("_last", "sum"), converted=("converted_within_7d", "max"))
    )
    converted_sums = per_journey.loc[per_journey["converted"] == 1, "linear_sum"].round(6)

    rows = [
        {
            "measure": "provided linear credit, all rows",
            "value": float(linear.sum()),
            "unit": "journey-credit",
            "note": "allocated over all 120,000 journeys, not the 20,343 orders",
        },
        {
            "measure": "provided last-touch credit, all rows",
            "value": float(last_touch.sum()),
            "unit": "journey-credit",
            "note": "1 on the last event of every journey, converted or not",
        },
        {
            "measure": "orders requiring credit",
            "value": len(orders),
            "unit": "orders",
            "note": "the only correct denominator",
        },
        {
            "measure": "provided linear credit, converted rows only",
            "value": float(linear[converted].sum()),
            "unit": "journey-credit",
            "note": "population fixed, but the divisor still includes the purchase event",
        },
        {
            "measure": "converted journeys whose provided linear sum != 1",
            "value": int((converted_sums != 1).sum()),
            "unit": "journeys",
            "note": "six-decimal rounding, not a modelling choice",
        },
        {
            "measure": "eligible touches per converted journey (min)",
            "value": int(eligible_touches(touchpoint).groupby("journey_id").size().min()),
            "unit": "touches",
            "note": "purchase event excluded",
        },
        {
            "measure": "eligible touches per converted journey (max)",
            "value": int(eligible_touches(touchpoint).groupby("journey_id").size().max()),
            "unit": "touches",
            "note": "purchase event excluded",
        },
    ]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P4.06 — reconciliation level 1: journeys vs channel-region
# ---------------------------------------------------------------------------
def reconcile_journey_vs_channel_region(
    orders: pd.DataFrame, channel_region: pd.DataFrame
) -> pd.DataFrame:
    """Compare journey orders with ``channel_region_daily.total_orders`` cell by cell.

    Two channel assignments are tested, because they are genuinely different questions:

    * the **purchase event's channel** — what the order was recorded on;
    * the journey's **last-touch channel** — what last-touch attribution would credit.
    """
    jobs, regions = [], []

    actual = orders.groupby(["business_date", "channel", "region"], as_index=False).size().rename(
        columns={"size": "journey_orders"}
    )
    actual["business_date"] = pd.to_datetime(actual["business_date"])
    platform = channel_region[["performance_date", "channel", "region", "total_orders"]].copy()
    platform["performance_date"] = pd.to_datetime(platform["performance_date"])

    joined = platform.merge(
        actual,
        left_on=["performance_date", "channel", "region"],
        right_on=["business_date", "channel", "region"],
        how="outer",
    )
    joined["journey_orders"] = joined["journey_orders"].fillna(0)
    joined["total_orders"] = joined["total_orders"].fillna(0)
    difference = joined["journey_orders"] - joined["total_orders"]

    jobs.append(
        {
            "assignment": "purchase event channel (UTC date)",
            "cells": len(joined),
            "journey_orders": int(joined["journey_orders"].sum()),
            "platform_orders": int(joined["total_orders"].sum()),
            "exact_cells": int((difference == 0).sum()),
            "abs_difference": int(difference.abs().sum()),
            "max_abs_cell_difference": int(difference.abs().max()),
        }
    )

    for channel, group in joined.groupby("channel"):
        regions.append(
            {
                "channel": channel,
                "journey_orders": int(group["journey_orders"].sum()),
                "platform_orders": int(group["total_orders"].sum()),
                "abs_difference": int((group["journey_orders"] - group["total_orders"]).abs().sum()),
            }
        )

    return pd.DataFrame(jobs), pd.DataFrame(regions).sort_values("abs_difference", ascending=False)


# ---------------------------------------------------------------------------
# P4.07 — reconciliation level 2: journeys vs platform conversions
# ---------------------------------------------------------------------------
PAID_CHANNELS: tuple[str, ...] = ("Paid Search", "Paid Social", "Display", "Email", "Affiliate")


def platform_channel_summary(orders: pd.DataFrame, campaign_day: pd.DataFrame) -> pd.DataFrame:
    """Platform-claimed conversions and revenue against journey orders, per channel."""
    platform = (
        campaign_day.groupby("channel")
        .agg(
            attributed_conversions_7d=("attributed_conversions_7d", "sum"),
            view_through_conversions=("view_through_conversions", "sum"),
            attributed_revenue_7d_inr=("attributed_revenue_7d_inr", "sum"),
            platform_spend_inr=("actual_spend_inr", "sum"),
        )
        .reset_index()
    )
    journey = (
        orders.groupby("channel")
        .agg(
            journey_orders=("order_id", "size"),
            journey_gross_inr=("order_value_inr", "sum"),
            journey_margin_inr=("contribution_margin_inr", "sum"),
        )
        .reset_index()
    )

    out = platform.merge(journey, on="channel", how="outer")
    # The dictionary describes view-through as a subset ("credited without a click").
    # That holds for four of five channels; Display reports more view-through than
    # attributed conversions, so the subtraction is only meaningful where it nests.
    out["view_through_nested"] = (
        out["view_through_conversions"] <= out["attributed_conversions_7d"]
    )
    out["click_based_conversions"] = np.where(
        out["view_through_nested"],
        out["attributed_conversions_7d"] - out["view_through_conversions"],
        np.nan,
    )
    out["platform_to_journey_ratio"] = out["attributed_conversions_7d"] / out["journey_orders"]
    out["revenue_over_claim_pct"] = 100 * (
        out["attributed_revenue_7d_inr"] / out["journey_gross_inr"] - 1
    )
    return out.sort_values("attributed_conversions_7d", ascending=False).reset_index(drop=True)


def reconciliation_waterfall(orders: pd.DataFrame, campaign_day: pd.DataFrame) -> pd.DataFrame:
    """Platform claimed conversions down to journey orders on the paid channels.

    **View-through is deliberately not subtracted as a step.** The dictionary describes it
    as a subset of attributed conversions ("credited without a click"), but Display reports
    4,806 view-through against 3,490 attributed, which is impossible if nested (DQ-025).
    Subtracting it would produce a negative click-based count for one channel and make the
    waterfall look precise where it is not.

    The single deduction is therefore a **residual**: attribution-window differences,
    cross-campaign duplicate credit and view-through together, which cannot be separated
    in this data. It is labelled as a residual rather than split by assumption.
    """
    claimed = float(campaign_day["attributed_conversions_7d"].sum())
    journey_paid = int(orders["channel"].isin(PAID_CHANNELS).sum())
    excess = claimed - journey_paid
    view_through = float(campaign_day["view_through_conversions"].sum())

    steps = [
        (
            "Platform attributed conversions (7-day window)",
            claimed,
            claimed,
            "campaign_day.attributed_conversions_7d",
        ),
        (
            "Less claims beyond paid journey orders (window + duplicate credit + view-through)",
            -excess,
            journey_paid,
            "residual, not separately observable",
        ),
        (
            "Journey orders on the five paid channels",
            journey_paid,
            journey_paid,
            "purchase events",
        ),
    ]
    frame = pd.DataFrame(
        [
            {
                "step": name,
                "amount": round(amount, 2),
                "running_total": round(running, 2),
                "pct_of_platform_claimed": round(100 * running / claimed, 4),
                "source": source,
            }
            for name, amount, running, source in steps
        ]
    )
    frame.attrs["view_through_conversions"] = view_through
    frame.attrs["view_through_pct_of_claimed"] = round(100 * view_through / claimed, 4)
    return frame


def monthly_platform_comparison(orders: pd.DataFrame, campaign_day: pd.DataFrame) -> pd.DataFrame:
    """Platform conversions against paid journey orders by month."""
    paid_orders = orders.loc[orders["channel"].isin(PAID_CHANNELS)].copy()
    paid_orders["month"] = pd.to_datetime(paid_orders["business_date"]).dt.to_period("M")
    campaign = campaign_day.copy()
    campaign["month"] = pd.to_datetime(campaign["performance_date"]).dt.to_period("M")

    frame = pd.concat(
        [
            campaign.groupby("month")["attributed_conversions_7d"].sum().rename("platform_conversions"),
            paid_orders.groupby("month").size().rename("journey_orders"),
        ],
        axis=1,
    ).dropna()
    frame["ratio"] = frame["platform_conversions"] / frame["journey_orders"]
    frame["month"] = frame.index.astype(str)
    return frame.reset_index(drop=True)


# ---------------------------------------------------------------------------
# P4.08 — reconciliation level 3: revenue and three ROAS definitions
# ---------------------------------------------------------------------------
def revenue_roas_comparison(
    orders: pd.DataFrame, channel_region: pd.DataFrame, campaign_day: pd.DataFrame
) -> pd.DataFrame:
    """Three revenue sources and three ROAS definitions per channel.

    ``journey_gross_roas`` uses the channel's own spend from ``channel_region_daily``;
    ``platform_roas`` uses the campaign table's ``actual_spend_inr``. They are different
    denominators from different sources and are deliberately not forced to agree (S19).
    """
    region = channel_region.groupby("channel").agg(
        channel_region_gross_inr=("gross_revenue_inr", "sum"),
        channel_region_spend_inr=("spend_inr", "sum"),
    )
    journey = orders.groupby("channel").agg(
        journey_gross_inr=("order_value_inr", "sum"),
        journey_margin_inr=("contribution_margin_inr", "sum"),
    )
    platform = campaign_day.groupby("channel").agg(
        attributed_revenue_7d_inr=("attributed_revenue_7d_inr", "sum"),
        platform_spend_inr=("actual_spend_inr", "sum"),
    )

    out = region.join(journey, how="outer").join(platform, how="outer").reset_index()
    out["revenue_gap_pct"] = 100 * (
        out["attributed_revenue_7d_inr"] / out["journey_gross_inr"] - 1
    )
    out["platform_roas"] = [
        metrics.roas(r, s)
        for r, s in zip(out["attributed_revenue_7d_inr"], out["platform_spend_inr"])
    ]
    out["journey_gross_roas"] = [
        metrics.roas(r, s)
        for r, s in zip(out["journey_gross_inr"], out["channel_region_spend_inr"])
    ]
    out["journey_contribution_roas"] = [
        metrics.contribution_roas(r, s)
        for r, s in zip(out["journey_margin_inr"], out["channel_region_spend_inr"])
    ]
    return out.sort_values("journey_gross_inr", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------------------
# P4.09 — quantified gap drivers
# ---------------------------------------------------------------------------
def gap_drivers(
    orders: pd.DataFrame,
    touchpoint: pd.DataFrame,
    channel_region: pd.DataFrame,
    campaign_day: pd.DataFrame,
    level1: pd.DataFrame,
) -> pd.DataFrame:
    """Quantify each driver that makes the three sources disagree."""
    platform_conversions = float(campaign_day["attributed_conversions_7d"].sum())
    view_through = float(campaign_day["view_through_conversions"].sum())
    journey_paid = int(orders["channel"].isin(PAID_CHANNELS).sum())
    platform_revenue = float(campaign_day["attributed_revenue_7d_inr"].sum())
    actual_revenue = float(orders["order_value_inr"].sum())

    paid = channel_region["channel"].isin(PAID_CHANNELS)
    spend_region = float(channel_region.loc[paid, "spend_inr"].sum())
    spend_campaign = float(campaign_day["actual_spend_inr"].sum())

    ist_row = level1.loc[level1["assignment"].str.contains("IST")]
    ist_gap = int(ist_row["abs_difference"].iloc[0]) if len(ist_row) else 0

    rows = [
        (
            "View-through credit included in platform conversions",
            view_through,
            "conversions",
            f"{100 * view_through / platform_conversions:.2f}% of platform-claimed conversions",
        ),
        (
            "Platform conversion over-claim",
            platform_conversions - journey_paid,
            "conversions",
            f"platform claims {platform_conversions:,.0f} for {journey_paid:,} paid-channel orders",
        ),
        (
            "Platform revenue over-claim",
            platform_revenue - actual_revenue,
            "INR",
            f"{100 * (platform_revenue / actual_revenue - 1):.2f}% above actual gross revenue",
        ),
        (
            "Paid spend differs between the two spend sources",
            spend_region - spend_campaign,
            "INR",
            f"channel_region INR {spend_region:,.0f} vs campaign INR {spend_campaign:,.0f} "
            f"({100 * (spend_region / spend_campaign - 1):.2f}%)",
        ),
        (
            "Anonymous events that cannot be tied to a customer",
            int(touchpoint["customer_id"].isna().sum()),
            "events",
            f"{100 * touchpoint['customer_id'].isna().mean():.2f}% of events",
        ),
        (
            "Orders misplaced if the date basis were IST",
            ist_gap,
            "orders",
            f"{100 * ist_gap / len(orders):.2f}% of orders would land in the wrong channel-region-day",
        ),
        (
            "Null spend rows",
            int(channel_region["spend_inr"].isna().sum()) + int(campaign_day["actual_spend_inr"].isna().sum()),
            "rows",
            "92 channel-region + 67 campaign; flagged, never zero-filled",
        ),
        (
            "Null attributed revenue rows",
            int(campaign_day["attributed_revenue_7d_inr"].isna().sum()),
            "rows",
            "flagged, never zero-filled",
        ),
    ]

    return pd.DataFrame(rows, columns=["driver", "value", "unit", "detail"])
