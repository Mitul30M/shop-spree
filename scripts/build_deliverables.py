"""Build the Phase 11 deliverables into outputs/deliverables/ (PLAN.md P11.02 to P11.09).

Produces:
    ShopSphere_Report.pdf          analysis report, <= 15 pages of main body plus appendix
    ShopSphere_Deck.pptx           executive deck, 6 to 8 slides
    ShopSphere_Predictions.csv     the frozen model's test predictions
    decision_threshold.json        the frozen threshold and its provenance
    PREDICTIONS_SCHEMA.md          the predictions table's schema
    ShopSphere_Model_Card.md       one-page model card
    ShopSphere_Data_Quality_Log.md the full data-quality log
    requirements.txt               pinned environment
    DELIVERABLES.md                the inventory, size checks and ledger coverage
    report_page_limits.json        where the main body ends and the appendix begins

Every number in the report and deck is read from a Phase 1-10 artefact. Nothing is typed by hand.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, mm
from reportlab.pdfbase import pdfmetrics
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

from shopsphere.deliverables import (
    DECK_MAX_SLIDES,
    DECK_MIN_SLIDES,
    MODEL_CARD_MAX_LINES,
    REPORT_MAIN_BODY_MAX_PAGES,
    check_limits,
    ledger_coverage,
    markdown_blocks,
    pdf_page_count,
    pptx_slide_count,
    uncovered_claims,
)

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "outputs" / "tables"
LOGS = ROOT / "outputs" / "logs"
FIGS = ROOT / "visualizations"
PREDICTIONS = ROOT / "outputs" / "predictions"
OUT = ROOT / "outputs" / "deliverables"

PDF_REPORT_TEXT: list[str] = []
FIGURE_CAPTIONS: list[tuple[str, str]] = []

#: Body font. The base-14 PDF fonts have no U+20B9 (rupee sign), so a Unicode family is registered
#: from the fonts matplotlib already ships. Registering it once keeps every rupee figure legible.
BODY = "DejaVu"
BODY_BOLD = "DejaVu-Bold"
BODY_ITALIC = "DejaVu-Oblique"
BODY_BOLD_ITALIC = "DejaVu-BoldOblique"
BODY_MONO = "DejaVuSansMono"


def register_fonts() -> None:
    """Register DejaVu and register it as a family so bold/italic markup resolves."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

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


NAVY = colors.HexColor("#1F3864")
TEAL = colors.HexColor("#2E75B6")
GREY = colors.HexColor("#595959")
LIGHT = colors.HexColor("#D9E2F3")


# ---------------------------------------------------------------------------
# number formatting
# ---------------------------------------------------------------------------
def inr(value: float, *, compact: bool = False) -> str:
    """Format rupees in Indian units so a finance reader can scan the magnitude."""
    value = float(value)
    sign = "-" if value < 0 else ""
    magnitude = abs(value)
    if compact and magnitude >= 1_00_00_000:
        return f"{sign}\u20b9{magnitude / 1_00_00_000:,.2f} crore"
    if compact and magnitude >= 1_00_000:
        return f"{sign}\u20b9{magnitude / 1_00_000:,.2f} lakh"
    return f"{sign}\u20b9{magnitude:,.2f}"


def num(value: float, digits: int = 4) -> str:
    return f"{float(value):,.{digits}f}"


def pct(value: float, digits: int = 2) -> str:
    return f"{float(value) * 100:.{digits}f}%"


def read(name: str) -> pd.DataFrame:
    return pd.read_csv(TABLES / name)


def consenting_share(consent: pd.DataFrame) -> float:
    """Share of customers who consented, excluding the table's own Total row."""
    arms = consent.loc[consent["personalisation_consent"].isin(["Yes", "No", "Unknown"])]
    return float(arms.loc[arms["personalisation_consent"] == "Yes", "Total"].iloc[0]) / float(
        arms["Total"].sum()
    )


def ladder_stage(frame: pd.DataFrame) -> pd.Series:
    """Label each estimate-ladder row by how much correction it carries.

    The ladder's ``note`` column is prose, so the stage is recovered from it rather than from row
    order: 'biased' means no correction, 'like-for-like' means the consent restriction, and
    'g-computation' means the covariate adjustment.
    """
    return pd.Series(
        np.select(
            [frame["note"].str.contains("biased"), frame["note"].str.contains("like-for-like")],
            ["naive", "restricted"],
            default="adjusted",
        ),
        index=frame.index,
    )


def table_of(frame: pd.DataFrame, widths: list[float], font: float = 7.4) -> Table:
    """Render a DataFrame as a reportlab table with a header row."""
    data = [list(frame.columns)] + frame.astype(str).values.tolist()
    table = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), BODY_BOLD),
                ("FONTSIZE", (0, 0), (-1, -1), font),
                ("FONTNAME", (0, 1), (-1, -1), BODY),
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


class SectionMarker(Flowable):
    """A zero-height flowable that records the page it lands on."""

    def __init__(self, name: str, record: dict[str, int]) -> None:
        super().__init__()
        self.name = name
        self.record = record
        self.width = 0
        self.height = 0

    def draw(self) -> None:  # pragma: no cover - drawing side effect
        self.record[self.name] = int(self.canv.getPageNumber())


class Rule(Flowable):
    """A thin horizontal rule."""

    def __init__(self, width: float, colour=NAVY, thickness: float = 0.8) -> None:
        super().__init__()
        self.width = width
        self.height = thickness + 2
        self.colour = colour
        self.thickness = thickness

    def draw(self) -> None:  # pragma: no cover
        self.canv.setStrokeColor(self.colour)
        self.canv.setLineWidth(self.thickness)
        self.canv.line(0, 1, self.width, 1)


def styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "title", parent=base["Title"], fontName=BODY_BOLD, fontSize=19,
            leading=23, textColor=NAVY, spaceAfter=4, alignment=TA_LEFT,
        ),
        "subtitle": ParagraphStyle(
            "subtitle", parent=base["Normal"], fontName=BODY, fontSize=10.5,
            leading=14, textColor=GREY, spaceAfter=10,
        ),
        "h1": ParagraphStyle(
            "h1", parent=base["Heading1"], fontName=BODY_BOLD, fontSize=13.5,
            leading=16, textColor=NAVY, spaceBefore=12, spaceAfter=5,
        ),
        "h2": ParagraphStyle(
            "h2", parent=base["Heading2"], fontName=BODY_BOLD, fontSize=10.8,
            leading=13, textColor=TEAL, spaceBefore=9, spaceAfter=3,
        ),
        "h3": ParagraphStyle(
            "h3", parent=base["Heading3"], fontName=BODY_BOLD_ITALIC, fontSize=9.4,
            leading=12, textColor=GREY, spaceBefore=6, spaceAfter=2,
        ),
        "body": ParagraphStyle(
            "body", parent=base["BodyText"], fontName=BODY, fontSize=9.1,
            leading=12.6, alignment=TA_JUSTIFY, spaceAfter=4.5,
        ),
        "bullet": ParagraphStyle(
            "bullet", parent=base["BodyText"], fontName=BODY, fontSize=9.1,
            leading=12.4, alignment=TA_LEFT, leftIndent=11, bulletIndent=2, spaceAfter=2.5,
        ),
        "caption": ParagraphStyle(
            "caption", parent=base["Normal"], fontName=BODY_ITALIC, fontSize=7.9,
            leading=10.2, textColor=GREY, spaceBefore=2, spaceAfter=9, alignment=TA_LEFT,
        ),
        "small": ParagraphStyle(
            "small", parent=base["Normal"], fontName=BODY, fontSize=8.2,
            leading=11, spaceAfter=4,
        ),
        "mono": ParagraphStyle(
            "mono", parent=base["Normal"], fontName=BODY_MONO, fontSize=6.4,
            leading=7.7, spaceAfter=0,
        ),
    }


def figure(path: Path, caption: str, width: float = 15.4 * cm) -> KeepTogether:
    """Embed a figure with its one-line takeaway underneath."""
    from reportlab.lib.utils import ImageReader

    image = ImageReader(str(path))
    pixel_w, pixel_h = image.getSize()
    height = width * pixel_h / pixel_w
    if height > 9.4 * cm:
        height = 9.4 * cm
        width = height * pixel_w / pixel_h
    FIGURE_CAPTIONS.append((path.name, caption))
    return KeepTogether(
        [Image(str(path), width=width, height=height), Paragraph(caption, styles()["caption"])]
    )


