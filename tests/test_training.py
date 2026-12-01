"""Tests for the Phase 7 development helpers (PLAN.md P7.01–P7.03).

These tests pin the metric arithmetic, the train-only guard, the resampling contract and the
imbalance decision rule. Heavy notebook runs are not repeated here beyond one LightGBM fit
per integration test.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from shopsphere.modelling import (
    CALIBRATION_METHODS,
    MODEL_FEATURES,
    NONLINEAR_MODELS,
    calibration_comparison,
    choose_imbalance_strategy,
    classification_metrics,
    cost_curve,
    development_rows,
    expected_calibration_error,
    fit_selected,
    imbalance_comparison,
    make_classifier,
    nonlinear_comparison,
    reference_baselines,
    reliability_table,
    sample_hyperparameters,
    threshold_sensitivity,
    time_ordered_validation_split,
    tune_on_validation,
    undersample_training,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"


@pytest.fixture(scope="module")
def frame() -> pd.DataFrame:
    return pd.read_parquet(CLEAN / "model_table.parquet")


# ---------------------------------------------------------------------------
# Metric arithmetic
# ---------------------------------------------------------------------------
def test_classification_metrics_are_hand_checkable() -> None:
    y = [0, 0, 1, 1]
    p = [0.1, 0.4, 0.35, 0.8]
    metrics = classification_metrics(y, p)

    assert metrics["n"] == 4
    assert metrics["positives"] == 2
    assert metrics["prevalence"] == pytest.approx(0.5)
    assert metrics["roc_auc"] == pytest.approx(0.75)
    assert metrics["brier"] == pytest.approx(0.158125)
    assert 0.0 < metrics["pr_auc"] < 1.0
    assert metrics["log_loss"] > 0.0


def test_single_class_returns_nan_aucs() -> None:
    metrics = classification_metrics([0, 0, 0], [0.1, 0.2, 0.3])

    assert np.isnan(metrics["pr_auc"])
    assert np.isnan(metrics["roc_auc"])
    assert np.isfinite(metrics["brier"])


def test_reliability_table_weights_sum_to_one() -> None:
    rng = np.random.default_rng(42)
    y = rng.integers(0, 2, size=500)
    p = rng.uniform(0.0, 1.0, size=500)
    table = reliability_table(y, p)

    assert table["weight"].sum() == pytest.approx(1.0)
    assert 0.0 <= expected_calibration_error(y, p) <= 1.0


# ---------------------------------------------------------------------------
# Train-only guard (S8)
# ---------------------------------------------------------------------------
def test_development_rows_refuses_the_test_split(frame: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="sealed until Phase 8"):
        development_rows(frame, "test")

    assert len(development_rows(frame, "train")) == 55_955
    assert len(development_rows(frame, "validation")) == 9_083


# ---------------------------------------------------------------------------
# P7.01 — baselines
# ---------------------------------------------------------------------------
def test_prevalence_baseline_is_constant_and_uninformative(frame: pd.DataFrame) -> None:
    table, curves = reference_baselines(frame)
    row = table.set_index("model").loc["prevalence baseline"]

    assert row["roc_auc"] == pytest.approx(0.5, abs=1e-9)
    assert row["pr_auc"] == pytest.approx(row["prevalence"], abs=1e-6)
    assert np.unique(curves["prevalence baseline"]).size == 1
    assert row["train_prevalence"] == pytest.approx(0.2478, abs=1e-3)


def test_logistic_baseline_beats_prevalence(frame: pd.DataFrame) -> None:
    table, curves = reference_baselines(frame)
    table = table.set_index("model")

    assert table.loc["logistic regression", "pr_auc"] > table.loc["prevalence baseline", "pr_auc"]
    assert table.loc["logistic regression", "roc_auc"] > 0.85
    assert curves["logistic regression"].shape == (9_083,)


# ---------------------------------------------------------------------------
# P7.02 — non-linear model factory and comparison
# ---------------------------------------------------------------------------
def test_make_classifier_builds_every_declared_family() -> None:
    for name in NONLINEAR_MODELS:
        assert make_classifier(name) is not None

    with pytest.raises(ValueError, match="Unknown non-linear model"):
        make_classifier("magic_forest")


def test_nonlinear_comparison_scores_validation_only(frame: pd.DataFrame) -> None:
    table, curves = nonlinear_comparison(frame, models=("lightgbm",))

    assert len(table) == 1
    assert table.loc[0, "model"] == "lightgbm"
    assert table.loc[0, "pr_auc"] > 0.5
    assert table.loc[0, "roc_auc"] > 0.5
    assert 0.0 <= table.loc[0, "ece"] <= 1.0
    assert curves["lightgbm"].shape == (9_083,)


# ---------------------------------------------------------------------------
# P7.03 — imbalance handling
# ---------------------------------------------------------------------------
def test_undersample_keeps_all_positives_and_is_balanced(frame: pd.DataFrame) -> None:
    train = development_rows(frame, "train")
    before = train["converted_within_7d"].value_counts().to_dict()

    resampled = undersample_training(train)
    labels = resampled["converted_within_7d"].astype(int)

    assert set(resampled["split"].unique()) == {"train"}
    assert int(labels.sum()) == before[1]
    assert int((labels == 0).sum()) == int(labels.sum())
    assert len(resampled) < len(train)
    # the caller's frame is untouched
    assert train["converted_within_7d"].value_counts().to_dict() == before


def test_undersample_rejects_validation_rows(frame: pd.DataFrame) -> None:
    mixed = pd.concat([development_rows(frame, "train"), development_rows(frame, "validation")])

    with pytest.raises(AssertionError, match="train"):
        undersample_training(mixed)


def test_choose_imbalance_ignores_negligible_pr_auc_gain() -> None:
    table = pd.DataFrame(
        {
            "strategy": ["none", "class_weight"],
            "pr_auc": [0.897376, 0.897457],
            "ece": [0.0073, 0.0744],
            "brier": [0.0485, 0.0579],
        }
    )

    assert choose_imbalance_strategy(table) == "none"


def test_imbalance_comparison_reports_all_strategies(frame: pd.DataFrame) -> None:
    before = frame["converted_within_7d"].value_counts().to_dict()

    table, curves, chosen = imbalance_comparison(frame, model_name="lightgbm")

    assert set(table["strategy"]) == {"none", "class_weight", "undersample"}
    assert table.set_index("strategy").loc["undersample", "train_rows"] < len(
        development_rows(frame, "train")
    )
    assert table.set_index("strategy").loc["class_weight", "mean_predicted"] > table.set_index(
        "strategy"
    ).loc["none", "mean_predicted"]
    assert chosen in set(table["strategy"])
    assert set(curves) == {"none", "class_weight", "undersample"}
    # scoring must not mutate the model table
    assert frame["converted_within_7d"].value_counts().to_dict() == before


# ---------------------------------------------------------------------------
# P7.04 — tuning on the earlier validation half
# ---------------------------------------------------------------------------
def test_time_ordered_split_is_disjoint_and_ordered(frame: pd.DataFrame) -> None:
    validation = development_rows(frame, "validation")
    early, late = time_ordered_validation_split(validation)

    assert len(early) + len(late) == len(validation) == 9_083
    assert early["prediction_ts"].max() <= late["prediction_ts"].min()
    assert set(early["journey_id"]).isdisjoint(set(late["journey_id"]))
    assert early["converted_within_7d"].nunique() == 2
    assert late["converted_within_7d"].nunique() == 2


def test_sample_hyperparameters_is_seeded() -> None:
    first = sample_hyperparameters("lightgbm", np.random.default_rng(42))
    second = sample_hyperparameters("lightgbm", np.random.default_rng(42))

    assert first == second
    assert {"n_estimators", "learning_rate", "num_leaves"} <= set(first)
    with pytest.raises(ValueError, match="Cannot sample"):
        sample_hyperparameters("magic_forest", np.random.default_rng(42))


def test_make_classifier_accepts_overrides_and_forces_seed() -> None:
    classifier = make_classifier(
        "lightgbm",
        params={"n_estimators": 7, "learning_rate": 0.1},
        seed=42,
    )
    params = classifier.get_params()

    assert params["n_estimators"] == 7
    assert params["learning_rate"] == pytest.approx(0.1)
    assert params["random_state"] == 42


def test_tuning_uses_early_half_and_logs_every_trial(frame: pd.DataFrame) -> None:
    log, best = tune_on_validation(frame, models=("lightgbm",), n_trials=1)

    assert len(log) == 2  # one benchmark + one tuned trial
    assert set(log["model"]) == {"logistic_benchmark", "lightgbm"}
    assert (log["n"] == 4_541).all()
    assert all(isinstance(json.loads(params), dict) for params in log["params"])
    assert best["val_holdout_rows"] == 4_542
    assert best["seed"] == 42
    assert best["model"] in {"logistic_benchmark", "lightgbm"}

    pipeline = fit_selected(frame, best)
    scores = pipeline.predict_proba(
        development_rows(frame, "validation")[list(MODEL_FEATURES)]
    )[:, 1]
    assert scores.shape == (9_083,)


# ---------------------------------------------------------------------------
# P7.05 — calibration on the tuning half, evaluation on the later half
# ---------------------------------------------------------------------------
def test_calibration_comparison_evaluates_on_holdout(frame: pd.DataFrame) -> None:
    validation = development_rows(frame, "validation")
    early, late = time_ordered_validation_split(validation)
    pipeline = fit_selected(frame, {"model": "logistic_benchmark", "params": {}})

    table, curves, chosen, raw = calibration_comparison(pipeline, early, late)

    assert set(table["method"]) == set(CALIBRATION_METHODS)
    assert chosen in CALIBRATION_METHODS
    assert raw.shape == (len(late),)
    assert set(curves) == set(CALIBRATION_METHODS)
    for method in CALIBRATION_METHODS:
        assert curves[method].shape == (len(late),)
        assert np.isfinite(table.set_index("method").loc[method, "brier_after"])
    chosen_brier = float(table.set_index("method").loc[chosen, "brier_after"])
    assert chosen_brier <= float(table["brier_after"].max()) + 1e-12


# ---------------------------------------------------------------------------
# P7.06 — business-cost threshold in INR
# ---------------------------------------------------------------------------
def test_cost_curve_chooses_none_when_action_is_expensive() -> None:
    y = np.array([0, 1, 0, 1, 0, 1])
    p = np.array([0.1, 0.9, 0.2, 0.8, 0.3, 0.7])

    _, summary = cost_curve(y, p, cost_action_inr=1_000.0, incremental_margin_inr=10.0)

    assert summary["cost_none_inr"] == pytest.approx(30.0)
    assert summary["cost_all_inr"] == pytest.approx(6_000.0)
    assert summary["cost_at_threshold_inr"] <= summary["cost_none_inr"]
    assert summary["threshold"] > 0.9
    assert summary["intervened"] == 0


def test_cost_curve_chooses_all_when_action_is_cheap_and_model_is_uninformative() -> None:
    # A constant score carries no ranking signal, so the only decision is "everyone or no
    # one". With a cheap action and a costly miss, intervening on everyone must win.
    y = np.array([0, 1, 0, 1])
    p = np.array([0.5, 0.5, 0.5, 0.5])

    _, summary = cost_curve(y, p, cost_action_inr=0.01, incremental_margin_inr=100.0)

    assert summary["cost_at_threshold_inr"] <= summary["cost_all_inr"]
    assert summary["threshold"] < 0.1
    assert summary["intervened"] == 4


def test_cost_curve_targets_only_predicted_positives_when_model_separates() -> None:
    # A cheap action does not imply "intervene on everyone": if the score separates the
    # classes perfectly, targeting only the predicted positives is cheaper than blanket
    # intervention. This pins the expected-cost logic against the earlier false assumption.
    y = np.array([0, 1, 0, 1])
    p = np.array([0.1, 0.9, 0.2, 0.8])

    _, summary = cost_curve(y, p, cost_action_inr=0.01, incremental_margin_inr=100.0)

    assert summary["cost_at_threshold_inr"] <= summary["cost_all_inr"]
    assert summary["cost_at_threshold_inr"] <= summary["cost_none_inr"]
    assert summary["intervened"] == 2
    assert summary["threshold"] > 0.2


def test_threshold_sensitivity_flags_one_base_case() -> None:
    y = np.array([0, 1, 0, 1])
    p = np.array([0.1, 0.9, 0.2, 0.8])

    table = threshold_sensitivity(
        y,
        p,
        avg_margin_inr=1_000.0,
        taus=(0.05, 0.10),
        cost_actions_inr=(25.0, 50.0),
    )

    assert len(table) == 4
    assert int(table["is_base"].sum()) == 1
    base = table.loc[table["is_base"]].iloc[0]
    assert base["assumed_incremental_effect"] == pytest.approx(0.05)
    assert base["cost_action_inr"] == pytest.approx(50.0)
    assert (table["cost_ratio"] > 0).all()
    assert table["threshold"].between(0.0, 1.0).all()
