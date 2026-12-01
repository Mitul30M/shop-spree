"""Gate 11 — all six deliverables exist, and each meets the brief's size limits (PLAN.md P11.09).

The gate checks three different things, and the distinction matters:

1. **Existence and size.** Six deliverables, and the report, deck and model card within their page,
   slide and line limits. The counts are measured from the produced files, not asserted from a
   constant.
2. **Content requirements that are observable.** Every section of the prescribed report outline is
   present, every chart caption states its units and its money type, the deck has one message per
   slide, the predictions table has a schema, and the data-quality log is complete.
3. **Traceability.** Every money and percentage figure in the report body and the deck is accounted
   for by `numbers_ledger.csv`. This is `P11.08`, and it is the check that stops the report drifting
   from the analysis it summarises.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest

from shopsphere.deliverables import (
    DECK_MAX_SLIDES,
    DECK_MIN_SLIDES,
    MODEL_CARD_MAX_LINES,
    REPORT_MAIN_BODY_MAX_PAGES,
    ledger_coverage,
    pdf_page_count,
    pptx_slide_count,
    uncovered_claims,
)

ROOT = Path(__file__).resolve().parents[1]
DELIV = ROOT / "outputs" / "deliverables"
LOGS = ROOT / "outputs" / "logs"
PLAN = ROOT / "docs" / "plan" / "plan.MD"

REPORT = DELIV / "ShopSphere_Report.pdf"
DECK = DELIV / "ShopSphere_Deck.pptx"
PREDICTIONS = DELIV / "ShopSphere_Predictions.csv"
MODEL_CARD = DELIV / "ShopSphere_Model_Card.md"
DQ_LOG = DELIV / "ShopSphere_Data_Quality_Log.md"
REQUIREMENTS = DELIV / "requirements.txt"

#: Section headings the brief prescribes for the report (P11.02).
REQUIRED_SECTIONS = (
    "Executive summary",
    "Data and data quality",
    "Funnel, cohorts and segments",
    "Attribution and reconciliation",
    "Experiment",
    "Conversion model",
    "Fixed-budget optimisation",
    "Three recommendations",
    "Limitations and ethics",
    "Appendix",
)

#: Words that identify a money type (S4). A chart caption must name one of these or say "no money".
MONEY_TYPES = (
    "gross revenue",
    "return-adjusted revenue",
    "contribution margin",
    "spend_inr",
    "spend",
    "INR",
    "no money",
)


@pytest.fixture(scope="module")
def report_text() -> str:
    path = DELIV / "report_text.txt"
    assert path.exists(), "report_text.txt is missing; run scripts/build_deliverables.py"
    return path.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def deck_text() -> str:
    path = DELIV / "deck_text.txt"
    assert path.exists(), "deck_text.txt is missing; run scripts/build_deliverables.py"
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 1 — existence and size
# ---------------------------------------------------------------------------
def test_six_deliverables_exist() -> None:
    for path in (REPORT, DECK, PREDICTIONS, MODEL_CARD, DQ_LOG, REQUIREMENTS):
        assert path.exists(), f"missing deliverable {path.name}"
        assert path.stat().st_size > 1_000, f"{path.name} is suspiciously small"


def test_report_main_body_within_page_limit() -> None:
    limits = json.loads((DELIV / "report_page_limits.json").read_text())
    total = pdf_page_count(REPORT)
    assert total == limits["total_pages"], "the page count on disk differs from the recorded one"
    assert limits["main_body_pages"] <= REPORT_MAIN_BODY_MAX_PAGES
    assert limits["appendix_starts_on"] == limits["main_body_pages"] + 1


def test_the_appendix_actually_contains_the_appendix(report_text: str) -> None:
    limits = json.loads((DELIV / "report_page_limits.json").read_text())
    assert limits["appendix_starts_on"] > 1
    assert "A1. Data dictionary" in report_text
    assert "A2. Data-quality log" in report_text


def test_deck_has_between_six_and_eight_slides() -> None:
    slides = pptx_slide_count(DECK)
    assert DECK_MIN_SLIDES <= slides <= DECK_MAX_SLIDES, f"{slides} slides"


def test_model_card_is_one_page() -> None:
    lines = MODEL_CARD.read_text(encoding="utf-8").splitlines()
    assert 20 <= len(lines) <= MODEL_CARD_MAX_LINES, len(lines)


def test_requirements_are_pinned() -> None:
    lines = [
        line.strip()
        for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert len(lines) > 50, "the environment file looks truncated"
    unpinned = [line for line in lines if "==" not in line and " @ " not in line]
    assert not unpinned, f"unpinned requirements: {unpinned[:5]}"
    assert any(line.startswith("reportlab==") for line in lines), "the PDF library is not pinned"


# ---------------------------------------------------------------------------
# 2 — content the brief prescribes
# ---------------------------------------------------------------------------
def test_report_contains_every_prescribed_section(report_text: str) -> None:
    missing = [section for section in REQUIRED_SECTIONS if section not in report_text]
    assert not missing, f"missing sections: {missing}"


def test_every_chart_caption_states_units_and_money_type() -> None:
    captions = json.loads((DELIV / "figure_captions.json").read_text())
    assert len(captions) >= 8, "the report should carry at least eight charts"
    for entry in captions:
        caption = entry["caption"]
        assert "Units" in caption, f"{entry['figure']} has no units"
        assert any(word in caption for word in MONEY_TYPES), (
            f"{entry['figure']} does not name a money type"
        )
        assert "Takeaway" in caption, f"{entry['figure']} has no one-line takeaway"


def test_every_figure_referenced_in_the_report_exists() -> None:
    captions = json.loads((DELIV / "figure_captions.json").read_text())
    for entry in captions:
        assert (ROOT / "visualizations" / entry["figure"]).exists(), entry["figure"]


def test_deck_has_one_message_per_slide() -> None:
    from pptx import Presentation

    pres = Presentation(str(DECK))
    for index, slide in enumerate(pres.slides, start=1):
        texts = [shape.text_frame.text.strip() for shape in slide.shapes if shape.has_text_frame]
        headline = max(texts, key=len)
        assert len(headline) >= 25, f"slide {index} has no headline-length message"
        # A slide should carry a claim, not just a label.
        assert len([text for text in texts if len(text) > 40]) >= 1, f"slide {index} has no supporting text"


def test_predictions_table_matches_its_schema() -> None:
    predictions = pd.read_csv(PREDICTIONS)
    schema = (DELIV / "PREDICTIONS_SCHEMA.md").read_text(encoding="utf-8")
    assert len(predictions) == 9_275, len(predictions)
    assert predictions["journey_id"].is_unique
    for column in predictions.columns:
        assert f"`{column}`" in schema, f"{column} is missing from the schema document"
    threshold = json.loads((DELIV / "decision_threshold.json").read_text())
    value = threshold.get("threshold", threshold.get("decision_threshold", threshold.get("break_even_probability")))
    assert value is not None, f"no threshold in {sorted(threshold)}"
    assert 0.0 < float(value) < 1.0


def test_data_quality_log_is_complete() -> None:
    text = DQ_LOG.read_text(encoding="utf-8")
    entries = re.findall(r"### (DQ-\d{3}) \| (Phase \d+) \| (.+?) \| (\w+)", text)
    assert len(entries) >= 78, len(entries)
    ids = [entry[0] for entry in entries]
    assert len(set(ids)) == len(ids), "duplicate DQ ids"
    # Every entry must carry the audit essentials; the why/impact headings have a few wordings.
    blocks = re.split(r"(?=### DQ-)", text)[1:]
    for block in blocks:
        for field in ("What:", "Rows affected:", "Evidence:"):
            assert field in block, f"{block.splitlines()[0][4:40]} is missing {field}"
        assert "Why" in block and "Impact" in block, block.splitlines()[0][:60]


def test_report_does_not_invent_a_total_of_the_recommendations(report_text: str) -> None:
    """The three ranges measure different things; the report must say they are not additive."""
    assert "not added" in report_text or "not additive" in report_text or "deliberately not added" in report_text


def test_limitations_are_stated(report_text: str) -> None:
    for phrase in ("synthetic", "Attribution is not causation", "consent"):
        assert phrase.lower() in report_text.lower(), phrase


# ---------------------------------------------------------------------------
# 3 — traceability (P11.08)
# ---------------------------------------------------------------------------
def test_every_published_figure_is_in_the_ledger(report_text: str, deck_text: str) -> None:
    ledger = pd.read_csv(LOGS / "numbers_ledger.csv", dtype=str, keep_default_na=False)
    main_body = report_text.split("Appendix")[0]
    missing = uncovered_claims(main_body + " " + deck_text, ledger)
    assert missing.empty, missing[["raw", "kind", "context"]].head(10).to_string()


def test_ledger_coverage_is_complete(report_text: str, deck_text: str) -> None:
    ledger = pd.read_csv(LOGS / "numbers_ledger.csv", dtype=str, keep_default_na=False)
    main_body = report_text.split("Appendix")[0]
    coverage = ledger_coverage(main_body + " " + deck_text, ledger)
    assert coverage["claims"] >= 100, coverage
    assert coverage["coverage"] >= 0.99, coverage


def test_ledger_ids_are_unique_and_sourced() -> None:
    ledger = pd.read_csv(LOGS / "numbers_ledger.csv", dtype=str, keep_default_na=False)
    assert ledger["number_id"].is_unique
    assert (ledger["source_file"].str.len() > 0).all()


def test_deliverables_manifest_lists_all_six() -> None:
    manifest = (DELIV / "DELIVERABLES.md").read_text(encoding="utf-8")
    for code in ("| A |", "| B |", "| C |", "| D |", "| E |", "| F |"):
        assert code in manifest, code
    assert "ledger coverage" in manifest.lower()


# ---------------------------------------------------------------------------
# the record
# ---------------------------------------------------------------------------
def test_plan_items_are_ticked() -> None:
    text = PLAN.read_text(encoding="utf-8")
    for item in ("P11.02", "P11.03", "P11.04", "P11.05", "P11.06", "P11.07", "P11.08", "P11.09"):
        assert re.search(rf"- \[x\] \*\*{item}\*\*", text), f"{item} is not ticked"


def test_logs_record_phase_eleven() -> None:
    dq = (LOGS / "data_quality_log.md").read_text(encoding="utf-8")
    ids = {int(match) for match in re.findall(r"### DQ-(\d{3})", dq)}
    assert max(ids) >= 84, f"Phase 11 has no DQ entries, highest is DQ-{max(ids):03d}"
    progress = (LOGS / "progress_log.md").read_text(encoding="utf-8")
    for item in ("P11.02", "P11.03", "P11.04", "P11.05", "P11.06", "P11.07", "P11.08", "P11.09"):
        assert f"| {item} | done |" in progress, item
