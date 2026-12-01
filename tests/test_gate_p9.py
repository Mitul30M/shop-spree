"""Gate 9 — feasible allocations for three scenarios, code-verified constraints, a robustness position.

The gate is not "did the notebook run". It is that the *artefacts* satisfy the case brief's rules
independently of the code that produced them. So this file deliberately **recomputes the S10
arithmetic from the saved tables** rather than calling :func:`constraint_report`. If the optimiser and
the audit shared a bug, the notebook would pass and this gate would still fail.

What is checked:

1. **Three feasible allocations.** Baseline, Conservative and Festival-surge each hold the total paid
   budget to within ₹1 and keep every channel inside `[lower_c, upper_c]` and at or above the 8% floor,
   with paid channels only and shares summing to 1.
2. **Identical totals.** The three scenarios must not differ in how much money there is.
3. **The region split reconciles**, and no guardrail-flagged region receives more money than today.
4. **The sensitivity suite** covers every declared assumption family and every variant keeps the total
   and the box.
5. **A robustness position is stated** — either the confidence target is met, or a staged plan is
   recorded with a reason.
6. **The decomposition is exact** and the recommendation table is complete.
7. **The record is kept**: notebook executed with no errors, plan ticked, DQ entries and progress lines
   present, and the gate table all green.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "outputs" / "tables"
LOGS = ROOT / "outputs" / "logs"
NOTEBOOK = ROOT / "notebooks" / "phase-9-budget-optimisation.ipynb"
PLAN = ROOT / "docs" / "plan" / "plan.MD"

PAID_CHANNELS = {"Paid Search", "Paid Social", "Display", "Email", "Affiliate"}
FLOOR = 0.08
TOTAL_TOLERANCE_INR = 1.0
SHARE_TOLERANCE = 1e-6
SCENARIOS = {"Baseline", "Conservative", "Festival-surge"}


def read(name: str) -> pd.DataFrame:
    path = TABLES / name
    assert path.exists(), f"missing artefact {name}; run the Phase 9 notebook"
    return pd.read_csv(path)


@pytest.fixture(scope="module")
def scenario_allocations() -> pd.DataFrame:
    return read("phase9_scenario_allocations.csv")


@pytest.fixture(scope="module")
def total_inr() -> float:
    return float(read("phase9_channel_shares.csv")["spend_inr_of_record"].sum())


# ---------------------------------------------------------------------------
# 1 and 2 — three feasible allocations with identical totals
# ---------------------------------------------------------------------------
def test_all_three_scenarios_are_present(scenario_allocations: pd.DataFrame) -> None:
    assert set(scenario_allocations["scenario"]) == SCENARIOS
    for scenario, block in scenario_allocations.groupby("scenario"):
        assert len(block) == len(PAID_CHANNELS), f"{scenario} does not fund exactly five channels"
        assert set(block["channel"]) == PAID_CHANNELS


def test_every_scenario_holds_the_baseline_total(
    scenario_allocations: pd.DataFrame, total_inr: float
) -> None:
    for scenario, block in scenario_allocations.groupby("scenario"):
        spread = float(block["proposed_inr"].sum())
        assert abs(spread - total_inr) <= TOTAL_TOLERANCE_INR, (
            f"{scenario} total {spread:,.2f} differs from {total_inr:,.2f}"
        )


def test_scenario_totals_are_identical_to_each_other(scenario_allocations: pd.DataFrame) -> None:
    totals = scenario_allocations.groupby("scenario")["proposed_inr"].sum().round(2)
    assert totals.nunique() == 1, totals.to_dict()


def test_every_share_obeys_its_own_band(
    scenario_allocations: pd.DataFrame, total_inr: float
) -> None:
    for scenario, block in scenario_allocations.groupby("scenario"):
        lower = block["lower_inr"].to_numpy(dtype=float) / total_inr
        upper = block["upper_inr"].to_numpy(dtype=float) / total_inr
        share = block["proposed_share"].to_numpy(dtype=float)
        assert (share >= lower - SHARE_TOLERANCE).all(), f"{scenario} breached a lower bound"
        assert (share <= upper + SHARE_TOLERANCE).all(), f"{scenario} breached an upper bound"


def test_every_share_clears_the_eight_percent_floor(scenario_allocations: pd.DataFrame) -> None:
    assert (scenario_allocations["proposed_share"] >= FLOOR - SHARE_TOLERANCE).all()


def test_shares_sum_to_one_and_agree_with_rupees(
    scenario_allocations: pd.DataFrame, total_inr: float
) -> None:
    for _, block in scenario_allocations.groupby("scenario"):
        assert block["proposed_share"].sum() == pytest.approx(1.0, abs=1e-9)
        recomputed = block["proposed_inr"] / total_inr
        assert np.allclose(recomputed, block["proposed_share"], atol=1e-9)


def test_the_band_itself_is_feasible(scenario_allocations: pd.DataFrame) -> None:
    """`sum(lower) <= 1 <= sum(upper)` must hold for the bounds every scenario was solved against."""
    block = scenario_allocations.loc[scenario_allocations["scenario"] == "Baseline"]
    total = float(block["proposed_inr"].sum())
    lower = float(block["lower_inr"].sum()) / total
    upper = float(block["upper_inr"].sum()) / total
    assert lower <= 1.0 + SHARE_TOLERANCE
    assert upper >= 1.0 - SHARE_TOLERANCE


def test_a_binding_constraint_is_reported(scenario_allocations: pd.DataFrame) -> None:
    allowed = {"lower bound", "upper bound", "interior"}
    assert set(scenario_allocations["binding"]) <= allowed
    for scenario, block in scenario_allocations.groupby("scenario"):
        assert (block["binding"] != "interior").any(), f"{scenario} reports no binding constraint"


# ---------------------------------------------------------------------------
# 3 — the region split and the guardrail
# ---------------------------------------------------------------------------
def test_region_split_reconstructs_the_channel_budgets(
    scenario_allocations: pd.DataFrame, total_inr: float
) -> None:
    region = read("phase9_region_split.csv")
    assert abs(float(region["proposed_inr"].sum()) - total_inr) <= TOTAL_TOLERANCE_INR
    per_channel = region.groupby("channel")["target_share_in_channel"].sum()
    assert np.allclose(per_channel.to_numpy(), 1.0, atol=1e-9)


def test_no_flagged_region_receives_more_money() -> None:
    region = read("phase9_region_split.csv")
    flagged = region.loc[region["guardrail_triggered"].astype(bool)]
    assert len(flagged) > 0, "the guardrail never fires, so it is not protecting anything"
    assert (flagged["proposed_inr"] <= flagged["current_inr"] + TOTAL_TOLERANCE_INR).all()


def test_guardrail_flags_are_backed_by_a_test() -> None:
    table = read("phase9_region_guardrails.csv")
    for column in ("cancellation_p_value", "support_p_value", "payment_failure_p_value"):
        assert table[column].between(0, 1).all()
    flagged = table.loc[table["guardrail_triggered"].astype(bool)]
    assert (flagged["guardrail_flags"].astype(str).str.len() > 0).all()
    assert not table.loc[~table["guardrail_triggered"].astype(bool), "guardrail_flags"].astype(
        str
    ).str.len().gt(0).any()


def test_the_guardrail_is_not_a_blanket_threshold() -> None:
    """A flat rule flagged 24 of 30; the tested rule must flag materially fewer."""
    table = read("phase9_region_guardrails.csv")
    assert int(table["guardrail_triggered"].sum()) < 12
    assert "thin_cell" in table.columns


# ---------------------------------------------------------------------------
# 4 — the sensitivity suite
# ---------------------------------------------------------------------------
def test_sensitivity_covers_every_declared_family() -> None:
    grid = read("phase9_sensitivity_grid.csv")
    assert set(grid["group"]) == {
        "objective",
        "attribution",
        "spend of record",
        "missing spend",
        "curve family",
        "elasticity",
        "constraint",
    }
    # The brief names objective, attribution method, spend-of-record, missing-spend treatment and
    # response-curve family explicitly; each must have at least one alternative.
    assert grid.groupby("group").size().min() >= 1


def test_every_variant_keeps_the_total_and_the_direction(
    scenario_allocations: pd.DataFrame,
) -> None:
    grid = read("phase9_sensitivity_grid.csv")
    assert grid["total_inr"].round(2).nunique() == 1
    # Direction must survive: at least four of five channels keep the base plan's sign.
    assert (grid["same_direction_channels"] >= 4).all()
    total = float(
        scenario_allocations.loc[
            scenario_allocations["scenario"] == "Baseline", "proposed_inr"
        ].sum()
    )
    assert abs(float(grid["total_inr"].iloc[0]) - total) <= TOTAL_TOLERANCE_INR


def test_the_floor_is_priced() -> None:
    """Removing the 8% floor must reduce the uplift, and the grid must say by how much."""
    grid = read("phase9_sensitivity_grid.csv").set_index("variant")
    assert "no 8% floor" in grid.index
    base = float(read("phase9_scenario_comparison.csv").set_index("scenario").loc["Baseline", "uplift_pct"])
    assert float(grid.loc["no 8% floor", "uplift_pct"]) < base


def test_monte_carlo_reports_a_share_and_an_interval() -> None:
    summary = read("phase9_monte_carlo.csv")
    assert set(summary["scenario"]) == SCENARIOS
    assert summary["share_beats_baseline"].between(0, 1).all()
    assert (summary["uplift_p05_inr"] <= summary["uplift_p50_inr"]).all()
    assert (summary["uplift_p50_inr"] <= summary["uplift_p95_inr"]).all()
    assert (summary["draws"] >= 500).all()


def test_tornado_is_sorted_and_centred() -> None:
    tornado = read("phase9_tornado.csv")
    assert tornado["swing_inr"].is_monotonic_decreasing
    assert (tornado["high_uplift_inr"] >= tornado["low_uplift_inr"]).all()
    assert tornado["assumption"].str.contains("elasticity").any()
    # The brief's ordering claim: the elasticity assumption dominates.
    assert tornado["assumption"].iloc[0] == "elasticity"


# ---------------------------------------------------------------------------
# 5 — a stated robustness position
# ---------------------------------------------------------------------------
def test_a_robustness_position_is_recorded() -> None:
    frontier = read("phase9_staged_frontier.csv")
    assert "chosen" in frontier.columns
    chosen = frontier.loc[frontier["chosen"].astype(bool)]
    assert len(chosen) == 1
    fraction = float(chosen["fraction_of_shift"].iloc[0])
    assert 0.0 <= fraction <= 1.0
    # The frontier must start at the compliant minimum and end at the full plan.
    assert frontier["fraction_of_shift"].iloc[0] == 0.0
    assert frontier["fraction_of_shift"].iloc[-1] == 1.0
    # And every fraction must be scored on the same paired draws.
    assert (frontier["uplift_p05_inr"] <= frontier["uplift_p50_inr"]).all()
    assert (frontier["uplift_p50_inr"] <= frontier["uplift_p95_inr"]).all()
    assert (frontier["share_beats_baseline"].between(0, 1)).all()


def test_either_the_target_is_met_or_a_smaller_shift_is_chosen() -> None:
    frontier = read("phase9_staged_frontier.csv")
    chosen = float(frontier.loc[frontier["chosen"].astype(bool), "fraction_of_shift"].iloc[0])
    meets = bool(frontier.loc[frontier["chosen"].astype(bool), "meets_target_confidence"].iloc[0])
    if meets:
        assert chosen == float(frontier.loc[frontier["meets_target_confidence"].astype(bool), "fraction_of_shift"].max())
    else:
        assert chosen < 1.0, "the target was missed but the full shift was taken anyway"


def test_the_current_mix_breaks_the_floor_which_is_why_staging_starts_at_compliance() -> None:
    compliant = read("phase9_compliant_baseline.csv")
    below = set(compliant.loc[compliant["below_floor_at_baseline"].astype(bool), "channel"])
    assert below == {"Display", "Email"}
    assert (compliant["compliant_share"] >= FLOOR - SHARE_TOLERANCE).all()
    assert compliant["compliant_inr"].sum() == pytest.approx(
        float(compliant["baseline_inr"].sum()), abs=TOTAL_TOLERANCE_INR
    )


# ---------------------------------------------------------------------------
# 6 — the decomposition and the recommendation table
# ---------------------------------------------------------------------------
def test_uplift_decomposition_is_exact() -> None:
    decomposition = read("phase9_uplift_decomposition.csv")
    recommendation = read("phase9_recommendation.csv")
    total_uplift = float(decomposition["uplift_contribution_inr"].sum())
    assert set(decomposition["channel"]) == PAID_CHANNELS
    # Parts must sum to the total uplift reported alongside them.
    assert total_uplift == pytest.approx(float(recommendation["uplift_contribution_inr"].sum()), abs=1.0)
    assert decomposition["share_of_total_uplift"].sum() == pytest.approx(1.0)
    # At least one channel must contribute more than the total, or the giveaway is being hidden.
    assert (decomposition["share_of_total_uplift"].abs() > 1.0).any()


def test_recommendation_table_is_complete() -> None:
    table = read("phase9_recommendation.csv")
    required = {
        "channel",
        "baseline_share",
        "compliant_share",
        "proposed_share",
        "target_share",
        "baseline_inr",
        "compliant_inr",
        "proposed_inr",
        "target_inr",
        "change_pct",
        "target_binding",
        "expected_uplift_range_inr",
        "confidence_share_draws_positive",
    }
    assert required <= set(table.columns)
    assert len(table) == len(PAID_CHANNELS)
    assert set(table["channel"]) == PAID_CHANNELS
    assert table["proposed_share"].sum() == pytest.approx(1.0, abs=1e-9)
    # Every plan in the table must hold the same total budget.
    assert table["proposed_inr"].sum() == pytest.approx(table["baseline_inr"].sum(), abs=TOTAL_TOLERANCE_INR)
    assert table["expected_uplift_range_inr"].notna().all()
    assert table["confidence_share_draws_positive"].between(0, 1).all()
    assert set(table["target_binding"]) <= {"lower bound", "upper bound", "interior"}


def test_the_recommended_plan_is_feasible() -> None:
    plan = read("phase9_recommended_plan.csv")
    total = float(plan["proposed_inr"].sum())
    lower = plan["lower_inr"] / total
    upper = plan["upper_inr"] / total
    assert (plan["proposed_share"] >= lower - SHARE_TOLERANCE).all()
    assert (plan["proposed_share"] <= upper + SHARE_TOLERANCE).all()
    assert (plan["proposed_share"] >= FLOOR - SHARE_TOLERANCE).all()


# ---------------------------------------------------------------------------
# 7 — the record
# ---------------------------------------------------------------------------
def test_gate_table_is_green() -> None:
    gate = read("phase9_gate_checks.csv")
    assert len(gate) >= 10
    failures = gate.loc[~gate["passed"].astype(bool), "check"].tolist()
    assert not failures, failures


def test_notebook_executed_without_error() -> None:
    nb = json.loads(NOTEBOOK.read_text())
    code = [cell for cell in nb["cells"] if cell["cell_type"] == "code"]
    assert len(code) >= 15
    errors = [
        output
        for cell in code
        for output in cell.get("outputs", [])
        if output.get("output_type") == "error"
    ]
    assert not errors, [e.get("ename") for e in errors]
    assert all(cell.get("execution_count") for cell in code), "the notebook was not fully executed"


def test_plan_items_are_ticked() -> None:
    text = PLAN.read_text()
    for item in (
        "P9.01", "P9.02", "P9.03", "P9.04", "P9.05",
        "P9.06", "P9.07", "P9.08", "P9.09", "P9.10", "P9.11", "P9.12", "P9.13",
    ):
        assert re.search(rf"- \[x\] \*\*{item}\*\*", text), f"{item} is not ticked"


def test_logs_record_phase_nine() -> None:
    dq = (LOGS / "data_quality_log.md").read_text()
    ids = {int(match) for match in re.findall(r"### DQ-(\d{3})", dq)}
    phase_nine = {number for number in ids if number >= 50}
    assert len(phase_nine) >= 12, sorted(phase_nine)

    progress = (LOGS / "progress_log.md").read_text()
    for item in ("P9.08", "P9.09", "P9.10", "P9.11", "P9.12", "P9.13"):
        assert f"| {item} | done |" in progress, f"{item} has no progress line" or item


def test_every_published_number_has_a_ledger_row() -> None:
    ledger = pd.read_csv(LOGS / "numbers_ledger.csv")
    phase_nine = ledger.loc[ledger["phase"] == 9]
    assert len(phase_nine) >= 25, len(phase_nine)
    assert phase_nine["source_file"].astype(str).str.startswith("outputs/tables/phase9_").all()
    assert phase_nine["number_id"].is_unique
