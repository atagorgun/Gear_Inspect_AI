# Manual test — 04G analysis, verification and assistant (commits labelled "P4")

Use the EXE from the PR's Windows CI artifact, with Tesseract installed. Use only authorized files.
Every correction makes a new analysis version, so a scratch data folder (`--data-dir`) is fine.

## Test 1: device information (point 1)

1. New analysis → brand **Klingelnberg** → the P65 sheet → Start. Open the run.
   - Expected, in the summary:
     - "Seçilen cihaz markası: Klingelnberg";
     - "Rapordan tespit edilen marka: … · Model: Rapordan belirlenemedi" (the model is never guessed);
     - "Tanınan rapor şablonu: …", marked as a candidate;
     - "Cihazın kararı: Rapordan belirlenemedi · Programın kararı (rapor limitleri): …".
   - Expected: no "UNKNOWN" or "BİLİNMİYOR" anywhere.

## Test 2: three views per measurement (point 2)

1. In the results table, look at the columns.
   - Expected columns: "Sayısal sonuç", "Tolerans kullanımı", "Kalan / aşım", "Veri durumu",
     "Nihai karar".
2. Find a Fα value read as 34.2 µm with the limit ≤ 45 µm.
   - Expected: "Tolerans içinde", "%76", "10.8 µm", "OCR doğrulaması bekliyor, Diş numarası eksik",
     "İnceleme gerekli".
   - Expected: the "Nihai karar" tooltip says what is missing.
3. Look at the summary line "Sayısal karşılaştırma (bilgi amaçlı, … ölçüm): …".
   - Expected: separate counts for within tolerance, outside tolerance, not comparable and awaiting
     verification.
   - Expected: values without a tooth number are counted as within tolerance when they are.

## Test 3: correction, confirmation and feedback (point 3)

1. Select a value without a tooth number → **Ölçümü düzelt…**.
   - Expected fields: value, unit, tooth number, flank, scope, parameter, printed limits, "Değeri de
     baskıyla karşılaştırıp doğruladım", reason, your name.
   - Expected: the original cell image is shown.
2. Enter the tooth number printed on the sheet, give a reason, then OK.
   - Expected: the detail switches to the new version, with the same measurement still selected.
   - Expected: the tooth number is visible in the table.
   - Expected: a message such as "Düzeltme kaydedildi. Sayısal değer tolerans içinde. Nihai karar
     için eksik: OCR doğrulaması bekliyor. Yeni analiz sürümü açıldı …; önceki sürüm korunuyor."
3. **Değeri onayla…** on the same value.
   - Expected: "Ölçüm doğrulandı. Sayısal değer tolerans içinde. Nihai karar: Uygun."
   - With the tooth number still missing, expected instead: "… Nihai karar için eksik: Diş numarası
     eksik."
4. Select several rows (Ctrl/Shift) → **Seçilenleri doğrula**.
   - Expected: a preview lists the values to confirm. Unread and conflicting values are listed
     separately and left out.
   - Expected: after OK, "N ölçüm doğrulandı."
   - Expected: values without a tooth number stay "İnceleme gerekli".
5. Select a toothless value → **Sütuna diş no ver**.
   - Expected: a list of the values of the same table column (same flank and table), then a tooth
     number field.
   - Expected: after OK, all of them carry the number. Values that already have another number are
     not changed.
6. Open the version history.
   - Expected: every earlier version is still there, with author, time and reason.

## Test 4: P65 tooth numbers (point 4)

1. Count the values with a tooth number in a new P65 analysis.
   - Expected: about 21 of the 36 tooth values. Previously 9.
   - Expected: no wrong number. A number that was not confirmed stays empty.

## Test 5: assistant (points 5–7)

Since the build-76 review, see Test 6 as well. Where they differ, Test 6 is newer.

1. Assistant → choose the P65 analysis → ask the eight questions below.
   - Expected: no "girdi modelin bağlam penceresine sığmadı" error.
   - Expected: if a smaller package was needed, the answer is still given.
   - Expected layout: direct answer; "Ölçümler (program tarafından hesaplandı)"; commentary; checks;
     "Eksik veri uyarısı".
   - Expected: sources and notes behind **Kaynaklar ve ayrıntılar**.
   - Expected: no UUID, no long file name, no CANDIDATE, UNKNOWN or UNREADABLE.
2. "Tolerans sınırına en yakın 5 ölçüm hangileri?"
   - Expected: exactly five rows, highest tolerance use first.
   - Expected: the answer says all comparable values were scanned.
   - Expected: no production-error explanations and no draft notes.
3. Automatic run of the eight questions with the real model (Windows command line, data folder of
   the app):
   ```
   GearInspect.exe --ai-questions
   GearInspect.exe --ai-questions --run <first 8 characters of the analysis id>
   ```
   - Exit 0: every check met. Exit 1: a check not met. Exit 3: no model or no analysis.
   - The report `logs\ai_questions_*.json` and `.md` holds every answer, the token budget, smaller
     retries and a scoring form.

The eight questions:
1. Bu raporu mühendislik açısından yorumla.
2. Tolerans sınırına en yakın 5 ölçüm hangileri?
3. Hangi ölçümler tolerans dışında?
4. Neden inceleme gerekli?
5. Sol ve sağ diş yanaklarını karşılaştır.
6. Hangi parametreler diğerlerine göre daha kritik?
7. Hangi değerleri manuel olarak doğrulamam gerekiyor?
8. Profil ve helis ölçümlerini ayrı ayrı değerlendir.

## Test 6: Gleason (point 8)

1. Run the two Gleason thumbnails again.
   - Expected: "Sayfa görüntüsü okunamayacak kadar kötü …", and no values.
   - The assessment is in `docs/GLEASON_SCANNED_REPORTS.md`.

## Not covered

- No real model was available in the development environment. The eight questions were tested with
  the program's own answers and with a fake model; only `--ai-questions` on your computer tests the
  real model.
- Only one P65 sample exists. The template stays a CANDIDATE, not production-validated.

## Test 6: after the build-76 real-model review

1. Settings → Yapay zekâ → **Yapay zekâyı test et**.
   - Expected: a window with a list of analyses, **Testi başlat** and **İptal et**.
2. Choose the P65 analysis → **Testi başlat**.
   - Expected: eight rows; the current question shows its elapsed seconds; the status line shows
     "Soru n/8" and the total time.
   - Expected: the start button stays disabled while the test runs. Closing and reopening the window
     shows the same running test.
3. Start another test and press **İptal et**.
   - Expected: "Test iptal edildi"; the answers already given are in the report.
4. When a test ends: the report is shown in the window. **Rapor klasörünü aç** opens `logs`;
   **Raporu dışa aktar…** copies the JSON and the MD file.
5. In the answers:
   - Expected: no `verified=false`, `limit_used_percent`, `outside: 0`, `FH_ALPHA_LEFT`, `tooth=14`
     or `left flank`; no file name in the main answer.
   - Expected: only tooth numbers that are in the table; "diş numarası bilinmiyor" otherwise.
   - Expected for "Hangi ölçümler tolerans dışında?": "Karşılaştırılabilen N ölçümde tolerans aşımı
     bulunmadı. M ölçüm değerlendirilemedi."
   - Expected: "Mühendislik değerlendirmesi" compares profile with helix and left with right flank,
     and names the priorities. No manufacturing cause is stated.
   - Expected: every automatic check met. A failed check is named in words.
6. For the reading difference (32 comparable values here, 30 on your computer): send the line
   **Okuma ortamı** from the report. It names the program and Tesseract versions, the language data
   and the number of values read.
