"""Gate 8 — one test read, subgroup diagnostics, explainability and a model card (PLAN.md P8.09).

Gate 8 is about *discipline as much as artefacts*. The tests check that:

1. the predictions table covers every test journey exactly once, with the frozen threshold and
   version, and with labels that follow from the probability;
2. the published metrics and cost table can be recomputed from the predictions file, so no number
   is hand-written;
3. the subgroup table carries the S16 flags and the explainability tables agree on the dominant
   feature — and the dominant feature is checked against the actual decision rule;
4. the logs, ledger and plan record that the test set was opened exactly once and never re-tuned.

The strongest test is :func:`test_frozen_decision_is_the_event_count_rule`: on the test period the
frozen score is equivalent to ``n_events_so_far <= 2``. That is the generator artefact this phase
exists to expose, and it must remain visible rather than being buried in prose.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from shopsphere.evaluation import MIN_SUBGROUP_N, MIN_SUBGROUP_POSITIVES
from shopsphere.metrics import expected_calibration_error

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"
TABLES = ROOT / "outputs" / "tables"
PREDICTIONS = ROOT / "outputs" / "predictions"
AUDIT = ROOT / "outputs" / "audit"
FIGURES = ROOT / "visualizations"
MODELS = ROOT / "outputs" / "models"
REPORT = ROOT / "report"
LOGS = ROOT / "outputs" / "logs"

PHASE8_TABLES = [
    "phase8_test_metrics.csv",
    "phase8_reliability.csv",
    "phase8_drift.csv",
    "phase8_psi.csv",
    "phase8_model_comparison.csv",
    "phase8_honest_ablation.csv",
    "phase8_cost_test.csv",
    "phase8_subgroups.csv",
    "phase8_permutation.csv",
    "phase8_shap_summary.csv",
    "phase8_shap_local.csv",
    "phase8_permutation_honest.csv",
    "phase8_predictions_contract.csv",
    "phase8_reproducibility.csv",
]

PHASE8_FIGURES = [
    "phase8_calibration.png",
    "phase8_drift.png",
    "phase8_cost_curve_test.png",
    "phase8_subgroups.png",
    "phase8_permutation_shap.png",
    "phase8_shap_dependence.png",
]

EXPECTED_COLUMNS = [
    "journey_id",
    "customer_id",
    "prediction_ts",
    "split",
    "predicted_probability",
    "raw_score",
    "predicted_label",
    "decision_threshold",
    "actual_converted_within_7d",
    "model_version",
    "seed",
]


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads((MODELS / "model_manifest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def predictions() -> pd.DataFrame:
    return pd.read_parquet(PREDICTIONS / "test_predictions.parquet")


@pytest.fixture(scope="module")
def test_rows() -> pd.DataFrame:
    frame = pd.read_parquet(CLEAN / "model_table.parquet")
    return frame.loc[frame["split"] == "test"].copy()


@pytest.fixture(scope="module")
def receipt() -> dict:
    return json.loads((AUDIT / "phase8_scoring_receipt.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def threshold_payload() -> dict:
    return json.loads((PREDICTIONS / "decision_threshold.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Artefacts
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name", PHASE8_TABLES)
def test_phase8_table_exists(name: str) -> None:
    path = TABLES / name
    assert path.exists(), f"run the Phase 8 notebook: {path}"
    assert len(pd.read_csv(path)) > 0, name


@pytest.mark.parametrize("name", PHASE8_FIGURES)
def test_phase8_figure_exists(name: str) -> None:
    path = FIGURES / name
    assert path.exists(), f"run the Phase 8 notebook: {path}"
    assert path.stat().st_size > 1_000, name


def test_phase8_notebook_exists_and_is_named_for_the_phase() -> None:
    path = ROOT / "notebooks" / "phase-8-final-evaluation.ipynb"
    assert path.exists()

    notebook = json.loads(path.read_text(encoding="utf-8"))
    code_cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
    assert len(code_cells) >= 15
    for cell in code_cells:
        assert cell.get("execution_count") is not None, "notebook has an unexecuted code cell"
        assert not any(
            output.get("output_type") == "error" for output in cell.get("outputs", [])
        ), "notebook has an error output"


# ---------------------------------------------------------------------------
# Predictions table (P8.06)
# ---------------------------------------------------------------------------
def test_predictions_files_have_the_exact_contract_columns(predictions: pd.DataFrame) -> None:
    assert list(predictions.columns) == EXPECTED_COLUMNS

    csv = pd.read_csv(PREDICTIONS / "test_predictions.csv")
    assert list(csv.columns) == EXPECTED_COLUMNS
    assert len(csv) == len(predictions)
    assert set(csv["journey_id"]) == set(predictions["journey_id"])


def test_predictions_cover_every_test_journey_exactly_once(
    predictions: pd.DataFrame, test_rows: pd.DataFrame
) -> None:
    assert len(predictions) == 9_275
    assert predictions["journey_id"].is_unique
    assert set(predictions["journey_id"]) == set(test_rows["journey_id"])
    assert set(predictions["split"].astype(str).unique()) == {"test"}


def test_threshold_is_the_frozen_manifest_value(
    predictions: pd.DataFrame, manifest: dict, threshold_payload: dict
) -> None:
    assert predictions["decision_threshold"].nunique() == 1
    assert predictions["decision_threshold"].iloc[0] == pytest.approx(manifest["threshold"])
    assert threshold_payload["decision_threshold"] == pytest.approx(manifest["threshold"])
    assert threshold_payload["retuned_on_test"] is False
    assert threshold_payload["model_version"] == predictions["model_version"].iloc[0]


def test_labels_follow_the_threshold_and_the_seed_is_fixed(
    predictions: pd.DataFrame, manifest: dict
) -> None:
    probability = predictions["predicted_probability"].to_numpy()
    assert ((probability >= 0.0) & (probability <= 1.0)).all()
    assert np.array_equal(
        (probability >= manifest["threshold"]).astype(int),
        predictions["predicted_label"].to_numpy(),
    )
    assert (predictions["seed"] == 42).all()
    assert predictions["model_version"].nunique() == 1


# ---------------------------------------------------------------------------
# Receipt (P8.07)
# ---------------------------------------------------------------------------
def test_receipt_hashes_match_every_output(receipt: dict) -> None:
    for name, digest in receipt["outputs"].items():
        path = PREDICTIONS / name
        assert path.exists(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, name


def test_receipt_counts_and_discipline(predictions: pd.DataFrame, receipt: dict) -> None:
    assert receipt["split_scored"] == "test"
    assert receipt["threshold_retuned_on_test"] is False
    assert receipt["rows"] == len(predictions) == 9_275
    assert receipt["positives"] == int(predictions["actual_converted_within_7d"].sum())
    assert receipt["customers"] == int(predictions["customer_id"].nunique())
    assert receipt["flagged"] == int(predictions["predicted_label"].sum())


# ---------------------------------------------------------------------------
# Recomputable metrics and cost (P8.01, P8.03)
# ---------------------------------------------------------------------------
def test_published_test_metrics_recompute_from_the_predictions(predictions: pd.DataFrame) -> None:
    table = pd.read_csv(TABLES / "phase8_test_metrics.csv")
    test = table.loc[table["split"] == "test"].set_index("metric")["value"]

    y = predictions["actual_converted_within_7d"].to_numpy()
    p = predictions["predicted_probability"].to_numpy()

    assert test["pr_auc"] == pytest.approx(average_precision_score(y, p), abs=1e-4)
    assert test["roc_auc"] == pytest.approx(roc_auc_score(y, p), abs=1e-4)
    assert test["brier"] == pytest.approx(brier_score_loss(y, p), abs=1e-5)
    assert test["ece"] == pytest.approx(expected_calibration_error(y, p), abs=1e-5)
    assert test["calibration_in_the_large"] == pytest.approx(p.mean() - y.mean(), abs=1e-5)


def test_cost_table_recomputes_from_the_confusion_matrix(
    predictions: pd.DataFrame, manifest: dict
) -> None:
    table = pd.read_csv(TABLES / "phase8_cost_test.csv").set_index("rule")
    frozen = table.loc[f"frozen threshold {manifest['threshold']:.4f}"]

    action = manifest["decision_rule"]["cost_action_inr"]
    margin = manifest["decision_rule"]["incremental_margin_inr"]
    expected = action * frozen["journeys_contacted"] + margin * frozen["false_negatives"]

    assert frozen["cost_inr"] == pytest.approx(expected, abs=1e-6)
    assert frozen["journeys_contacted"] == int(predictions["predicted_label"].sum())
    assert frozen["false_negatives"] == int(
        ((predictions["predicted_label"] == 0) & (predictions["actual_converted_within_7d"] == 1)).sum()
    )
    no_contact = table.loc["intervene on nobody", "cost_inr"]
    assert frozen["savings_vs_none_inr"] == pytest.approx(no_contact - frozen["cost_inr"], abs=1e-6)


# ---------------------------------------------------------------------------
# Subgroups (P8.04)
# ---------------------------------------------------------------------------
def test_subgroup_table_has_the_s16_flags() -> None:
    table = pd.read_csv(TABLES / "phase8_subgroups.csv")

    assert len(table) == 26
    required = {
        "dimension", "level", "n", "positives", "prevalence", "prevalence_ci_low", "prevalence_ci_high",
        "pr_auc", "pr_auc_ci_low", "pr_auc_ci_high", "roc_auc", "roc_auc_ci_low", "roc_auc_ci_high",
        "brier", "brier_ci_low", "brier_ci_high", "calibration_in_the_large", "citl_ci_low", "citl_ci_high",
        "precision", "recall", "recall_ci_low", "recall_ci_high",
        "false_positive_rate", "fpr_ci_low", "fpr_ci_high",
        "false_negative_rate", "fnr_ci_low", "fnr_ci_high", "indicative_only",
    }
    assert required <= set(table.columns)

    flagged = set(zip(table.loc[table["indicative_only"], "dimension"],
                      table.loc[table["indicative_only"], "level"]))
    assert flagged == {("gender", "Non-binary"), ("age_band", "65+")}

    for _, row in table.iterrows():
        if row["n"] < MIN_SUBGROUP_N or row["positives"] < MIN_SUBGROUP_POSITIVES:
            assert bool(row["indicative_only"]), (row["dimension"], row["level"])


# ---------------------------------------------------------------------------
# Explainability (P8.05)
# ---------------------------------------------------------------------------
def test_explainability_tables_agree_on_the_dominant_feature() -> None:
    permutation = pd.read_csv(TABLES / "phase8_permutation.csv").set_index("feature")
    shap = pd.read_csv(TABLES / "phase8_shap_summary.csv").set_index("feature")
    honest = pd.read_csv(TABLES / "phase8_permutation_honest.csv").set_index("feature")

    assert permutation.loc["n_events_so_far", "importance_share"] > 0.90
    assert shap.loc["n_events_so_far", "share"] > 0.75
    assert honest.index[0] == "n_campaigns_so_far"
    assert honest.loc["n_campaigns_so_far", "importance_share"] > 0.70


def test_frozen_decision_is_the_event_count_rule(
    predictions: pd.DataFrame, test_rows: pd.DataFrame
) -> None:
    merged = test_rows[["journey_id", "n_events_so_far"]].merge(
        predictions[["journey_id", "predicted_label"]], on="journey_id", validate="one_to_one"
    )

    assert np.array_equal(
        merged["n_events_so_far"].le(2).astype(int).to_numpy(),
        merged["predicted_label"].to_numpy(),
    )
    assert merged.loc[merged["predicted_label"] == 1, "n_events_so_far"].max() <= 2


def test_shap_local_examples_carry_top_contributions() -> None:
    local = pd.read_csv(TABLES / "phase8_shap_local.csv")

    assert set(local["case"]).issubset(
        {"highest score, converted", "highest-scoring missed converter", "highest-scoring true negative"}
    )
    assert len(local) >= 9
    assert local["shap_log_odds"].abs().max() > 1.0


# ---------------------------------------------------------------------------
# Model card (P8.08)
# ---------------------------------------------------------------------------
def test_model_card_has_the_required_sections_and_stays_short() -> None:
    text = (REPORT / "model_card.md").read_text(encoding="utf-8")

    for heading in (
        "## Intended use",
        "## What it is not for",
        "## Data window and features",
        "## Performance",
        "## Calibration",
        "## Subgroups",
        "## Limitations",
        "## Monitoring plan",
        "## Ethics",
    ):
        assert heading in text, heading

    assert "0.8949" in text
    assert "0.4547" in text
    assert "n_events_so_far <= 2" in text
    assert "PSI" in text
    assert len(text.splitlines()) <= 130, "model card is drifting past one page"


# ---------------------------------------------------------------------------
# Logs, ledger and plan
# ---------------------------------------------------------------------------
def test_phase8_dq_entries_exist() -> None:
    text = (LOGS / "data_quality_log.md").read_text(encoding="utf-8")

    for dq_id in ("DQ-042", "DQ-043", "DQ-044", "DQ-045", "DQ-046", "DQ-047", "DQ-048", "DQ-049"):
        assert f"### {dq_id} |" in text, dq_id


def test_progress_log_marks_the_first_test_use_exactly_once() -> None:
    text = (LOGS / "progress_log.md").read_text(encoding="utf-8")

    # the header documents the marker; only a standalone line means it actually happened
    markers = [line for line in text.splitlines() if line.strip() == "TEST SET FIRST USED"]
    assert len(markers) == 1

    # and it must sit after P8.01, not before the test set was opened
    lines = text.splitlines()
    marker_index = lines.index("TEST SET FIRST USED")
    p801_index = next(
        index for index, line in enumerate(lines) if "| P8.01 |" in line
    )
    assert p801_index < marker_index

    assert re.search(r"^\d{4}-\d{2}-\d{2}.*TEST SET FIRST USED", text, re.MULTILINE) is None
    for item in range(1, 10):
        assert f"| P8.0{item} |" in text, f"P8.0{item}"


def test_plan_items_are_ticked() -> None:
    text = (ROOT / "docs" / "plan" / "plan.MD").read_text(encoding="utf-8")

    for item in range(1, 10):
        assert f"- [x] **P8.0{item}**" in text, f"P8.0{item} not ticked"


def test_ledger_gains_phase8_numbers_and_stays_unique() -> None:
    ledger = pd.read_csv(LOGS / "numbers_ledger.csv")

    assert int((ledger["phase"] == 8).sum()) >= 14
    assert ledger["number_id"].is_unique
    assert ledger["description"].is_unique


def test_tuning_log_is_not_rewritten_by_phase8() -> None:
    tuning = pd.read_csv(MODELS / "tuning_log.csv")

    assert len(tuning) == 31
    assert "test" not in " ".join(tuning.columns).lower()
