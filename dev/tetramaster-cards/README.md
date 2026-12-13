# Tetra Master monster cards (ids 251-459)

How the 209 monster cards added on 2026-12-12 were made. Nothing here runs in the game.

- `monster_cards.csv`: every new card: id, name, tier, stat code, and the monster its numbers came from.
- `monster_cards_source.json`: the same cards with the monster models and monster names behind each one.
- `monster_cards_sheet.png`: all 209 pictures on the blue card back.
- `build_cards.py`: picks one card per monster look from SeraphisXI's MoogleTactics catalogue (before Wings of the
  Goddess), names it, and fits its stats to the 250 PlayOnline cards tier by tier. Needs their add-on's `catalog.lua`
  turned into a CSV and their portrait folder, which are not kept here.
- `pixelize.py`: turns a 256x256 monster render into a 42x51 sprite in the style of Nalfey's cards.
- `server_match.json`: what the server's own monster data (data/zones/*/mobs.yaml) says about each look (family,
  commonest monsters, notorious monsters); used for the names.
- `build_drop_table.py`: writes the server's `modules/custom/lua/tetramaster_monster_cards.lua` (monster name -> card)
  from `monster_cards_source.json` and the server's mobs.yaml files. Run it again after a Phoenix update adds monsters.

Source pictures and card numbers: SeraphisXI's MoogleTactics add-on, used with their permission (to Hurami, 2026-12-12).
Pixel style matched to Nalfey's cards, with his go-ahead. The monster designs are Square Enix's.