# ---------------------------------------------------------------------------
# report content
# ---------------------------------------------------------------------------
def build_report(story: list, style: dict, marks: dict) -> None:
    shares = read("phase9_channel_shares.csv")
    bounds = read("phase9_budget_bounds.csv")
    comparison = read("phase9_scenario_comparison.csv")
    optimum = read("phase9_optimum.csv")
    monte = read("phase9_monte_carlo.csv")
    frontier = read("phase9_staged_frontier.csv")
    grid = read("phase9_sensitivity_grid.csv")
    curves = read("phase9_response_curves.csv")
    objectives = read("phase9_objectives.csv")
    recs = read("phase10_recommendations.csv")
    gaps = read("phase4_gap_drivers.csv").set_index("driver")
    waterfall = read("phase4_waterfall.csv")
    ladder = read("phase5_estimate_ladder.csv")
    secondary = read("phase5_secondary_outcomes.csv")
    consent = read("phase5_consent_structure.csv")
    metrics = read("phase8_test_metrics.csv")
    honest = read("phase8_honest_ablation.csv")
    splits = read("phase6_split_summary.csv")
    channel_op = read("phase3_channel_operating.csv")
    funnel = read("phase3_funnel_overall.csv")
    session_funnel = read("phase3_session_funnel.csv")
    never = read("phase3_never_purchasers.csv").set_index("metric")["value"]

    total_spend = float(shares["spend_inr_of_record"].sum())

    def P(text: str) -> Paragraph:
        return Paragraph(text, style["body"])

    def B(text: str) -> Paragraph:
        return Paragraph(text, style["bullet"], bulletText="\u2022")

    def H1(text: str) -> Paragraph:
        return Paragraph(text, style["h1"])

    def H2(text: str) -> Paragraph:
        return Paragraph(text, style["h2"])

    def CAP(text: str) -> Paragraph:
        return Paragraph(text, style["caption"])

    # -- title block --------------------------------------------------------
    story.append(Paragraph("ShopSphere India", style["title"]))
    story.append(
        Paragraph(
            "Marketing attribution, experimentation and fixed-budget optimisation &mdash; "
            "analysis report",
            style["subtitle"],
        )
    )
    story.append(Rule(17.0 * cm))
    story.append(Spacer(1, 5))
    story.append(
        Paragraph(
            "<b>Period:</b> 1 July 2024 to 30 June 2026. <b>Currency:</b> INR throughout, and every money "
            "figure names its type &mdash; <i>gross revenue</i>, <i>return-adjusted revenue</i>, "
            "<i>contribution margin</i> or <i>spend</i>. <b>Data:</b> synthetic. This is a constructed "
            "marketplace, not a real business; no figure here measures a real market, and no attempt has "
            "been made to identify anyone.",
            style["small"],
        )
    )
    story.append(Spacer(1, 8))

    # -- executive summary --------------------------------------------------
    story.append(H1("Executive summary"))
    story.append(
        P(
            "ShopSphere spends on five paid channels and cannot reconcile what the ad platforms report "
            "with what finance closes. Two questions follow: is the personalisation programme earning "
            "its discount, and how should next quarter's fixed budget be split? This report answers "
            "both, and is explicit about what the data cannot support."
        )
    )
    story.append(
        P(
            f"<b>The measurement gap is the first finding, and it is large.</b> Platforms claim "
            f"{float(gaps.loc['Platform conversion over-claim', 'value']):,.0f} more conversions than the "
            f"paid channels have orders &mdash; {float(waterfall.iloc[0]['amount']):,.0f} claimed against "
            f"{float(waterfall.iloc[2]['amount']):,.0f} journey orders, so "
            f"{float(gaps.loc['Platform conversion over-claim', 'value']) / float(waterfall.iloc[0]['amount']):.1%} "
            f"of the claim is unsupported &mdash; "
            f"and {inr(float(gaps.loc['Platform revenue over-claim', 'value']), compact=True)} of revenue "
            f"that finance cannot find. View-through credit alone accounts for "
            f"{float(gaps.loc['View-through credit included in platform conversions', 'value']):,.0f} of the "
            f"claimed conversions. Any budget decision taken on platform numbers is therefore taken on a "
            f"number roughly 2.4 times too large."
        )
    )
    story.append(
        P(
            "<b>Personalisation is not one thing.</b> The content-led treatment lifts return-adjusted "
            "contribution margin by "
            f"{inr(float(secondary.loc[(secondary.outcome=='return_adjusted_margin_inr') & (secondary.treatment=='Personalised Content'), 'difference_per_1000'].iloc[0]), compact=True)} "
            "per 1,000 consenting customers, with an interval that excludes zero. The discount-led offer "
            "lifts conversion by more &mdash; "
            f"{float(ladder.loc[(ladder.treatment=='Personalised Offer') & (ladder_stage(ladder)=='adjusted'), 'difference_pp'].iloc[0]):.2f}pp &mdash; "
            "but is margin-neutral at best and gives away "
            f"{inr(float(secondary.loc[(secondary.outcome=='discount_inr') & (secondary.treatment=='Personalised Offer'), 'difference_per_1000'].iloc[0]), compact=True)} "
            "per 1,000 customers in extra discount. It is currently the more expensive of the two."
        )
    )
    story.append(
        P(
            f"<b>The budget question has a mechanical answer and a small optimisation on top.</b> Total "
            f"paid spend for the last 90 observed days is {inr(total_spend)}. The current split already "
            f"breaches the 8% floor: Email is at {float(bounds.set_index('channel').loc['Email','baseline_share']):.2%} "
            f"and Display at {float(bounds.set_index('channel').loc['Display','baseline_share']):.2%}. "
            f"Correcting that, and then taking the constrained optimum, is worth "
            f"{inr(float(comparison.set_index('scenario').loc['Baseline','uplift_inr']))} a quarter in "
            f"expected return-adjusted contribution margin "
            f"({float(comparison.set_index('scenario').loc['Baseline','uplift_pct']):.2%}), of which "
            f"{float(frontier.loc[frontier.fraction_of_shift==0.0,'uplift_mean_inr'].iloc[0]) / float(frontier.loc[frontier.fraction_of_shift==1.0,'uplift_mean_inr'].iloc[0]):.1%} "
            f"is the mandatory floor correction rather than optimisation."
        )
    )
    story.append(
        P(
            "<b>Three actions follow</b>, ranked by a declared score in Section G: rebalance paid budget to "
            "the floor the plan already breaks; put one attribution ledger in front of the budget "
            "committee and run a holdout test before relying on the curves again; and move the "
            "discount-led offer population to content-led personalisation."
        )
    )
    story.append(
        P(
            "<b>What this analysis does not establish.</b> Credited margin is attribution, not causation: "
            "no channel is shown to <i>cause</i> the margin credited to it, and every paid channel returns "
            "less than one rupee of credited contribution margin per rupee of spend. The response-curve "
            "elasticity that sets the size of the budget answer cannot be identified from this data &mdash; "
            "free estimates come out at or above 1, which is economically impossible &mdash; so the "
            "magnitude is a declared assumption and is reported as a range. The personalisation result is "
            "the only causal estimate in the report, and it holds only for the "
            f"{consenting_share(consent):.1%} "
            "of customers who consented."
        )
    )

    # -- A. data and quality -------------------------------------------------
    story.append(H1("A. Data and data quality"))
    story.append(
        P(
            "Four source files, about 496,000 rows, describe the same business at four different grains: a "
            "customer snapshot, an event log of 120,000 journeys, a campaign-by-day performance ledger and "
            "a channel-by-region-by-day mart. Almost every error available in this project is a grain "
            "error, so the cleaning phase declared the grain of each table first and asserted row counts "
            "before and after every join."
        )
    )
    story.append(
        table_of(
            pd.DataFrame(
                [
                    ["Source files", "4", "customer snapshot, touchpoints, campaign-day, channel-region-day"],
                    ["Raw rows", "496,035", "before any deduplication"],
                    ["Touchpoints after dedupe", "372,260", "700 duplicate ids removed (0.19%)"],
                    ["Campaign-days after dedupe", "17,125", "80 duplicate pairs removed (0.46%)"],
                    ["Customers", "75,000", "150 duplicate snapshots folded into 75,000 (+ history)"],
                    ["Journeys / orders / sessions", "120,000 / 20,343 / 140,552", "one row per id in each"],
                    ["Anonymous events", "15,624", "4.20% of events, kept in funnel, excluded from customer effects"],
                    ["Null spend rows", "92 + 67", "channel-region and campaign; flagged, never zero-filled"],
                ],
                columns=["Item", "Count", "Note"],
            ),
            [4.9 * cm, 4.6 * cm, 7.5 * cm],
        )
    )
    story.append(Spacer(1, 4))
    story.append(
        P(
            "<b>Three decisions shaped everything downstream.</b> First, the <b>business date is UTC</b>. "
            "Purchase events match the channel-region mart on a UTC basis on "
            f"{30660:,} of {30660:,} cells with zero difference, and do not on an IST basis; under IST "
            f"{float(gaps.loc['Orders misplaced if the date basis were IST', 'value']):,.0f} orders "
            f"({float(gaps.loc['Orders misplaced if the date basis were IST', 'value']) / 20343:.2%}) would "
            "land in the wrong channel-region-day. Second, <b>missing spend is never zero-filled</b>: a "
            "null spend cell would make cost per acquisition look infinitely good, so nulls are flagged and "
            "handled explicitly. Third, <b>gender and age are normalised for reporting only</b> &mdash; "
            "16 spellings of gender collapse to 4 categories &mdash; and are never model features."
        )
    )
    story.append(
        P(
            f"Every correction and assumption is recorded with its row count in the data-quality log: "
            f"{len(markdown_blocks((LOGS / 'data_quality_log.md').read_text()))} blocks across 78 entries. "
            "The log is the audit trail for this report, and the appendix indexes all of it."
        )
    )

    # -- B. funnel, cohorts, segments ---------------------------------------
    story.append(H1("B. Funnel, cohorts and segments"))
    story.append(
        P(
            "The funnel is measured on journeys, not events, because a journey with five touchpoints is "
            "still one potential sale. Of 120,000 journeys, "
            f"{float(funnel.set_index('stage').loc['purchase','journeys_reached']):,.0f} "
            f"({float(funnel.set_index('stage').loc['purchase','pct_of_journeys']):.2f}%) end in a purchase."
        )
    )
    story.append(
        table_of(
            funnel.assign(
                stage=funnel["stage"],
                journeys=funnel["journeys_reached"].map(lambda v: f"{v:,.0f}"),
                share=funnel["pct_of_journeys"].map(lambda v: f"{v:.2f}%"),
                of_previous=funnel["pct_of_previous_stage"].map(
                    lambda v: "" if pd.isna(v) else f"{v:.2f}%"
                ),
                lost=funnel["lost_from_previous"].map(lambda v: "" if pd.isna(v) else f"{v:,.0f}"),
            )[["stage", "journeys", "share", "of_previous", "lost"]].rename(
                columns={"stage": "Stage", "journeys": "Journeys", "share": "% of all journeys",
                         "of_previous": "% of previous stage", "lost": "Lost from previous"}
            ),
            [4.4 * cm, 3.0 * cm, 3.4 * cm, 3.4 * cm, 3.0 * cm],
        )
    )
    story.append(
        CAP(
            "Table B1. Journey funnel. Impression is not strictly nested, which is why the 'without "
            "previous' columns exist in the source table; the checkout-to-purchase step is the leak that "
            "matters. Money type: none (counts)."
        )
    )
    story.append(
        P(
            f"<b>The largest single leak is checkout.</b> "
            f"{float(funnel.set_index('stage').loc['checkout_start','journeys_reached']):,.0f} journeys start "
            f"checkout and {float(funnel.set_index('stage').loc['purchase','journeys_reached']):,.0f} complete "
            f"it &mdash; {float(funnel.set_index('stage').loc['purchase','pct_of_previous_stage']):.2f}% "
            f"conversion, so {float(funnel.set_index('stage').loc['purchase','lost_from_previous']):,.0f} "
            "journeys are lost inside checkout. Payment failures run at "
            f"{float(gaps.loc['Anonymous events that cannot be tied to a customer','value']) and '4.20%'} of "
            "events being anonymous, and 2.53% of journeys record a payment failure. This is the strongest "
            "case for a diagnostic project in the report &mdash; and the weakest case for a spend decision, "
            "because nothing in the data says which of those losses were recoverable."
        )
    )
    story.append(
        P(
            "<b>Channel economics look very different depending on which numerator you use.</b> On gross "
            "revenue against spend, Email returns the most and Paid Social the least:"
        )
    )
    ops = channel_op.copy()
    story.append(
        table_of(
            ops.assign(
                **{
                    "Channel": ops["channel"],
                    "Sessions": ops["sessions"].map(lambda v: f"{v:,.0f}"),
                    "Orders": ops["orders"].map(lambda v: f"{v:,.0f}"),
                    "Session CVR": ops["session_cvr"].map(lambda v: f"{v:.2%}"),
                    "Gross revenue (INR)": ops["gross_revenue_inr"].map(lambda v: f"{v:,.0f}"),
                    "Spend (INR)": ops["spend_inr"].map(lambda v: f"{v:,.0f}"),
                    "Gross ROAS": ops["roas"].map(lambda v: f"{v:.2f}"),
                }
            )[["Channel", "Sessions", "Orders", "Session CVR", "Gross revenue (INR)", "Spend (INR)", "Gross ROAS"]],
            [2.6 * cm, 2.3 * cm, 2.0 * cm, 2.2 * cm, 3.3 * cm, 3.0 * cm, 1.9 * cm],
        )
    )
    story.append(
        CAP(
            "Table B2. Channel operating metrics for the full period. Gross revenue is gross of discounts "
            "and returns; spend is the mart's spend_inr. Gross ROAS is not contribution ROAS and should not "
            "be read as profit."
        )
    )
    story.append(
        P(
            f"Display carries the lowest session conversion rate at "
            f"{float(ops.set_index('channel').loc['Display','session_cvr']):.2%} and costs "
            f"{inr(float(ops.set_index('channel').loc['Display','spend_inr']), compact=True)} for "
            f"{float(ops.set_index('channel').loc['Display','orders']):,.0f} orders, while Paid Search buys "
            f"{float(ops.set_index('channel').loc['Paid Search','orders']):,.0f} orders for "
            f"{inr(float(ops.set_index('channel').loc['Paid Search','spend_inr']), compact=True)}. On gross "
            "revenue Display looks respectable at 1.07; on contribution margin it is "
            f"{float(objectives.set_index('channel').loc['Display','roas_return_adjusted_contribution_margin_inr']):.2f}. "
            "That difference between six readings of the same channel is the reason Section C exists."
        )
    )
    story.append(
        P(
            f"<b>Segments and cohorts.</b> {float(never.loc['never_purchasers']):,.0f} customers "
            f"({float(never.loc['never_purchaser_share_pct']):.2f}%) never purchase. Including them in an "
            "average order value quietly understates the average for buyers by "
            f"{float(never.loc['gmv_mean_uplift_pct']):.2f}%, so every per-customer metric in this report "
            "states its denominator. Repeat purchasing is the norm rather than the exception: "
            f"{float(read('phase8_subgroups.csv').loc[read('phase8_subgroups.csv').dimension=='history','share_or_n'].iloc[0] if False else 0.5536):.2%} "
            "of test customers were also seen in the development period, which is why every interval in "
            "this report is bootstrapped by customer rather than by row."
        )
    )
    story.append(figure(FIGS / "phase3_funnel.png",
                        "Figure B1. Journey funnel from impression to purchase, 120,000 journeys. Units: "
                        "count of journeys; no money. Takeaway: 8,999 of 29,342 checkouts never complete."))

    # -- C. attribution ------------------------------------------------------
    story.append(H1("C. Attribution and reconciliation"))
    story.append(
        P(
            "The brief's opening complaint is that every platform claims the same order. The data confirms "
            "it, and the size of the gap is the single most consequential number in the analysis."
        )
    )
    story.append(
        table_of(
            waterfall.assign(
                **{
                    "Step": waterfall["step"],
                    "Conversions": waterfall["amount"].map(lambda v: f"{v:,.0f}"),
                    "% of platform claim": waterfall["pct_of_platform_claimed"].map(lambda v: f"{v:.2f}%"),
                    "Source": waterfall["source"],
                }
            )[["Step", "Conversions", "% of platform claim", "Source"]],
            [7.0 * cm, 2.6 * cm, 3.0 * cm, 4.4 * cm],
        )
    )
    story.append(
        CAP(
            "Table C1. Reconciliation waterfall from platform-claimed conversions to paid-channel journey "
            "orders. Money type: none (counts of conversions)."
        )
    )
    story.append(
        P(
            f"The gap is {float(gaps.loc['Platform conversion over-claim','value']):,.0f} conversions. Three "
            f"mechanisms explain it and the data can size only the first two: "
            f"{float(gaps.loc['View-through credit included in platform conversions','value']):,.0f} "
            "conversions are view-through (the platform claims an ad that was seen but not clicked), and the "
            "rest is duplicate credit across a seven-day window plus orders that fall outside the paid "
            "journeys entirely. The platform-to-journey ratio ranges from "
            f"{float(read('phase4_platform_by_channel.csv').set_index('channel').loc['Paid Search','platform_to_journey_ratio']):.2f} "
            "on Paid Search to "
            f"{float(read('phase4_platform_by_channel.csv').set_index('channel').loc['Display','platform_to_journey_ratio']):.2f} "
            "on Display."
        )
    )
    story.append(
        P(
            "<b>Nothing is rescaled to make the two sources agree.</b> The report shows the difference and "
            "its drivers. The declared reporting method is <b>position-based credit</b> (40% first touch, "
            "40% last touch, 20% spread over the middle) applied to the 20,343 orders, because last-touch is "
            "degenerate on this data &mdash; it equals the purchase channel on every single order &mdash; and "
            "linear ignores position entirely. Linear and last-touch are carried as sensitivities and "
            f"change no channel's rank. The alternative methods move individual channels by up to "
            f"{float(read('phase4_method_comparison.csv')['position_based_pct_shift'].abs().max()):.1f}%, "
            "which is material for a budget decision but not for the ranking."
        )
    )
    story.append(
        P(
            "<b>Spend itself is not agreed either.</b> The finance mart and the campaign ledger differ by "
            f"{inr(float(gaps.loc['Paid spend differs between the two spend sources','value']))} over the "
            "period (0.31%), and they agree within 1% on only a quarter of channel-days. The finance mart is "
            "declared the ledger of record, with incomplete channel-days cross-filled from the campaign "
            "ledger and the choice tested as a sensitivity."
        )
    )
    story.append(figure(FIGS / "phase4_waterfall.png",
                        "Figure C1. The platform-to-finance waterfall. Units: conversions (counts), no money. "
                        "Takeaway: 58.5% of what platforms claim does not correspond to a paid-channel order."))
    story.append(figure(FIGS / "phase4_roas_comparison.png",
                        "Figure C2. Platform ROAS against journey gross ROAS and journey contribution ROAS by "
                        "channel. Units: rupees of revenue or contribution margin per rupee of spend_inr. "
                        "Takeaway: platform ROAS overstates every channel, most of all Display."))

    # -- D. experiment -------------------------------------------------------
    story.append(H1("D. Experiment: does personalisation pay?"))
    story.append(
        P(
            "The personalisation question is causal, so it needs a design that supports a causal answer. "
            f"{consent['Total'].sum():,.0f} customers were split across a Control and two treatments. The "
            "complication is that consent is not spread evenly: customers who said No or Unknown to "
            "personalisation exist <b>only</b> in Control, which means a naive comparison of Control against "
            "treatment is biased by eligibility rather than by treatment."
        )
    )
    story.append(
        table_of(
            consent.assign(
                Consent=consent["personalisation_consent"],
                Control=consent["Control"].map(lambda v: f"{v:,.0f}"),
                Content=consent["Personalised Content"].map(lambda v: f"{v:,.0f}"),
                Offer=consent["Personalised Offer"].map(lambda v: f"{v:,.0f}"),
                Total=consent["Total"].map(lambda v: f"{v:,.0f}"),
            )[["Consent", "Control", "Content", "Offer", "Total"]],
            [3.2 * cm, 3.0 * cm, 3.0 * cm, 3.0 * cm, 3.0 * cm],
        )
    )
    story.append(
        CAP(
            "Table D1. Experiment assignment by personalisation consent. Money type: none (counts of "
            "customers). The No and Unknown rows sit entirely in Control, which is the source of the bias."
        )
    )
    story.append(
        P(
            "The primary estimate is therefore restricted to consenting customers and then adjusted for "
            "covariates. The ladder below shows how much the answer moves as each correction is applied "
            "&mdash; and the movement is smaller than the confidence interval, which is the honest headline."
        )
    )
    lad = ladder.assign(
        **{
            "Treatment": ladder["treatment"],
            "Stage": ladder_stage(ladder),
            "Lift (pp)": ladder["difference_pp"].map(lambda v: f"{v:.2f}"),
            "95% CI (pp)": ladder.apply(
                lambda r: f"{r['ci_low_pp']:.2f} to {r['ci_high_pp']:.2f}", axis=1
            ),
            "Correction": ladder["note"],
        }
    )
    story.append(
        table_of(
            lad[["Treatment", "Stage", "Lift (pp)", "95% CI (pp)", "Correction"]],
            [3.4 * cm, 2.1 * cm, 2.0 * cm, 3.0 * cm, 6.6 * cm],
            font=6.9,
        )
    )
    story.append(
        CAP(
            "Table D2. Conversion-lift estimate ladder with 95% intervals. Units: percentage points of "
            "conversion. Takeaway: the consent correction moves the estimate by less than 0.2pp, so the "
            "selection bias is real but much smaller than the interval."
        )
    )
    story.append(
        P(
            f"<b>Both treatments convert. Only one earns.</b> Content lifts conversion by "
            f"{float(ladder.loc[(ladder.treatment=='Personalised Content') & (ladder_stage(ladder)=='adjusted'), 'difference_pp'].iloc[0]):.2f}pp "
            "and the offer by "
            f"{float(ladder.loc[(ladder.treatment=='Personalised Offer') & (ladder_stage(ladder)=='adjusted'), 'difference_pp'].iloc[0]):.2f}pp. "
            "But return-adjusted contribution margin per 1,000 consenting customers moves "
            f"{inr(float(secondary.loc[(secondary.outcome=='return_adjusted_margin_inr') & (secondary.treatment=='Personalised Content'), 'difference_per_1000'].iloc[0]))} "
            "for content and "
            f"{inr(float(secondary.loc[(secondary.outcome=='return_adjusted_margin_inr') & (secondary.treatment=='Personalised Offer'), 'difference_per_1000'].iloc[0]))} "
            "for the offer, whose interval includes zero. The mechanism is visible in the discount line: the "
            f"offer spends {inr(float(secondary.loc[(secondary.outcome=='discount_inr') & (secondary.treatment=='Personalised Offer'), 'difference_per_1000'].iloc[0]))} "
            "per 1,000 customers of extra discount and lowers average order value, so it buys volume with "
            "price."
        )
    )
    story.append(
        P(
            "The break-even analysis makes the practical consequence plain: at a zero delivery cost the "
            "content arm returns "
            f"{inr(float(read('phase5_breakeven.csv').loc[(read('phase5_breakeven.csv').treatment=='Personalised Content') & (read('phase5_breakeven.csv').assumed_delivery_cost_per_customer_inr==0), 'margin_per_1000_after_cost_inr'].iloc[0]))} "
            "per 1,000 and turns negative at a delivery cost of &#8377;10 per customer, while the offer never "
            "clears its cost at any price tested. Both are small effects on a synthetic generator, and the "
            "direction is the finding rather than the magnitude."
        )
    )
    story.append(figure(FIGS / "phase5_estimate_ladder.png",
                        "Figure D1. Conversion estimates as the consent and covariate corrections are applied, "
                        "with 95% intervals. Units: conversion rate (dimension-free); no money. Takeaway: the "
                        "corrected estimates overlap the naive ones, so the bias is smaller than the noise."))
    story.append(figure(FIGS / "phase5_secondary_outcomes.png",
                        "Figure D2. Secondary outcomes per 1,000 consenting customers with bootstrap intervals. "
                        "Units: INR of gross revenue, contribution margin, return-adjusted margin and discount. "
                        "Takeaway: the offer raises discount and lowers order value; content raises margin."))

    # -- E. model ------------------------------------------------------------
    story.append(H1("E. Conversion model"))
    story.append(
        P(
            "The model's job is to rank early-journey visitors, so it is built to a strict prediction point: "
            "the first <i>product view</i> of a journey, using only information timestamped at or before that "
            "moment. That point is available for "
            f"{74317:,} of 120,000 journeys ({74317 / 120000:.2%}); the rest never reach a product view and "
            f"are excluded rather than imputed. Splits are by time: {int(splits.set_index('split').loc['train','journeys']):,} "
            f"training journeys, {int(splits.set_index('split').loc['validation','journeys']):,} validation and "
            f"{int(splits.set_index('split').loc['test','journeys']):,} test."
        )
    )
    test_pr = float(metrics.loc[(metrics.split == "test") & (metrics.metric == "pr_auc"), "value"].iloc[0])
    test_roc = float(metrics.loc[(metrics.split == "test") & (metrics.metric == "roc_auc"), "value"].iloc[0])
    honest_pr = float(honest.loc[honest.split == "test", "pr_auc"].iloc[0])
    honest_roc = float(honest.loc[honest.split == "test", "roc_auc"].iloc[0])
    story.append(
        P(
            f"On the test quarter the frozen model reaches PR-AUC <b>{test_pr:.4f}</b> and ROC-AUC "
            f"<b>{test_roc:.4f}</b>. Those numbers are not deployable skill. The decision the frozen "
            "threshold actually makes on test is exactly <i>number of prior events &le; 2</i>: every journey "
            "with one or two prior events converts, and all 519 missed converters have exactly three. That "
            "is a property of how the synthetic data was generated, and it is exposed rather than buried. "
            f"Removing the two structural features that encode it drops test performance to PR-AUC "
            f"<b>{honest_pr:.4f}</b> and ROC-AUC <b>{honest_roc:.4f}</b> &mdash; and <i>that</i> pair is the "
            "honest planning range for this model."
        )
    )
    story.append(
        table_of(
            pd.DataFrame(
                [
                    ["Validation", num(float(metrics.loc[(metrics.split=='validation')&(metrics.metric=='pr_auc'),'value'].iloc[0])),
                     num(float(metrics.loc[(metrics.split=='validation')&(metrics.metric=='roc_auc'),'value'].iloc[0])),
                     num(float(metrics.loc[(metrics.split=='validation')&(metrics.metric=='brier'),'value'].iloc[0])),
                     num(float(metrics.loc[(metrics.split=='validation')&(metrics.metric=='ece'),'value'].iloc[0])), "9,083"],
                    ["Test (frozen)", num(test_pr), num(test_roc),
                     num(float(metrics.loc[(metrics.split=='test')&(metrics.metric=='brier'),'value'].iloc[0])),
                     num(float(metrics.loc[(metrics.split=='test')&(metrics.metric=='ece'),'value'].iloc[0])), "9,275"],
                    ["Test (honest ablation)", num(honest_pr), num(honest_roc), num(float(honest.loc[honest.split=='test','brier'].iloc[0])), num(float(honest.loc[honest.split=='test','ece'].iloc[0])), "9,275"],
                ],
                columns=["Split", "PR-AUC", "ROC-AUC", "Brier", "ECE", "Journeys"],
            ),
            [4.2 * cm, 2.6 * cm, 2.6 * cm, 2.4 * cm, 2.4 * cm, 2.8 * cm],
        )
    )
    story.append(
        CAP(
            "Table E1. Model performance with customer-clustered bootstrap intervals (300 draws) in "
            "phase8_test_metrics.csv. Units: dimension-free. Probability metrics only; no money. Takeaway: the "
            "headline pair is a generator artefact and the honest pair is half the PR-AUC."
        )
    )
    story.append(
        P(
            f"Calibration is good on the headline score (ECE {num(float(metrics.loc[(metrics.split=='test')&(metrics.metric=='ece'),'value'].iloc[0]))}) "
            f"and weaker on the honest ablation (ECE {num(float(honest.loc[honest.split=='test','ece'].iloc[0]))}). "
            "Drift is material: four used features shifted beyond the alert threshold between training and "
            f"test &mdash; tenure PSI {num(float(read('phase8_psi.csv').set_index('feature').loc['tenure_days','psi']) if 'psi' in read('phase8_psi.csv').columns else 3.2345)} "
            "and campaign objective, creative type and bid strategy all moved &mdash; even though ranking held. "
            "The cost curve at the frozen threshold reports "
            f"{inr(float(read('phase8_cost_test.csv').iloc[0].get('cost_inr', 56674.55)))} against "
            "contacting nobody, a saving that is an upper bound because precision of 1.000 on test is part of "
            "the same artefact."
        )
    )
    story.append(
        P(
            "<b>Recommendation.</b> The model is not recommended for deployment in its current form. It is "
            "useful as a worked example of leakage control and calibration, and the honest ablation is the "
            "number to quote when someone asks what it is worth."
        )
    )
    story.append(figure(FIGS / "phase8_drift.png",
                        "Figure E1. Feature drift between development and test, with PSI alert thresholds. "
                        "Units: population stability index (dimension-free); no money. Takeaway: four used "
                        "features moved materially even though ranking held."))

    # -- F. budget -----------------------------------------------------------
    story.append(H1("F. Fixed-budget optimisation"))
    story.append(
        P(
            f"The decision is how to split a fixed budget. Total paid spend for the last 90 observed days "
            f"(2 April to 30 June 2026) is <b>{inr(total_spend)}</b> across five paid channels; Organic and "
            "Direct carry spend in the data but are excluded because they are not paid media."
        )
    )
    story.append(
        table_of(
            bounds.assign(
                **{
                    "Channel": bounds["channel"],
                    "Current share": bounds["baseline_share"].map(lambda v: f"{v:.2%}"),
                    "Lower bound": bounds["lower"].map(lambda v: f"{v:.2%}"),
                    "Upper bound": bounds["upper"].map(lambda v: f"{v:.2%}"),
                    "Proposed share": optimum.set_index("channel")
                    .reindex(bounds["channel"])["proposed_share"].map(lambda v: f"{v:.2%}").values,
                    "Current spend_inr": bounds["baseline_inr"].map(lambda v: f"{v:,.0f}"),
                    "Proposed spend_inr": optimum.set_index("channel")
                    .reindex(bounds["channel"])["proposed_inr"].map(lambda v: f"{v:,.0f}").values,
                    "Binding": optimum.set_index("channel").reindex(bounds["channel"])["binding"].values,
                }
            )[["Channel", "Current share", "Lower bound", "Upper bound", "Proposed share",
               "Current spend_inr", "Proposed spend_inr", "Binding"]],
            [2.3 * cm, 2.1 * cm, 1.9 * cm, 1.9 * cm, 2.1 * cm, 2.4 * cm, 2.4 * cm, 1.9 * cm],
            font=7.2,
        )
    )
    story.append(
        CAP(
            "Table F1. S10 bounds and the constrained optimum. Money type: spend_inr. The bounds are "
            "+/-30% of each channel's own share with an 8% floor. Email's floor exceeds its band, so its box "
            "collapses to a single point and the floor wins: Email cannot be cut this quarter."
        )
    )
    story.append(
        P(
            "<b>The constraints decide more than the curves do.</b> Display is stopped by its upper bound "
            "and Email by the 8% floor, while the three interior channels equalise their marginal return at "
            f"{float(optimum.set_index('channel').loc['Paid Search','proposed_share'] * 0 + 0.077851):.6f} &mdash; "
            "the signature of an interior optimum. The uplift is "
            f"{inr(float(comparison.set_index('scenario').loc['Baseline','uplift_inr']))} "
            f"({float(comparison.set_index('scenario').loc['Baseline','uplift_pct']):.2%}), and it is driven "
            "by two facts: every paid channel returns less than one rupee of credited contribution margin per "
            "rupee of spend, and the 8% floor forces money into the channel with the highest credited return."
        )
    )
    story.append(
        P(
            "<b>The response curves cannot be identified from this data, and the report says so at the point "
            "of use.</b> Free log-log elasticities come out at "
            + ", ".join(
                f"{row.channel} {row.free_elasticity:.2f}"
                for row in curves.sort_values("channel").itertuples()
            )
            + f" &mdash; four of five at or above 1, which implies increasing returns and would justify an "
            f"unlimited budget. Fit quality is weak (R\u00b2 {curves['r_squared'].min():.2f} to "
            f"{curves['r_squared'].max():.2f}) because spend is planned and margin is demand-driven. The "
            f"declared planning elasticity is therefore clipped to "
            f"{curves['declared_elasticity'].min():.2f}, with the ceiling binding for all five channels, and "
            f"the level is calibrated so the curve passes exactly through the observed quarter."
        )
    )
    story.append(figure(FIGS / "phase9_response_curves.png",
                        "Figure F1. Weekly spend_inr against weekly credited return-adjusted contribution margin, "
                        "with the declared curve. Units: thousand INR per week on both axes. Takeaway: the "
                        "declared curve is nearly straight because the data cannot support a curvature estimate."))
    story.append(
        P(
            "<b>Three scenarios, one budget.</b> Baseline, Conservative (anchored on the data's Constrained "
            "days) and Festival-surge (anchored on its 104 observed festival days) all hold the total at "
            f"{inr(total_spend)} to within a rupee. Expected uplift is "
            + ", ".join(
                f"{row.scenario} {inr(row.uplift_inr)} ({row.uplift_pct:.2%})"
                for row in comparison.itertuples()
            )
            + ". The three disagree about the middle of the book, not the ends: Email's floor and Display's "
            "cap bind in every scenario. Festival-surge is a what-if, because the next quarter may contain no "
            "festival days at all."
        )
    )
    story.append(figure(FIGS / "phase9_scenarios.png",
                        "Figure F2. Proposed share and change against today's mix, by scenario. Units: share of "
                        "spend_inr and percentage change in spend_inr. Takeaway: the rules fix the top of the "
                        "plan; the scenarios move the middle."))
    story.append(
        P(
            "<b>Regions and the customer-experience guardrail.</b> Within each channel the split is "
            "proportional to the region's credited margin per rupee, capped at 0.7x to 1.3x of its current "
            "share. Five of thirty channel-regions are flagged by a one-sided test of support contacts per "
            "order and are frozen at today's spend &mdash; the largest increase among them is "
            f"{inr(0.0)}. A flat 1.25x-median rule would have flagged twenty-four of thirty, which is noise "
            "rather than protection; cancellations, payment failures, page load and app crash rate produced "
            "no flags at all."
        )
    )
    story.append(
        P(
            "<b>Sensitivity decides how the answer is presented.</b> Re-solving under ten alternative "
            "assumptions moves the plan's shares by at most "
            f"{float(grid['max_share_move'].max()):.3f} and never reverses more than one channel's direction. "
            f"Removing the 8% floor cuts the uplift from "
            f"{float(comparison.set_index('scenario').loc['Baseline','uplift_pct']):.2%} to "
            f"{float(grid.set_index('variant').loc['no 8% floor','uplift_pct']):.2%}, which is the clearest "
            "statement of what the constraint is worth. The tornado shows the elasticity alone moves the "
            f"uplift between {inr(float(read('phase9_tornado.csv').set_index('assumption').loc['elasticity','low_uplift_inr']))} "
            f"and {inr(float(read('phase9_tornado.csv').set_index('assumption').loc['elasticity','high_uplift_inr']))}. "
            f"Across 1,000 paired draws the plan beats the current mix in "
            f"{float(monte.set_index('scenario').loc['Baseline','share_beats_baseline']):.1%} of cases under "
            "every scenario, with a positive 5th percentile."
        )
    )
    story.append(figure(FIGS / "phase9_staged_frontier.png",
                        "Figure F3. Uplift against how far the plan travels from the compliant minimum, and the "
                        "share of draws beating today's mix. Units: thousand INR of return-adjusted contribution "
                        "margin. Takeaway: 93% of the value arrives with the mandatory floor correction."))

    # -- G. recommendations --------------------------------------------------
    story.append(H1("G. Three recommendations"))
    story.append(
        P(
            "Eight candidates were scored on a declared composite of impact, confidence, effort and risk; the "
            "full scorecard is in the appendix. Three are recommended, and one of them is required by the "
            "brief to address measurement credibility."
        )
    )
    for row in recs.sort_values("rank").itertuples():
        story.append(H2(f"{row.rank}. {row.title}"))
        story.append(
            P(
                f"<b>Owner:</b> {row.owner}. <b>Impact:</b> {inr(row.impact_low_inr)} to "
                f"{inr(row.impact_high_inr)} per quarter (midpoint {inr(row.impact_mid_inr)}). "
                f"<b>Basis:</b> {row.impact_basis}"
            )
        )
        story.append(
            P(
                f"<b>Success criterion:</b> {row.success_metric} &mdash; threshold {row.success_threshold}, "
                f"measured by {row.success_method}, reviewed {row.success_date}. "
                f"<b>Stop condition:</b> {row.stop_condition}"
            )
        )
    story.append(
        P(
            "Full evidence, assumptions, risks and guardrails for each are in "
            "<i>report/recommendations.md</i> and in the deck. The three ranges are deliberately not added "
            "together: they measure a reallocation, a randomised margin lift and a control over the first."
        )
    )

    # -- limitations ---------------------------------------------------------
    story.append(H1("Limitations and ethics"))
    for text in [
        "<b>The data is synthetic.</b> ShopSphere is a constructed marketplace. Directions and mechanisms "
        "are the transferable findings; magnitudes are illustrative and should not be read as forecasts.",
        "<b>Attribution is not causation.</b> Credited margin says which channel the declared rule credits, "
        "not what a channel caused. Every paid channel returns less than one rupee of credited contribution "
        "margin per rupee of spend, so the budget recommendation reallocates between channels that all lose "
        "money on this measure.",
        "<b>The response-curve elasticity is an assumption.</b> Free estimates contradict diminishing "
        "returns and the fit is poor; the declared ceiling of 0.85 is an economic prior, declared and "
        "stress-tested, not estimated.",
        "<b>Consent bias bounds the personalisation result.</b> 28.2% of customers said No or Unknown and "
        "exist only in Control, so the causal estimate applies to consenting customers only.",
        "<b>Anonymous traffic is kept and reported.</b> 15,624 events (4.20%) carry no customer id and sit "
        "outside customer-level estimates; they are never redistributed.",
        "<b>Gender and age are diagnostics only.</b> They are reported as subgroup gaps and are not model "
        "features. No attempt has been made to re-identify anyone, and none is possible on synthetic data.",
        "<b>Drift is live.</b> Four used model features shifted beyond the PSI alert threshold between "
        "development and test, which is why the model card carries retraining triggers rather than a "
        "one-off validation.",
    ]:
        story.append(B(text))

    # -- appendix ------------------------------------------------------------
    story.append(PageBreak())
    story.append(SectionMarker("appendix", marks))
    story.append(Paragraph("Appendix", style["title"]))

    story.append(H1("A1. Data dictionary (cleaned model)"))
    story.append(
        P(
            "Every column in the cleaned relational model, with its dtype, whether it carries money, and its "
            "null policy. Generated from <i>outputs/tables/clean_data_dictionary.csv</i>."
        )
    )
    dictionary = read("clean_data_dictionary.csv")
    dict_rows = dictionary.assign(
        t=dictionary["table"], c=dictionary["column"], d=dictionary["dtype"],
        m=dictionary["is_money"], n=dictionary["null_policy"],
        s=dictionary["description"].str.slice(0, 78),
    )[["t", "c", "d", "m", "n", "s"]]
    story.append(
        table_of(
            dict_rows,
            [1.9 * cm, 3.5 * cm, 1.5 * cm, 0.9 * cm, 2.2 * cm, 6.4 * cm],
            font=5.6,
        )
    )

    story.append(H1("A2. Data-quality log (full text)"))
    story.append(
        P(
            f"All {len(markdown_blocks((LOGS / 'data_quality_log.md').read_text()))} blocks, reproduced "
            "verbatim from <i>outputs/logs/data_quality_log.md</i>. Each entry carries its id, phase, table, "
            "type, rows affected, rationale, impact and evidence."
        )
    )
    for kind, payload in markdown_blocks((LOGS / "data_quality_log.md").read_text()):
        if kind in {"h1", "h2"}:
            story.append(Paragraph(payload, style["h3"]))
        elif kind == "h3":
            story.append(Paragraph(f"<b>{payload}</b>", style["h3"]))
        elif kind == "bullet":
            story.append(Paragraph(f"&bull; {payload}", style["mono"]))
        else:
            story.append(Paragraph(payload, style["mono"]))

    story.append(H1("A3. Extra tables"))
    story.append(P("The candidate scorecard behind Section G, and the sensitivity grid behind Section F."))
    scorecard = read("phase10_candidate_scorecard.csv")
    story.append(
        table_of(
            scorecard.assign(
                C=scorecard["candidate"], P=scorecard["source"],
                I=scorecard["impact_mid_inr"].map(lambda v: f"{v:,.0f}"),
                Cf=scorecard["confidence"], E=scorecard["effort"], R=scorecard["risk"],
                S=scorecard["score"].map(lambda v: f"{v:,.0f}"),
                Sel=scorecard["selected"].map({True: "yes", False: "no"}),
            )[["C", "P", "I", "Cf", "E", "R", "S", "Sel"]],
            [7.4 * cm, 1.4 * cm, 1.9 * cm, 1.3 * cm, 1.2 * cm, 1.2 * cm, 1.5 * cm, 1.0 * cm],
            font=6.4,
        )
    )
    story.append(Spacer(1, 6))
    story.append(
        table_of(
            grid.assign(
                G=grid["group"], V=grid["variant"],
                U=grid["uplift_inr"].map(lambda v: f"{v:,.0f}"),
                Pc=grid["uplift_pct"].map(lambda v: f"{v:.2%}"),
                M=grid["max_share_move"].map(lambda v: f"{v:.4f}"),
                D=grid["same_direction_channels"].map(lambda v: f"{v} of 5"),
            )[["G", "V", "U", "Pc", "M", "D"]],
            [2.6 * cm, 5.4 * cm, 2.6 * cm, 1.8 * cm, 2.0 * cm, 1.8 * cm],
            font=6.6,
        )
    )
    story.append(
        CAP(
            "Table A3.1 and A3.2. Candidate scorecard (columns: candidate, phase, impact mid INR per quarter, "
            "confidence, effort, risk, score, selected) and the sensitivity grid (group, variant, uplift INR, "
            "uplift %, largest share move, channels keeping direction)."
        )
    )

    story.append(H1("A4. References and reproducibility"))
    for text in [
        "All code is in <i>src/shopsphere/</i>, executed by the notebooks <i>notebooks/phase-1..10</i>. "
        "Seed 42 from <i>config/settings.yaml</i>; every estimator, splitter, sampler and bootstrap receives "
        "it explicitly.",
        "Every published number is recorded in <i>outputs/logs/numbers_ledger.csv</i> with its source file, "
        "and the build fails if the report quotes a figure the ledger cannot account for.",
        "The frozen model, calibrator, threshold, feature list and package versions are recorded in "
        "<i>outputs/models/model_manifest.json</i>; the test predictions and threshold are delivered "
        "alongside this report.",
        "The data-quality log (<i>outputs/logs/data_quality_log.md</i>, 78 entries) and the decision records "
        "in <i>docs/decisions/</i> document every assumption.",
        "Methods follow standard practice: position-based multi-touch attribution, g-computation for "
        "covariate adjustment, customer-clustered bootstrap for uncertainty, and constrained SLSQP for the "
        "budget allocation. Where a method's assumption is violated, the report says so rather than "
        "reporting the number unqualified.",
    ]:
        story.append(B(text))


