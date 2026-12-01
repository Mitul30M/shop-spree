"""Render a markdown report to PDF and report page counts (PLAN.md P11.02).

This exists so the "15 pages excluding appendix" limit can be **measured** rather than estimated. It
converts a markdown file to A4 pages with reportlab, embeds any `![alt](path)` images at the page
width, renders pipe tables, and reports how many pages the body took before the appendix started.

Usage:
    uv run python scripts/render_markdown_report.py
    uv run python scripts/render_markdown_report.py REPORT-FINAL.MD out.pdf
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    Image,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.lib.utils import ImageReader

ROOT = Path(__file__).resolve().parents[1]

BODY = "DejaVu"
BODY_BOLD = "DejaVu-Bold"
BODY_ITALIC = "DejaVu-Oblique"
BODY_BOLD_ITALIC = "DejaVu-BoldOblique"
BODY_MONO = "DejaVuSansMono"

NAVY = colors.HexColor("#1F3864")
TEAL = colors.HexColor("#2E75B6")
GREY = colors.HexColor("#595959")

FRAME_WIDTH = 21.0 * cm - 2 * 1.85 * cm


def register_fonts() -> None:
    """Register DejaVu so the rupee sign has a glyph."""
    ttf = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    mapping = {
        BODY: "DejaVuSans.ttf",
        BODY_BOLD: "DejaVuSans-Bold.ttf",
        BODY_ITALIC: "DejaVuSans-Oblique.ttf",
        BODY_BOLD_ITALIC: "DejaVuSans-BoldOblique.ttf",
        BODY_MONO: "DejaVuSansMono.ttf",
    }
    for name, filename in mapping.items():
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(ttf / filename)))
    pdfmetrics.registerFontFamily(
        BODY, normal=BODY, bold=BODY_BOLD, italic=BODY_ITALIC, boldItalic=BODY_BOLD_ITALIC
    )


def styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "h1": ParagraphStyle(
            "h1", parent=base["Heading1"], fontName=BODY_BOLD, fontSize=15, leading=18,
            textColor=NAVY, spaceBefore=10, spaceAfter=6,
        ),
        "h2": ParagraphStyle(
            "h2", parent=base["Heading2"], fontName=BODY_BOLD, fontSize=12, leading=15,
            textColor=NAVY, spaceBefore=10, spaceAfter=5,
        ),
        "h3": ParagraphStyle(
            "h3", parent=base["Heading3"], fontName=BODY_BOLD, fontSize=10.4, leading=13,
            textColor=TEAL, spaceBefore=8, spaceAfter=3,
        ),
        "body": ParagraphStyle(
            "body", parent=base["BodyText"], fontName=BODY, fontSize=8.9, leading=12.2,
            alignment=TA_JUSTIFY, spaceAfter=4.5,
        ),
        "bullet": ParagraphStyle(
            "bullet", parent=base["BodyText"], fontName=BODY, fontSize=8.9, leading=12.0,
            alignment=TA_LEFT, leftIndent=11, bulletIndent=2, spaceAfter=2.5,
        ),
        "quote": ParagraphStyle(
            "quote", parent=base["BodyText"], fontName=BODY, fontSize=8.7, leading=11.8,
            alignment=TA_LEFT, leftIndent=12, rightIndent=12, textColor=colors.HexColor("#333333"),
            borderPadding=4, backColor=colors.HexColor("#F2F5FB"), spaceBefore=3, spaceAfter=6,
        ),
        "caption": ParagraphStyle(
            "caption", parent=base["Normal"], fontName=BODY_ITALIC, fontSize=7.6, leading=9.8,
            textColor=GREY, spaceBefore=2, spaceAfter=8, alignment=TA_LEFT,
        ),
        "mono": ParagraphStyle(
            "mono", parent=base["Normal"], fontName=BODY_MONO, fontSize=6.6, leading=8.0,
        ),
        "th": ParagraphStyle(
            "th", parent=base["Normal"], fontName=BODY_BOLD, fontSize=7.2, leading=9.2,
            textColor=colors.white,
        ),
        "td": ParagraphStyle(
            "td", parent=base["Normal"], fontName=BODY, fontSize=6.9, leading=8.8,
        ),
    }


def inline(text: str) -> str:
    """Convert the small amount of inline markdown this report uses into reportlab markup."""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", text)
    text = re.sub(
        r"`(.+?)`",
        lambda match: f'<font face="{BODY_MONO}" size="8">{match.group(1)}</font>',
        text,
    )
    return text


class SectionMarker(Flowable):
    """Records the page it is drawn on, so the appendix boundary can be measured."""

    def __init__(self, name: str, record: dict[str, int]) -> None:
        super().__init__()
        self.name = name
        self.record = record
        self.width = 0
        self.height = 0

    def draw(self) -> None:  # pragma: no cover
        self.record[self.name] = int(self.canv.getPageNumber())


def parse_table(lines: list[str], index: int) -> tuple[list[list[str]], int]:
    """Read a pipe table starting at ``index``; returns the rows and the next index."""
    rows: list[list[str]] = []
    while index < len(lines) and lines[index].lstrip().startswith("|"):
        raw = lines[index].strip()
        if not re.fullmatch(r"\|[\s:\-|]+\|", raw):  # separator row
            cells = [cell.strip() for cell in raw.strip("|").split("|")]
            rows.append(cells)
        index += 1
    return rows, index


def build_table(rows: list[list[str]], style: dict[str, ParagraphStyle]) -> Table:
    columns = max(len(row) for row in rows)
    rows = [row + [""] * (columns - len(row)) for row in rows]
    width = FRAME_WIDTH / columns
    data = [
        [Paragraph(inline(cell), style["th"] if row_index == 0 else style["td"]) for cell in row]
        for row_index, row in enumerate(rows)
    ]
    table = Table(data, colWidths=[width] * columns, repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#BFBFBF")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F5FB")]),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    return table


def build_story(markdown: str, style: dict[str, ParagraphStyle], marks: dict) -> list:
    story: list = []
    lines = markdown.splitlines()
    index = 0
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            story.append(Paragraph(inline(" ".join(buffer)), style["body"]))
            story.append(Spacer(1, 2))
            buffer.clear()

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if not stripped:
            flush()
            index += 1
            continue

        # horizontal rule
        if re.fullmatch(r"-{3,}", stripped):
            flush()
            story.append(Spacer(1, 4))
            index += 1
            continue

        # image
        match = re.fullmatch(r"!\[(.*?)\]\((.*?)\)", stripped)
        if match:
            flush()
            alt, source = match.groups()
            path = ROOT / source
            if path.exists():
                reader = ImageReader(str(path))
                pixel_w, pixel_h = reader.getSize()
                width = FRAME_WIDTH
                height = width * pixel_h / pixel_w
                if height > 9.2 * cm:
                    height = 9.2 * cm
                    width = height * pixel_w / pixel_h
                story.append(KeepTogether([Image(str(path), width=width, height=height)]))
            else:
                story.append(Paragraph(f"[missing image: {source}]", style["caption"]))
            index += 1
            continue

        # table
        if stripped.startswith("|"):
            flush()
            rows, index = parse_table(lines, index)
            if len(rows) > 1:
                story.append(build_table(rows, style))
                story.append(Spacer(1, 4))
            continue

        # headings
        if stripped.startswith("#"):
            flush()
            level = len(stripped) - len(stripped.lstrip("#"))
            text = stripped[level:].strip()
            key = "h1" if level == 1 else "h2" if level == 2 else "h3"
            story.append(Paragraph(inline(text), style[key]))
            index += 1
            continue

        # blockquote
        if stripped.startswith(">"):
            flush()
            collected: list[str] = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                collected.append(lines[index].strip().lstrip(">").strip())
                index += 1
            story.append(Paragraph(inline(" ".join(c for c in collected if c)), style["quote"]))
            continue

        # bullet
        if re.match(r"^[-*]\s+", stripped):
            flush()
            story.append(Paragraph(inline(re.sub(r"^[-*]\s+", "", stripped)), style["bullet"], bulletText="\u2022"))
            index += 1
            continue

        # caption line (italic only, starts and ends with *)
        if stripped.startswith("*") and stripped.endswith("*") and not stripped.startswith("**"):
            flush()
            story.append(Paragraph(inline(stripped), style["caption"]))
            index += 1
            continue

        buffer.append(stripped)
        index += 1

    flush()
    return story


class Doc(BaseDocTemplate):
    def __init__(self, filename: str, **kwargs) -> None:
        super().__init__(filename, **kwargs)
        frame = Frame(
            self.leftMargin, self.bottomMargin, self.width, self.height, id="body",
            leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
        )
        self.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=self._decorate)])

    def _decorate(self, canv, doc) -> None:  # pragma: no cover
        canv.saveState()
        canv.setFont(BODY, 7.2)
        canv.setFillColor(GREY)
        canv.drawString(self.leftMargin, A4[1] - 1.0 * cm, "ShopSphere India \u2014 analysis report")
        canv.drawRightString(A4[0] - self.rightMargin, A4[1] - 1.0 * cm, "Synthetic data \u00b7 INR")
        canv.setStrokeColor(colors.HexColor("#BFBFBF"))
        canv.setLineWidth(0.4)
        canv.line(self.leftMargin, A4[1] - 1.15 * cm, A4[0] - self.rightMargin, A4[1] - 1.15 * cm)
        canv.drawRightString(A4[0] - self.rightMargin, 0.9 * cm, f"Page {canv.getPageNumber()}")
        canv.restoreState()


def pdf_pages(path: Path) -> int:
    return len(re.findall(rb"/Type\s*/Page[^s]", Path(path).read_bytes()))


def render(source: Path, target: Path) -> dict[str, object]:
    register_fonts()
    style = styles()
    text = source.read_text(encoding="utf-8")

    # Everything from the appendix heading onwards is appendix.
    body_text, _, appendix_text = text.partition("\n# Appendix\n")

    marks: dict[str, int] = {}
    story = build_story(body_text, style, marks)
    story.append(PageBreak())
    story.append(SectionMarker("appendix", marks))
    story.extend(build_story(appendix_text, style, marks))

    doc = Doc(
        str(target),
        pagesize=A4,
        leftMargin=1.85 * cm,
        rightMargin=1.85 * cm,
        topMargin=1.45 * cm,
        bottomMargin=1.5 * cm,
        title="ShopSphere India \u2014 analysis report",
    )
    doc.build(story)

    total = pdf_pages(target)
    appendix_pages = marks["appendix"]
    return {
        "total_pages": total,
        "main_body_pages": appendix_pages - 1,
        "appendix_pages": total - (appendix_pages - 1),
        "appendix_starts_on": appendix_pages,
        "words_main_body": len(body_text.split()),
        "words_appendix": len(appendix_text.split()),
    }


def main() -> int:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "REPORT-FINAL.MD"
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "outputs" / "deliverables" / "REPORT-FINAL.pdf"
    if not source.is_absolute():
        source = ROOT / source
    if not target.is_absolute():
        target = ROOT / target
    target.parent.mkdir(parents=True, exist_ok=True)

    counts = render(source, target)
    print(json.dumps(counts, indent=2))
    limit = 15
    ok = int(counts["main_body_pages"]) <= limit
    print(f"MAIN BODY: {counts['main_body_pages']} pages (limit {limit}) -> {'PASS' if ok else 'OVER'}")

    record = ROOT / "outputs" / "deliverables" / "report_final_page_limits.json"
    record.write_text(json.dumps({**counts, "source": str(source.relative_to(ROOT))}, indent=2) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
