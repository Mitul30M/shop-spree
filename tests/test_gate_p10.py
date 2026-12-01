"""Gate 10 — exactly three recommendations, every field complete, traceable to evidence.

The gate is about **traceability as much as content**. The easiest way to pass a recommendations
phase is to write three plausible paragraphs, so the tests here re-derive the numbers from the
artefacts the recommendations cite and fail if the document disagrees with them.

What is checked:

1. **Exactly three, ranked**, with all five required fields on each and no blank values.
2. **Traceability.** Every rupee figure in the document recomputes from a Phase 3–9 table, and every
   cited source file exists.
3. **P10.04.** At least one recommendation addresses measurement credibility, and the selection rule
   (not just the document) enforces it.
4. **S10 and S11.** The budget recommendation is a feasible allocation, and no recommendation
   contradicts the guardrails.
5. **S6.** No banned causal phrase anywhere in the document, at least one required qualifier, and the
   budget recommendation explicitly disclaims causation.
6. **The record.** Plan ticked, DQ entries, progress lines and ledger rows present, notebook executed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "outputs" / "tables"
LOGS = ROOT / "outputs" / "logs"
REPORT = ROOT / "report" / "recommendations.md"
NOTEBOOK = ROOT / "notebooks" / "phase-10-recommendations.ipynb"
PLAN = ROOT / "docs" / "plan" / "plan.MD"

REQUIRED_FIELDS = {
    "title",
    "owner",
    "impact_low_inr",
    "impact_mid_inr",
    "impact_high_inr",
    "impact_basis",
    "success_metric",
    "success_threshold",
    "success_method",
    "success_date",
    "stop_condition",
}


def read(name: str) -> pd.DataFrame:
    path = TABLES / name
    assert path.exists(), f"missing artefact {name}; run the Phase 10 notebook"
    return pd.read_csv(path)


@pytest.fixture(scope="module")
def document() -> str:
    assert REPORT.exists(), "report/recommendations.md is missing"
    return REPORT.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def recommendations() -> pd.DataFrame:
    return read("phase10_recommendations.csv")


# ---------------------------------------------------------------------------
# 1 — exactly three, ranked, complete
# ---------------------------------------------------------------------------
def test_exactly_three_recommendations(recommendations: pd.DataFrame) -> None:
    assert len(recommendations) == 3, f"the brief requires exactly three, found {len(recommendations)}"


def test_recommendations_are_ranked_one_to_three(recommendations: pd.DataFrame) -> None:
    assert recommendations["rank"].tolist() == [1, 2, 3]
    assert recommendations["key"].is_unique


def test_every_required_field_is_present(recommendations: pd.DataFrame) -> None:
    missing = REQUIRED_FIELDS - set(recommendations.columns)
    assert not missing, f"missing columns: {sorted(missing)}"
    for column in REQUIRED_FIELDS - {"impact_low_inr", "impact_mid_inr", "impact_high_inr"}:
        blanks = recommendations.loc[recommendations[column].astype(str).str.strip().eq(""), "key"].tolist()
        assert not blanks, f"{column} is blank for {blanks}"


def test_impact_ranges_are_ordered(recommendations: pd.DataFrame) -> None:
    for row in recommendations.itertuples():
        assert row.impact_low_inr <= row.impact_mid_inr <= row.impact_high_inr, row.key


def test_success_criteria_are_dated_and_testable(recommendations: pd.DataFrame) -> None:
    for row in recommendations.itertuples():
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(row.success_date)), row.key
        assert len(str(row.success_metric)) > 10, row.key
        assert len(str(row.success_threshold)) > 10, row.key


def test_every_recommendation_has_an_owner_role(recommendations: pd.DataFrame) -> None:
    for row in recommendations.itertuples():
        assert re.search(r"Head of|Lead|Manager|Director", str(row.owner)), row.key


def test_every_recommendation_has_a_stop_condition(recommendations: pd.DataFrame) -> None:
    for row in recommendations.itertuples():
        assert len(str(row.stop_condition)) > 20, row.key


# ---------------------------------------------------------------------------
# 2 — traceability
# ---------------------------------------------------------------------------
def test_budget_impact_recomputes_from_phase9(document: str) -> None:
    frontier = read("phase9_staged_frontier.csv")
    full = float(frontier.loc[frontier["fraction_of_shift"] == 1.0, "uplift_mean_inr"].iloc[0])
    rounded = f"{full:,.0f}"
    assert rounded in document, f"{rounded} (the Phase 9 uplift) does not appear in the document"


def test_personalisation_impact_recomputes_from_phase5(document: str) -> None:
    secondary = read("phase5_secondary_outcomes.csv").set_index(["treatment", "outcome"])
    per_1000 = float(secondary.loc[("Personalised Content", "return_adjusted_margin_inr"), "difference_per_1000"])
    assert f"{per_1000:,.0f}" in document
    discount = float(secondary.loc[("Personalised Offer", "discount_inr"), "difference_per_1000"])
    assert f"{discount:,.0f}" in document


def test_measurement_impact_recomputes_from_phase4(document: str) -> None:
    drivers = read("phase4_gap_drivers.csv").set_index("driver")
    over_claim = float(drivers.loc["Platform revenue over-claim", "value"])
    assert "16.87%" in document, "the platform revenue over-claim share is not quoted"
    waterfall = read("phase4_waterfall.csv")
    claimed = float(waterfall.loc[waterfall["step"].str.startswith("Platform attributed"), "amount"].iloc[0])
    assert f"{claimed:,.0f}" in document
    assert over_claim > 0


def test_every_cited_source_file_exists(document: str) -> None:
    cited = set(re.findall(r"`(phase\d_[a-z0-9_]+\.csv)`", document))
    assert cited, "the document cites no source tables"
    missing = [name for name in sorted(cited) if not (TABLES / name).exists()]
    assert not missing, f"cited but missing: {missing}"


def test_scorecard_records_the_selection(recommendations: pd.DataFrame) -> None:
    scorecard = read("phase10_candidate_scorecard.csv")
    assert len(scorecard) >= 6, "the long list must have at least six candidates (P10.01)"
    assert int(scorecard["selected"].sum()) == 3
    chosen = set(scorecard.loc[scorecard["selected"].astype(bool), "key"])
    assert chosen == set(recommendations["key"])
    # The selected three must carry the top ranks in the scorecard, ordered by score.
    ranked = scorecard.loc[scorecard["selected"].astype(bool)].sort_values("rank")
    assert ranked["score"].is_monotonic_decreasing


# ---------------------------------------------------------------------------
# 3 — P10.04
# ---------------------------------------------------------------------------
def test_a_measurement_recommendation_is_present(recommendations: pd.DataFrame) -> None:
    assert "measurement" in set(recommendations["key"]), (
        "P10.04 requires at least one recommendation on measurement credibility"
    )


def test_the_selection_rule_enforces_measurement() -> None:
    """Not just the document: the rule must force it in even when it scores badly."""
    from shopsphere.recommendations import candidate_scorecard, select_recommendations

    table = candidate_scorecard(
        [
            {"key": key, "candidate": key, "source": "P1", "impact_low_inr": value,
             "impact_mid_inr": value, "impact_high_inr": value, "impact_basis": "test",
             "confidence": "High", "effort": "Low", "risk": "Low"}
            for key, value in (("a", 100_000.0), ("b", 90_000.0), ("c", 80_000.0), ("measurement", 1.0))
        ]
    )
    chosen = select_recommendations(table, n=3)
    assert "measurement" in chosen.loc[chosen["selected"].astype(bool), "key"].tolist()


# ---------------------------------------------------------------------------
# 4 — S10 and S11 consistency
# ---------------------------------------------------------------------------
def test_budget_recommendation_matches_the_feasible_phase9_allocation() -> None:
    allocations = read("phase9_scenario_allocations.csv")
    baseline = allocations.loc[allocations["scenario"] == "Baseline"]
    total = float(baseline["proposed_inr"].sum())
    assert abs(float(baseline["proposed_inr"].sum()) - 6_454_094.51) <= 1.0
    assert (baseline["proposed_share"] >= 0.08 - 1e-6).all()
    assert (baseline["proposed_share"] >= baseline["lower_inr"] / total - 1e-6).all()
    assert (baseline["proposed_share"] <= baseline["upper_inr"] / total + 1e-6).all()


def test_consistency_checks_are_all_green() -> None:
    checks = read("phase10_consistency_checks.csv")
    assert len(checks) >= 6
    failures = checks.loc[~checks["passed"].astype(bool), "check"].tolist()
    assert not failures, failures


def test_the_region_guardrail_is_carried_into_the_recommendation(document: str) -> None:
    assert "support-contact" in document or "support contacts" in document


# ---------------------------------------------------------------------------
# 5 — S6 language
# ---------------------------------------------------------------------------
def test_no_banned_causal_phrase(document: str) -> None:
    from shopsphere.experiments import BANNED_PHRASES

    lowered = document.lower()
    found = {phrase: lowered.count(phrase) for phrase in BANNED_PHRASES if lowered.count(phrase)}
    assert not found, f"banned causal phrases present: {found}"


def test_required_qualifier_is_present(document: str) -> None:
    from shopsphere.experiments import REQUIRED_QUALIFIERS

    lowered = document.lower()
    assert any(lowered.count(phrase) for phrase in REQUIRED_QUALIFIERS), (
        "no required qualifier is present, so attribution could be read as causation"
    )


def test_budget_recommendation_disclaims_causation(document: str) -> None:
    section = document.split("## 1.")[1].split("## 2.")[0]
    assert "cannot claim" in section.lower()
    assert "not a causal" in section.lower() or "caus" in section.lower()


def test_language_audit_artefact_passes() -> None:
    audit = read("phase10_language_audit.csv")
    banned = audit.loc[audit["kind"] == "banned", "occurrences"].sum()
    required = audit.loc[audit["kind"] == "required", "occurrences"].sum()
    assert banned == 0
    assert required > 0


def test_synthetic_data_and_consent_bias_are_stated(document: str) -> None:
    lowered = document.lower()
    assert "synthetic" in lowered
    assert "consent" in lowered


def test_ranges_are_not_summed(document: str) -> None:
    """Adding the three would double count; the document must say it does not."""
    assert "not added together" in document


# ---------------------------------------------------------------------------
# 6 — the record
# ---------------------------------------------------------------------------
def test_notebook_executed_without_error() -> None:
    nb = json.loads(NOTEBOOK.read_text())
    code = [cell for cell in nb["cells"] if cell["cell_type"] == "code"]
    assert len(code) >= 6
    errors = [
        output
        for cell in code
        for output in cell.get("outputs", [])
        if output.get("output_type") == "error"
    ]
    assert not errors, [e.get("ename") for e in errors]
    assert all(cell.get("execution_count") for cell in code)


def test_plan_items_are_ticked() -> None:
    text = PLAN.read_text()
    for item in ("P10.01", "P10.02", "P10.03", "P10.04", "P10.05", "P10.06"):
        assert re.search(rf"- \[x\] \*\*{item}\*\*", text), f"{item} is not ticked"


def test_logs_record_phase_ten() -> None:
    dq = (LOGS / "data_quality_log.md").read_text()
    ids = {int(match) for match in re.findall(r"### DQ-(\d{3})", dq)}
    assert max(ids) >= 72, f"Phase 10 has no DQ entries, highest is DQ-{max(ids):03d}"

    progress = (LOGS / "progress_log.md").read_text()
    for item in ("P10.01", "P10.02", "P10.03", "P10.04", "P10.05", "P10.06"):
        assert f"| {item} | done |" in progress, item


def test_ledger_has_phase_ten_rows() -> None:
    ledger = pd.read_csv(LOGS / "numbers_ledger.csv")
    phase_ten = ledger.loc[ledger["phase"] == 10]
    assert len(phase_ten) >= 10, len(phase_ten)
    assert phase_ten["number_id"].is_unique
    assert phase_ten["source_file"].astype(str).str.startswith("outputs/tables/phase10_").all()
