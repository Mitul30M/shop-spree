"""Metric primitives (PLAN.md P3.01).

Rules, from `AGENTS.md` §4.5 and S5:

* A denominator of **0 or NaN returns NaN** — never 0, never infinity.
* A group-level metric is **sum(numerator) / sum(denominator)**, never the mean of
  row-level ratios. Callers aggregate first, then call these functions.
* Every metric is named so its money type is obvious: `*_inr` columns in, labelled
  ratios out.

Money definitions used here are recorded in `DQ-021`:

=======  ==============================================================
term     definition
=======  ==============================================================
gross    `order_value_inr` as booked; the discount is **not** netted out
net      `order_value_inr - discount_value_inr`, the amount the customer pays
margin   `contribution_margin_inr` as given; may be negative
return-  gross revenue excluding orders with `returned_within_30d = 1`
adjusted
=======  ==============================================================
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    log_loss,
    roc_auc_score,
)

NAN = float("nan")


# ---------------------------------------------------------------------------
# Core division rule
# ---------------------------------------------------------------------------
def safe_divide(numerator: float, denominator: float) -> float:
    """Divide, returning ``NaN`` where the denominator is 0 or missing.

    This is the only division allowed in the project: a zero denominator means the
    metric is undefined, not zero.
    """
    if denominator is None or numerator is None:
        return NAN
    try:
        if pd.isna(denominator) or pd.isna(numerator):
            return NAN
    except (TypeError, ValueError):
        pass
    if denominator == 0:
        return NAN
    return float(numerator) / float(denominator)


def safe_divide_series(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    """Vectorised :func:`safe_divide` for aligned Series."""
    denominator = denominator.astype(float)
    numerator = numerator.astype(float)
    result = numerator / denominator
    invalid = denominator.isna() | (denominator == 0) | numerator.isna()
    return result.mask(invalid, np.nan)


# ---------------------------------------------------------------------------
# Named metrics
# ---------------------------------------------------------------------------
def ctr(clicks: float, impressions: float) -> float:
    """Click-through rate = clicks / impressions."""
    return safe_divide(clicks, impressions)


def session_cvr(orders: float, sessions: float) -> float:
    """Session conversion rate = orders / sessions."""
    return safe_divide(orders, sessions)


def cpa(spend_inr: float, conversions: float) -> float:
    """Cost per acquisition in INR = spend / conversions."""
    return safe_divide(spend_inr, conversions)


def roas(revenue_inr: float, spend_inr: float) -> float:
    """Return on ad spend = revenue / spend."""
    return safe_divide(revenue_inr, spend_inr)


def contribution_roas(margin_inr: float, spend_inr: float) -> float:
    """Contribution ROAS = contribution margin / spend."""
    return safe_divide(margin_inr, spend_inr)


def return_adjusted_revenue(gross_revenue_inr: float, returned_revenue_inr: float) -> float:
    """Gross revenue excluding the value of returned orders."""
    if gross_revenue_inr is None or returned_revenue_inr is None:
        return NAN
    try:
        if pd.isna(gross_revenue_inr) or pd.isna(returned_revenue_inr):
            return NAN
    except (TypeError, ValueError):
        pass
    return float(gross_revenue_inr) - float(returned_revenue_inr)


def net_order_value(gross_order_value_inr: float, discount_value_inr: float) -> float:
    """Net order value = gross order value less the discount applied."""
    if gross_order_value_inr is None or discount_value_inr is None:
        return NAN
    try:
        if pd.isna(gross_order_value_inr) or pd.isna(discount_value_inr):
            return NAN
    except (TypeError, ValueError):
        pass
    return float(gross_order_value_inr) - float(discount_value_inr)


def average_order_value(revenue_inr: float, orders: float) -> float:
    """Average order value in INR = revenue / orders."""
    return safe_divide(revenue_inr, orders)


def margin_per_order(margin_inr: float, orders: float) -> float:
    """Contribution margin per order in INR."""
    return safe_divide(margin_inr, orders)


def margin_per_journey(margin_inr: float, journeys: float) -> float:
    """Contribution margin per journey in INR."""
    return safe_divide(margin_inr, journeys)


def rate(numerator: float, denominator: float) -> float:
    """A generic proportion, e.g. conversion or return rate."""
    return safe_divide(numerator, denominator)


# ---------------------------------------------------------------------------
# Uncertainty
# ---------------------------------------------------------------------------
def wilson_interval(successes: float, trials: float, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a proportion (95% by default).

    Preferred over the normal approximation because it behaves sanely for small
    counts and at proportions near 0 or 1, which is exactly where subgroup rates
    in this project sit.
    """
    if trials is None or successes is None:
        return (NAN, NAN)
    try:
        if pd.isna(trials) or pd.isna(successes):
            return (NAN, NAN)
    except (TypeError, ValueError):
        return (NAN, NAN)
    trials = float(trials)
    if trials <= 0:
        return (NAN, NAN)

    p = float(successes) / trials
    denominator = 1.0 + z * z / trials
    centre = (p + z * z / (2.0 * trials)) / denominator
    half = (
        z * math.sqrt(p * (1.0 - p) / trials + z * z / (4.0 * trials * trials)) / denominator
    )
    return (max(0.0, centre - half), min(1.0, centre + half))


