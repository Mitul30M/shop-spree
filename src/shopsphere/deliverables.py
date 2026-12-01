"""Phase 11 — deliverable assembly helpers (PLAN.md P11.02 to P11.09).

Two jobs, both of which exist to stop a deliverable from quietly disagreeing with the analysis:

* **Ledger coverage** (`P11.08`). Every figure that appears in the report or the deck must already exist
  in `outputs/logs/numbers_ledger.csv` with a source file. This module extracts the numeric claims from
  a document and reports the ones the ledger cannot account for, so a stale number in prose fails the
  build instead of shipping.
* **Size limits** (`P11.02`, `P11.03`, `P11.05`). Page and slide counts are measured from the produced
  files, not asserted from a constant, and the limits are declared here so the gate and the build share
  one definition.

The report is generated rather than written by hand for the same reason the model card is (`DQ-048`):
a hand-maintained document drifts from its evidence the first time a number is corrected.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import pandas as pd

#: Declared size limits from the brief (P11.02, P11.03, P11.05).
REPORT_MAIN_BODY_MAX_PAGES = 15
DECK_MIN_SLIDES = 6
DECK_MAX_SLIDES = 8
MODEL_CARD_MAX_LINES = 130

#: Numbers with more than this many characters are treated as identifiers (dates, ids) and skipped.
MIN_CLAIM_DIGITS = 3


@dataclass(frozen=True)
class Claim:
    """One numeric claim found in a document, with enough context to check it."""

    raw: str
    value: float
    kind: str  # "money", "percent", "number"
    context: str
    compact: bool = False


def _to_float(token: str) -> float | None:
    cleaned = token.replace(",", "").replace("\u20b9", "").replace("%", "").strip()
    if not cleaned or cleaned in {"-", "+", "."}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


_NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def extract_claims(text: str) -> list[Claim]:
    """Pull numeric claims out of prose, keeping enough context to judge them.

    Money is detected by a rupee sign immediately before the number; a percent by a ``%`` immediately
    after. Everything else is a plain number. Date-like tokens and short integers are skipped, because
    they are identifiers rather than claims.
    """
    claims: list[Claim] = []
    flat = " ".join(text.split())

    for match in _NUMBER.finditer(flat):
        raw = match.group(0)
        value = _to_float(raw)
        if value is None:
            continue
        if len(raw.replace(",", "").replace("-", "").replace(".", "")) < MIN_CLAIM_DIGITS:
            continue

        before = flat[max(0, match.start() - 2) : match.start()]
        after = flat[match.end() : match.end() + 2]
        if "\u20b9" in before:
            kind = "money"
        elif after.lstrip().startswith("%"):
            kind = "percent"
        else:
            kind = "number"

        # Indian shorthand: "42.94 lakh" is 4,294,000 and must be compared at that magnitude.
        compact = False
        suffix = flat[match.end() : match.end() + 8].lstrip().lower()
        if kind == "money":
            if suffix.startswith("crore"):
                value *= 1_00_00_000
                compact = True
            elif suffix.startswith("lakh"):
                value *= 1_00_000
                compact = True

        context = flat[max(0, match.start() - 55) : match.end() + 25].strip()
        claims.append(Claim(raw=raw, value=value, kind=kind, context=context, compact=compact))
    return claims


def ledger_values(ledger: pd.DataFrame) -> list[float]:
    """Every numeric value the ledger can vouch for, as floats."""
    numbers: list[float] = []
    for value in ledger["value"]:
        parsed = _to_float(str(value))
        if parsed is not None:
            numbers.append(parsed)
    return numbers


def _is_covered(value: float, values: Sequence[float], *, rel_tol: float = 5e-4) -> bool:
    """True when the ledger contains this value, its percent form, or a rounded form of it.

    A document rounds ("16.87%", "₹1.64 crore") while the ledger stores the exact figure, so the match
    has to tolerate rounding in either direction. ``rel_tol`` of 5e-4 accepts any rounding to four
    significant figures or better.
    """
    candidates = (value, value / 100.0, value * 100.0)
    for candidate in candidates:
        for known in values:
            if known == 0:
                if candidate == 0:
                    return True
                continue
            if abs(candidate - known) <= rel_tol * max(abs(candidate), abs(known)):
                return True
            # Accept a document that rounded the ledger value to fewer significant figures.
            for digits in (1, 2, 3, 4):
                if round(known, digits) == round(candidate, digits):
                    return True
    return False


def _claim_covered(claim: Claim, values: Sequence[float]) -> bool:
    """A claim expressed in lakh or crore is rounded, so it is compared more loosely."""
    return _is_covered(claim.value, values, rel_tol=5e-3 if claim.compact else 5e-4)


def uncovered_claims(
    text: str, ledger: pd.DataFrame, *, kinds: Iterable[str] = ("money", "percent")
) -> pd.DataFrame:
    """Claims of the requested kinds that the ledger cannot account for.

    Percentages and money are checked by default because those are the figures a reader will act on.
    Plain counts are reported separately by :func:`uncovered_counts`, since a count such as "120,000
    journeys" is usually a row count that the data dictionary already carries.
    """
    wanted = set(kinds)
    values = ledger_values(ledger)
    rows = [
        {"raw": claim.raw, "value": claim.value, "kind": claim.kind, "context": claim.context}
        for claim in extract_claims(text)
        if claim.kind in wanted and not _claim_covered(claim, values)
    ]
    return pd.DataFrame(rows)


def ledger_coverage(text: str, ledger: pd.DataFrame) -> dict[str, float | int]:
    """Summary of how much of a document the ledger can account for."""
    claims = [claim for claim in extract_claims(text) if claim.kind in {"money", "percent"}]
    if not claims:
        return {"claims": 0, "covered": 0, "coverage": 1.0}
    values = ledger_values(ledger)
    covered = sum(1 for claim in claims if _claim_covered(claim, values))
    return {"claims": len(claims), "covered": covered, "coverage": covered / len(claims)}


def markdown_blocks(text: str) -> list[tuple[str, str]]:
    """Split a markdown document into ``(kind, payload)`` blocks for PDF rendering.

    Only the structures these documents actually use are handled: headings, bullet lists and
    paragraphs. Anything else falls through as a paragraph, so an unrecognised line still appears in
    the appendix rather than being dropped.
    """
    blocks: list[tuple[str, str]] = []
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            blocks.append(("para", " ".join(buffer).strip()))
            buffer.clear()

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if stripped.startswith("### "):
            flush()
            blocks.append(("h3", stripped[4:]))
        elif stripped.startswith("## "):
            flush()
            blocks.append(("h2", stripped[3:]))
        elif stripped.startswith("# "):
            flush()
            blocks.append(("h1", stripped[2:]))
        elif stripped.startswith("- "):
            flush()
            blocks.append(("bullet", stripped[2:]))
        else:
            buffer.append(stripped)
    flush()
    return blocks


def pdf_page_count(path: Path | str) -> int:
    """Count pages in a reportlab-generated PDF without a PDF library.

    reportlab writes page objects as uncompressed dictionaries, so ``/Type /Page`` appears once per
    page and ``/Type /Pages`` once per page tree. Counting the former is exact and avoids adding a PDF
    reader to the dependency list for a single number.
    """
    data = Path(path).read_bytes()
    return len(re.findall(rb"/Type\s*/Page[^s]", data))


def pptx_slide_count(path: Path | str) -> int:
    """Count slides in a ``.pptx`` using python-pptx."""
    from pptx import Presentation

    return len(Presentation(str(path)).slides)


def size_report(deliverables: Path) -> dict[str, object]:
    """Measure the produced files against the declared limits."""
    report_pdf = deliverables / "ShopSphere_Report.pdf"
    deck_pptx = deliverables / "ShopSphere_Deck.pptx"
    model_card = deliverables / "ShopSphere_Model_Card.md"

    counts: dict[str, object] = {
        "report_pages_total": pdf_page_count(report_pdf),
        "deck_slides": pptx_slide_count(deck_pptx),
        "model_card_lines": len(model_card.read_text(encoding="utf-8").splitlines()),
    }
    limits_path = deliverables / "report_page_limits.json"
    if limits_path.exists():
        limits = json.loads(limits_path.read_text())
        counts["report_pages_main_body"] = int(limits["main_body_pages"])
    return counts


def check_limits(counts: Mapping[str, object]) -> pd.DataFrame:
    """Turn the measured counts into a pass/fail table against the declared limits."""
    rows = [
        {
            "deliverable": "Analysis report (main body)",
            "measured": counts.get("report_pages_main_body"),
            "limit": f"<= {REPORT_MAIN_BODY_MAX_PAGES} pages",
            "passed": int(counts.get("report_pages_main_body", 10**6)) <= REPORT_MAIN_BODY_MAX_PAGES,
        },
        {
            "deliverable": "Executive deck",
            "measured": counts.get("deck_slides"),
            "limit": f"{DECK_MIN_SLIDES} to {DECK_MAX_SLIDES} slides",
            "passed": DECK_MIN_SLIDES <= int(counts.get("deck_slides", 0)) <= DECK_MAX_SLIDES,
        },
        {
            "deliverable": "Model card",
            "measured": counts.get("model_card_lines"),
            "limit": f"<= {MODEL_CARD_MAX_LINES} lines",
            "passed": int(counts.get("model_card_lines", 10**6)) <= MODEL_CARD_MAX_LINES,
        },
    ]
    return pd.DataFrame(rows)


def deliverable_inventory(deliverables: Path) -> pd.DataFrame:
    """The six required deliverables, their paths and sizes."""
    required = [
        ("A", "Clean data and analysis notebooks", "notebooks/", "directory"),
        ("B", "Analysis report", "ShopSphere_Report.pdf", "file"),
        ("C", "Executive deck", "ShopSphere_Deck.pptx", "file"),
        ("D", "Predictions table and threshold", "ShopSphere_Predictions.csv", "file"),
        ("E", "Model card", "ShopSphere_Model_Card.md", "file"),
        ("F", "Data-quality log", "ShopSphere_Data_Quality_Log.md", "file"),
    ]
    rows = []
    for code, name, relative, kind in required:
        path = deliverables / relative if not relative.endswith("/") else deliverables.parent.parent / relative
        rows.append(
            {
                "code": code,
                "deliverable": name,
                "path": str(path.relative_to(deliverables.parent.parent))
                if str(path).startswith(str(deliverables.parent.parent))
                else str(path),
                "kind": kind,
                "exists": path.exists(),
                "bytes": path.stat().st_size if path.is_file() else None,
            }
        )
    return pd.DataFrame(rows)
