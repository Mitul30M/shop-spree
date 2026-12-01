# Deliverables

Built by `scripts/build_deliverables.py`. Every number in the report and deck is read from a
Phase 1-10 artefact; nothing is typed by hand.

## The six deliverables

| # | Deliverable | Path | Size |
|---|---|---|---|
| A | Clean data and analysis notebooks | `notebooks/` | — (notebooks) |
| B | Analysis report | `outputs/deliverables/ShopSphere_Report.pdf` | 1,265 KB |
| C | Executive deck | `outputs/deliverables/ShopSphere_Deck.pptx` | 41 KB |
| D | Predictions table and threshold | `outputs/deliverables/ShopSphere_Predictions.csv` | 1,264 KB |
| E | Model card | `outputs/deliverables/ShopSphere_Model_Card.md` | 6 KB |
| F | Data-quality log | `outputs/deliverables/ShopSphere_Data_Quality_Log.md` | 121 KB |

## Size checks against the brief

| Deliverable | Measured | Limit | Passes |
|---|---|---|---|
| Analysis report (main body) | 9 | <= 15 pages | True |
| Executive deck | 8 | 6 to 8 slides | True |
| Model card | 113 | <= 130 lines | True |

The report's main body ends on page 9 and the appendix begins on page 10, out of 30 pages in total.

## Numbers ledger coverage

- Money and percentage claims checked: **130**
- Accounted for by `outputs/logs/numbers_ledger.csv`: **130** (100.00%)
- Unexplained: **0** (listed in `ledger_gaps.csv`)

## Supporting files

| File | What it is |
|---|---|
| `PREDICTIONS_SCHEMA.md` | schema and usage notes for the predictions table |
| `decision_threshold.json` | the frozen threshold and its provenance |
| `report_page_limits.json` | total pages, main-body pages and where the appendix starts |
| `ledger_gaps.csv` | numeric claims the ledger cannot account for |
| `requirements.txt` | the pinned environment |
