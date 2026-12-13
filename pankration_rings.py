"""Pankration skill rings (items 23876-23886): Zandjarl's rings that speed up skill-ups, one each for the 8 crafts,
fishing, magic and combat (2026-12-12, the Pankration build plan's phase 4, the user: "expensive rings that speed up
skill-ups"). Our own items; nothing retail is changed.

What it changes in the FINAL FANTASY XI folder (each record kept once in backups\\pankration-rings):
  * Item: the empty armor slots 23876-23886 in ROM\\286\\73.DAT (and the Japanese ROM\\286\\72.DAT) get a ring's
    record: name, description, level 1, every job. Each is made from a guild craft ring (Carpenter's Ring 15819 to
    Chef's Ring 15826, all level 1 and every job), which stay exactly as they were. The craft rings keep their guild
    ring's icon; the fishing, magic and combat rings take the Pelican, Tamas and Rajas Rings' icons.
The server side is the server's modules\\pankration (sql\\pankration_rings.sql, lua\\pankration_rings.lua).
Stats: +50% skill-up chance in the ring's area while worn.

    python pankration_rings.py status | apply | restore
"""
import argparse, os, struct, sys

KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KIT)
import forever_gear_records as gear
import forever_beta_shirt as fbs                     # shared: game files, item record helpers

TEMPLATE_FILE, TEMPLATE_FIRST = "ROM/118/109.DAT", 10240   # the English armor file (holds the guild rings)
BACKUP = os.path.join(KIT, "backups", "pankration-rings")
ICON, ICON_SIZE, ICON_HEAD = 0x280, 0x839, b"\x91armor   "
NOTE = "A Pankration prize from Zandjarl."

# item id, English name, what it raises, the guild ring it is made from, the ring whose icon it takes,
# Japanese name and description
RINGS = (
    (23876, "Woodworking Pit Ring", "Woodworking", 15819, 15819, "闘技の指輪：木工", "木工スキル上昇率+50%"),
    (23877, "Smithing Pit Ring", "Smithing", 15820, 15820, "闘技の指輪：鍛冶", "鍛冶スキル上昇率+50%"),
    (23878, "Goldsmithing Pit Ring", "Goldsmithing", 15821, 15821, "闘技の指輪：彫金", "彫金スキル上昇率+50%"),
    (23879, "Clothcraft Pit Ring", "Clothcraft", 15822, 15822, "闘技の指輪：裁縫", "裁縫スキル上昇率+50%"),
    (23880, "Leathercraft Pit Ring", "Leathercraft", 15823, 15823, "闘技の指輪：革工", "革工スキル上昇率+50%"),
    (23881, "Bonecraft Pit Ring", "Bonecraft", 15824, 15824, "闘技の指輪：骨工", "骨工スキル上昇率+50%"),
    (23882, "Alchemy Pit Ring", "Alchemy", 15825, 15825, "闘技の指輪：錬金術", "錬金術スキル上昇率+50%"),
    (23883, "Cooking Pit Ring", "Cooking", 15826, 15826, "闘技の指輪：調理", "調理スキル上昇率+50%"),
    (23884, "Fishing Pit Ring", "Fishing", 15819, 15554, "闘技の指輪：釣り", "釣りスキル上昇率+50%"),
    (23885, "Magic Pit Ring", "Magic", 15819, 15545, "闘技の指輪：魔法", "魔法スキル上昇率+50%"),
    (23886, "Combat Pit Ring", "Combat", 15819, 15543, "闘技の指輪：戦闘", "戦闘スキル上昇率+50%"),
)

for _ring in RINGS:                                  # gear's Japanese table knows our items too
    gear.JP_TEXT[_ring[0]] = (_ring[5], _ring[6] + "\n闘技場の景品。")


def texts(name, area):
    plural = name.replace(" Ring", " Rings")
    return [(0, name), (1, 0), (0, name), (0, plural), (0, "%s skill-up rate +50%%\n%s" % (area, NOTE))]


def build_record(template, icon_template, item_id, name, area):
    """A ring's English record: the guild ring's, with our id, texts and level 1, and the icon ring's icon."""
    if not fbs.strings(bytearray(template))[0].endswith("Ring"):
        raise RuntimeError("the guild ring record is not where expected")
    return build_from_texts(template, icon_template, item_id, texts(name, area))


def build_from_texts(template, icon_template, item_id, entries):
    """template with our id, level 1, the given text entries and the icon template's icon (pankration_exp_rings.py
    uses this too)."""
    rec = bytearray(template)
    struct.pack_into("<I", rec, 0x00, item_id)
    struct.pack_into("<H", rec, 0x10, 1)            # level 1 (the guild rings already are)
    table = bytearray(); heads = []; base = 4 + 8 * len(entries)
    for kind, value in entries:
        heads.append((base + len(table), kind))
        if kind == 1:
            table += struct.pack("<I", value)
        else:
            text = value.encode("latin-1") + b"\0"; text += b"\0" * (-len(text) % 4)
            table += struct.pack("<I", 1) + b"\0" * 24 + text
    blob = struct.pack("<I", len(entries)) + b"".join(struct.pack("<II", o, k) for o, k in heads) + table
    if 0x30 + len(blob) > ICON:
        raise ValueError("texts too long")
    rec[0x30:ICON] = b"\0" * (ICON - 0x30)
    rec[0x30:0x30 + len(blob)] = blob
    for source in (rec, icon_template):
        if struct.unpack_from("<I", source, ICON)[0] != ICON_SIZE or bytes(source[ICON + 4:ICON + 13]) != ICON_HEAD:
            raise RuntimeError("the icon is not where expected")
    icon = bytearray(icon_template[ICON:ICON + 4 + ICON_SIZE])
    icon[13:21] = ("%05d   " % item_id).encode("ascii")
    rec[ICON:ICON + len(icon)] = icon
    return bytes(rec)


def template(g, item_id):
    return gear.read_slot(fbs.gpath(g, TEMPLATE_FILE), item_id, TEMPLATE_FIRST).translate(gear.DEC)


def expected_records(g):
    """{item id: (English name, its record)} for every ring."""
    out = {}
    for item_id, name, area, base_id, icon_id, _, _ in RINGS:
        out[item_id] = (name, build_record(template(g, base_id), template(g, icon_id), item_id, name, area))
    return out


def apply(g, log=print, force=False):
    done = []
    for item_id, (name, record) in expected_records(g).items():
        if gear.ensure_records(g, item_id, name, BACKUP, record):
            done.append(name)
    if done:
        return "Pankration skill rings: %d of %d put in the game files." % (len(done), len(RINGS))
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
        print(apply(g) or "Pankration skill rings: already in place.")
    else:
        print("\n".join(restore(g)) or "nothing to restore")


if __name__ == "__main__":
    main()
