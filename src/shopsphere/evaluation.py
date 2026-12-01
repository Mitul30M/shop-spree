"""Phase 8 — final evaluation of the frozen model (PLAN.md P8.01 to P8.07).

Everything here scores an **already frozen** artefact: the model, calibrator and threshold are
read from ``outputs/models/model_manifest.json`` and nothing is re-fitted or re-tuned. The rule
for the whole phase is that the test period is read **once**, so the functions take the scored
frame rather than deciding which rows to use.

Design notes
------------
* **Uncertainty is customer-clustered.** 55.36% of test customers also appear in train or
  validation (`DQ-031`), so journeys are not independent observations. Every interval resamples
  *customers*, never rows.
* **Within a customer, dependence is preserved** by resampling whole customers and taking all of
  their journeys (the same construction Phase 6 validated).
* **A metric with a zero denominator returns NaN**, never 0 and never infinity (`S5`). This
  matters for subgroups, where a small cell can have no positives.
* **SHAP is exact, not sampled.** For a linear model the Shapley values of the log-odds have a
  closed form, ``phi_j = w_j * (x_j - E[x_j])``, so they are computed directly and checked for
  additivity rather than approximated.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from shopsphere.metrics import (
    classification_metrics,
    expected_calibration_error,
    safe_divide,
    wilson_interval,
)
from shopsphere.modelling import (
    MODEL_FEATURES,
    SEED,
    STRUCTURAL_FEATURES,
    fit_on_train,
    predict_calibrated,
)

#: Minimum cell size before a subgroup result is treated as evidence rather than illustration (S16).
MIN_SUBGROUP_N = 200
MIN_SUBGROUP_POSITIVES = 30

#: Conventional PSI reading: < 0.10 stable, 0.10-0.25 investigate, > 0.25 material shift.
PSI_WATCH = 0.10
PSI_ALERT = 0.25


# ---------------------------------------------------------------------------
# Identity and scoring
# ---------------------------------------------------------------------------
def frozen_model_version(manifest: Mapping[str, Any]) -> str:
    """A short, stable identifier for the frozen artefact.

    Derived from the model file hash so two different freezes can never share a version string,
    and so a predictions table can always be traced back to the exact bytes that produced it.
    """
    digest = str(manifest["artefacts"]["model_joblib_sha256"])[:12]
    return f"phase7-{manifest['model']['kind']}-{digest}"


def score_rows(
    bundle: Mapping[str, Any],
    rows: pd.DataFrame,
    *,
    features: Sequence[str] = MODEL_FEATURES,
    threshold: float,
    model_version: str,
) -> pd.DataFrame:
    """Attach raw score, calibrated probability and the frozen decision to ``rows``.

    The decision is ``predicted_probability >= threshold`` with the threshold coming from the
    manifest. Nothing here can change the threshold, which is the point: P8.03 forbids re-tuning
    on test.
    """
    if not 0.0 <= threshold <= 1.0:
        raise ValueError(f"threshold must be a probability, got {threshold!r}")

    out = rows.copy()
    out["raw_score"] = np.asarray(
        bundle["pipeline"].predict_proba(rows[list(features)])[:, 1], dtype=float
    )
    out["predicted_probability"] = predict_calibrated(bundle, rows, features=features)
    out["decision_threshold"] = float(threshold)
    out["predicted_label"] = (out["predicted_probability"] >= threshold).astype(int)
    out["model_version"] = model_version
    return out


def decision_metrics(y_true: Any, probabilities: Any, threshold: float) -> dict[str, float | int]:
    """Confusion-matrix quantities at a fixed threshold, in the S5 style.

    ``fpr`` and ``fnr`` are the two error rates a fairness review needs; ``npv`` answers "if we
    did not contact this journey, how often were we right". Any denominator of zero yields NaN.
    """
    y = np.asarray(y_true).astype(int)
    p = np.asarray(probabilities, dtype=float)
    if y.shape != p.shape:
        raise ValueError(f"shape mismatch: y {y.shape} vs probabilities {p.shape}")

    flagged = p >= threshold
    tp = int(np.sum(flagged & (y == 1)))
    fp = int(np.sum(flagged & (y == 0)))
    fn = int(np.sum(~flagged & (y == 1)))
    tn = int(np.sum(~flagged & (y == 0)))

    return {
        "threshold": float(threshold),
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "true_negatives": tn,
        "flagged": tp + fp,
        "flagged_rate": safe_divide(tp + fp, len(y)),
        "precision": safe_divide(tp, tp + fp),
        "recall": safe_divide(tp, tp + fn),
        "false_positive_rate": safe_divide(fp, fp + tn),
        "false_negative_rate": safe_divide(fn, fn + tp),
        "specificity": safe_divide(tn, tn + fp),
        "negative_predictive_value": safe_divide(tn, tn + fn),
    }


def evaluation_metrics(y_true: Any, probabilities: Any, threshold: float) -> dict[str, float | int]:
    """The full P8.01 metric set for one scored population."""
    y = np.asarray(y_true).astype(int)
    p = np.asarray(probabilities, dtype=float)

    result: dict[str, float | int] = dict(classification_metrics(y, p))
    result["ece"] = expected_calibration_error(y, p)
    result["calibration_in_the_large"] = float(np.mean(p) - np.mean(y))
    result.update(decision_metrics(y, p, threshold))
    return result


# ---------------------------------------------------------------------------
# Customer-clustered bootstrap
# ---------------------------------------------------------------------------
def cluster_key(
    frame: pd.DataFrame,
    *,
    customer_column: str = "customer_id",
    journey_column: str = "journey_id",
) -> np.ndarray:
    """Cluster label per row: the customer, or the journey itself when the customer is anonymous.

    Naively filling a missing ``customer_id`` with the string ``"anonymous"`` puts all anonymous
    traffic into a single cluster. A bootstrap then resamples that block as one unit and returns an
    interval that is far too narrow — with 375 anonymous test journeys the resample never varies.
    Each anonymous journey is its own independent unit here.
    """
    customer = frame[customer_column].astype("object")
    journey = frame[journey_column].astype(str)
    return np.where(customer.isna(), "anon:" + journey, customer).astype(str)


def _auc_pair(y: np.ndarray, p: np.ndarray) -> tuple[float, float]:
    if len(np.unique(y)) < 2:
        return float("nan"), float("nan")
    return float(average_precision_score(y, p)), float(roc_auc_score(y, p))


def default_statistics() -> dict[str, Callable[[np.ndarray, np.ndarray], float]]:
    """Statistics bootstrapped by default: ranking, probability quality and decision errors."""

    def pr_auc(y: np.ndarray, p: np.ndarray) -> float:
        return _auc_pair(y, p)[0]

    def roc_auc(y: np.ndarray, p: np.ndarray) -> float:
        return _auc_pair(y, p)[1]

    return {
        "pr_auc": pr_auc,
        "roc_auc": roc_auc,
        "brier": lambda y, p: float(brier_score_loss(y, p)),
        "ece": lambda y, p: expected_calibration_error(y, p),
        "calibration_in_the_large": lambda y, p: float(np.mean(p) - np.mean(y)),
    }


def clustered_bootstrap(
    y_true: Any,
    probabilities: Any,
    groups: Any,
    *,
    statistics: Mapping[str, Callable[[np.ndarray, np.ndarray], float]] | None = None,
    n_boot: int = 300,
    seed: int = SEED,
) -> pd.DataFrame:
    """Bootstrap 95% intervals by resampling **customers**, not journeys.

    Returns one row per statistic with the point estimate from the full sample, the percentile
    interval, and how many draws produced a usable value (a draw whose resample contains only one
    class cannot rank, so it is dropped for AUC-type statistics and counted).
    """
    y = np.asarray(y_true).astype(int)
    p = np.asarray(probabilities, dtype=float)
    groups = np.asarray(groups)
    if not (len(y) == len(p) == len(groups)):
        raise ValueError("y, probabilities and groups must have the same length")

    statistics = dict(statistics or default_statistics())
    labels, uniques = pd.factorize(pd.Series(groups))
    positions = {code: np.flatnonzero(labels == code) for code in range(len(uniques))}

    rng = np.random.default_rng(seed)
    draws: dict[str, list[float]] = {name: [] for name in statistics}
    for _ in range(n_boot):
        sampled = rng.choice(len(uniques), size=len(uniques), replace=True)
        index = np.concatenate([positions[code] for code in sampled])
        y_draw = y[index]
        p_draw = p[index]
        for name, statistic in statistics.items():
            value = statistic(y_draw, p_draw)
            draws[name].append(float(value) if value == value else float("nan"))

    rows = []
    for name, statistic in statistics.items():
        point = statistic(y, p)
        values = np.asarray(draws[name], dtype=float)
        usable = values[~np.isnan(values)]
        rows.append(
            {
                "metric": name,
                "value": float(point) if point == point else float("nan"),
                "ci_low": float(np.percentile(usable, 2.5)) if len(usable) else float("nan"),
                "ci_high": float(np.percentile(usable, 97.5)) if len(usable) else float("nan"),
                "draws_used": int(len(usable)),
                "draws_requested": int(n_boot),
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Subgroups (P8.04)
# ---------------------------------------------------------------------------
def _wilson( successes: float, trials: float ) -> tuple[float, float]:
    if trials is None or trials == 0 or math.isnan(trials):
        return float("nan"), float("nan")
    return wilson_interval(successes, trials)


def subgroup_table(
    frame: pd.DataFrame,
    *,
    probability_column: str,
    threshold: float,
    dimensions: Mapping[str, str],
    label_column: str = "converted_within_7d",
    group_column: str = "customer_id",
    journey_column: str = "journey_id",
    min_n: int = MIN_SUBGROUP_N,
    min_positives: int = MIN_SUBGROUP_POSITIVES,
    n_boot: int = 200,
    seed: int = SEED,
) -> pd.DataFrame:
    """Per-subgroup performance with clustered intervals, and an honest size flag.

    ``dimensions`` maps a display name to a column, so one call produces the whole P8.04 table.
    Cells below ``min_n`` journeys or ``min_positives`` conversions are marked
    ``indicative_only`` and must not carry a conclusion (S16).
    """
    rows: list[dict[str, Any]] = []
    for dimension, column in dimensions.items():
        if column not in frame:
            raise KeyError(f"subgroup column {column!r} is not in the frame")
        levels = frame[column].astype("object").fillna("unknown")
        for level in sorted(levels.unique(), key=str):
            subset = frame.loc[levels == level]
            y = subset[label_column].to_numpy().astype(int)
            p = subset[probability_column].to_numpy(dtype=float)
            groups = (
                cluster_key(subset, customer_column=group_column, journey_column=journey_column)
                if group_column == "customer_id"
                else subset[group_column].fillna("anonymous").to_numpy()
            )

            metrics = evaluation_metrics(y, p, threshold)
            intervals = clustered_bootstrap(y, p, groups, n_boot=n_boot, seed=seed)
            intervals = intervals.set_index("metric")

            fpr_low, fpr_high = _wilson(metrics["false_positives"], metrics["false_positives"] + metrics["true_negatives"])
            fnr_low, fnr_high = _wilson(metrics["false_negatives"], metrics["false_negatives"] + metrics["true_positives"])
            prevalence_low, prevalence_high = _wilson(float(y.sum()), float(len(y)))
            precision_low, precision_high = _wilson(
                metrics["true_positives"],
                metrics["true_positives"] + metrics["false_positives"],
            )
            recall_low, recall_high = _wilson(
                metrics["true_positives"],
                metrics["true_positives"] + metrics["false_negatives"],
            )

            row: dict[str, Any] = {
                "dimension": dimension,
                "level": level,
                "n": int(len(subset)),
                "positives": int(y.sum()),
                "prevalence": float(y.mean()),
                "prevalence_ci_low": prevalence_low,
                "prevalence_ci_high": prevalence_high,
                "pr_auc": metrics["pr_auc"],
                "pr_auc_ci_low": intervals.loc["pr_auc", "ci_low"],
                "pr_auc_ci_high": intervals.loc["pr_auc", "ci_high"],
                "roc_auc": metrics["roc_auc"],
                "roc_auc_ci_low": intervals.loc["roc_auc", "ci_low"],
                "roc_auc_ci_high": intervals.loc["roc_auc", "ci_high"],
                "brier": metrics["brier"],
                "brier_ci_low": intervals.loc["brier", "ci_low"],
                "brier_ci_high": intervals.loc["brier", "ci_high"],
                "calibration_in_the_large": metrics["calibration_in_the_large"],
                "citl_ci_low": intervals.loc["calibration_in_the_large", "ci_low"],
                "citl_ci_high": intervals.loc["calibration_in_the_large", "ci_high"],
                "flagged": metrics["flagged"],
                "precision": metrics["precision"],
                "precision_ci_low": precision_low,
                "precision_ci_high": precision_high,
                "recall": metrics["recall"],
                "recall_ci_low": recall_low,
                "recall_ci_high": recall_high,
                "false_positive_rate": metrics["false_positive_rate"],
                "fpr_ci_low": fpr_low,
                "fpr_ci_high": fpr_high,
                "false_negative_rate": metrics["false_negative_rate"],
                "fnr_ci_low": fnr_low,
                "fnr_ci_high": fnr_high,
                "indicative_only": bool(
                    len(subset) < min_n or y.sum() < min_positives
                ),
            }
            rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Explainability (P8.05)
# ---------------------------------------------------------------------------
def permutation_importance(
    bundle: Mapping[str, Any],
    rows: pd.DataFrame,
    *,
    features: Sequence[str] = MODEL_FEATURES,
    n_repeats: int = 5,
    seed: int = SEED,
    scoring: str = "roc_auc",
) -> pd.DataFrame:
    """Drop in ranking quality when one feature's values are shuffled.

    Permutation happens in the raw column, so the preprocessing (impute/scale/one-hot) is
    re-applied to the shuffled column exactly as it would be at scoring time. The calibrated
    probability is a monotone transform of the raw score, so the ranking metric is unchanged by
    using the raw pipeline output — which is faster and identical.
    """
    if scoring not in {"roc_auc", "pr_auc"}:
        raise ValueError("scoring must be 'roc_auc' or 'pr_auc'")

    pipeline = bundle["pipeline"] if isinstance(bundle, Mapping) else bundle
    y = rows["converted_within_7d"].astype(int).to_numpy()

    def score(frame: pd.DataFrame) -> float:
        p = np.asarray(pipeline.predict_proba(frame[list(features)])[:, 1], dtype=float)
        return float(roc_auc_score(y, p) if scoring == "roc_auc" else average_precision_score(y, p))

    baseline = score(rows)
    rng = np.random.default_rng(seed)

    result = []
    for feature in features:
        drops = []
        for _ in range(n_repeats):
            shuffled = rows.copy()
            shuffled[feature] = rng.permutation(shuffled[feature].to_numpy())
            drops.append(baseline - score(shuffled))
        result.append(
            {
                "feature": feature,
                "importance_mean": float(np.mean(drops)),
                "importance_std": float(np.std(drops, ddof=0)),
                "n_repeats": n_repeats,
                "baseline_score": baseline,
                "scoring": scoring,
            }
        )

    table = pd.DataFrame(result).sort_values("importance_mean", ascending=False)
    width = max(abs(table["importance_mean"]).sum(), 1e-12)
    table["importance_share"] = table["importance_mean"].abs() / width
    return table.reset_index(drop=True)


def _parent_feature(expanded_name: str, features: Sequence[str]) -> str:
    """Map an expanded column (``cat__device_type_Mobile``) back to its source feature."""
    stripped = expanded_name.split("__", 1)[-1]
    matches = [f for f in features if stripped == f or stripped.startswith(f + "_")]
    if not matches:
        raise ValueError(f"cannot map expanded column {expanded_name!r} to a source feature")
    return max(matches, key=len)


def linear_shap(
    bundle: Mapping[str, Any],
    rows: pd.DataFrame,
    *,
    reference: pd.DataFrame,
    features: Sequence[str] = MODEL_FEATURES,
) -> tuple[pd.DataFrame, float]:
    """Exact Shapley contributions to the **log-odds** for a linear model.

    For ``logit(p) = b + sum_j w_j x_j`` the Shapley value of feature ``j`` is
    ``w_j (x_j - E[x_j])``: additive, symmetric and exact, with the reference ``E[x]`` taken from
    the training rows the model was fitted on.

    Expanded one-hot columns are summed back to their parent feature, so one column in the result
    corresponds to one column in the model table. Returns the contribution frame and the base
    value (the model's log-odds for an average training row).
    """
    pipeline = bundle["pipeline"]
    preprocess = pipeline.named_steps["preprocess"]
    model = pipeline.named_steps["model"]
    if not hasattr(model, "coef_"):
        raise TypeError("linear_shap expects a linear classifier with coef_")

    weights = np.asarray(model.coef_).ravel()
    intercept = float(np.asarray(model.intercept_).ravel()[0])

    expanded = preprocess.get_feature_names_out()
    x_rows = preprocess.transform(rows[list(features)])
    x_reference = preprocess.transform(reference[list(features)])

    mean_row = np.asarray(x_reference.mean(axis=0)).ravel()
    base_value = float(intercept + mean_row @ weights)

    contributions = (np.asarray(x_rows) - mean_row) * weights
    parents = [_parent_feature(name, features) for name in expanded]

    frame = pd.DataFrame(contributions, columns=list(expanded))
    aggregated = frame.T.groupby(parents).sum().T
    aggregated = aggregated.reindex(columns=list(features), fill_value=0.0)
    aggregated.index = rows.index
    return aggregated, base_value


def shap_global_summary(contributions: pd.DataFrame) -> pd.DataFrame:
    """Mean absolute contribution per feature, ordered, with the share of total attribution."""
    summary = pd.DataFrame(
        {
            "feature": contributions.columns,
            "mean_abs_shap": contributions.abs().mean(axis=0).to_numpy(),
            "mean_shap": contributions.mean(axis=0).to_numpy(),
        }
    ).sort_values("mean_abs_shap", ascending=False)
    total = max(float(summary["mean_abs_shap"].sum()), 1e-12)
    summary["share"] = summary["mean_abs_shap"] / total
    return summary.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Drift (P8.02)
# ---------------------------------------------------------------------------
def population_stability_index(
    expected: pd.Series, actual: pd.Series, *, bins: int = 10, numeric: bool = True
) -> float:
    """PSI between a reference and a later distribution of one column.

    Numeric columns are binned on **reference** quantiles (so the binning cannot adapt to the new
    data), categorical columns use level shares with unseen levels pooled into ``other``.
    """
    reference = expected.dropna()
    later = actual.dropna()
    if reference.empty or later.empty:
        return float("nan")

    epsilon = 1e-6
    if numeric:
        edges = np.unique(np.quantile(reference.to_numpy(dtype=float), np.linspace(0, 1, bins + 1)))
        if len(edges) < 2:
            return 0.0
        edges[0], edges[-1] = -np.inf, np.inf
        expected_counts = np.histogram(reference.to_numpy(dtype=float), bins=edges)[0]
        actual_counts = np.histogram(later.to_numpy(dtype=float), bins=edges)[0]
    else:
        levels = reference.astype("object").unique()
        expected_counts = np.array([(reference == level).sum() for level in levels], dtype=float)
        actual_counts = np.array([(later == level).sum() for level in levels], dtype=float)

    expected_share = np.clip(expected_counts / max(expected_counts.sum(), 1), epsilon, None)
    actual_share = np.clip(actual_counts / max(actual_counts.sum(), 1), epsilon, None)
    return float(np.sum((actual_share - expected_share) * np.log(actual_share / expected_share)))


def psi_table(
    reference: pd.DataFrame,
    later: pd.DataFrame,
    *,
    features: Sequence[str],
    categorical: Sequence[str],
    bins: int = 10,
) -> pd.DataFrame:
    """PSI per feature between two splits, with the conventional reading attached."""
    rows = []
    for feature in features:
        is_numeric = feature not in set(categorical)
        value = population_stability_index(
            reference[feature], later[feature], bins=bins, numeric=is_numeric
        )
        rows.append(
            {
                "feature": feature,
                "kind": "numeric" if is_numeric else "categorical",
                "psi": value,
                "reading": (
                    "material shift"
                    if value >= PSI_ALERT
                    else "investigate"
                    if value >= PSI_WATCH
                    else "stable"
                ),
            }
        )
    return pd.DataFrame(rows).sort_values("psi", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------------------
# The honest ablation, re-measured on the evaluation split (DQ-029 / DQ-036)
# ---------------------------------------------------------------------------
def fit_honest_model(
    frame: pd.DataFrame, *, seed: int = SEED
) -> tuple[Any, list[str]]:
    """The same logistic recipe minus the two structural features, fitted on train only.

    Returns the pipeline and the feature list, because callers need the reduced list to score and
    to permute. Exposed separately so the explainability section can describe the *honest* model
    with the same machinery it uses on the frozen one.
    """
    reduced = [feature for feature in MODEL_FEATURES if feature not in STRUCTURAL_FEATURES]
    pipeline = fit_on_train(
        frame, features=reduced, classifier=LogisticRegression(max_iter=2000, random_state=seed)
    )
    return pipeline, reduced


def honest_ablation(
    frame: pd.DataFrame,
    *,
    split: str,
    threshold: float,
    n_boot: int = 300,
    seed: int = SEED,
) -> pd.DataFrame:
    """The same logistic recipe without the two structural features, scored on ``split``.

    This is not a second model choice and nothing is selected from it: it is the pre-declared
    diagnostic that quantifies how much of the frozen model's apparent power comes from the
    synthetic generator's event template (`DQ-029`). It is fitted on train only, like everything
    else.
    """
    if split not in {"validation", "test"}:
        raise ValueError("honest_ablation scores an evaluation split only")

    rows = frame.loc[frame["split"] == split]
    y = rows["converted_within_7d"].to_numpy().astype(int)

    pipeline, reduced = fit_honest_model(frame, seed=seed)
    p = np.asarray(pipeline.predict_proba(rows[reduced])[:, 1], dtype=float)

    metrics = evaluation_metrics(y, p, threshold)
    intervals = clustered_bootstrap(y, p, cluster_key(rows), n_boot=n_boot, seed=seed)
    intervals = intervals.set_index("metric")

    return pd.DataFrame(
        [
            {
                "split": split,
                "feature_set": f"without {len(STRUCTURAL_FEATURES)} structural features",
                "n_features": len(reduced),
                "n": int(len(rows)),
                "positives": int(y.sum()),
                "pr_auc": metrics["pr_auc"],
                "pr_auc_ci_low": intervals.loc["pr_auc", "ci_low"],
                "pr_auc_ci_high": intervals.loc["pr_auc", "ci_high"],
                "roc_auc": metrics["roc_auc"],
                "roc_auc_ci_low": intervals.loc["roc_auc", "ci_low"],
                "roc_auc_ci_high": intervals.loc["roc_auc", "ci_high"],
                "brier": metrics["brier"],
                "ece": metrics["ece"],
            }
        ]
    )


# ---------------------------------------------------------------------------
# Scoring receipt (P8.07)
# ---------------------------------------------------------------------------
def write_json(path: Path | str, payload: Mapping[str, Any]) -> Path:
    """Write JSON with stable formatting, so a re-run produces identical bytes."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def sha256_file(path: Path | str) -> str:
    """SHA-256 of a file, re-exported from the modelling module for convenience."""
    import hashlib

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
