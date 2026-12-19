# 05J — Statistics

Part of `tasks/05_ui_and_data_management.md`. No reader, OCR, evaluation, migration or dependency
change. Nothing is written; figures are computed when shown. No verdict is computed or changed.

## Scope
- `analytics/statistics.py` (plain Python, no Qt/DB/AI): one `ReportRecord` per measurement report
  linked to a part (latest run of each correction chain, verdicts as listed), an explicit `Cohort`
  (revision: all / one / unknown; data: real or synthetic, never both; vendor: all / one) and
  `PartStatistics`: cohort size (the denominator) and reports left outside by reason; documents and
  documents linked through more than one chain; identity (T25): reports with exactly one printed serial,
  distinct serials (pieces, a lower bound), repeat measurements, reports with no or several serials
  (unknown identity, never counted as pieces); program / device / human / drawing verdict counts;
  breakdown by linked revision and vendor; per parameter: reports with it, evaluated, with NOK, with open
  rows, NOK rows / rows; warnings (no reports, mixed revisions, unknown revision, mixed vendors,
  re-analysed documents, unknown identity, repeats, mixed value kinds) (T26).
- Trend of one parameter: one point per report and flank in analysis-date order (the analysis date is not
  the production or measurement date; printed report dates are kept as text, never parsed): the row with
  the largest absolute value, sign kept, with that row's report limits and verdict. Nothing averaged or
  fitted. Refused when the reports state the parameter with different value kinds or dimensions.
- Part card tab "Statistics" (`ui/statistics_tab.py`): cohort pickers, summary lines with denominators,
  warning banner, parameter table, trend chart drawn with QPainter (flank by colour and marker shape, NOK
  rows ringed). Default cohort: real data if any is linked, otherwise synthetic; all revisions and vendors
  (with warnings).

## Not in scope
A cross-part statistics page, production or capability indices (Cp/Cpk), parsing printed dates, Excel
output of statistics, statistics on drawing-requirement rows (report-limit rows only).

## Acceptance (tests: `tests/test_05j_statistics.py`)
Reports are not pieces (T25); revisions, vendors and data kinds separated or warned (T26); NOK
distribution with denominators; trend points and refusal of mixed value kinds; service records use the
stored verdicts and change nothing; part card tab (TR/EN, cohort change, empty cohort).