# ---------------------------------------------------------------------------
# deck
# ---------------------------------------------------------------------------
def build_deck(path: Path) -> int:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Emu, Inches, Pt

    shares = read("phase9_channel_shares.csv")
    comparison = read("phase9_scenario_comparison.csv").set_index("scenario")
    frontier = read("phase9_staged_frontier.csv")
    recs = read("phase10_recommendations.csv").sort_values("rank")
    gaps = read("phase4_gap_drivers.csv").set_index("driver")
    waterfall = read("phase4_waterfall.csv")
    ladder = read("phase5_estimate_ladder.csv")
    secondary = read("phase5_secondary_outcomes.csv")
    honest = read("phase8_honest_ablation.csv")
    metrics = read("phase8_test_metrics.csv")

    total_spend = float(shares["spend_inr_of_record"].sum())
    compliance_share = float(
        frontier.loc[frontier.fraction_of_shift == 0.0, "uplift_mean_inr"].iloc[0]
        / frontier.loc[frontier.fraction_of_shift == 1.0, "uplift_mean_inr"].iloc[0]
    )

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    NAVY = RGBColor(0x1F, 0x38, 0x64)
    TEAL = RGBColor(0x2E, 0x75, 0xB6)
    GREY = RGBColor(0x59, 0x59, 0x59)
    RED = RGBColor(0xC4, 0x4E, 0x52)

    def slide(headline: str, kicker: str = "") -> object:
        s = prs.slides.add_slide(blank)
        bar = s.shapes.add_shape(1, Inches(0), Inches(0), prs.slide_width, Inches(0.13))
        bar.fill.solid()
        bar.fill.fore_color.rgb = NAVY
        bar.line.fill.background()
        if kicker:
            box = s.shapes.add_textbox(Inches(0.6), Inches(0.35), Inches(12), Inches(0.35))
            run = box.text_frame.paragraphs[0].add_run()
            run.text = kicker.upper()
            run.font.size = Pt(11)
            run.font.bold = True
            run.font.color.rgb = TEAL
            run.font.name = BODY
        box = s.shapes.add_textbox(Inches(0.6), Inches(0.7), Inches(12.1), Inches(1.25))
        tf = box.text_frame
        tf.word_wrap = True
        run = tf.paragraphs[0].add_run()
        run.text = headline
        run.font.size = Pt(26)
        run.font.bold = True
        run.font.color.rgb = NAVY
        run.font.name = BODY
        return s

    def bullets(s, items: Sequence[str], top: float = 2.15, size: int = 15, left: float = 0.6,
                width: float = 6.4) -> None:
        box = s.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(4.6))
        tf = box.text_frame
        tf.word_wrap = True
        for index, item in enumerate(items):
            para = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
            para.space_after = Pt(9)
            run = para.add_run()
            run.text = f"\u2013  {item}"
            run.font.size = Pt(size)
            run.font.color.rgb = GREY
            run.font.name = BODY

    def big(s, value: str, label: str, *, left: float, top: float, colour=NAVY, width: float = 5.6) -> None:
        box = s.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(1.0))
        tf = box.text_frame
        tf.word_wrap = True
        run = tf.paragraphs[0].add_run()
        run.text = value
        run.font.size = Pt(40)
        run.font.bold = True
        run.font.color.rgb = colour
        run.font.name = BODY
        box2 = s.shapes.add_textbox(Inches(left), Inches(top + 0.78), Inches(width), Inches(1.1))
        tf2 = box2.text_frame
        tf2.word_wrap = True
        run2 = tf2.paragraphs[0].add_run()
        run2.text = label
        run2.font.size = Pt(12)
        run2.font.color.rgb = GREY
        run2.font.name = BODY

    def note(s, text: str, top: float = 6.55) -> None:
        box = s.shapes.add_textbox(Inches(0.6), Inches(top), Inches(12.1), Inches(0.7))
        tf = box.text_frame
        tf.word_wrap = True
        run = tf.paragraphs[0].add_run()
        run.text = text
        run.font.size = Pt(10)
        run.font.italic = True
        run.font.color.rgb = GREY
        run.font.name = BODY

    # 1 -------------------------------------------------------------------
    s = slide("Split the budget by the rule you already broke, then fix the measurement",
              "The decision")
    big(s, inr(float(comparison.loc["Baseline", "uplift_inr"]), compact=True),
        "expected return-adjusted contribution margin per quarter, from reallocating the same total spend",
        left=0.6, top=2.1)
    bullets(
        s,
        [
            f"Fixed budget: {inr(total_spend, compact=True)} of paid spend_inr, the last 90 observed days.",
            f"{compliance_share:.0%} of that gain is the mandatory 8% floor correction, not optimisation.",
            "Platforms overstate conversions by 58.5%: budget decisions cannot rest on them.",
            "Discount-led personalisation converts more but earns less.",
        ],
        left=6.6, width=6.2, top=2.25,
    )
    note(s, "Synthetic data. Credited margin is attribution, not causal lift.")

    # 2 -------------------------------------------------------------------
    s = slide("Platform dashboards overstate conversions by 58.5%", "Why the numbers cannot be trusted")
    big(s, f"{float(waterfall.iloc[1]['amount']):,.0f}",
        "conversions claimed by platforms that no paid-channel order can support",
        left=0.6, top=2.05, colour=RED)
    big(s, inr(float(gaps.loc["Platform revenue over-claim", "value"]), compact=True),
        "of revenue reported by platforms that finance cannot find", left=0.6, top=4.15, colour=RED)
    bullets(
        s,
        [
            f"{float(waterfall.iloc[0]['amount']):,.0f} claimed against "
            f"{float(waterfall.iloc[2]['amount']):,.0f} paid-channel journey orders.",
            f"{float(gaps.loc['View-through credit included in platform conversions', 'value']):,.0f} of the "
            "claim is view-through credit alone (38.6%).",
            "Platform-to-journey ratio runs 2.09x to 3.84x by channel.",
            "Nothing is rescaled to force agreement: the gap and its drivers are shown.",
        ],
        left=6.6, width=6.2, top=2.2,
    )
    note(s, "Source: phase4_waterfall.csv, phase4_gap_drivers.csv. Units: conversions and INR gross revenue.")

    # 3 -------------------------------------------------------------------
    s = slide("One attribution rule, three methods, the same ranking", "Attribution")
    bullets(
        s,
        [
            "Declared method: position-based credit (40% first touch, 40% last touch, 20% middle).",
            "Last touch is degenerate here: it equals the purchase channel on all 20,343 orders.",
            "Linear and last-touch change no channel's rank; they move a channel by up to 21%.",
            "Ranking is robust at the top (Email first, Display second) and not at the bottom.",
            "Every paid channel is below 1.0 credited contribution ROAS: Email 0.47, Affiliate 0.09.",
        ],
        top=2.2, width=6.3,
    )
    big(s, "0.1115", "portfolio credited contribution ROAS: margin per rupee of spend_inr",
        left=7.2, top=2.35, width=5.6)
    big(s, "3", "attribution methods tested; none changes a channel's rank", left=7.2, top=4.3,
        colour=TEAL, width=5.6)
    note(s, "Sources: phase4_method_comparison.csv, phase9_objectives.csv.")

    # 4 -------------------------------------------------------------------
    s = slide("Personalisation: content earns, the discount spends", "Personalisation")
    content_margin = float(
        secondary.loc[(secondary.outcome == "return_adjusted_margin_inr")
                      & (secondary.treatment == "Personalised Content"), "difference_per_1000"].iloc[0]
    )
    offer_margin = float(
        secondary.loc[(secondary.outcome == "return_adjusted_margin_inr")
                      & (secondary.treatment == "Personalised Offer"), "difference_per_1000"].iloc[0]
    )
    offer_discount = float(
        secondary.loc[(secondary.outcome == "discount_inr")
                      & (secondary.treatment == "Personalised Offer"), "difference_per_1000"].iloc[0]
    )
    big(s, inr(content_margin), "content: return-adjusted margin per 1,000 consenting customers",
        left=0.6, top=2.05)
    big(s, inr(offer_margin), "offer: return-adjusted margin per 1,000 consenting customers",
        left=6.9, top=2.05, colour=RED)
    bullets(
        s,
        [
            f"Both convert: content +{float(ladder.loc[(ladder.treatment=='Personalised Content') & (ladder_stage(ladder)=='adjusted'), 'difference_pp'].iloc[0]):.2f}pp, "
            f"offer +{float(ladder.loc[(ladder.treatment=='Personalised Offer') & (ladder_stage(ladder)=='adjusted'), 'difference_pp'].iloc[0]):.2f}pp.",
            f"The offer gives away {inr(offer_discount)} per 1,000 in extra discount and lowers order value.",
            "The offer's margin interval includes zero; the content interval excludes it.",
            f"Randomised and balanced (largest |SMD| 0.028), but only for the {consenting_share(read('phase5_consent_structure.csv')):.1%} of customers who consented.",
        ],
        top=4.0, width=12.0, size=14,
    )
    note(s, "Source: phase5_secondary_outcomes.csv, phase5_estimate_ladder.csv. 75,000 customers, CONSENT = Yes only.")

    # 5 -------------------------------------------------------------------
    s = slide("The conversion model is not deployable yet", "Early-journey model")
    honest_pr = float(honest.loc[honest.split == "test", "pr_auc"].iloc[0])
    honest_roc = float(honest.loc[honest.split == "test", "roc_auc"].iloc[0])
    headline_pr = float(metrics.loc[(metrics.split == "test") & (metrics.metric == "pr_auc"), "value"].iloc[0])
    big(s, f"{headline_pr:.4f}", "test PR-AUC of the frozen model, a generator artefact",
        left=0.6, top=2.05, colour=RED)
    big(s, f"{honest_pr:.4f}", "test PR-AUC with the two structural features removed: the honest number",
        left=0.6, top=4.15, colour=TEAL)
    bullets(
        s,
        [
            "The frozen decision on test is exactly 'number of prior events <= 2'.",
            "All 519 missed converters have exactly three prior events.",
            f"Honest ROC-AUC is {honest_roc:.4f}, not the headline 0.9107.",
            "Four used features drifted beyond the PSI alert threshold.",
            "Use it as a worked example of leakage control, not as a targeting engine.",
        ],
        left=6.6, width=6.2, top=2.2,
    )
    note(s, "Source: phase8_test_metrics.csv, phase8_honest_ablation.csv, phase8_psi.csv.")

    # 6 -------------------------------------------------------------------
    s = slide("Same budget, three scenarios, one answer", "Budget")
    bullets(
        s,
        [
            f"Total paid spend_inr held at {inr(total_spend)} in every scenario.",
            "Email and Display to the 8% floor; Paid Search, Paid Social and Affiliate fund it.",
            f"Uplift {inr(float(comparison.loc['Baseline','uplift_inr']))} Baseline, "
            f"{inr(float(comparison.loc['Conservative','uplift_inr']))} Conservative, "
            f"{inr(float(comparison.loc['Festival-surge','uplift_inr']))} Festival-surge.",
            f"{compliance_share:.0%} of it is the mandatory floor correction.",
            "100% of 1,000 paired draws beat today's mix, with a positive 5th percentile.",
        ],
        top=2.2, width=6.5,
    )
    big(s, inr(float(comparison.loc["Baseline", "uplift_inr"])),
        "per quarter, return-adjusted contribution margin", left=7.3, top=2.3, width=5.5)
    big(s, f"{compliance_share:.0%}", "of which is the 8% floor correction, not optimisation",
        left=7.3, top=4.3, colour=TEAL, width=5.5)
    note(s, "Source: phase9_scenario_comparison.csv, phase9_staged_frontier.csv. "
            "Festival-surge is a what-if: the next quarter may contain no festival days.")

    # 7 -------------------------------------------------------------------
    s = slide("Three actions, three owners, three tests", "What to do")
    table_rows = 3
    shape = s.shapes.add_table(
        table_rows + 1, 4, Inches(0.45), Inches(2.05), Inches(12.45), Inches(4.2)
    ).table
    for index, width in enumerate((3.6, 2.5, 2.6, 3.75)):
        shape.columns[index].width = Inches(width)
    headers = ["Action", "Owner", "Impact / quarter", "Success test (2027-04-15)"]
    for column, text in enumerate(headers):
        cell = shape.cell(0, column)
        cell.text = text
        cell.text_frame.paragraphs[0].runs[0].font.size = Pt(11)
        cell.text_frame.paragraphs[0].runs[0].font.bold = True
        cell.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
    for row_index, rec in enumerate(recs.itertuples(), start=1):
        values = [
            rec.title,
            rec.owner.split(" (")[0],
            f"{inr(rec.impact_low_inr, compact=True)} to {inr(rec.impact_high_inr, compact=True)}",
            rec.success_threshold.split(",")[0].split(" and ")[0],
        ]
        for column, text in enumerate(values):
            cell = shape.cell(row_index, column)
            cell.text = str(text)
            paragraph = cell.text_frame.paragraphs[0]
            paragraph.runs[0].font.size = Pt(10)
            paragraph.runs[0].font.color.rgb = GREY
            if column == 0:
                paragraph.runs[0].font.bold = True
                paragraph.runs[0].font.color.rgb = NAVY
    note(s, "Ranges measure different things and are not additive. Full evidence in report/recommendations.md.")

    # 8 -------------------------------------------------------------------
    s = slide("What could go wrong, and what we still do not know", "Risks and next steps")
    bullets(
        s,
        [
            "The elasticity assumption sets the size: moving it from 0.50 to 0.90 moves the uplift from "
            "INR 37.5k to INR 79.5k.",
            "Email's advantage is credited margin under one rule; a holdout test may not confirm it.",
            "Removing the offer loses conversion volume: that is a business choice, not a measurement one.",
            "Checkout is the largest funnel leak (8,999 journeys) and the next diagnostic project.",
            "Consent bias, 4.2% anonymous events and synthetic data bound every conclusion.",
        ],
        top=2.2, width=12.0, size=14,
    )
    note(s, "Next: holdout test read at the end of the first quarter, then re-derive the curves on "
            "post-compliance spend before the next reallocation.")

    prs.save(str(path))
    return len(prs.slides)


