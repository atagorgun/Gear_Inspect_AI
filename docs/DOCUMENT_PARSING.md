# Document parsing and evidence

## Pipeline
Validate PDF signature, bounded size/pages and parser safety. Hash and preserve original. Extract text and positions with pdfplumber, render with pypdfium2 only as needed. Detect vendor and template by multiple layout markers; an unknown template cannot be considered verified. Allow manual vendor selection but not automatic acceptance of unknown fields. Adapter contract: `probe(document)->match/warnings`, `extract(document)->candidates, coverage, warnings`; no verdict logic inside adapter. Maintain versioned template fixtures and original labels.

Recognize Klingelnberg and Gleason (GINA/GAMA candidates, actual versions TBD). Do not invent layouts. Start with synthetic fixtures clearly labelled; a real vendor adapter is gated by authorized, legible sample PDFs. TR/EN/DE dictionary with Unicode normalization, preserve original text, synonyms scoped by vendor and standard. Decimal comma, decimal point, thousands separators, negative and ±, µ/μ/u, units in headers, mixed units, merged cells, multiline headings, per-flank columns, summary versus individual tooth, continuation pages and legends all require tests. Ambiguous number formatting blocks verification. Geometry and nominal, actual, deviation, tolerance and grade columns must not be conflated.

## Fallbacks
1. Text and layout extraction, template-specific mappings.
2. OCR for missing/poor text (Tesseract in use; see DECISIONS). Pages without text, and pages whose text layer leaves a large embedded image unread, are OCR-read; only the visible CropBox is read. Crop at appropriate resolution; retain page mapping. OCR confidence alone never verifies critical values.
3. Local vision model for candidate extraction of difficult regions, structured JSON only; schema validate and reconcile independent evidence. Do not infer missing digits.
4. User evidence review for conflict, unknown layout or critical unreadable values. Save correction separately and rerun. Allow manual entry with source and reason; no silent assumptions.

## Graphs
Store original plot crop/coordinates, axes, units, scale, magnification, tooth/flank, reference curve and evaluation window where known. Priority raw numeric export (future CSV/XML) > validated vector PDF extraction > qualitative image interpretation. Identify trends, slope-like variation, local peaks, waviness, asymmetry, periodicity only as observations/hypotheses. Unknown axes/scale -> no numeric estimates. No verdict from unverified digitization; never recompute standardized deviations from plotted pixels alone. Designed modifications may be intentional; do not infer nominal modification from shape. Display original plot and limitations.

## Drawing PDF
Extract antet/title block (part/rev/units), gear table, special notes, dimension/tolerance callouts, feature/datum identifiers, standard and edition, nominal modifications and measurement conditions. Bind requirement to exact characteristic/tooth scope. Drawing revision and applicability must be established; absent revision -> user review. Preserve source page and region for every requirement; show conflicting requirements and missing measurements. Reuse only verified extraction of exact drawing hash/revision. DWG later via tested legal adapter; unsupported features explicit, PDF export fallback. No visual estimation of dimensions from drawing scale.
