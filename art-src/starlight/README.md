# Starlight Celebration

The XI Forever Offline launcher offers Starlight in **Options → Theme** through December 31, 2026. Select it and return to **Home**. Click the picture to cycle through the eight banners. While idle, the gallery also advances about every twelve seconds.

## Art and credits

Merit photographed the decorations in FINAL FANTASY XI. The six original 1920 × 1080 screenshots are from [the December 2019 tour of the three nations](https://kasoukuukan.com/2019/12/22/ff11-seibousai-2019-tree/) on メリ爺のゲーム万歳. FINAL FANTASY XI © SQUARE ENIX CO., LTD. All Rights Reserved. Public redistribution permission for the screenshots has not been verified.

| Banner | Scene | Original |
| --- | --- | --- |
| 03 | Northern San d'Oria, castle approach | [avenue.jpg](https://kasoukuukan.com/wp-content/uploads/2019/12/Mer191221004716a.jpg) |
| 04 | Windurst Woods, tree at sunset | [windurst.jpg](https://kasoukuukan.com/wp-content/uploads/2019/12/Mer191221003920a.jpg) |
| 05 | Bastok Markets, illuminated arches | [arches.jpg](https://kasoukuukan.com/wp-content/uploads/2019/12/Mer191221005411a.jpg) |
| 06 | Northern San d'Oria, red ribbons | [sandoria.jpg](https://kasoukuukan.com/wp-content/uploads/2019/12/Mer191221005019a.jpg) |
| 07 | Windurst Woods, tree decorations | [lanterns.jpg](https://kasoukuukan.com/wp-content/uploads/2019/12/Mer191221003937a.jpg) |
| 08 | Bastok Markets, silver trees | [bastok.jpg](https://kasoukuukan.com/wp-content/uploads/2019/12/Mer191221005335a.jpg) |

The wide views use a vertical crop. The three postcards show the entire screenshot and a tip from the local Smilebringer event. The silver-haired Elvaan courier, music box and nine menu sprites are AI-generated pixel illustrations made for this theme. The launcher supplies the mode shields, small bitmap lettering and crystal renderer. Galmuri11 by Lee Minseo (quiple) is used for postcard tips and card subtitles under the SIL Open Font License. The font and licence are in `assets/press/fonts`.

The existing theme song is **A Starlight to Remember** by **J-NULL × NOX**. VanaSync also carries it in Launcher Themes.

## Rebuilding

From the XI Forever Offline project root with Python, Pillow and NumPy installed, run

```
python art-src/scripts/star_art.py all
```

Use `buttons` or `banners` to build just one set. For a separate test output, append `--out PATH` and optionally `--sheet SHEET.png`. The renderer reads the kit's UI sizes, font and shared drawing helpers. Keep the two original banner filenames and the dated theme key when rebuilding. The player needs only the built files under `assets/press` and the existing launcher. The build does not access the network.