def add_wilson_ci(
    frame: pd.DataFrame,
    *,
    success_column: str,
    trial_column: str,
    rate_column: str,
    z: float = 1.96,
) -> pd.DataFrame:
    """Add ``<rate_column>_ci_low`` / ``_ci_high`` columns from a Wilson interval."""
    successes = frame[success_column].astype(float)
    trials = frame[trial_column].astype(float)

    bounds = [wilson_interval(s, t, z=z) for s, t in zip(successes, trials)]
    out = frame.copy()
    out[f"{rate_column}_ci_low"] = [b[0] for b in bounds]
    out[f"{rate_column}_ci_high"] = [b[1] for b in bounds]
    return out


# ---------------------------------------------------------------------------
# Classification metrics (P7.01)
# ---------------------------------------------------------------------------
# Probabilistic classifiers need more than one number: a model can rank well and still quote
# probabilities you cannot multiply by money. Ranking is reported by PR-AUC (sensitive to the
# ~25% positive class) and ROC-AUC; probability quality by Brier, log-loss and ECE.
def classification_metrics(y_true: Any, probabilities: Any) -> dict[str, float | int]:
    """PR-AUC, ROC-AUC, Brier and log-loss for predicted probabilities.

    PR-AUC is the primary ranking metric because the positive class is ~25%, and Brier /
    log-loss report probability quality. A single-class sample cannot be ranked, so the AUCs
    return ``NaN`` rather than 0 — a 0 would read as "perfectly wrong" instead of "not
    defined" (S5: never turn a missing denominator into a number).
    """
    y = np.asarray(y_true).astype(int)
    p = np.asarray(probabilities, dtype=float)
    if y.shape != p.shape:
        raise ValueError(f"shape mismatch: y {y.shape} vs probabilities {p.shape}")
    if len(y) == 0:
        raise ValueError("no rows to score")

    result: dict[str, float | int] = {
        "n": int(len(y)),
        "positives": int(y.sum()),
        "prevalence": float(y.mean()),
    }
    if len(np.unique(y)) < 2:
        result["pr_auc"] = float("nan")
        result["roc_auc"] = float("nan")
    else:
        result["pr_auc"] = float(average_precision_score(y, p))
        result["roc_auc"] = float(roc_auc_score(y, p))
    result["brier"] = float(brier_score_loss(y, p))
    result["log_loss"] = float(log_loss(y, p, labels=[0, 1]))
    return result


def reliability_table(y_true: Any, probabilities: Any, *, n_bins: int = 10) -> pd.DataFrame:
    """Observed vs predicted conversion by probability bin (calibration evidence).

    Empty bins are dropped rather than filled with zero, and each surviving bin carries its
    share of the sample so :func:`expected_calibration_error` can weight it.
    """
    y = np.asarray(y_true).astype(int)
    p = np.asarray(probabilities, dtype=float)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    index = np.clip(np.digitize(p, edges[1:-1], right=True), 0, n_bins - 1)

    rows: list[dict[str, float | int]] = []
    for bucket in range(n_bins):
        mask = index == bucket
        if not mask.any():
            continue
        rows.append(
            {
                "bin_lower": float(edges[bucket]),
                "bin_upper": float(edges[bucket + 1]),
                "n": int(mask.sum()),
                "mean_predicted": float(p[mask].mean()),
                "observed_rate": float(y[mask].mean()),
            }
        )

    table = pd.DataFrame(rows)
    table["abs_gap"] = (table["mean_predicted"] - table["observed_rate"]).abs()
    table["weight"] = table["n"] / len(y)
    return table


def expected_calibration_error(y_true: Any, probabilities: Any, *, n_bins: int = 10) -> float:
    """Weighted mean absolute gap between predicted and observed rates (ECE)."""
    table = reliability_table(y_true, probabilities, n_bins=n_bins)
    return float((table["abs_gap"] * table["weight"]).sum())
