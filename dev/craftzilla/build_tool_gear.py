"""Gear that helps fishing or crafting, for the XIFO app's Fish and Craft tabs (2026-12-04, TheGreatCacnea's suggestion;
Hurami: "yes absolutely and make sure to use the in-game gear icons").

Reads the server's own item data (sql/item_basic.sql, item_equipment.sql, item_mods.sql, item_latents.sql) and keeps the era gear
(armor 12000-15999, weapons 16000-18199, level 75 or less, no item level) that carries:
  FISH (127)                   fishing skill, as the game adds it (fishingutils GetEffectiveSkill)
  WOOD..COOK (128-135)         crafting skill for that craft, as the game adds it (synthutils getSynthDifficulty)
  SYNTH_ANTI_HQ_<craft> (144-151)  the guild craft rings: no HQ in that craft, success +1% (synthutils)
Writes
  <kit>/tool_gear.json                 the ids, for the launcher's card ("tools": what the character owns of them)
  <app>/src/crafting/toolGear.json     id -> name, slot mask, level, jobs mask, fish, craft[8], ring (craft index or -1)
Run:  python dev\\craftzilla\\build_tool_gear.py --server C:\\ffxi-local\\server --app C:\\xifo-app
"""
import argparse
import json
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CRAFT_MODS = {128: 0, 129: 1, 130: 2, 131: 3, 132: 4, 133: 5, 134: 6, 135: 7}   # Woodworking .. Cooking (the app's craft order)
RING_MODS = {144 + i: i for i in range(8)}
FISH = 127


# item_basic drops the apostrophes; these are the in-game names
OWNERS = ("Fisherman", "Angler", "Chef", "Carpenter", "Blacksmith", "Goldsmith", "Weaver", "Tanner", "Boneworker",
          "Alchemist", "Culinarian", "Smithy", "Smith", "Tailor", "Bonecrafter", "Fisher", "Carver")


# (2026-12-06) XI: Forever Offline's own items whose database name is not their in-game name
CUSTOM_NAMES = {23033: "Forever Pole", 23868: "Forever Track Pants"}


def pretty(name):
    small = {"of", "the", "a", "an", "and", "in", "on", "to"}
    words = str(name or "").replace("_", " ").split()
    words = [w if (i and w in small) else (w[:1].upper() + w[1:]) for i, w in enumerate(words)]
    if words and words[0].endswith("s") and words[0][:-1] in OWNERS:
        words[0] = words[0][:-1] + "'s"
    return " ".join(words)


# (2026-12-14, Pochy: "Crafting Torques (neck) & Kupo Shield were released for all crafting skills") gear from after the
# era that this world hands out anyway: the eight crafting torques (battlefield drops, custom/late/crafting_torques.lua),
# the Fisher's Torque (level 75 here: house_rules.py) and the Kupo Shield (a Pankration prize). id -> level in this world.
LATER_OK = {10925: 75, 10948: 70, 10949: 70, 10950: 70, 10951: 70, 10952: 70, 10953: 70, 10954: 70, 10955: 70, 26406: 1}


def in_era(item, level, ilevel):
    return (12000 <= item <= 15999 or 16000 <= item <= 18199) and level <= 75 and ilevel == 0


