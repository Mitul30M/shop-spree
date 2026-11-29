"""Funnel, segment and cohort analysis (PLAN.md P3.03–P3.07).

Everything here reads the clean tables only. Group metrics are always
**sum(numerator) / sum(denominator)** via :mod:`shopsphere.metrics`, never the mean of
row-level ratios (S5).

Two vocabulary rules that matter for interpretation:

* a journey **reached** a stage if it contains at least one event of that type — the
  funnel is not a strict path, and non-monotonic journeys are counted and reported;
* "conversion" is the journey-level ``converted_within_7d`` flag, which is an
  *association* between touchpoints and an order, not an incremental effect (S6).
"""

from __future__ import annotations

from typing import Iterable, Sequence

import numpy as np
import pandas as pd

from shopsphere import metrics

#: Declared funnel order (PLAN.md P3.03).
FUNNEL_STAGES: tuple[str, ...] = (
    "impression",
    "click",
    "landing_view",
    "site_search",
    "product_view",
    "add_to_cart",
    "checkout_start",
    "purchase",
)

#: Session-stage flags present in the session table.
SESSION_STAGES: tuple[tuple[str, str], ...] = (
    ("product_view", "has_product_view"),
    ("add_to_cart", "has_add_to_cart"),
    ("checkout_start", "has_checkout_start"),
    ("purchase", "has_purchase"),
)

#: Cuts required by PLAN.md P3.03 / P3.05.
JOURNEY_CUTS: tuple[str, ...] = (
    "first_touch_channel",
    "last_touch_channel",
    "device_type",
    "platform",
    "region",
    "customer_segment",
    "festival_flag",
    "is_anonymous",
)

#: The analysis window, used to decide which cohort months are observable.
DATA_START_YM = 2024 * 12 + 7
DATA_END_YM = 2026 * 12 + 6


# ---------------------------------------------------------------------------
# Journey-level funnel
# ---------------------------------------------------------------------------
def journey_stage_matrix(touchpoint: pd.DataFrame) -> pd.DataFrame:
    """Boolean matrix: did each journey contain at least one event of each stage?"""
    present = pd.crosstab(touchpoint["journey_id"], touchpoint["event_type"]) > 0
    for stage in FUNNEL_STAGES:
        if stage not in present.columns:
            present[stage] = False
    return present[list(FUNNEL_STAGES)]


def funnel_counts(
    stage_matrix: pd.DataFrame, stages: Sequence[str] = FUNNEL_STAGES
) -> pd.DataFrame:
    """Overall funnel: journeys reaching each stage, and whether the stage nests.

    The declared order is **not** a strict path. A stage is ``nested_in_previous`` only
    if every journey reaching it also reached the stage before. Where it is not nested,
    the step conversion is meaningless and is returned as ``NaN`` rather than as a
    number above 100%.
    """
    total = len(stage_matrix)
    rows: list[dict[str, object]] = []
    previous_reached: int | None = None
    previous_stage: str | None = None

    for stage in stages:
        reached = int(stage_matrix[stage].sum())
        skipping = (
            int((stage_matrix[stage] & ~stage_matrix[previous_stage]).sum())
            if previous_stage is not None
            else 0
        )
        nested = previous_stage is None or skipping == 0

        rows.append(
            {
                "stage": stage,
                "journeys_reached": reached,
                "pct_of_journeys": 100 * reached / total if total else np.nan,
                "reached_without_previous": skipping,
                "nested_in_previous": nested,
                "pct_of_previous_stage": (
                    100 * reached / previous_reached if nested and previous_reached else np.nan
                ),
                "lost_from_previous": (
                    previous_reached - reached if nested and previous_reached is not None else np.nan
                ),
            }
        )
        previous_reached = reached
        previous_stage = stage
    return pd.DataFrame(rows)


def funnel_by_cut(
    stage_matrix: pd.DataFrame,
    meta: pd.DataFrame,
    cut: str,
    stages: Sequence[str] = FUNNEL_STAGES,
) -> pd.DataFrame:
    """Funnel counts for every value of ``cut``.

    ``meta`` must contain ``journey_id`` and the cut column. Step conversions are only
    reported where the stage nests inside the previous one (see :func:`funnel_counts`).
    """
    merged = stage_matrix.reset_index().merge(
        meta[["journey_id", cut]], on="journey_id", how="left"
    )
    nested = non_monotonic_counts(stage_matrix, stages).set_index("later_stage")[
        "journeys_skipping"
    ]
    rows: list[dict[str, object]] = []

    for value, group in merged.groupby(cut, dropna=False):
        total = len(group)
        previous: int | None = None
        previous_stage: str | None = None
        for stage in stages:
            reached = int(group[stage].sum())
            nested_here = previous_stage is not None and int(nested.get(stage, 1)) == 0
            rows.append(
                {
                    "cut": cut,
                    "cut_value": value,
                    "stage": stage,
                    "journeys": total,
                    "journeys_reached": reached,
                    "pct_of_cut": 100 * reached / total if total else np.nan,
                    "nested_in_previous": previous_stage is None or nested_here,
                    "pct_of_previous_stage": (
                        100 * reached / previous if nested_here and previous else np.nan
                    ),
                }
            )
            previous = reached
            previous_stage = stage
    return pd.DataFrame(rows)


