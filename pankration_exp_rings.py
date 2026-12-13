"""Pankration experience rings (items 23887-23890): Zandjarl's own rings that raise experience for a while, sold and
recharged for jettons (2026-12-12, the user: "make all 4 of them original to pankration ... players can have 2 of
them at any time", recharges at half price). They replace the experience bands he sold before. Our own items;
nothing retail is changed.

What it changes in the FINAL FANTASY XI folder (each record kept once in backups\\pankration-exp-rings):
  * Item: the empty armor slots 23887-23890 in ROM\\286\\73.DAT (and the Japanese ROM\\286\\72.DAT) get a ring's
    record: name, description, level 1, every job, its charges and the wait between uses. Each is made from the
    Empress Band (15762), which stays exactly as it was. The icons come from the Empress, Emperor and Chariot Bands
    and the Anniversary Ring.
The server side is the server's modules\\pankration (sql\\pankration_exp_rings.sql, lua\\pankration_exp_rings.lua),
which holds the same charges and waits.

    python pankration_exp_rings.py status | apply | restore
"""
import argparse, os, struct, sys

KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KIT)
import forever_gear_records as gear
import forever_beta_shirt as fbs                     # shared: game files, item record helpers
import pankration_rings as pr                        # shared: the ring record builder

TEMPLATE_FILE, TEMPLATE_FIRST = pr.TEMPLATE_FILE, pr.TEMPLATE_FIRST
TEMPLATE_ID = 15762                                  # Empress Band
BACKUP = os.path.join(KIT, "backups", "pankration-exp-rings")
NOTE = pr.NOTE

# item id, English name, bonus %, minutes, most bonus exp, charges, seconds between uses, icon item,
# Japanese name. Must match the server's lua\pankration_exp_rings.lua.
RINGS = (
    (23887, "Brawler's Ring", 25, 120, 750, 10, 900, 15762, "拳闘士の指輪"),
    (23888, "Gladiator's Ring", 50, 180, 1500, 5, 3600, 15763, "剣闘士の指輪"),
    (23889, "Champion's Ring", 75, 180, 3000, 3, 28800, 15761, "王者の指輪"),
    (23890, "Pankrator's Ring", 100, 240, 5000, 2, 57600, 15793, "パンクラチオンの指輪"),
)

for _ring in RINGS:                                  # gear's Japanese table knows our items too
    gear.JP_TEXT[_ring[0]] = (_ring[8], "取得経験値ボーナス:+%d%%\n最大効果時間:%d分 最大ボーナス:%d\n闘技場の景品。"
                              % (_ring[2], _ring[3], _ring[4]))


def description(bonus, minutes, cap):
    return "Experience point bonus: +%d%%\nMaximum duration: %d min.\nMaximum bonus: %d\n%s" % (bonus, minutes, cap,
                                                                                               NOTE)


def build_record(template, icon_template, ring):
    """A ring's English record: the Empress Band's, with our id, texts, level 1, charges and wait, and an icon."""
    item_id, name, bonus, minutes, cap, charges, reuse = ring[:7]
    if not fbs.strings(bytearray(template))[0].endswith("Band"):
        raise RuntimeError("the Empress Band record is not where expected")
    texts = [(0, name), (1, 0), (0, name), (0, name.replace(" Ring", " Rings")), (0, description(bonus, minutes, cap))]
    rec = bytearray(pr.build_from_texts(template, icon_template, item_id, texts))
    rec[0x20] = charges
    struct.pack_into("<I", rec, 0x24, reuse)
    return bytes(rec)


def template(g, item_id):
    return gear.read_slot(fbs.gpath(g, TEMPLATE_FILE), item_id, TEMPLATE_FIRST).translate(gear.DEC)


def expected_records(g):
    """{item id: (English name, its record)} for every ring."""
    band = template(g, TEMPLATE_ID)
    return {r[0]: (r[1], build_record(band, template(g, r[7]), r)) for r in RINGS}


def apply(g, log=print, force=False):
    done = []
    for item_id, (name, record) in expected_records(g).items():
        if gear.ensure_records(g, item_id, name, BACKUP, record):
            done.append(name)
    if done:
        return "Pankration experience rings: %d of %d put in the game files." % (len(done), len(RINGS))
    return None


def status(g):
    lines = []
    for item_id, (name, record) in expected_records(g).items():
        lines += gear.status(g, item_id, record)
    return lines


def restore(g):
    lines = []
    for item_id, name, *_ in RINGS:
        lines += ["%s: %s" % (name, lang) for lang in gear.ensure_records(g, item_id, name, BACKUP, restore=True)]
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "apply", "restore"])
    ap.add_argument("--game")
    a = ap.parse_args()
    g = fbs.game_dir(a.game)
    if a.cmd == "status":
        print("\n".join(status(g)))
    elif a.cmd == "apply":
        print(apply(g) or "Pankration experience rings: already in place.")
    else:
        print("\n".join(restore(g)) or "nothing to restore")


if __name__ == "__main__":
    main()
