"""Experimentation and incremental impact (PLAN.md P5.01–P5.06).

The central problem this module has to respect: **assignment is not random** (S17).
`personalisation_consent` is ``No`` or ``Unknown`` for 21,176 customers, and every one of
them sits in Control. So a naive Control-vs-treatment comparison mixes two differences at
once — the treatment effect and the fact that the treatment arms were only ever offered to
consenting customers.

Three estimates are therefore produced for every comparison:

* **naive** — all Control vs the treatment arm. Biased; reported for contrast only.
* **restricted** — Consent = Yes only, unadjusted. Like-for-like on eligibility.
* **adjusted** — Consent = Yes only, with covariate adjustment by g-computation on a
  logistic model. This is the primary estimate.

The gap between naive and restricted is the **selection effect**, not a treatment effect.

Everything here is *association* unless the design supports more; the wording in the
notebook follows S6.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

SEED = 42

CONTROL = "Control"
TREATMENTS: tuple[str, ...] = ("Personalised Offer", "Personalised Content")

#: Covariates used for balance diagnostics (PLAN.md P5.04).
BALANCE_VARIABLES: tuple[str, ...] = (
    "age_clean",
    "annual_income_band",
    "city_tier",
    "region",
    "preferred_device",
    "customer_segment",
    "loyalty_tier",
    "acquisition_channel",
    "app_user_flag",
    "fraud_risk_band",
    "signup_year",
)

#: Covariates used for adjustment. Deliberately narrower than the balance list:
#: ``customer_segment`` and ``loyalty_tier`` are snapshot fields that may themselves be
#: affected by the treatment, so adjusting for them could introduce post-treatment bias.
ADJUSTMENT_VARIABLES: tuple[str, ...] = (
    "age_clean",
    "annual_income_band",
    "city_tier",
    "region",
    "preferred_device",
    "acquisition_channel",
    "app_user_flag",
    "fraud_risk_band",
    "signup_year",
)

CATEGORICAL_VARIABLES: tuple[str, ...] = (
    "annual_income_band",
    "city_tier",
    "region",
    "preferred_device",
    "customer_segment",
    "loyalty_tier",
    "acquisition_channel",
    "fraud_risk_band",
)


# ---------------------------------------------------------------------------
# P5.01 — analysis units and outcomes
# ---------------------------------------------------------------------------
def customer_outcomes(
    customer_dim: pd.DataFrame, journey: pd.DataFrame, orders: pd.DataFrame
) -> pd.DataFrame:
    """One row per customer with the six declared outcomes.

    Customers with no journey are kept as **non-converters with zero orders**. Dropping them
    would condition on an outcome and inflate every rate; the share with no journey is
    ~21.7% and is balanced across arms, so including them is both correct and harmless.
    """
    journey_rollup = journey.groupby("customer_id").agg(
        n_journeys=("journey_id", "size"),
        converted=("converted_within_7d", "max"),
        n_orders=("n_orders", "sum"),
        gross_revenue_inr=("total_order_value_inr", "sum"),
        discount_inr=("total_discount_value_inr", "sum"),
        contribution_margin_inr=("total_contribution_margin_inr", "sum"),
        payment_failures=("any_payment_failure", "sum"),
    )

    returned = orders.loc[orders["returned_within_30d"] == 1].groupby("customer_id").agg(
        returned_revenue_inr=("order_value_inr", "sum"),
        returned_margin_inr=("contribution_margin_inr", "sum"),
    )

    frame = customer_dim.merge(journey_rollup, on="customer_id", how="left")
    frame = frame.merge(returned, on="customer_id", how="left")

    zero_fill = [
        "n_journeys",
        "converted",
        "n_orders",
        "gross_revenue_inr",
        "discount_inr",
        "contribution_margin_inr",
        "payment_failures",
        "returned_revenue_inr",
        "returned_margin_inr",
    ]
    for column in zero_fill:
        frame[column] = frame[column].fillna(0)
    for column in ("n_journeys", "converted", "n_orders", "payment_failures"):
        frame[column] = frame[column].astype(int)

    frame["return_adjusted_revenue_inr"] = frame["gross_revenue_inr"] - frame["returned_revenue_inr"]
    frame["return_adjusted_margin_inr"] = (
        frame["contribution_margin_inr"] - frame["returned_margin_inr"]
    )
    # Contribution margin already nets the discount. The pre-promotional margin is
    # recovered by adding it back, so the discount cost can be reported separately.
    frame["margin_before_discount_inr"] = (
        frame["contribution_margin_inr"] + frame["discount_inr"]
    )
    frame["signup_year"] = pd.to_datetime(frame["signup_date"]).dt.year
    return frame


OUTCOMES: tuple[str, ...] = (
    "converted",
    "n_orders",
    "gross_revenue_inr",
    "contribution_margin_inr",
    "return_adjusted_margin_inr",
    "payment_failures",
)


# ---------------------------------------------------------------------------
# P5.02 / P5.03 — cohort construction and the consent structure
# ---------------------------------------------------------------------------
def assignment_consistency(journey: pd.DataFrame, customer_dim: pd.DataFrame) -> pd.DataFrame:
    """Check that journey-level and customer-level ``experiment_group`` agree."""
    merged = journey.merge(
        customer_dim[["customer_id", "experiment_group"]],
        on="customer_id",
        how="inner",
        suffixes=("_journey", "_customer"),
    )
    agree = int((merged["experiment_group_journey"] == merged["experiment_group_customer"]).sum())

    return pd.DataFrame(
        [
            {
                "journeys_with_customer": len(merged),
                "journeys_anonymous": int(len(journey) - len(merged)),
                "groups_agree": agree,
                "agreement_pct": round(100 * agree / len(merged), 4),
                "mismatches": len(merged) - agree,
            }
        ]
    )


def consent_structure(customer_dim: pd.DataFrame) -> pd.DataFrame:
    """``personalisation_consent`` x ``experiment_group`` with row and column totals."""
    table = pd.crosstab(
        customer_dim["personalisation_consent"],
        customer_dim["experiment_group"],
        margins=True,
        margins_name="Total",
    )
    table.index.name = "personalisation_consent"
    return table.reset_index()


def consent_only_control_check(customer_dim: pd.DataFrame) -> pd.DataFrame:
    """Which experiment arms contain non-consenting customers?"""
    rows = []
    for consent in ("No", "Unknown"):
        arms = sorted(customer_dim.loc[customer_dim["personalisation_consent"] == consent, "experiment_group"].unique())
        rows.append(
            {
                "consent": consent,
                "customers": int((customer_dim["personalisation_consent"] == consent).sum()),
                "arms_present": ", ".join(arms) if arms else "none",
                "control_only": arms == [CONTROL],
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P5.04 — balance diagnostics
# ---------------------------------------------------------------------------
def _smd_continuous(control: pd.Series, treatment: pd.Series) -> float:
    c = control.dropna().astype(float)
    t = treatment.dropna().astype(float)
    if len(c) < 2 or len(t) < 2:
        return float("nan")
    denominator = np.sqrt((c.var(ddof=1) + t.var(ddof=1)) / 2.0)
    if denominator == 0:
        return float("nan")
    return float((t.mean() - c.mean()) / denominator)


def _smd_binary(p_control: float, p_treatment: float) -> float:
    denominator = np.sqrt((p_control * (1 - p_control) + p_treatment * (1 - p_treatment)) / 2.0)
    if denominator == 0:
        return 0.0
    return float((p_treatment - p_control) / denominator)


def balance_table(
    frame: pd.DataFrame,
    *,
    control: str = CONTROL,
    treatment: str = "Personalised Offer",
    variables: Sequence[str] = BALANCE_VARIABLES,
    group_column: str = "experiment_group",
) -> pd.DataFrame:
    """Standardised mean differences per variable level.

    Continuous variables contribute one row; categorical variables contribute one row per
    level, with a separate row for missingness so that differential missingness cannot hide.
    ``|SMD| > 0.1`` is the conventional imbalance threshold.
    """
    subset = frame.loc[frame[group_column].isin([control, treatment])]
    left = subset.loc[subset[group_column] == control]
    right = subset.loc[subset[group_column] == treatment]

    rows: list[dict[str, Any]] = []
    for variable in variables:
        if variable not in subset.columns:
            continue
        values = subset[variable]

        if pd.api.types.is_numeric_dtype(values) and values.nunique() > 2:
            rows.append(
                {
                    "variable": variable,
                    "level": "mean",
                    "control_value": float(left[variable].mean()),
                    "treatment_value": float(right[variable].mean()),
                    "smd": _smd_continuous(left[variable], right[variable]),
                    "n_control": int(left[variable].notna().sum()),
                    "n_treatment": int(right[variable].notna().sum()),
                }
            )
            # differential missingness is itself an imbalance
            missing_smd = _smd_binary(
                float(left[variable].isna().mean()), float(right[variable].isna().mean())
            )
            rows.append(
                {
                    "variable": variable,
                    "level": "missing",
                    "control_value": float(left[variable].isna().mean()),
                    "treatment_value": float(right[variable].isna().mean()),
                    "smd": missing_smd,
                    "n_control": len(left),
                    "n_treatment": len(right),
                }
            )
            continue

        levels = sorted(values.dropna().unique().tolist())
        for level in levels:
            p_control = float((left[variable] == level).mean())
            p_treatment = float((right[variable] == level).mean())
            rows.append(
                {
                    "variable": variable,
                    "level": str(level),
                    "control_value": p_control,
                    "treatment_value": p_treatment,
                    "smd": _smd_binary(p_control, p_treatment),
                    "n_control": len(left),
                    "n_treatment": len(right),
                }
            )
        if values.isna().any():
            p_control = float(left[variable].isna().mean())
            p_treatment = float(right[variable].isna().mean())
            rows.append(
                {
                    "variable": variable,
                    "level": "missing",
                    "control_value": p_control,
                    "treatment_value": p_treatment,
                    "smd": _smd_binary(p_control, p_treatment),
                    "n_control": len(left),
                    "n_treatment": len(right),
                }
            )

    out = pd.DataFrame(rows)
    out["abs_smd"] = out["smd"].abs()
    out["imbalanced"] = out["abs_smd"] > 0.1
    return out.sort_values(["variable", "abs_smd"], ascending=[True, False]).reset_index(drop=True)


def balance_summary(balance: pd.DataFrame) -> pd.DataFrame:
    """Worst |SMD| per variable, which is what a Love plot shows."""
    return (
        balance.groupby("variable", as_index=False)
        .agg(max_abs_smd=("abs_smd", "max"), worst_level=("level", "first"))
        .assign(imbalanced=lambda d: d["max_abs_smd"] > 0.1)
        .sort_values("max_abs_smd", ascending=False)
        .reset_index(drop=True)
    )


# ---------------------------------------------------------------------------
# P5.05 / P5.06 — effect estimates
# ---------------------------------------------------------------------------
def _difference_in_rates(frame: pd.DataFrame, control: str, treatment: str, outcome: str) -> float:
    control_mean = float(frame.loc[frame["experiment_group"] == control, outcome].mean())
    treatment_mean = float(frame.loc[frame["experiment_group"] == treatment, outcome].mean())
    return treatment_mean - control_mean


def bootstrap_difference(
    frame: pd.DataFrame,
    *,
    control: str = CONTROL,
    treatment: str = "Personalised Offer",
    outcome: str = "converted",
    n_boot: int = 2000,
    seed: int = SEED,
    cluster_column: str | None = None,
) -> dict[str, float]:
    """Difference in means with a percentile bootstrap CI.

    Resampling is by **customer** by default. Pass ``cluster_column`` to resample clusters
    (used for the journey-level secondary analysis, where journeys within a customer are not
    independent).
    """
    rng = np.random.default_rng(seed)
    subset = frame.loc[frame["experiment_group"].isin([control, treatment])]

    if cluster_column is None:
        control_values = subset.loc[subset["experiment_group"] == control, outcome].to_numpy(float)
        treatment_values = subset.loc[subset["experiment_group"] == treatment, outcome].to_numpy(float)
        point = treatment_values.mean() - control_values.mean()

        draws = np.empty(n_boot)
        for i in range(n_boot):
            c = rng.choice(control_values, size=len(control_values), replace=True)
            t = rng.choice(treatment_values, size=len(treatment_values), replace=True)
            draws[i] = t.mean() - c.mean()
    else:
        control_frame = subset.loc[subset["experiment_group"] == control, [cluster_column, outcome]]
        treatment_frame = subset.loc[subset["experiment_group"] == treatment, [cluster_column, outcome]]
        point = _difference_in_rates(subset, control, treatment, outcome)

        control_groups = control_frame.groupby(cluster_column)[outcome].mean()
        treatment_groups = treatment_frame.groupby(cluster_column)[outcome].mean()

        draws = np.empty(n_boot)
        for i in range(n_boot):
            c = rng.choice(control_groups.to_numpy(float), size=len(control_groups), replace=True)
            t = rng.choice(treatment_groups.to_numpy(float), size=len(treatment_groups), replace=True)
            draws[i] = t.mean() - c.mean()

    return {
        "difference": float(point),
        "ci_low": float(np.percentile(draws, 2.5)),
        "ci_high": float(np.percentile(draws, 97.5)),
        "n_control": int((subset["experiment_group"] == control).sum()),
        "n_treatment": int((subset["experiment_group"] == treatment).sum()),
    }


def _adjusted_model(features: Sequence[str]) -> Pipeline:
    """Preprocessing + logistic model.

    ``features`` must include the treatment indicator, otherwise the model has nothing to
    estimate and every adjusted effect collapses to zero.
    """
    categorical = [v for v in features if v in CATEGORICAL_VARIABLES]
    numeric = [v for v in features if v not in CATEGORICAL_VARIABLES]

    transformers = []
    if numeric:
        transformers.append(
            ("num", Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]), list(numeric))
        )
    if categorical:
        transformers.append(
            ("cat", Pipeline([("impute", SimpleImputer(strategy="constant", fill_value="Missing")), ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), list(categorical))
        )

    return Pipeline(
        [
            ("prepare", ColumnTransformer(transformers)),
            ("model", LogisticRegression(max_iter=2000, random_state=SEED)),
        ]
    )


def adjusted_effect(
    frame: pd.DataFrame,
    *,
    control: str = CONTROL,
    treatment: str = "Personalised Offer",
    outcome: str = "converted",
    variables: Sequence[str] = ADJUSTMENT_VARIABLES,
    n_boot: int = 400,
    seed: int = SEED,
) -> dict[str, float]:
    """Average marginal effect of the treatment from a covariate-adjusted logistic model.

    G-computation: fit once, then predict every customer under treatment and under control
    and average. The reported effect is the difference in mean predicted probability, which
    is on the same percentage-point scale as the unadjusted estimate.
    """
    subset = frame.loc[frame["experiment_group"].isin([control, treatment])].copy()
    subset["_treated"] = (subset["experiment_group"] == treatment).astype(int)

    features = ["_treated", *variables]

    def fit_ame(data: pd.DataFrame) -> float:
        model = _adjusted_model(features)
        model.fit(data[features], data[outcome].astype(int))
        treated = data[features].copy()
        treated["_treated"] = 1
        control_rows = data[features].copy()
        control_rows["_treated"] = 0
        p_treated = model.predict_proba(treated)[:, 1]
        p_control = model.predict_proba(control_rows)[:, 1]
        return float(p_treated.mean() - p_control.mean())

    point = fit_ame(subset)

    rng = np.random.default_rng(seed)
    draws = np.empty(n_boot)
    for i in range(n_boot):
        sample = subset.iloc[rng.integers(0, len(subset), size=len(subset))]
        draws[i] = fit_ame(sample)

    return {
        "difference": point,
        "ci_low": float(np.percentile(draws, 2.5)),
        "ci_high": float(np.percentile(draws, 97.5)),
        "n_control": int((subset["experiment_group"] == control).sum()),
        "n_treatment": int((subset["experiment_group"] == treatment).sum()),
    }


def estimate_ladder(
    frame: pd.DataFrame,
    *,
    control: str = CONTROL,
    treatment: str = "Personalised Offer",
    outcome: str = "converted",
    n_boot: int = 2000,
    n_boot_adjusted: int = 400,
    seed: int = SEED,
) -> pd.DataFrame:
    """Naive, restricted and adjusted estimates side by side.

    The naive-minus-restricted gap is the **selection effect**: it is what the non-consenting
    Control customers contribute when they are left in the comparison.
    """
    consent_yes = frame.loc[frame["personalisation_consent"] == "Yes"]

    naive = bootstrap_difference(frame, control=control, treatment=treatment, outcome=outcome, n_boot=n_boot, seed=seed)
    restricted = bootstrap_difference(consent_yes, control=control, treatment=treatment, outcome=outcome, n_boot=n_boot, seed=seed)
    adjusted = adjusted_effect(consent_yes, control=control, treatment=treatment, outcome=outcome, n_boot=n_boot_adjusted, seed=seed)

    rows = [
        ("naive (all Control vs treatment)", naive, "biased: Control contains non-consenting customers"),
        ("restricted (Consent = Yes only)", restricted, "like-for-like on eligibility, unadjusted"),
        ("adjusted (Consent = Yes, covariates)", adjusted, "g-computation on a logistic model"),
    ]
    out = pd.DataFrame(
        [
            {
                "comparison": f"{control} vs {treatment}",
                "outcome": outcome,
                "estimate": label,
                "difference": stats["difference"],
                "ci_low": stats["ci_low"],
                "ci_high": stats["ci_high"],
                "n_control": stats["n_control"],
                "n_treatment": stats["n_treatment"],
                "note": note,
            }
            for label, stats, note in rows
        ]
    )
    out["difference_pp"] = 100 * out["difference"]
    out["ci_low_pp"] = 100 * out["ci_low"]
    out["ci_high_pp"] = 100 * out["ci_high"]
    return out


# ---------------------------------------------------------------------------
# P5.07 — secondary outcomes
# ---------------------------------------------------------------------------
SECONDARY_OUTCOMES: tuple[str, ...] = (
    "gross_revenue_inr",
    "contribution_margin_inr",
    "return_adjusted_margin_inr",
    "discount_inr",
    "payment_failures",
)


def _bootstrap_means(
    control_values: np.ndarray,
    treatment_values: np.ndarray,
    n_boot: int,
    rng: np.random.Generator,
) -> np.ndarray:
    draws = np.empty(n_boot)
    for i in range(n_boot):
        c = rng.choice(control_values, size=len(control_values), replace=True)
        t = rng.choice(treatment_values, size=len(treatment_values), replace=True)
        draws[i] = t.mean() - c.mean()
    return draws


def secondary_outcomes(
    frame: pd.DataFrame,
    *,
    treatment: str = "Personalised Offer",
    control: str = CONTROL,
    n_boot: int = 2000,
    seed: int = SEED,
) -> pd.DataFrame:
    """Secondary outcomes per 1,000 consenting customers, with bootstrap CIs.

    Reported per 1,000 customers because a per-customer effect in rupees is too small to
    read. AOV is a ratio of sums (revenue / orders) and is bootstrapped by customer, so the
    numerator and denominator always come from the same resampled population.
    """
    subset = frame.loc[
        frame["experiment_group"].isin([control, treatment])
        & (frame["personalisation_consent"] == "Yes")
    ]
    left = subset.loc[subset["experiment_group"] == control]
    right = subset.loc[subset["experiment_group"] == treatment]
    rng = np.random.default_rng(seed)

    rows: list[dict[str, Any]] = []
    for outcome in SECONDARY_OUTCOMES:
        control_values = left[outcome].to_numpy(float)
        treatment_values = right[outcome].to_numpy(float)
        draws = _bootstrap_means(control_values, treatment_values, n_boot, rng)
        difference = treatment_values.mean() - control_values.mean()
        rows.append(
            {
                "outcome": outcome,
                "control_per_1000": 1000 * control_values.mean(),
                "treatment_per_1000": 1000 * treatment_values.mean(),
                "difference_per_1000": 1000 * difference,
                "ci_low_per_1000": 1000 * float(np.percentile(draws, 2.5)),
                "ci_high_per_1000": 1000 * float(np.percentile(draws, 97.5)),
            }
        )

    # AOV: ratio of sums, resampled by customer
    revenue = right["gross_revenue_inr"].to_numpy(float)
    order_counts = right["n_orders"].to_numpy(float)
    control_revenue = left["gross_revenue_inr"].to_numpy(float)
    control_orders = left["n_orders"].to_numpy(float)

    control_aov = control_revenue.sum() / control_orders.sum()
    treatment_aov = revenue.sum() / order_counts.sum()
    draws = np.empty(n_boot)
    for i in range(n_boot):
        c_idx = rng.integers(0, len(control_revenue), size=len(control_revenue))
        t_idx = rng.integers(0, len(revenue), size=len(revenue))
        c_aov = control_revenue[c_idx].sum() / control_orders[c_idx].sum()
        t_aov = revenue[t_idx].sum() / order_counts[t_idx].sum()
        draws[i] = t_aov - c_aov

    rows.append(
        {
            "outcome": "average_order_value_inr",
            "control_per_1000": np.nan,
            "treatment_per_1000": np.nan,
            "difference_per_1000": float(treatment_aov - control_aov),
            "ci_low_per_1000": float(np.percentile(draws, 2.5)),
            "ci_high_per_1000": float(np.percentile(draws, 97.5)),
            "control_aov_inr": control_aov,
            "treatment_aov_inr": treatment_aov,
        }
    )

    out = pd.DataFrame(rows)
    out["treatment"] = treatment
    out["clears_zero"] = (out["ci_low_per_1000"] > 0) | (out["ci_high_per_1000"] < 0)
    return out


# ---------------------------------------------------------------------------
# P5.08 — practical significance
# ---------------------------------------------------------------------------
def incremental_margin_per_customer(
    frame: pd.DataFrame,
    *,
    treatment: str = "Personalised Offer",
    control: str = CONTROL,
    n_boot: int = 2000,
    seed: int = SEED,
) -> dict[str, float]:
    """Adjusted incremental contribution margin per customer, with a bootstrap CI.

    This is the quantity the delivery cost has to be compared against: the break-even
    delivery cost per treated customer **is** this number.
    """
    subset = frame.loc[
        frame["experiment_group"].isin([control, treatment])
        & (frame["personalisation_consent"] == "Yes")
    ]
    treated = subset.assign(_t=(subset["experiment_group"] == treatment).astype(int))

    features = ["_t", *ADJUSTMENT_VARIABLES]

    def fit_ame(data: pd.DataFrame) -> float:
        numeric = [v for v in features if v not in CATEGORICAL_VARIABLES]
        categorical = [v for v in features if v in CATEGORICAL_VARIABLES]
        transformers = [("num", Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]), numeric)]
        if categorical:
            transformers.append(("cat", Pipeline([("impute", SimpleImputer(strategy="constant", fill_value="Missing")), ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), categorical))
        model = Pipeline([("prepare", ColumnTransformer(transformers)), ("model", LinearRegression())])
        model.fit(data[features], data["contribution_margin_inr"].astype(float))

        treated_rows = data[features].copy()
        treated_rows["_t"] = 1
        control_rows = data[features].copy()
        control_rows["_t"] = 0
        return float(model.predict(treated_rows).mean() - model.predict(control_rows).mean())

    point = fit_ame(treated)
    rng = np.random.default_rng(seed)
    draws = np.empty(n_boot)
    for i in range(n_boot):
        sample = treated.iloc[rng.integers(0, len(treated), size=len(treated))]
        draws[i] = fit_ame(sample)

    return {
        "incremental_margin_per_customer_inr": point,
        "ci_low_inr": float(np.percentile(draws, 2.5)),
        "ci_high_inr": float(np.percentile(draws, 97.5)),
    }


def breakeven_sensitivity(
    incremental: Mapping[str, float], assumed_costs: Sequence[float]
) -> pd.DataFrame:
    """For each assumed delivery cost, does the whole CI clear it?"""
    rows = []
    for cost in assumed_costs:
        rows.append(
            {
                "assumed_delivery_cost_per_customer_inr": cost,
                "point_clears": incremental["incremental_margin_per_customer_inr"] > cost,
                "ci_low_clears": incremental["ci_low_inr"] > cost,
                "margin_per_1000_after_cost_inr": 1000
                * (incremental["incremental_margin_per_customer_inr"] - cost),
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P5.09 — exploratory heterogeneity
# ---------------------------------------------------------------------------
def heterogeneity(
    frame: pd.DataFrame,
    *,
    treatment: str = "Personalised Offer",
    by: Sequence[str],
    control: str = CONTROL,
    n_boot: int = 500,
    seed: int = SEED,
) -> pd.DataFrame:
    """Subgroup conversion lifts, flagged where the cell is too small to interpret (S16).

    These are **exploratory**. No multiplicity correction is applied and none of these
    contrasts was pre-registered; they are for generating hypotheses, not for ranking.
    """
    consent_yes = frame.loc[frame["personalisation_consent"] == "Yes"]
    rows: list[dict[str, Any]] = []

    for variable in by:
        for level, group in consent_yes.groupby(variable):
            if not group["experiment_group"].isin([control, treatment]).any():
                continue
            stats = bootstrap_difference(
                group, control=control, treatment=treatment, outcome="converted",
                n_boot=n_boot, seed=seed,
            )
            control_rows = group.loc[group["experiment_group"] == control]
            treatment_rows = group.loc[group["experiment_group"] == treatment]
            positives = int(control_rows["converted"].sum() + treatment_rows["converted"].sum())

            rows.append(
                {
                    "variable": variable,
                    "level": str(level),
                    "n_control": len(control_rows),
                    "n_treatment": len(treatment_rows),
                    "positives": positives,
                    "difference_pp": 100 * stats["difference"],
                    "ci_low_pp": 100 * stats["ci_low"],
                    "ci_high_pp": 100 * stats["ci_high"],
                    "indicative_only": bool(
                        len(control_rows) < 200 or len(treatment_rows) < 200 or positives < 30
                    ),
                }
            )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P5.10 — supporting evidence from campaign cells
# ---------------------------------------------------------------------------
def campaign_cell_summary(campaign_day: pd.DataFrame) -> pd.DataFrame:
    """Descriptive comparison of the campaign test cells.

    ``Holdout`` rows still carry spend and impressions, which is why the cell is described
    by impressions and sessions rather than by spend alone.
    """
    grouped = campaign_day.groupby("experiment_cell").agg(
        campaign_days=("performance_date", "nunique"),
        impressions=("impressions", "sum"),
        clicks=("clicks", "sum"),
        landing_page_sessions=("landing_page_sessions", "sum"),
        attributed_conversions_7d=("attributed_conversions_7d", "sum"),
        actual_spend_inr=("actual_spend_inr", "sum"),
        incremental_conversions_estimate=("incremental_conversions_estimate", "sum"),
        incremental_rows=("incremental_conversions_estimate", "count"),
    ).reset_index()

    grouped["conversions_per_1000_impressions"] = 1000 * grouped["attributed_conversions_7d"] / grouped["impressions"]
    grouped["sessions_per_1000_impressions"] = 1000 * grouped["landing_page_sessions"] / grouped["impressions"]
    grouped["ctr_pct"] = 100 * grouped["clicks"] / grouped["impressions"]
    grouped["cpm_inr"] = grouped["actual_spend_inr"] / grouped["impressions"] * 1000
    grouped["incremental_per_row"] = grouped["incremental_conversions_estimate"] / grouped["incremental_rows"].replace(0, np.nan)
    return grouped.sort_values("impressions", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------------------
# P5.11 — power for a better experiment
# ---------------------------------------------------------------------------
def required_sample_size(
    baseline_rate: float, minimum_detectable_effect: float, alpha: float = 0.05, power: float = 0.8
) -> int:
    """Customers required **per arm** for a two-proportion test."""
    from scipy.stats import norm

    p1 = float(baseline_rate)
    p2 = float(baseline_rate + minimum_detectable_effect)
    z_alpha = norm.ppf(1 - alpha / 2)
    z_power = norm.ppf(power)
    variance = p1 * (1 - p1) + p2 * (1 - p2)
    return int(np.ceil(((z_alpha + z_power) ** 2 * variance) / (p2 - p1) ** 2))


def design_scenarios(
    baseline_rate: float, monthly_reachable: float, effects: Sequence[float], arms: int = 2
) -> pd.DataFrame:
    """Sample size and run length for a set of candidate effects."""
    rows = []
    for effect in effects:
        per_arm = required_sample_size(baseline_rate, effect)
        total = per_arm * arms
        rows.append(
            {
                "minimum_detectable_effect_pp": 100 * effect,
                "customers_per_arm": per_arm,
                "customers_total": total,
                "months_required": total / monthly_reachable,
                "arms": arms,
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P5.12 — language audit
# ---------------------------------------------------------------------------
BANNED_PHRASES: tuple[str, ...] = (
    "caused",
    "proves that",
    "proved that",
    "drove the",
    "guarantees",
    "will increase sales",
)

REQUIRED_QUALIFIERS: tuple[str, ...] = (
    "association",
    "not a causal",
    "non-random",
)


def language_audit(text: str) -> pd.DataFrame:
    """Scan prose for causal wording that the design does not support (S6)."""
    lowered = text.lower()
    rows = []
    for phrase in BANNED_PHRASES:
        rows.append({"phrase": phrase, "kind": "banned", "occurrences": lowered.count(phrase)})
    for phrase in REQUIRED_QUALIFIERS:
        rows.append({"phrase": phrase, "kind": "required", "occurrences": lowered.count(phrase)})
    return pd.DataFrame(rows)