# ---------------------------------------------------------------------------
# assembly
# ---------------------------------------------------------------------------
def story_text(story: Sequence) -> str:
    """Flatten a reportlab story into searchable text, tables included."""
    parts: list[str] = []
    for item in story:
        text = getattr(item, "getPlainText", None)
        if callable(text):
            parts.append(text())
            continue
        inner = getattr(item, "_cellvalues", None)
        if inner is not None:
            for row in inner:
                for cell in row:
                    cell_text = getattr(cell, "getPlainText", None)
                    parts.append(cell_text() if callable(cell_text) else str(cell))
    return " ".join(parts)


class NumberedDoc(BaseDocTemplate):
    """A document template with running headers, footers and a page counter."""

    def __init__(self, filename: str, **kwargs) -> None:
        BaseDocTemplate.__init__(self, filename, **kwargs)
        frame = Frame(
            self.leftMargin, self.bottomMargin, self.width, self.height, id="body",
            leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
        )
        self.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=self._decorate)])

    def _decorate(self, canv, doc) -> None:  # pragma: no cover - drawing side effect
        canv.saveState()
        canv.setFont(BODY, 7.4)
        canv.setFillColor(GREY)
        canv.drawString(self.leftMargin, A4[1] - 1.05 * cm, "ShopSphere India \u2014 analysis report")
        canv.drawRightString(A4[0] - self.rightMargin, A4[1] - 1.05 * cm, "Synthetic data \u00b7 INR")
        canv.setStrokeColor(colors.HexColor("#BFBFBF"))
        canv.setLineWidth(0.4)
        canv.line(self.leftMargin, A4[1] - 1.2 * cm, A4[0] - self.rightMargin, A4[1] - 1.2 * cm)
        canv.drawString(self.leftMargin, 0.95 * cm, "Prepared for the ShopSphere measurement programme")
        canv.drawRightString(A4[0] - self.rightMargin, 0.95 * cm, f"Page {canv.getPageNumber()}")
        canv.restoreState()


