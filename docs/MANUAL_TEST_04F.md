# Manual test — 04F report templates and partial reading

Use the EXE from the PR's Windows CI artifact, with Tesseract installed (see Settings).
Use only authorized files.

## Test 1: P65 profile/lead sheet

1. New analysis → brand **Klingelnberg** → select the P65 sample → Start.
   - Expected: the analysis finishes, in about 10–20 s on a typical PC.
   - Expected: the run is saved as partial, with OCR candidates.
2. Open the run.
   - Expected: the summary has the line "Okuma: … okunan · … okunamayan · … doğrulama bekleyen".
   - Expected: the line "Okuma kapsamı: %… (40 beklenen değer hücresinin … tanesi)" also
     says that coverage is not accuracy.
3. Look at the PDF preview.
   - Expected: outlines on every value cell. Green means verified, orange means read but
     awaiting verification, dashed red means not read.
   - Expected: the "scan" toolbar button hides and shows the outlines.
4. Select a row whose value is "—" (not read) → **Düzelt**.
   - Expected: the dialog shows the original cell with a red frame.
5. Type the printed value, choose µm, give a reason, then OK.
   - Expected: a new analysis version, with the earlier version kept.
   - Expected: the record history shows the correction with your name and reason.
   - Expected: the counts show one more value entered by a person.
6. Choose **Gleason** and the P65 file.
   - Expected: "farklı bir cihaz markasının düzenine uyuyor" (BRAND_MISMATCH); no run is saved.

## Test 2: Gleason thumbnails

1. Run both Gleason thumbnails with any brand.
   - Expected: "Sayfa görüntüsü okunamayacak kadar kötü …" (IMAGE_QUALITY_INSUFFICIENT); no
     run is saved.
   - Expected: the message tooltip lists the per-layout reasons and the image measurements.

## Test 3: other report

1. Run any other unsupported report.
   - Expected: "Desteklenmeyen rapor şablonu: …".

## Not covered

Only one P65 sample exists. Results on other P65 sheets are not known yet. The template is a
CANDIDATE, not production-validated.
