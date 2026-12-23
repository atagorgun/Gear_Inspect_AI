# 05M — Visual identity: KIZILELMA photographs (package P2, done 2026-12-23)

User decisions 2026-12-23:
- the TB3 and AKINCI photographs are replaced with KIZILELMA photographs;
- only real photographs with a usage permission (licence or written permission) are used;
- the approved 05L interface is not changed beyond the visual identity.

## Candidates (Wikimedia Commons, file pages read on 2026-12-23; nothing downloaded)
Source: `Category:Baykar Bayraktar Kızılelma`. Licence and author come from the file pages; the image
pixels were not inspected yet.

| # | File | Size | Licence | Author (credit) | Date | Subject |
|---|---|---|---|---|---|---|
| 1 | `Bayraktar Kızılelma on the deck of TCG Anadolu (L-400) - 1.jpg` | 8000×6000 | CC BY-SA 4.0 | Ata Barış (own work) | 2023-04-17 | Prototype on the deck of TCG Anadolu |
| 2 | `Bayraktar Kızılelma on the deck of TCG Anadolu (L-400) - 2.jpg` | 8000×6000 | CC BY-SA 4.0 | Ata Barış (own work) | 2023-04-17 | Same shoot, another angle |
| 3 | `Bayraktar Kizilelma UCAV at Teknofest 2023 in Istanbul.jpg` | 3988×2242 (16:9) | CC BY 4.0 | Erişim | 2023-04-29 | Teknofest 2023 exhibition |
| 4 | `Bayraktar Kızılelma Teknofest 2023.jpg` | 4169×1773 (panorama) | CC BY-SA 4.0 | Erişim | 2023-04-29 | Teknofest 2023, wide crop |

Not proposed:
- `Baykar Bayraktar Kızılelma.png`: a video still with a time-limited YouTube CC BY 3.0 review;
- `Baykar Bayraktar Kızılelma 01 (cropped).jpg`: a meeting photo, not the aircraft;
- news-agency and Baykar photographs: no free licence shown.

## Plan after the user chooses
1. Download only the chosen files, once, with the user's approval.
2. Resize to 1600 px and re-encode, like the 05L assets. An adapted file keeps its licence:
   CC BY-SA 4.0 adaptations stay CC BY-SA 4.0.
3. Record the source, author and licence in `brand_assets/ATTRIBUTION.txt`, `licenses/brand_assets/`,
   `docs/DEPENDENCIES.md` and Settings > System. Show a short credit under the photograph.
4. Replace `hero_tb3.jpg` and `akinci.jpg`, and remove their attribution entries.
5. Change no other part of the 05L design.

## Done (2026-12-23; the user asked Claude to choose)
- **Home hero:** candidate 1, `kizilelma_hero.jpg`, CC BY-SA 4.0, Ata Barış. Side view on the deck;
  the same series as the former TB3 photograph. The visitors on the left fall under the navy fade of
  the hero.
- **Sign-in:** candidate 3, `kizilelma_login.jpg`, CC BY 4.0, Erişim. Clean apron with no crowd. The
  crop anchor changed from 0.65 to 0.45 so the aircraft is centred; the tow tractor stays in the dark
  fade at the bottom.
- Fetched once from Wikimedia Commons as the 1920 px renditions, resized to 1600 px and re-encoded.
  - SHA-256 `kizilelma_hero.jpg`: `995450a0a15ce16c…`
  - SHA-256 `kizilelma_login.jpg`: `5ff5c092b72e486d…`
- `hero_tb3.jpg` and `akinci.jpg` were removed; ATTRIBUTION, DEPENDENCIES and the licence collection
  were updated.
- No other UI change: same layout, same fade and the same credit position.
