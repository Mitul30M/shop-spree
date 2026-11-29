"""Unit tests for the experiment analysis (PLAN.md P5.01–P5.06)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from shopsphere.experiments import (
    CONTROL,
    TREATMENTS,
    adjusted_effect,
    assignment_consistency,
    balance_summary,
    balance_table,
    bootstrap_difference,
    consent_only_control_check,
    consent_structure,
    customer_outcomes,
    estimate_ladder,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"


@pytest.fixture(scope="module")
def data():
    customer_dim = pd.read_parquet(CLEAN / "customer_dim.parquet")
    journey = pd.read_parquet(CLEAN / "journey.parquet")
    orders = pd.read_parquet(CLEAN / "order.parquet")
    return {
        "customer_dim": customer_dim,
        "journey": journey,
        "orders": orders,
        "frame": customer_outcomes(customer_dim, journey, orders),
    }


# ---------------------------------------------------------------------------
# P5.01 — analysis frame
# ---------------------------------------------------------------------------
def test_frame_is_one_row_per_customer(data) -> None:
    frame = data["frame"]

    assert len(frame) == 75_000
    assert frame["customer_id"].is_unique
    assert int(frame["converted"].sum()) == 17_294
    assert int(frame["n_orders"].sum()) == 19_813


def test_customers_without_a_journey_are_retained(data) -> None:
    frame = data["frame"]
    no_journey = frame[frame["n_journeys"] == 0]

    assert len(no_journey) == 16_263
    # they are non-converters with zero money, not missing rows
    assert (no_journey["converted"] == 0).all()
    assert (no_journey["gross_revenue_inr"] == 0).all()


def test_anonymous_orders_sit_outside_the_customer_frame(data) -> None:
    frame = data["frame"]
    assert len(data["orders"]) - int(frame["n_orders"].sum()) == 530


def test_outcomes_are_internally_consistent(data) -> None:
    frame = data["frame"]

    # Identity, not an inequality: returned orders can carry negative margin, so removing
    # them can *raise* the adjusted margin. Revenue is always positive, so it only falls.
    adjusted_margin = frame["return_adjusted_margin_inr"]
    expected_margin = frame["contribution_margin_inr"] - frame["returned_margin_inr"]
    assert (adjusted_margin - expected_margin).abs().max() < 1e-6
    assert (frame["return_adjusted_revenue_inr"] <= frame["gross_revenue_inr"] + 1e-9).all()

    # margin_before_discount - discount == contribution margin, by construction
    assert (
        frame["margin_before_discount_inr"] - frame["discount_inr"]
        - frame["contribution_margin_inr"]
    ).abs().max() < 1e-6

    # some returned orders are loss-making, which is why the margin identity matters
    assert int((frame["returned_margin_inr"] < 0).sum()) > 0


# ---------------------------------------------------------------------------
# P5.02 — cohort construction
# ---------------------------------------------------------------------------
def test_journey_and_customer_groups_agree(data) -> None:
    consistency = assignment_consistency(data["journey"], data["customer_dim"]).iloc[0]

    assert int(consistency["mismatches"]) == 0
    assert float(consistency["agreement_pct"]) == 100.0
    assert int(consistency["journeys_anonymous"]) == 5_322


# ---------------------------------------------------------------------------
# P5.03 — the consent structure (S17)
# ---------------------------------------------------------------------------
def test_non_consenting_customers_are_control_only(data) -> None:
    check = consent_only_control_check(data["customer_dim"])

    assert check["control_only"].all()
    assert int(check["customers"].sum()) == 21_176

    structure = consent_structure(data["customer_dim"]).set_index("personalisation_consent")
    for consent in ("No", "Unknown"):
        assert structure.loc[consent, "Personalised Offer"] == 0
        assert structure.loc[consent, "Personalised Content"] == 0
        assert structure.loc[consent, "Control"] > 0


def test_consenting_arms_are_similar_in_size(data) -> None:
    structure = consent_structure(data["customer_dim"]).set_index("personalisation_consent")
    yes = structure.loc["Yes"]

    assert int(yes["Control"]) == 18_284
    assert int(yes["Personalised Offer"]) == 17_839
    assert int(yes["Personalised Content"]) == 17_701


# ---------------------------------------------------------------------------
# P5.04 — balance
# ---------------------------------------------------------------------------
def test_balance_is_within_threshold(data) -> None:
    for treatment in TREATMENTS:
        for label, subset in (
            ("all", data["frame"]),
            ("consent", data["frame"][data["frame"]["personalisation_consent"] == "Yes"]),
        ):
            summary = balance_summary(balance_table(subset, treatment=treatment))
            assert summary["max_abs_smd"].max() < 0.1, f"{treatment} {label} imbalanced"


def test_balance_reports_missingness_as_a_level(data) -> None:
    table = balance_table(data["frame"], treatment="Personalised Offer")
    age_levels = set(table.loc[table["variable"] == "age_clean", "level"])

    assert "mean" in age_levels
    assert "missing" in age_levels


# ---------------------------------------------------------------------------
# P5.05 / P5.06 — estimates
# ---------------------------------------------------------------------------
def test_bootstrap_is_deterministic_and_ordered(data) -> None:
    first = bootstrap_difference(data["frame"], treatment="Personalised Offer", n_boot=300, seed=42)
    second = bootstrap_difference(data["frame"], treatment="Personalised Offer", n_boot=300, seed=42)

    assert first["difference"] == second["difference"]
    assert first["ci_low"] == second["ci_low"]
    assert first["ci_low"] < first["difference"] < first["ci_high"]


def test_restricted_estimate_exceeds_naive_for_both_treatments(data) -> None:
    """The selection effect: dropping ineligible Control customers raises the estimate."""
    for treatment in TREATMENTS:
        ladder = estimate_ladder(
            data["frame"], treatment=treatment, n_boot=300, n_boot_adjusted=40, seed=42
        ).set_index("estimate")

        naive = float(ladder.loc["naive (all Control vs treatment)", "difference_pp"])
        restricted = float(ladder.loc["restricted (Consent = Yes only)", "difference_pp"])
        adjusted = float(ladder.loc["adjusted (Consent = Yes, covariates)", "difference_pp"])

        assert 0 < naive < restricted
        assert abs(adjusted - restricted) < 0.5


def test_adjusted_estimate_is_not_degenerate(data) -> None:
    """Guards the bug where the treatment column never reached the model."""
    consent_yes = data["frame"][data["frame"]["personalisation_consent"] == "Yes"]
    adjusted = adjusted_effect(
        consent_yes, treatment="Personalised Offer", n_boot=20, seed=42
    )

    assert adjusted["difference"] != 0
    assert adjusted["ci_low"] < adjusted["difference"] < adjusted["ci_high"]


def test_all_ladder_intervals_exclude_zero(data) -> None:
    estimates = pd.read_csv(ROOT / "outputs" / "tables" / "phase5_estimate_ladder.csv")

    assert len(estimates) == 6
    assert (estimates["ci_low_pp"] > 0).all()
    assert (estimates["difference_pp"] > 0).all()


def test_offer_and_content_intervals_overlap(data) -> None:
    """The data does not establish that Offer beats Content, and the report must not claim it."""
    estimates = pd.read_csv(ROOT / "outputs" / "tables" / "phase5_estimate_ladder.csv")
    restricted = estimates[estimates["estimate"] == "restricted (Consent = Yes only)"].set_index("treatment")

    offer = restricted.loc["Personalised Offer"]
    content = restricted.loc["Personalised Content"]
    assert offer["ci_low_pp"] < content["ci_high_pp"]
    assert content["ci_low_pp"] < offer["ci_high_pp"]
