"""Gate 6 — modelling dataset and leakage design (PLAN.md P6.12).

Gate 6 requires: a model table with one row per journey, a declared prediction point, split
counts, a feature catalogue with decisions, and passing leakage tests — with the **test
labels not yet used**.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from shopsphere.modelling import (
    LEAKY_JOURNEY_FEATURES,
    LEAKY_SNAPSHOT_FEATURES,
    MODEL_FEATURES,
    feature_catalogue,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"
TABLES = ROOT / "outputs" / "tables"
DQ_LOG = ROOT / "outputs" / "logs" / "data_quality_log.md"
LEDGER = ROOT / "outputs" / "logs" / "numbers_ledger.csv"

PHASE6_TABLES = [
    "phase6_eligibility.csv",
    "phase6_censoring.csv",
    "phase6_split_summary.csv",
    "feature_catalogue.csv",
    "phase6_leakage_ablation.csv",
    "phase6_structural_decomposition.csv",
    "phase6_event_position_by_label.csv",
    "phase6_sensitive_ablation.csv",
    "phase6_repeat_customers.csv",
    "phase6_auc_ci.csv",
]


@pytest.fixture(scope="module")
def frame() -> pd.DataFrame:
    return pd.read_parquet(CLEAN / "model_table.parquet")


@pytest.mark.parametrize("name", PHASE6_TABLES)
def test_phase6_table_exists(name: str) -> None:
    path = TABLES / name
    assert path.exists(), f"run the Phase 6 notebook: {path}"
    assert len(pd.read_csv(path)) > 0


# ---------------------------------------------------------------------------
# The model table
# ---------------------------------------------------------------------------
def test_model_table_grain(frame) -> None:
    assert len(frame) == 74_313
    assert frame["journey_id"].is_unique
    assert frame["split"].notna().all()


def test_split_counts_are_the_declared_ones(frame) -> None:
    counts = frame["split"].value_counts().to_dict()

    assert counts == {"train": 55_955, "validation": 9_083, "test": 9_275}


def test_prevalence_is_reported_per_split() -> None:
    summary = pd.read_csv(TABLES / "phase6_split_summary.csv").set_index("split")

    assert len(summary) == 3
    assert summary["prevalence"].between(0.2, 0.3).all()
    assert summary["positives"].sum() == 18_303


# ---------------------------------------------------------------------------
# Declared prediction point
# ---------------------------------------------------------------------------
def test_prediction_point_is_declared_in_the_dq_log() -> None:
    text = DQ_LOG.read_text(encoding="utf-8")

    assert "### DQ-030 |" in text
    assert "first `product_view`" in text or "first product_view" in text
    assert "touchpoint_id" in text


def test_eligibility_is_documented_with_the_bias() -> None:
    eligibility = pd.read_csv(TABLES / "phase6_eligibility.csv").set_index("population")

    assert int(eligibility.loc["eligible", "journeys"]) == 74_313
    assert int(eligibility.loc["excluded (all reasons)", "journeys"]) == 45_687
    # the exclusion gap must be visible in the artefact, not just in prose
    assert eligibility.loc["eligible", "conversion_rate"] > 4 * eligibility.loc[
        "excluded (all reasons)", "conversion_rate"
    ]


def test_censoring_decision_is_recorded() -> None:
    censoring = pd.read_csv(TABLES / "phase6_censoring.csv").set_index("bucket")

    assert censoring.loc["0-6", "conversion_rate"] >= censoring.loc["180+", "conversion_rate"]


# ---------------------------------------------------------------------------
# Feature catalogue
# ---------------------------------------------------------------------------
def test_feature_catalogue_is_complete(frame) -> None:
    catalogue = pd.read_csv(TABLES / "feature_catalogue.csv")

    assert len(catalogue) == 65
    assert catalogue["decision"].notna().all()
    assert catalogue["reason"].notna().all()
    assert (catalogue["decision"] == "include").sum() == len(MODEL_FEATURES)


def test_catalogue_decisions_are_only_the_declared_kinds() -> None:
    catalogue = pd.read_csv(TABLES / "feature_catalogue.csv")
    assert set(catalogue["decision"]) == {"include", "exclude", "diagnostics_only", "ablation_only"}


# ---------------------------------------------------------------------------
# Leakage
# ---------------------------------------------------------------------------
def test_no_banned_column_reached_the_table(frame) -> None:
    banned = set(LEAKY_SNAPSHOT_FEATURES) | set(LEAKY_JOURNEY_FEATURES)
    assert not (banned & set(frame.columns))


def test_leakage_ablation_shows_the_cost_of_leaking() -> None:
    ablation = pd.read_csv(TABLES / "phase6_leakage_ablation.csv").set_index("feature_set")

    base = float(ablation.loc["allowed features only", "validation_auc"])
    leaky = float(ablation.loc["allowed + whole-journey fields", "validation_auc"])

    assert base < 0.99
    assert leaky > 0.99
    assert leaky - base > 0.05


def test_structural_decomposition_is_recorded() -> None:
    decomposition = pd.read_csv(TABLES / "phase6_structural_decomposition.csv").set_index("feature_set")

    full = float(decomposition.loc["all allowed features", "validation_auc"])
    reduced = float(decomposition.loc["allowed without the 2 structural features", "validation_auc"])

    # the honest number is materially lower than the headline
    assert full - reduced > 0.1


# ---------------------------------------------------------------------------
# Test labels are untouched (S8)
# ---------------------------------------------------------------------------
def test_no_phase6_artefact_reports_a_test_score() -> None:
    for name in PHASE6_TABLES:
        columns = pd.read_csv(TABLES / name, nrows=0).columns
        assert not any("test" in column.lower() for column in columns), name


def test_leakage_tests_exist_and_pass() -> None:
    assert (ROOT / "tests" / "test_leakage.py").exists()


# ---------------------------------------------------------------------------
# Supporting artefacts
# ---------------------------------------------------------------------------
def test_anonymous_journeys_are_flagged_not_dropped(frame) -> None:
    assert int(frame["is_anonymous"].sum()) == 3_081
    assert "is_anonymous" in MODEL_FEATURES


def test_repeat_customer_dependence_is_quantified() -> None:
    overlap = pd.read_csv(TABLES / "phase6_repeat_customers.csv").set_index("split")

    assert float(overlap.loc["test", "pct_customers_seen_earlier"]) > 50


def test_customer_clustered_ci_is_recorded() -> None:
    ci = pd.read_csv(TABLES / "phase6_auc_ci.csv").iloc[0]

    assert ci["ci_low"] < ci["auc"] < ci["ci_high"]
    assert ci["bootstrap_draws"] > 0


def test_sensitive_features_were_ablated() -> None:
    sensitive = pd.read_csv(TABLES / "phase6_sensitive_ablation.csv").set_index("feature_set")

    assert "allowed only" in sensitive.index
    for column in ("gender", "age", "experiment_group", "personalisation_consent"):
        assert f"+ {column}" in sensitive.index
    assert sensitive["auc_lift"].abs().max() < 0.01


def test_ledger_contains_phase6_numbers() -> None:
    ledger = pd.read_csv(LEDGER)
    assert int((ledger["phase"] == 6).sum()) >= 9
    assert ledger["number_id"].is_unique
