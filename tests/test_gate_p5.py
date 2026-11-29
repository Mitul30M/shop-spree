"""Gate 5 — experimentation and incremental impact (PLAN.md P5.13).

Gate 5 requires: naive vs like-for-like vs adjusted effects with CIs, balance shown,
a practical-significance judgement made, and a better design written.
"""

from __future__ import annotations

from pathlib import Path

import nbformat
import pandas as pd
import pytest

from shopsphere.experiments import (
    BANNED_PHRASES,
    REQUIRED_QUALIFIERS,
    campaign_cell_summary,
    customer_outcomes,
    design_scenarios,
    language_audit,
    required_sample_size,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"
TABLES = ROOT / "outputs" / "tables"
NOTEBOOK = ROOT / "notebooks" / "phase-5-experiments.ipynb"
LEDGER = ROOT / "outputs" / "logs" / "numbers_ledger.csv"

PHASE5_TABLES = [
    "phase5_descriptives.csv",
    "phase5_assignment_consistency.csv",
    "phase5_anonymous.csv",
    "phase5_consent_structure.csv",
    "phase5_balance_summary.csv",
    "phase5_naive_estimates.csv",
    "phase5_estimate_ladder.csv",
    "phase5_secondary_outcomes.csv",
    "phase5_breakeven.csv",
    "phase5_heterogeneity.csv",
    "phase5_campaign_cells.csv",
    "phase5_power_design.csv",
    "phase5_language_audit.csv",
]


@pytest.fixture(scope="module")
def frame():
    return customer_outcomes(
        pd.read_parquet(CLEAN / "customer_dim.parquet"),
        pd.read_parquet(CLEAN / "journey.parquet"),
        pd.read_parquet(CLEAN / "orders.parquet" if (CLEAN / "orders.parquet").exists() else CLEAN / "order.parquet"),
    )


# ---------------------------------------------------------------------------
# Artefacts
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name", PHASE5_TABLES)
def test_phase5_table_exists(name: str) -> None:
    path = TABLES / name
    assert path.exists(), f"run the Phase 5 notebook: {path}"
    assert len(pd.read_csv(path)) > 0


# ---------------------------------------------------------------------------
# Design integrity (P5.03, P5.04)
# ---------------------------------------------------------------------------
def test_consent_only_subset_has_no_no_or_unknown(frame) -> None:
    consent_yes = frame[frame["personalisation_consent"] == "Yes"]

    assert len(consent_yes) == 53_824
    assert int(consent_yes["personalisation_consent"].isin(["No", "Unknown"]).sum()) == 0


def test_non_consenting_customers_are_control_only() -> None:
    structure = pd.read_csv(TABLES / "phase5_consent_structure.csv").set_index("personalisation_consent")

    for consent in ("No", "Unknown"):
        assert structure.loc[consent, "Personalised Offer"] == 0
        assert structure.loc[consent, "Personalised Content"] == 0


def test_balance_is_within_threshold() -> None:
    summary = pd.read_csv(TABLES / "phase5_balance_summary.csv")

    assert set(summary["specification"]) == {"all Control vs treatment", "Consent = Yes only"}
    assert summary["max_abs_smd"].max() < 0.1


# ---------------------------------------------------------------------------
# Estimates (P5.05, P5.06)
# ---------------------------------------------------------------------------
def test_estimate_ladder_has_three_estimates_per_treatment() -> None:
    ladder = pd.read_csv(TABLES / "phase5_estimate_ladder.csv")

    assert len(ladder) == 6
    assert set(ladder["estimate"]) == {
        "naive (all Control vs treatment)",
        "restricted (Consent = Yes only)",
        "adjusted (Consent = Yes, covariates)",
    }
    assert ladder[["ci_low_pp", "ci_high_pp"]].notna().all().all()
    assert (ladder["ci_low_pp"] < ladder["difference_pp"]).all()
    assert (ladder["difference_pp"] < ladder["ci_high_pp"]).all()


def test_selection_effect_is_positive_and_small() -> None:
    ladder = pd.read_csv(TABLES / "phase5_estimate_ladder.csv")
    naive = ladder[ladder["estimate"].str.startswith("naive")].set_index("treatment")["difference_pp"]
    restricted = ladder[ladder["estimate"].str.startswith("restricted")].set_index("treatment")["difference_pp"]

    selection = restricted - naive
    assert (selection > 0).all()
    assert (selection < 0.5).all()


def test_bootstrap_seed_is_fixed() -> None:
    """Re-running the notebook must reproduce the same interval."""
    ladder = pd.read_csv(TABLES / "phase5_estimate_ladder.csv")
    restricted = ladder[ladder["estimate"] == "restricted (Consent = Yes only)"].set_index("treatment")

    assert restricted.loc["Personalised Offer", "ci_low_pp"] == pytest.approx(1.1287, abs=1e-3)
    assert restricted.loc["Personalised Content", "ci_low_pp"] == pytest.approx(0.2988, abs=1e-3)


# ---------------------------------------------------------------------------
# Secondary outcomes and practical significance (P5.07, P5.08)
# ---------------------------------------------------------------------------
def test_offer_lift_is_bought_with_discount() -> None:
    secondary = pd.read_csv(TABLES / "phase5_secondary_outcomes.csv")
    offer = secondary[secondary["treatment"] == "Personalised Offer"].set_index("outcome")

    # discount rises materially and significantly
    assert offer.loc["discount_inr", "difference_per_1000"] > 50_000
    assert offer.loc["discount_inr", "ci_low_per_1000"] > 0
    # margin does not rise, and its CI includes zero
    assert offer.loc["contribution_margin_inr", "difference_per_1000"] < 0
    assert offer.loc["contribution_margin_inr", "ci_low_per_1000"] < 0
    assert offer.loc["contribution_margin_inr", "ci_high_per_1000"] > 0


def test_neither_treatment_clears_a_zero_delivery_cost() -> None:
    breakeven = pd.read_csv(TABLES / "phase5_breakeven.csv")
    at_zero = breakeven[breakeven["assumed_delivery_cost_per_customer_inr"] == 0]

    assert set(at_zero["treatment"]) == {"Personalised Offer", "Personalised Content"}
    assert not at_zero["ci_low_clears"].any()


def test_break_even_costs_match_the_incremental_margin() -> None:
    breakeven = pd.read_csv(TABLES / "phase5_breakeven.csv")
    offer = breakeven[breakeven["treatment"] == "Personalised Offer"]

    # Offer's incremental margin is negative, so every assumed cost fails
    assert (offer["point_clears"] == False).all()  # noqa: E712


# ---------------------------------------------------------------------------
# Heterogeneity (P5.09)
# ---------------------------------------------------------------------------
def test_heterogeneity_is_flagged_and_bounded() -> None:
    subgroups = pd.read_csv(TABLES / "phase5_heterogeneity.csv")

    assert len(subgroups) == 19
    assert subgroups["indicative_only"].dtype == bool
    assert subgroups["ci_low_pp"].lt(subgroups["ci_high_pp"]).all()
    # small cells must be flagged rather than interpreted
    small = subgroups[(subgroups["n_control"] < 200) | (subgroups["n_treatment"] < 200)]
    assert small["indicative_only"].all()


# ---------------------------------------------------------------------------
# Campaign cells (P5.10)
# ---------------------------------------------------------------------------
def test_campaign_cells_are_not_comparable() -> None:
    campaign_day = pd.read_parquet(CLEAN / "campaign_day.parquet")
    summary = campaign_cell_summary(campaign_day)

    cpm = summary.set_index("experiment_cell")["cpm_inr"]
    assert cpm.max() / cpm.min() > 1.5
    # Holdout carries spend and impressions, as the brief warns
    assert summary.set_index("experiment_cell").loc["Holdout", "impressions"] > 0
    assert summary.set_index("experiment_cell").loc["Holdout", "actual_spend_inr"] > 0


# ---------------------------------------------------------------------------
# Power and design (P5.11)
# ---------------------------------------------------------------------------
def test_power_calculation_is_monotone() -> None:
    small = required_sample_size(0.2222, 0.01)
    large = required_sample_size(0.2222, 0.02)

    assert small > large > 0


def test_design_scenarios_match_the_declared_baseline() -> None:
    design = pd.read_csv(TABLES / "phase5_power_design.csv").set_index("minimum_detectable_effect_pp")

    assert design.loc[1.0, "customers_per_arm"] == 27_555
    assert design.loc[2.0, "customers_per_arm"] == 6_992
    assert design.loc[1.0, "months_required"] > 15
    assert design.loc[2.0, "months_required"] < 5


# ---------------------------------------------------------------------------
# Language audit (P5.12)
# ---------------------------------------------------------------------------
def test_language_audit_is_clean() -> None:
    audit = pd.read_csv(TABLES / "phase5_language_audit.csv")

    banned = audit[audit["kind"] == "banned"]
    assert int(banned["occurrences"].sum()) == 0, banned[banned["occurrences"] > 0]

    required = audit[audit["kind"] == "required"].groupby("phrase")["occurrences"].sum()
    for phrase in REQUIRED_QUALIFIERS:
        assert required[phrase] > 0, f"missing qualifier: {phrase}"


def test_notebook_markdown_contains_no_causal_wording() -> None:
    """Scan the committed markdown directly, skipping cells that quote the banned list."""
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    text = "\n".join(
        cell.source
        for cell in notebook.cells
        if cell.cell_type == "markdown" and "language-audit-ignore" not in cell.source
    )
    audit = language_audit(text)

    assert int(audit.loc[audit["kind"] == "banned", "occurrences"].sum()) == 0


# ---------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------
def test_ledger_contains_phase5_numbers() -> None:
    ledger = pd.read_csv(LEDGER)
    assert int((ledger["phase"] == 5).sum()) >= 9
    assert ledger["number_id"].is_unique
