# Parameter display system (05N) — engineer review sheet

`src/gearinspect/domain/notation.py` is the single source for how a parameter is shown on screens, in
Excel, in AI text and in statistics. The database ids in the first column never change. What it holds:
- **Symbol:** the symbol printed by the report layout, with subscripts.
- **Group:** used for ordering.
- **Standard:** the one named on the report sheet. No edition is added or assumed.
- **Turkish name and description:** taken from the catalogue.

The device's own printed symbol stays on every observation (`raw_label`). Screens show it next to the
catalogue symbol when the two differ, and the tooltip always shows it.

**Status:** every name and description below waits for a gear engineer's review
(`engineer_reviewed=False`). The descriptions give general meanings only. They contain no tolerances,
formulas, clause numbers or editions. To approve or correct an entry:
1. Write the correction in this table.
2. Change the entry in `notation.py`.
3. Set `engineer_reviewed=True` only for the wording the engineer approved.

Groups: PROFILE = Profil, HELIX = Helis (yanak çizgisi), PITCH = Hatve (bölüm), RUNOUT = Salgı,
TOOTH_THICKNESS = Diş kalınlığı, DIMENSION = Ölçü, OTHER = Diğer.

| Id | Symbol | Group | Standard on the sheet | Turkish name | Turkish description | Meaning confirmed | Engineer review |
|---|---|---|---|---|---|---|---|
| `F_ALPHA` | Fα | PROFILE | DIN 3962 | Toplam profil sapması | Toplam profil sapması: değerlendirme aralığında ölçülen profili içine alan iki tasarım profili arasındaki mesafe. | evet | bekliyor |
| `FH_ALPHA` | fHα | PROFILE | DIN 3962 | Profil eğim sapması | Profil eğim sapması: ortalama profil çizgisini değerlendirme aralığının uçlarında kesen iki tasarım profili arasındaki mesafe (işaretli). | evet | bekliyor |
| `FF_ALPHA` | ffα | PROFILE | DIN 3962 | Profil biçim sapması | Profil biçim sapması: değerlendirme aralığında ölçülen profili içine alan, ortalama profil çizgisinin iki kopyası arasındaki mesafe. | evet | bekliyor |
| `FH_ALPHA_M` | fHαm | PROFILE | DIN 3962 | Ortalama profil eğim sapması | Ölçülen dişlerin profil eğim sapmalarının ortalaması (işaretli). | evet | bekliyor |
| `FH_ALPHA_VAR` | Var (fHα) | PROFILE | DIN 3962 | Profil eğim sapması değişimi | Ölçülen dişler arasında profil eğim sapmasının değişimi; cihazın yazdığı gibi. | evet | bekliyor |
| `C_ALPHA` | Cα | PROFILE | DIN 3962 | Bombe (profil modifikasyonu) | Profil bombesi (modifikasyon); cihazın yazdığı gibi. | evet | bekliyor |
| `F_BETA` | Fβ | HELIX | DIN 3962 | Toplam helis sapması | Toplam helis sapması: değerlendirme aralığında ölçülen helisi içine alan iki tasarım helisi arasındaki mesafe. | evet | bekliyor |
| `FH_BETA` | fHβ | HELIX | DIN 3962 | Helis eğim sapması | Helis eğim sapması: ortalama helis çizgisini değerlendirme aralığının uçlarında kesen iki tasarım helisi arasındaki mesafe (işaretli). | evet | bekliyor |
| `FF_BETA` | ffβ | HELIX | DIN 3962 | Helis biçim sapması | Helis biçim sapması: değerlendirme aralığında ölçülen helisi içine alan, ortalama helis çizgisinin iki kopyası arasındaki mesafe. | evet | bekliyor |
| `FH_BETA_M` | fHβm | HELIX | DIN 3962 | Ortalama helis eğim sapması | Ölçülen dişlerin helis eğim sapmalarının ortalaması (işaretli). | evet | bekliyor |
| `FH_BETA_VAR` | Var (fHβ) | HELIX | DIN 3962 | Helis eğim sapması değişimi | Ölçülen dişler arasında helis eğim sapmasının değişimi; cihazın yazdığı gibi. | evet | bekliyor |
| `C_BETA` | Cβ | HELIX | DIN 3962 | Bombe (helis modifikasyonu) | Helis bombesi (modifikasyon); cihazın yazdığı gibi. | evet | bekliyor |
| `KLN_KON` | Kon | OTHER | — | Basılı 'Kon' (anlamı doğrulanmadı) | Cihazın yazdığı bir kalem; anlamı doğrulanmadı. Yorumlanmadan, basıldığı gibi gösterilir. | **hayır** | bekliyor |
| `KLN_MFH_BETA` | MfHβ | OTHER | — | Basılı 'MfHβ' (anlamı doğrulanmadı) | Cihazın yazdığı bir kalem; anlamı doğrulanmadı. Yorumlanmadan, basıldığı gibi gösterilir. | **hayır** | bekliyor |
| `FP_MAX` | fp max | PITCH | DIN 3962 | En büyük tekil hatve sapması | En büyük tekil hatve sapması: komşu iki aynı taraf yanak arasındaki gerçek hatvenin teorik hatveden en büyük farkı. | evet | bekliyor |
| `FU_MAX` | fu max | PITCH | DIN 3962 | En büyük komşu hatve farkı | Komşu iki hatvenin tekil hatve sapmaları arasındaki en büyük fark. | evet | bekliyor |
| `RP` | Rp | PITCH | DIN 3962 | Hatve sapması aralığı | Tekil hatve sapmalarının aralığı (en büyük eksi en küçük). | evet | bekliyor |
| `FP_TOTAL` | Fp | PITCH | DIN 3962 | Toplam birikimli hatve sapması | Toplam birikimli hatve sapması: tüm dişler boyunca birikimli hatve sapmaları arasındaki en büyük fark. | evet | bekliyor |
| `FP_Z8` | Fp z/8 | PITCH | DIN 3962 | z/8 üzerinde birikimli hatve sapması | z/8 hatvelik bir sektör üzerindeki birikimli hatve sapması. | evet | bekliyor |
| `FR` | Fr | RUNOUT | DIN 3962 | Salgı | Salgı: bir turda her diş boşluğuna yerleştirilen probun en büyük ve en küçük radyal konumu arasındaki fark. | evet | bekliyor |
| `RS` | Rs | TOOTH_THICKNESS | DIN 3962 | Diş kalınlığı değişimi | Diş kalınlığı değişimi: ölçülen dişlerdeki en büyük ve en küçük diş kalınlığı arasındaki fark. | evet | bekliyor |
| `MDK` | MdK | DIMENSION | — | Bilyeler üzeri ölçü | Bilyeler üzeri ölçü; cihazın yazdığı gibi. | evet | bekliyor |
| `G_FH_ALPHA` | fHα | PROFILE | — | GAMA: profil eğim sapması | Profil eğim sapması (işaretli). Gleason GAMA sayfası; sayfada standart adı yok. | evet | bekliyor |
| `G_F_ALPHA` | Fα | PROFILE | — | GAMA: toplam profil sapması | Toplam profil sapması. Gleason GAMA sayfası; sayfada standart adı yok. | evet | bekliyor |
| `G_FF_ALPHA` | ffα | PROFILE | — | GAMA: profil biçim sapması | Profil biçim sapması. Gleason GAMA sayfası; sayfada standart adı yok. | evet | bekliyor |
| `G_FH_ALPHA_M` | fHαm | PROFILE | — | GAMA: ortalama profil eğim sapması | Ortalama profil eğim sapması (işaretli). Gleason GAMA sayfası; sayfada standart adı yok. | evet | bekliyor |
| `G_C_ALPHA` | Cα | OTHER | — | GAMA: basılı 'Cα' (bombe olduğu varsayılır, doğrulanmadı) | Cihazın yazdığı bir kalem; anlamı doğrulanmadı. Yorumlanmadan, basıldığı gibi gösterilir. Gleason GAMA sayfası; sayfada standart adı yok. | **hayır** | bekliyor |
| `G_V_ALPHA_F` | Vαf | OTHER | — | GAMA: basılı 'Vαf' (anlamı doğrulanmadı) | Cihazın yazdığı bir kalem; anlamı doğrulanmadı. Yorumlanmadan, basıldığı gibi gösterilir. Gleason GAMA sayfası; sayfada standart adı yok. | **hayır** | bekliyor |
| `B_FP_MAX` | fp max | PITCH | DIN 3965 | Konik: en büyük tekil hatve sapması | En büyük tekil hatve sapması: komşu iki aynı taraf yanak arasındaki gerçek hatvenin teorik hatveden en büyük farkı. Konik dişli sayfası. | evet | bekliyor |
| `B_FU_MAX` | fu max | PITCH | DIN 3965 | Konik: en büyük komşu hatve farkı | Komşu iki hatvenin tekil hatve sapmaları arasındaki en büyük fark. Konik dişli sayfası. | evet | bekliyor |
| `B_RP` | Rp | PITCH | DIN 3965 | Konik: hatve hatası aralığı | Tekil hatve sapmalarının aralığı (en büyük eksi en küçük). Konik dişli sayfası. | evet | bekliyor |
| `B_FP` | Fp | PITCH | DIN 3965 | Konik: toplam bölüm hatası | Tüm dişler boyunca toplam bölüm (birikimli hatve) hatası. Konik dişli sayfası. | evet | bekliyor |
| `B_FP_Z8` | Fp z/8 | PITCH | DIN 3965 | Konik: z/8 üzerinde toplam bölüm hatası | z/8 hatvelik bir sektör üzerindeki birikimli hatve sapması. Konik dişli sayfası. | evet | bekliyor |
| `B_RUNOUT_CALC` | Calculated run out | RUNOUT | — | Konik: hesaplanan salgı (DIN'e göre değil) | Cihazın hesapladığı salgı; sayfada DIN'e göre olmadığı belirtilir. Konik dişli sayfası. | evet | bekliyor |
| `B_FR` | Fr | RUNOUT | DIN 3965 | Konik: hatve çizgisi salgısı | Hatve çizgisi salgısı; cihazın yazdığı gibi. Konik dişli sayfası. | evet | bekliyor |
| `B_RS` | Rs | TOOTH_THICKNESS | DIN 3965 | Konik: diş kalınlığı değişimi | Diş kalınlığı değişimi: ölçülen dişlerdeki en büyük ve en küçük diş kalınlığı arasındaki fark. Konik dişli sayfası. | evet | bekliyor |

An id that is not in the catalogue (for example `FP_SINGLE` from the synthetic drawing) is shown as
the id itself, marked "katalogda yok", and is not interpreted.