def non_monotonic_counts(
    stage_matrix: pd.DataFrame, stages: Sequence[str] = FUNNEL_STAGES
) -> pd.DataFrame:
    """Journeys that reached a later stage without the stage before it."""
    rows = []
    for earlier, later in zip(stages, stages[1:]):
        rows.append(
            {
                "earlier_stage": earlier,
                "later_stage": later,
                "journeys_skipping": int((stage_matrix[later] & ~stage_matrix[earlier]).sum()),
                "journeys_reaching_later": int(stage_matrix[later].sum()),
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Session-level funnel
# ---------------------------------------------------------------------------
def session_funnel(sessions: pd.DataFrame) -> pd.DataFrame:
    """Session funnel on the four stage flags the session table carries."""
    total = len(sessions)
    rows: list[dict[str, object]] = []
    previous: int | None = None

    for stage, column in SESSION_STAGES:
        reached = int(sessions[column].sum())
        rows.append(
            {
                "stage": stage,
                "sessions_reached": reached,
                "pct_of_sessions": 100 * reached / total if total else np.nan,
                "pct_of_previous_stage": (100 * reached / previous if previous else np.nan),
            }
        )
        previous = reached
    return pd.DataFrame(rows)


def operating_session_cvr(channel_region: pd.DataFrame) -> pd.DataFrame:
    """Platform-side operating view per channel, using ratio-of-sums.

    This is the number a channel dashboard shows, and it is **not** comparable to the
    journey-level rate: the denominators differ.
    """
    grouped = channel_region.groupby("channel").agg(
        sessions=("sessions", "sum"),
        orders=("total_orders", "sum"),
        impressions=("impressions", "sum"),
        clicks=("clicks", "sum"),
        gross_revenue_inr=("gross_revenue_inr", "sum"),
        spend_inr=("spend_inr", "sum"),
        cancelled_orders=("cancelled_orders", "sum"),
        returned_orders=("returned_orders", "sum"),
    )
    out = grouped.reset_index()
    out["session_cvr"] = [metrics.session_cvr(o, s) for o, s in zip(out["orders"], out["sessions"])]
    out["ctr"] = [metrics.ctr(c, i) for c, i in zip(out["clicks"], out["impressions"])]
    out["cancellation_rate"] = [
        metrics.rate(c, o) for c, o in zip(out["cancelled_orders"], out["orders"])
    ]
    out["return_rate"] = [metrics.rate(r, o) for r, o in zip(out["returned_orders"], out["orders"])]
    out["roas"] = [metrics.roas(r, s) for r, s in zip(out["gross_revenue_inr"], out["spend_inr"])]
    return out.sort_values("orders", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Segment behaviour
# ---------------------------------------------------------------------------
def attach_customer_segment(journeys: pd.DataFrame, customer_dim: pd.DataFrame) -> pd.DataFrame:
    """Add ``customer_segment`` to journeys; anonymous journeys get their own label."""
    segment = customer_dim.set_index("customer_id")["customer_segment"]
    out = journeys.copy()
    out["customer_segment"] = out["customer_id"].map(segment).fillna("Anonymous")
    return out


def enrich_orders(orders: pd.DataFrame, journeys_meta: pd.DataFrame, cuts: Iterable[str]) -> pd.DataFrame:
    """Attach **journey-level** cut attributes to each order.

    Overlapping columns (``device_type``, ``platform``, ``region``, ...) are taken from the
    journey, not from the purchase event. Numerator and denominator must be grouped on the
    same definition or the ratio is meaningless: a journey is assigned one device, and the
    orders belonging to it must inherit that device even if the purchase event itself was
    recorded on another.
    """
    columns = ["journey_id", *[c for c in cuts if c != "journey_id"]]
    journey_side = journeys_meta[columns].copy()
    overlap = [c for c in journey_side.columns if c in orders.columns and c != "journey_id"]
    order_side = orders.drop(columns=overlap)
    return order_side.merge(journey_side, on="journey_id", how="left")


def segment_behaviour(
    journeys_meta: pd.DataFrame,
    orders_enriched: pd.DataFrame,
    cut: str,
) -> pd.DataFrame:
    """Behaviour metrics for every value of ``cut``, with Wilson CIs on the key rates."""
    journey_side = journeys_meta.groupby(cut, dropna=False).agg(
        journeys=("journey_id", "size"),
        conversions=("converted_within_7d", "sum"),
        gross_revenue_inr=("total_order_value_inr", "sum"),
        contribution_margin_inr=("total_contribution_margin_inr", "sum"),
        payment_failures=("any_payment_failure", "sum"),
        festival_journeys=("festival_flag", "sum"),
    )
    order_side = orders_enriched.groupby(cut, dropna=False).agg(
        orders=("order_id", "size"),
        returned_orders=("returned_within_30d", "sum"),
        gross_order_value_inr=("order_value_inr", "sum"),
        discount_value_inr=("discount_value_inr", "sum"),
        order_margin_inr=("contribution_margin_inr", "sum"),
    )

    out = journey_side.join(order_side, how="outer").reset_index()
    out["net_order_value_inr"] = out["gross_order_value_inr"] - out["discount_value_inr"]

    out["conversion_rate"] = [
        metrics.rate(c, j) for c, j in zip(out["conversions"], out["journeys"])
    ]
    out["aov_inr"] = [
        metrics.average_order_value(r, o) for r, o in zip(out["gross_order_value_inr"], out["orders"])
    ]
    out["margin_per_order_inr"] = [
        metrics.margin_per_order(m, o) for m, o in zip(out["order_margin_inr"], out["orders"])
    ]
    out["margin_per_journey_inr"] = [
        metrics.margin_per_journey(m, j) for m, j in zip(out["contribution_margin_inr"], out["journeys"])
    ]
    out["payment_failure_rate"] = [
        metrics.rate(f, j) for f, j in zip(out["payment_failures"], out["journeys"])
    ]
    out["return_rate"] = [
        metrics.rate(r, o) for r, o in zip(out["returned_orders"], out["orders"])
    ]
    out["aov_per_journey_inr"] = [
        metrics.rate(r, j) for r, j in zip(out["gross_revenue_inr"], out["journeys"])
    ]

    out = metrics.add_wilson_ci(
        out, success_column="conversions", trial_column="journeys", rate_column="conversion_rate"
    )
    out = metrics.add_wilson_ci(
        out, success_column="payment_failures", trial_column="journeys", rate_column="payment_failure_rate"
    )
    out = metrics.add_wilson_ci(
        out, success_column="returned_orders", trial_column="orders", rate_column="return_rate"
    )

    ordered = [
        cut,
        "journeys",
        "orders",
        "conversions",
        "returned_orders",
        "conversion_rate",
        "conversion_rate_ci_low",
        "conversion_rate_ci_high",
        "aov_inr",
        "margin_per_order_inr",
        "margin_per_journey_inr",
        "payment_failure_rate",
        "payment_failure_rate_ci_low",
        "payment_failure_rate_ci_high",
        "return_rate",
        "return_rate_ci_low",
        "return_rate_ci_high",
        "gross_revenue_inr",
        "contribution_margin_inr",
    ]
    return out[ordered].sort_values("journeys", ascending=False).reset_index(drop=True)


def behaviour_by_cuts(
    journeys_meta: pd.DataFrame,
    orders_enriched: pd.DataFrame,
    cuts: Iterable[str] = JOURNEY_CUTS,
) -> pd.DataFrame:
    """Run :func:`segment_behaviour` for several cuts and stack them into one table."""
    frames = []
    for cut in cuts:
        table = segment_behaviour(journeys_meta, orders_enriched, cut)
        table = table.rename(columns={cut: "cut_value"})
        table.insert(0, "cut", cut)
        frames.append(table)
    return pd.concat(frames, ignore_index=True)


# ---------------------------------------------------------------------------
# Cohort / retention
# ---------------------------------------------------------------------------
def cohort_retention(
    customer_dim: pd.DataFrame,
    orders: pd.DataFrame,
    max_month: int = 12,
) -> pd.DataFrame:
    """Signup-month cohorts: share of the cohort ordering in month 0, 1, 2, …

    A cell is **observable** only if the cohort's month *m* falls inside the data window.
    Unobservable cells are returned as ``NaN`` rather than zero, because "no order" and
    "no data" are different facts.
    """
    customers = customer_dim[["customer_id", "signup_date"]].dropna(subset=["signup_date"]).copy()
    customers["cohort_month"] = customers["signup_date"].dt.to_period("M")
    sizes = (
        customers.groupby("cohort_month")["customer_id"]
        .nunique()
        .rename("cohort_size")
        .rename_axis("cohort_month")
        .reset_index()
    )

    order_rows = orders.dropna(subset=["customer_id"]).merge(
        customers[["customer_id", "cohort_month"]], on="customer_id", how="inner"
    )
    order_rows["order_month"] = order_rows["business_date"].dt.to_period("M")
    order_rows["month_index"] = (
        order_rows["order_month"].astype(int) - order_rows["cohort_month"].astype(int)
    )
    order_rows = order_rows[order_rows["month_index"].between(0, max_month)]

    observed = (
        order_rows.groupby(["cohort_month", "month_index"])["customer_id"]
        .nunique()
        .rename("customers_with_order")
        .reset_index()
    )

    grid = pd.MultiIndex.from_product(
        [sizes["cohort_month"], range(0, max_month + 1)], names=["cohort_month", "month_index"]
    ).to_frame(index=False)
    grid = grid.merge(observed, on=["cohort_month", "month_index"], how="left")
    # A missing cell means no customer in that cohort ordered that month: a true zero.
    grid["customers_with_order"] = grid["customers_with_order"].fillna(0).astype(int)
    grid = grid.merge(sizes, on="cohort_month", how="left")
    grid["retention_rate"] = grid["customers_with_order"] / grid["cohort_size"]

    grid["period_ym"] = (
        grid["cohort_month"].dt.year * 12 + grid["cohort_month"].dt.month + grid["month_index"]
    )
    grid["observable"] = grid["period_ym"].between(DATA_START_YM, DATA_END_YM)
    grid.loc[~grid["observable"], "retention_rate"] = np.nan

    grid["cohort_month"] = grid["cohort_month"].astype(str)
    return grid.drop(columns="period_ym")


def first_order_cohort_retention(orders: pd.DataFrame, max_month: int = 12) -> pd.DataFrame:
    """First-order-month cohorts: share of the cohort ordering in month 0, 1, 2, …

    This is the only retention view that is fully observable inside the data window.
    Signup-month cohorts cannot be used as the primary view because signups run from
    2021 to 2024-07 while orders only exist from 2024-07, so month 0 is measurable for
    a single signup cohort.

    Caveat: a customer's "first order" is the first order **observed in the data**, which
    may not be their true first order, and customers acquired before the window appear as
    new when they first order inside it.
    """
    orders_with_customer = orders.dropna(subset=["customer_id"]).copy()
    first_month = (
        orders_with_customer.groupby("customer_id")["business_date"].min().dt.to_period("M")
    )
    sizes = (
        first_month.value_counts()
        .rename("cohort_size")
        .rename_axis("cohort_month")
        .reset_index()
    )

    orders_with_customer["cohort_month"] = orders_with_customer["customer_id"].map(first_month)
    orders_with_customer["order_month"] = orders_with_customer["business_date"].dt.to_period("M")
    orders_with_customer["month_index"] = (
        orders_with_customer["order_month"].astype(int)
        - orders_with_customer["cohort_month"].astype(int)
    )
    orders_with_customer = orders_with_customer[
        orders_with_customer["month_index"].between(0, max_month)
    ]

    observed = (
        orders_with_customer.groupby(["cohort_month", "month_index"])["customer_id"]
        .nunique()
        .rename("customers_with_order")
        .reset_index()
    )

    grid = pd.MultiIndex.from_product(
        [sizes["cohort_month"], range(0, max_month + 1)], names=["cohort_month", "month_index"]
    ).to_frame(index=False)
    grid = grid.merge(observed, on=["cohort_month", "month_index"], how="left")
    grid["customers_with_order"] = grid["customers_with_order"].fillna(0).astype(int)
    grid = grid.merge(sizes, on="cohort_month", how="left")
    grid["retention_rate"] = grid["customers_with_order"] / grid["cohort_size"]

    grid["period_ym"] = (
        grid["cohort_month"].dt.year * 12 + grid["cohort_month"].dt.month + grid["month_index"]
    )
    grid["observable"] = grid["period_ym"].between(DATA_START_YM, DATA_END_YM)
    grid.loc[~grid["observable"], "retention_rate"] = np.nan

    grid["cohort_month"] = grid["cohort_month"].astype(str)
    return grid.drop(columns="period_ym")


def churn_by_acquisition(customer_dim: pd.DataFrame) -> pd.DataFrame:
    """Churn rate by acquisition channel, with Wilson CIs.

    This uses the snapshot ``churn_180d_label``, which is a different source from the
    journey-derived retention above; the two must not be presented as one series.
    """
    grouped = customer_dim.groupby("acquisition_channel").agg(
        customers=("customer_id", "size"),
        churned=("churn_180d_label", "sum"),
    ).reset_index()
    grouped["churn_rate"] = [metrics.rate(c, n) for c, n in zip(grouped["churned"], grouped["customers"])]
    grouped = metrics.add_wilson_ci(
        grouped, success_column="churned", trial_column="customers", rate_column="churn_rate"
    )
    return grouped.sort_values("churn_rate", ascending=False).reset_index(drop=True)