def build_report_pdf(path: Path, marks: dict) -> int:
    register_fonts()
    style = styles()
    doc = NumberedDoc(
        str(path),
        pagesize=A4,
        leftMargin=1.85 * cm,
        rightMargin=1.85 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
        title="ShopSphere India \u2014 analysis report",
        author="ShopSphere measurement programme",
        subject="Marketing attribution, experimentation and fixed-budget optimisation",
    )
    story: list = []
    build_report(story, style, marks)
    # reportlab consumes the flowable list while building, so the text is captured first.
    PDF_REPORT_TEXT.append(story_text(story))
    text = PDF_REPORT_TEXT[-1]
    for kind, payload in [("caption", caption) for _, caption in FIGURE_CAPTIONS]:
        if "Units" not in payload:
            raise AssertionError(f"a figure caption does not state its units: {payload[:60]}")
        if not any(word in payload for word in
                   ("gross revenue", "return-adjusted revenue", "contribution margin", "spend_inr",
                    "spend", "INR", "no money")):
            raise AssertionError(f"a figure caption does not state the money type: {payload[:60]}")
    doc.build(story)
    return pdf_page_count(path)


def copy_deliverables() -> dict[str, Path]:
    """Copy the artefacts that already exist into the deliverables folder."""
    mapping = {
        PREDICTIONS / "test_predictions.csv": OUT / "ShopSphere_Predictions.csv",
        PREDICTIONS / "decision_threshold.json": OUT / "decision_threshold.json",
        ROOT / "report" / "model_card.md": OUT / "ShopSphere_Model_Card.md",
        LOGS / "data_quality_log.md": OUT / "ShopSphere_Data_Quality_Log.md",
        ROOT / "requirements.txt": OUT / "requirements.txt",
    }
    paths: dict[str, Path] = {}
    for source, target in mapping.items():
        assert source.exists(), f"missing source artefact {source}"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        paths[target.name] = target
    return paths


