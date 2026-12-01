"""Unit tests for the Phase 8 evaluation helpers (PLAN.md P8.01–P8.07).

The tests use small synthetic frames so they run in under a second. They pin the parts that are
easy to get subtly wrong: customer clustering (including anonymous journeys), zero denominators,
subgroup flags, exact SHAP additivity, PSI direction and deterministic JSON output.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from shopsphere.evaluation import (
    MIN_SUBGROUP_N,
    MIN_SUBGROUP_POSITIVES,
    PSI_ALERT,
    PSI_WATCH,
    cluster_key,
    clustered_bootstrap,
    decision_metrics,
    evaluation_metrics,
    frozen_model_version,
    honest_ablation,
    linear_shap,
    permutation_importance,
    population_stability_index,
    psi_table,
    sha256_file,
    shap_global_summary,
    subgroup_table,
    write_json,
)
from shopsphere.modelling import build_model_pipeline


# ---------------------------------------------------------------------------
# Clustering and decision arithmetic
# ---------------------------------------------------------------------------
def test_cluster_key_keeps_each_anonymous_journey_separate() -> None:
    frame = pd.DataFrame(
        {
            "customer_id": ["c1", "c1", None, None],
            "journey_id": ["j1", "j2", "j3", "j4"],
        }
    )

    keys = cluster_key(frame)

    assert keys.tolist() == ["c1", "c1", "anon:j3", "anon:j4"]
    assert len(set(keys)) == 3


def test_decision_metrics_are_hand_checkable() -> None:
    metrics = decision_metrics([1, 1, 0, 0], [0.9, 0.4, 0.8, 0.1], 0.5)

    assert metrics["true_positives"] == 1
    assert metrics["false_positives"] == 1
    assert metrics["false_negatives"] == 1
    assert metrics["true_negatives"] == 1
    assert metrics["precision"] == pytest.approx(0.5)
    assert metrics["recall"] == pytest.approx(0.5)
    assert metrics["false_positive_rate"] == pytest.approx(0.5)
    assert metrics["false_negative_rate"] == pytest.approx(0.5)
    assert metrics["negative_predictive_value"] == pytest.approx(0.5)


def test_decision_metrics_return_nan_not_zero_for_empty_denominators() -> None:
    metrics = decision_metrics([0, 0, 0], [0.1, 0.2, 0.3], 0.9)

    assert math.isnan(metrics["precision"])
    assert math.isnan(metrics["recall"])
    assert math.isnan(metrics["false_negative_rate"])
    assert metrics["false_positive_rate"] == pytest.approx(0.0)


def test_evaluation_metrics_carries_calibration_and_decision_fields() -> None:
    y = np.array([0, 0, 1, 1, 1, 0, 1, 1])
    p = np.array([0.05, 0.10, 0.80, 0.90, 0.65, 0.20, 0.55, 0.75])

    metrics = evaluation_metrics(y, p, 0.6)

    for key in ("pr_auc", "roc_auc", "brier", "ece", "calibration_in_the_large", "precision", "recall"):
        assert key in metrics
    assert 0.0 <= metrics["ece"] <= 1.0


def test_evaluation_metrics_reject_shape_mismatch() -> None:
    with pytest.raises(ValueError, match="shape mismatch"):
        evaluation_metrics([0, 1], [0.1], 0.5)


# ---------------------------------------------------------------------------
# Customer-clustered bootstrap
# ---------------------------------------------------------------------------
def _clustered_sample() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(42)
    customers = np.repeat([f"c{i}" for i in range(60)], 4)
    y = np.repeat(rng.integers(0, 2, size=60), 4)
    p = np.clip(np.repeat(rng.random(60), 4) + rng.normal(0, 0.02, size=240), 0, 1)
    return y, p, customers


def test_clustered_bootstrap_is_deterministic_for_a_fixed_seed() -> None:
    y, p, groups = _clustered_sample()

    first = clustered_bootstrap(y, p, groups, n_boot=40, seed=42)
    second = clustered_bootstrap(y, p, groups, n_boot=40, seed=42)

    pd.testing.assert_frame_equal(first, second)
    assert set(first["metric"]) == {
        "pr_auc", "roc_auc", "brier", "ece", "calibration_in_the_large"
    }
    assert (first["draws_requested"] == 40).all()


def test_clustered_bootstrap_rejects_length_mismatch() -> None:
    with pytest.raises(ValueError, match="same length"):
        clustered_bootstrap([0, 1, 1], [0.1, 0.8], ["a", "b", "c"], n_boot=5)


# ---------------------------------------------------------------------------
# Subgroups
# ---------------------------------------------------------------------------
def _subgroup_frame() -> pd.DataFrame:
    rng = np.random.default_rng(7)
    n_big, n_small = 260, 12
    frame = pd.DataFrame(
        {
            "journey_id": [f"j{i}" for i in range(n_big + n_small)],
            "customer_id": [f"c{i}" for i in range(n_big + n_small)],
            "converted_within_7d": rng.integers(0, 2, size=n_big + n_small),
            "predicted_probability": rng.random(n_big + n_small),
            "group": ["big"] * n_big + ["small"] * n_small,
        }
    )
    return frame


def test_subgroup_table_flags_small_and_low_positive_cells() -> None:
    frame = _subgroup_frame()

    table = subgroup_table(
        frame,
        probability_column="predicted_probability",
        threshold=0.5,
        dimensions={"group": "group"},
        n_boot=25,
    ).set_index("level")

    assert bool(table.loc["small", "indicative_only"]) is True
    assert bool(table.loc["big", "indicative_only"]) is False
    assert table.loc["small", "n"] < MIN_SUBGROUP_N
    assert table.loc["big", "n"] > MIN_SUBGROUP_N


def test_subgroup_table_reports_interval_columns_that_contain_their_estimate() -> None:
    frame = _subgroup_frame()

    table = subgroup_table(
        frame,
        probability_column="predicted_probability",
        threshold=0.5,
        dimensions={"group": "group"},
        n_boot=30,
    )

    prefixes = {
        "prevalence": "prevalence",
        "pr_auc": "pr_auc",
        "roc_auc": "roc_auc",
        "brier": "brier",
        "recall": "recall",
        "false_positive_rate": "fpr",
    }
    for metric, prefix in prefixes.items():
        assert f"{prefix}_ci_low" in table
        assert f"{prefix}_ci_high" in table

    for row in table.itertuples():
        for metric, prefix in prefixes.items():
            value = getattr(row, metric)
            if not math.isnan(value):
                assert getattr(row, f"{prefix}_ci_low") <= value <= getattr(row, f"{prefix}_ci_high")


# ---------------------------------------------------------------------------
# Explainability
# ---------------------------------------------------------------------------
def test_permutation_importance_finds_the_feature_that_carries_the_label() -> None:
    rng = np.random.default_rng(42)
    signal = rng.integers(0, 2, size=600)
    frame = pd.DataFrame(
        {
            "signal": signal,
            "noise": rng.normal(size=600),
            "converted_within_7d": signal,
        }
    )
    pipeline = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
    pipeline.fit(frame[["signal", "noise"]], frame["converted_within_7d"])

    table = permutation_importance(
        pipeline, frame, features=["signal", "noise"], n_repeats=3, seed=42
    ).set_index("feature")

    assert table.loc["signal", "importance_mean"] >= 0.45
    assert table.loc["noise", "importance_mean"] < 0.1
    assert table.loc["signal", "importance_share"] > 0.9


def test_linear_shap_is_exact_and_collapses_one_hot_columns() -> None:
    rng = np.random.default_rng(42)
    features = ["n_events_so_far", "device_type"]
    n = 600
    frame = pd.DataFrame(
        {
            "n_events_so_far": rng.integers(1, 4, size=n),
            "device_type": rng.choice(["Mobile", "Desktop"], size=n),
        }
    )
    frame["converted_within_7d"] = (frame["n_events_so_far"] <= 2).astype(int)
    pipeline = build_model_pipeline(
        LogisticRegression(max_iter=1000, random_state=42), features=features, min_frequency=50
    )
    pipeline.fit(frame[features], frame["converted_within_7d"])

    contributions, base_value = linear_shap(
        {"pipeline": pipeline}, frame, reference=frame, features=features
    )
    logits = pipeline.decision_function(frame[features])

    assert list(contributions.columns) == features
    assert np.max(np.abs(contributions.sum(axis=1).to_numpy() + base_value - logits)) < 1e-9

    summary = shap_global_summary(contributions)
    assert summary["share"].sum() == pytest.approx(1.0)
    assert summary["feature"].iloc[0] == "n_events_so_far"


# ---------------------------------------------------------------------------
# Drift
# ---------------------------------------------------------------------------
def test_psi_is_zero_for_the_same_distribution() -> None:
    values = pd.Series(np.linspace(0, 1, 500))

    assert population_stability_index(values, values) == pytest.approx(0.0, abs=1e-12)


def test_psi_detects_a_large_numeric_shift() -> None:
    reference = pd.Series(np.linspace(0, 1, 500))
    shifted = reference + 2.0

    assert population_stability_index(reference, shifted) > PSI_ALERT


def test_psi_table_attaches_the_conventional_reading() -> None:
    reference = pd.DataFrame(
        {
            "stable": np.linspace(0, 1, 400),
            "shifted": np.linspace(0, 1, 400),
            "category": ["a", "b"] * 200,
        }
    )
    later = reference.copy()
    later["shifted"] = later["shifted"] + 3.0

    table = psi_table(
        reference,
        later,
        features=["stable", "shifted", "category"],
        categorical=["category"],
    ).set_index("feature")

    assert table.loc["stable", "reading"] == "stable"
    assert table.loc["shifted", "reading"] == "material shift"
    assert table.loc["category", "psi"] == pytest.approx(0.0)
    assert table.loc["shifted", "psi"] > PSI_WATCH


# ---------------------------------------------------------------------------
# Freeze helpers and guards
# ---------------------------------------------------------------------------
def test_frozen_model_version_is_derived_from_the_model_hash() -> None:
    manifest = {
        "model": {"kind": "logistic_benchmark"},
        "artefacts": {"model_joblib_sha256": "abcdef1234567890"},
    }

    assert frozen_model_version(manifest) == "phase7-logistic_benchmark-abcdef123456"


def test_write_json_is_byte_stable(tmp_path: Path) -> None:
    first = write_json(tmp_path / "a.json", {"b": 1, "a": [2, 3]})
    second = write_json(tmp_path / "b.json", {"a": [2, 3], "b": 1})

    assert first.read_bytes() == second.read_bytes()
    assert sha256_file(first) == sha256_file(second)
    assert json.loads(first.read_text(encoding="utf-8")) == {"a": [2, 3], "b": 1}


def test_honest_ablation_refuses_to_score_the_train_split() -> None:
    with pytest.raises(ValueError, match="evaluation split"):
        honest_ablation(pd.DataFrame({"split": ["train"]}), split="train", threshold=0.5)