def build(server):
    names = {}
    for line in open(os.path.join(server, "sql", "item_basic.sql"), encoding="utf-8", errors="replace"):
        m = re.match(r"INSERT INTO `item_basic` VALUES \((\d+),\d+,'((?:[^'\\]|\\.)*)'", line)
        if m:
            names[int(m.group(1))] = m.group(2)
    equip = {}
    for line in open(os.path.join(server, "sql", "item_equipment.sql"), encoding="utf-8", errors="replace"):
        m = re.match(r"INSERT INTO `item_equipment` VALUES \((\d+),'(?:[^'\\]|\\.)*',(\d+),(\d+),(\d+),\d+,\d+,\d+,(\d+)", line)
        if m:
            equip[int(m.group(1))] = {"level": int(m.group(2)), "ilevel": int(m.group(3)), "jobs": int(m.group(4)), "slot": int(m.group(5))}
    # (2026-12-04, Hurami: "the shirt has a plus one fishing") XI: Forever Offline's own items live in
    # modules/custom/sql (the Forever Beta Shirt: Fishing +1): they count whatever their id
    custom, mod_lines = set(), [line for line in open(os.path.join(server, "sql", "item_mods.sql"), encoding="utf-8", errors="replace")]
    cleared, custom_mods = set(), []
    folder = os.path.join(server, "modules", "custom", "sql")
    for fn in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not fn.endswith(".sql"):
            continue
        for line in open(os.path.join(folder, fn), encoding="utf-8", errors="replace"):
            m = re.match(r"REPLACE INTO `item_basic` \([^)]*\) VALUES \((\d+),\d+,'((?:[^'\\]|\\.)*)'", line)
            if m:
                names[int(m.group(1))] = m.group(2)
                custom.add(int(m.group(1)))
            m = re.match(r"REPLACE INTO `item_equipment` \([^)]*\) VALUES \((\d+),'(?:[^'\\]|\\.)*',(\d+),(\d+),(\d+),\d+,\d+,\d+,(\d+)", line)
            if m:
                equip[int(m.group(1))] = {"level": int(m.group(2)), "ilevel": int(m.group(3)), "jobs": int(m.group(4)), "slot": int(m.group(5))}
            # (2026-12-06, silenthill27 / VirtualReality / tealeah_) the Pole, Patch, Track Pants and Gloves clear their mods
            # (DELETE ... WHERE itemId = n) and add them back with INSERT INTO: both forms count, and a cleared id keeps
            # only what its own file adds
            m = re.match(r"DELETE FROM `item_mods` WHERE `itemId` = (\d+)", line)
            if m:
                cleared.add(int(m.group(1)))
            if line.startswith(("REPLACE INTO `item_mods`", "INSERT INTO `item_mods`")):
                custom_mods.append(line.split("VALUES", 1)[1])
    gear = {}
    rows = [(line, False) for line in mod_lines] + [(line, True) for line in custom_mods]
    # (2026-12-08, Pochy: the Hocho was missing) a bonus that is on whenever the piece is worn is a latent effect with the
    # condition "equipped in slot" (40) in item_latents.sql (Hocho: Cooking +3 in the main hand). Other latents (skill
    # below 40...) depend on the character, so they are left out.
    latents = os.path.join(server, "sql", "item_latents.sql")
    if os.path.exists(latents):
        for item, mod, value, cond in re.findall(r"\((\d+),(\d+),(-?\d+),(\d+),\d+\)", open(latents, encoding="utf-8", errors="replace").read()):
            if int(cond) == 40:
                rows.append(("(%s,%s,%s)" % (item, mod, value), False))
    for line, own in rows:
        for item, mod, value in re.findall(r"\((\d+),(\d+),(-?\d+)\)", line):
            item, mod, value = int(item), int(mod), int(value)
            if item in cleared and not own:
                continue
            if mod != FISH and mod not in CRAFT_MODS and mod not in RING_MODS:
                continue
            e = equip.get(item)
            if e and item in LATER_OK:
                e = dict(e, level=LATER_OK[item])
            if not e or not (item in custom or item in LATER_OK or in_era(item, e["level"], e["ilevel"])) or item not in names:
                continue
            g = gear.setdefault(item, {"name": CUSTOM_NAMES.get(item) or pretty(names[item]), "slot": e["slot"], "level": e["level"], "jobs": e["jobs"],
                                       "fish": 0, "craft": [0] * 8, "ring": -1})
            if mod == FISH:
                g["fish"] += value
            elif mod in CRAFT_MODS:
                g["craft"][CRAFT_MODS[mod]] += value
            elif value > 0:
                g["ring"] = RING_MODS[mod]
    return {str(k): v for k, v in sorted(gear.items())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default=r"C:\ffxi-local\server")
    ap.add_argument("--app", default=r"C:\xifo-app")
    args = ap.parse_args()
    gear = build(args.server)
    with open(os.path.join(HERE, "tool_gear.json"), "w", encoding="utf-8") as f:
        json.dump(sorted(int(i) for i in gear), f)
    if os.path.isdir(os.path.join(args.app, "src", "crafting")):
        with open(os.path.join(args.app, "src", "crafting", "toolGear.json"), "w", encoding="utf-8") as f:
            json.dump(gear, f, separators=(",", ":"))
    print(f"{len(gear)} pieces: " + ", ".join(g["name"] for g in gear.values()))


if __name__ == "__main__":
    main()