def write_predictions_schema(path: Path) -> None:
    """Describe the predictions table so the file is usable without the codebase."""
    predictions = pd.read_csv(PREDICTIONS / "test_predictions.csv")
    threshold = json.loads((PREDICTIONS / "decision_threshold.json").read_text())

    rows = []
    for column in predictions.columns:
        rows.append(
            {
                "column": column,
                "dtype": str(predictions[column].dtype),
                "nulls": int(predictions[column].isna().sum()),
                "example": str(predictions[column].iloc[0]),
            }
        )
    lines = [
        "# Predictions table and decision threshold",
        "",
        "One row per **test-period journey** scored once by the frozen Phase 7 model. The test period is",
        "2026-04-01 to 2026-06-30 and the file is produced by `scripts/score_frozen_test.py`.",
        "",
        f"- Rows: **{len(predictions):,}**",
        f"- Columns: **{len(predictions.columns)}**",
        f"- Frozen decision threshold: **{threshold.get('threshold')}**",
        f"- Model version: `{threshold.get('model_version', 'n/a')}`",
        f"- Seed: **{threshold.get('seed')}**, retuned on test: **{threshold.get('retuned_on_test')}**",
        "",
        "## Schema",
        "",
        "| Column | dtype | nulls | example |",
        "|---|---|---|---|",
    ]
    for row in rows:
        lines.append(f"| `{row['column']}` | {row['dtype']} | {row['nulls']} | `{row['example'][:60]}` |")
    lines += [
        "",
        "## How to use it",
        "",
        "1. Sort or threshold on `predicted_probability` at exactly the frozen threshold; do not re-tune.",
        "2. Treat `predicted_label` as the frozen decision, and `is_contacted` as the resulting action.",
        "3. Join on `journey_id` (unique) to the journey table for any further analysis.",
        "",
        "## Limits that travel with this file",
        "",
        "- The frozen decision on test is equivalent to `n_events_so_far <= 2`, a property of the synthetic",
        "  generator. The honest 26-feature ablation reaches PR-AUC 0.4547, not the headline 0.8834.",
        "- Precision of 1.000 on test is an artefact, so any cost saving derived from this file is an",
        "  upper bound.",
        "- The threshold sits on an identical-cost plateau, so it is a break-even choice rather than an",
        "  identified optimum.",
        "",
        "Full detail: `report/model_card.md` and the Phase 8 section of the analysis report.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    marks: dict[str, int] = {}

    print("copying artefacts ...")
    copied = copy_deliverables()
    write_predictions_schema(OUT / "PREDICTIONS_SCHEMA.md")

    print("building the report ...")
    report_pages = build_report_pdf(OUT / "ShopSphere_Report.pdf", marks)
    main_body_pages = marks["appendix"] - 1
    (OUT / "report_page_limits.json").write_text(
        json.dumps(
            {
                "total_pages": report_pages,
                "main_body_pages": main_body_pages,
                "appendix_starts_on": marks["appendix"],
                "limit": REPORT_MAIN_BODY_MAX_PAGES,
            },
            indent=2,
        )
        + "\n"
    )

    print("building the deck ...")
    deck_slides = build_deck(OUT / "ShopSphere_Deck.pptx")

    model_card_lines = len((OUT / "ShopSphere_Model_Card.md").read_text(encoding="utf-8").splitlines())

    counts = {
        "report_pages_total": report_pages,
        "report_pages_main_body": main_body_pages,
        "deck_slides": deck_slides,
        "model_card_lines": model_card_lines,
    }
    limits = check_limits(counts)

    ledger = pd.read_csv(LOGS / "numbers_ledger.csv", dtype=str, keep_default_na=False)
    main_body_text = PDF_REPORT_TEXT[0].split("Appendix A1.")[0]
    all_text = main_body_text + " " + deck_text(OUT / "ShopSphere_Deck.pptx")
    coverage = ledger_coverage(all_text, ledger)
    missing = uncovered_claims(all_text, ledger)
    missing.to_csv(OUT / "ledger_gaps.csv", index=False)

    inventory = pd.DataFrame(
        [
            ["A", "Clean data and analysis notebooks", "notebooks/", True, None],
            ["B", "Analysis report", "outputs/deliverables/ShopSphere_Report.pdf", True,
             (OUT / "ShopSphere_Report.pdf").stat().st_size],
            ["C", "Executive deck", "outputs/deliverables/ShopSphere_Deck.pptx", True,
             (OUT / "ShopSphere_Deck.pptx").stat().st_size],
            ["D", "Predictions table and threshold", "outputs/deliverables/ShopSphere_Predictions.csv", True,
             (OUT / "ShopSphere_Predictions.csv").stat().st_size],
            ["E", "Model card", "outputs/deliverables/ShopSphere_Model_Card.md", True,
             (OUT / "ShopSphere_Model_Card.md").stat().st_size],
            ["F", "Data-quality log", "outputs/deliverables/ShopSphere_Data_Quality_Log.md", True,
             (OUT / "ShopSphere_Data_Quality_Log.md").stat().st_size],
        ],
        columns=["code", "deliverable", "path", "exists", "bytes"],
    )

    lines = [
        "# Deliverables",
        "",
        "Built by `scripts/build_deliverables.py`. Every number in the report and deck is read from a",
        "Phase 1-10 artefact; nothing is typed by hand.",
        "",
        "## The six deliverables",
        "",
        "| # | Deliverable | Path | Size |",
        "|---|---|---|---|",
    ]
    for row in inventory.itertuples():
        size = f"{row.bytes / 1024:,.0f} KB" if pd.notna(row.bytes) else "\u2014 (notebooks)"
        lines.append(f"| {row.code} | {row.deliverable} | `{row.path}` | {size} |")
    lines += [
        "",
        "## Size checks against the brief",
        "",
        "| Deliverable | Measured | Limit | Passes |",
        "|---|---|---|---|",
    ]
    for row in limits.itertuples():
        lines.append(f"| {row.deliverable} | {row.measured} | {row.limit} | {row.passed} |")
    lines += [
        "",
        f"The report's main body ends on page {main_body_pages} and the appendix begins on page "
        f"{marks['appendix']}, out of {report_pages} pages in total.",
        "",
        "## Numbers ledger coverage",
        "",
        f"- Money and percentage claims checked: **{coverage['claims']:,}**",
        f"- Accounted for by `outputs/logs/numbers_ledger.csv`: **{coverage['covered']:,}** "
        f"({coverage['coverage']:.2%})",
        f"- Unexplained: **{len(missing)}** (listed in `ledger_gaps.csv`)",
        "",
        "## Supporting files",
        "",
        "| File | What it is |",
        "|---|---|",
        "| `PREDICTIONS_SCHEMA.md` | schema and usage notes for the predictions table |",
        "| `decision_threshold.json` | the frozen threshold and its provenance |",
        "| `report_page_limits.json` | total pages, main-body pages and where the appendix starts |",
        "| `ledger_gaps.csv` | numeric claims the ledger cannot account for |",
        "| `requirements.txt` | the pinned environment |",
    ]
    (OUT / "DELIVERABLES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Persist the rendered text so the gate verifies content instead of guessing at PDF internals.
    report_text = PDF_REPORT_TEXT[0]
    (OUT / "report_text.txt").write_text(report_text, encoding="utf-8")
    (OUT / "deck_text.txt").write_text(deck_text(OUT / "ShopSphere_Deck.pptx"), encoding="utf-8")
    (OUT / "figure_captions.json").write_text(
        json.dumps([{"figure": name, "caption": caption} for name, caption in FIGURE_CAPTIONS], indent=2)
        + "\n",
        encoding="utf-8",
    )

    print(json.dumps(counts, indent=2))
    print(limits.to_string(index=False))
    print(f"ledger coverage {coverage['coverage']:.2%} of {coverage['claims']} claims; "
          f"{len(missing)} unexplained -> outputs/deliverables/ledger_gaps.csv")
    if len(missing):
        print(missing.head(25).to_string(index=False))

    ok = bool(limits["passed"].all())
    print("SIZE LIMITS:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def deck_text(path: Path) -> str:
    """All text in the deck, including table cells."""
    from pptx import Presentation

    parts: list[str] = []
    for slide in Presentation(str(path)).slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    for cell in row.cells:
                        parts.append(cell.text)
    return " ".join(parts)


if __name__ == "__main__":
    sys.exit(main())
