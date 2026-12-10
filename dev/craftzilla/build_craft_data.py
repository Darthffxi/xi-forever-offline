"""Craftzilla's data, from the server's own files and the kit's price lists.

    python dev/craftzilla/build_craft_data.py --server C:\\ffxi-local\\server [--app C:\\xifo-app]

Reads   <server>/sql/synth_recipes.sql, item_basic.sql, item_equipment.sql, scripts/enum/key_item.codegen.lua
        <kit>/ah_prices.json, ah_npc_prices.json, ah_famous_prices.json (through ah_sim.py's own pricing, at rate 1)
Writes  <kit>/craftzilla_items.json                 the launcher (which bag items and key items the app needs to hear about)
        <kit>/dev/armory/craft_items.json           xiforever.com's armory service (which items' icons it may show)
        <kit>/dev/craftzilla/craftzilla_data.lua    the game's side; then copied, with craftzilla_rules.lua, to
        <kit>/addons-src/craftzilla/data.lua, rules.lua                              the add-on (/craftzilla)
        <server>/modules/custom/lua/craftzilla_data.lua, craftzilla_rules.lua        the server's !craftzilla
        <server>/modules/custom/late/craftzilla.lua (from dev/craftzilla/craftzilla.lua)
        <app>/src/crafting/data.json                the XIFO app (with --app)

What is in it: every synthesis recipe of the era's content, the items they use and make (name, stack,
Rare / Ex, the lowest NPC or guild shop price, the auction house simulator's price), the key items some recipes need.
Run it again when the server's recipes or the kit's price files change.
(2026-12-10, Akiraheaven: "desynth stuff in the app craftzilla") the era's desynthesis recipes go in data.json as
"desynth" (same shape as "recipes") and their items in craftzilla_items.json / craft_items.json; the game's side
(craftzilla_data.lua) keeps synthesis only, with the items synthesis uses."""
import argparse
import datetime
import json
import os
import re
import shutil
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.abspath(os.path.join(HERE, "..", ".."))
CRAFTS = ["Woodworking", "Smithing", "Goldsmithing", "Clothcraft", "Leathercraft", "Bonecraft", "Alchemy", "Cooking"]
TAGS = ["", "ROTZ", "COP", "TOAU", "WOTG"]          # the content XI: Forever Offline can switch on (index 0 = base game)
FLAG_EX, FLAG_RARE, FLAG_NOAUCTION = 16384, 32768, 64
HQ_CRYSTAL_STEP = 142                                 # 4096 Fire Crystal -> 4238 Inferno Crystal, and so on


def split_values(text):
    """The fields of one SQL VALUES (...) tuple: commas outside quotes."""
    out, cur, quote, i = [], [], False, 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\" and i + 1 < len(text):
                cur.append(text[i + 1]); i += 2; continue
            if ch == "'":
                if text[i + 1:i + 2] == "'":
                    cur.append("'"); i += 2; continue
                quote = False
            else:
                cur.append(ch)
        elif ch == "'":
            quote = True
            cur.append("\x00")                      # marks a string field (so 'NULL' the text is not NULL the value)
        elif ch == ",":
            out.append("".join(cur).strip()); cur = []
        else:
            cur.append(ch)
        i += 1
    out.append("".join(cur).strip())
    return out


def rows_of(path):
    """(variables, [fields]) of a dump: SET @NAME = n lines and INSERT INTO ... VALUES (...) lines."""
    variables, rows = {}, []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("SET @"):
                m = re.match(r"SET @(\w+)\s*=\s*(\d+)", line)
                if m:
                    variables[m.group(1)] = int(m.group(2))
            elif line.startswith("INSERT INTO"):
                m = re.search(r"VALUES \((.*)\);", line)          # (a comment may follow the row)
                if m:
                    rows.append(split_values(m.group(1)))
    return variables, rows


def number(field, variables):
    """A numeric field: a number, a @VARIABLE, or flags joined with |."""
    total = 0
    for part in field.split("|"):
        part = part.strip()
        if part.startswith("@"):
            total |= variables[part[1:]]
        elif part and part != "NULL":
            total |= int(part)
    return total


def text(field):
    return None if field == "NULL" else field.lstrip("\x00")


def pretty(name):
    small = {"of", "the", "a", "an", "and", "in", "on", "to"}
    words = str(name or "").replace("_", " ").split()
    return " ".join(w if (i and w in small) else (w[:1].upper() + w[1:]) for i, w in enumerate(words))


def load_items(server):
    variables, rows = rows_of(os.path.join(server, "sql", "item_basic.sql"))
    items = {}
    for f in rows:
        items[int(f[0])] = {"name": text(f[2]), "short": text(f[3]), "stack": max(1, number(f[6], variables)), "flags": number(f[7], variables),
                            "ah": number(f[8], variables), "sell": number(f[9], variables)}
    # (2026-12-08, Zerikferil: Eye Drops 129 in the app, 519 in the game) Phoenix puts 213 vendor prices back to the
    # era's, in the live database; the app and the add-on have to pay the same (make_craft_prices.py item_rows does too)
    revert = os.path.join(server, "modules", "phoenix", "sql", "pre_rmt_basesell_vendor_revert.sql")
    if os.path.exists(revert):
        with open(revert, "r", encoding="utf-8", errors="replace") as handle:
            for price, itemid in re.findall(r"UPDATE item_basic SET baseSell = (\d+) WHERE itemid = (\d+)", handle.read()):
                if int(itemid) in items:
                    items[int(itemid)]["sell"] = int(price)
    _v, rows = rows_of(os.path.join(server, "sql", "item_equipment.sql"))
    for f in rows:
        item = items.get(int(f[0]))
        if item is not None:
            item["equip"] = (int(f[2]), int(f[3]), int(f[11]))          # level, ilevel, su_level
    return items


def auction_prices(items):
    """{item id: the auction house simulator's price at rate 1}, by ah_sim.py's own rules."""
    sys.modules.setdefault("mariadb", types.ModuleType("mariadb"))
    sys.path.insert(0, KIT)
    import ah_sim
    rows = [(i, it["name"], it["stack"], it["sell"], i if "equip" in it else None, *(it.get("equip") or (None, None, None)))
            for i, it in items.items() if it["ah"] > 0 and it["ah"] != 255]
    ah_sim.query = lambda conn, sql, params=(): rows
    ah_sim.out_of_era_scrolls = lambda conn, era: set()
    ah_sim.price_rate = lambda here=KIT: 1.0
    settings = ah_sim.load_settings(here=KIT) if "here" in ah_sim.load_settings.__code__.co_varnames else ah_sim.load_settings()
    made = ah_sim.eligible_items(None, settings, ah_sim.load_price_file(settings, KIT))
    return {int(i): int(it.fair) for i, it in made.items()}


def key_item_names(server):
    names = {}
    path = os.path.join(server, "scripts", "enum", "key_item.codegen.lua")
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            m = re.match(r"\s*([A-Z0-9_]+)\s*=\s*(\d+)\s*,", line)
            if m:
                names[int(m.group(2))] = pretty(m.group(1).lower())
    return names


def build(server):
    items = load_items(server)
    with open(os.path.join(KIT, "ah_npc_prices.json"), "r", encoding="utf-8-sig") as f:
        npc = {int(k): int(v) for k, v in json.load(f)["items"].items()}
    auction = auction_prices(items)
    kinames = key_item_names(server)
    _v, rows = rows_of(os.path.join(server, "sql", "synth_recipes.sql"))
    recipes, desynths, used, keys = [], [], set(), {}
    skipped = {"desynth content": 0, "content": 0, "unknown item": 0, "same item": 0}
    synth_used = set()
    for f in rows:
        rid, desynth, ki = int(f[0]), int(f[1]), int(f[2])
        levels = [int(x) for x in f[3:11]]
        crystal, hq_crystal = int(f[11]), int(f[12])
        ingredients = [int(x) for x in f[13:21] if int(x)]
        results, qty = [int(x) for x in f[21:25]], [int(x) for x in f[25:29]]
        tag = text(f[30]) or ""
        if desynth and tag not in TAGS:
            skipped["desynth content"] += 1; continue
        if tag not in TAGS:
            skipped["content"] += 1; continue
        if any(i not in items for i in ingredients + results + [crystal]) or not ingredients or not any(levels):
            skipped["unknown item"] += 1; continue
        if not desynth and len(ingredients) == 1 and ingredients[0] == results[0]:
            skipped["same item"] += 1; continue       # (the wedding ring re-synthesis: its own rule on the server)
        if hq_crystal != crystal + HQ_CRYSTAL_STEP:
            raise SystemExit(f"recipe {rid}: HQ crystal {hq_crystal} is not crystal {crystal} + {HQ_CRYSTAL_STEP}")
        skills = [[i, lv] for i, lv in enumerate(levels) if lv]
        (desynths if desynth else recipes).append([rid, ki, skills, crystal, ingredients, results, qty, TAGS.index(tag)])
        used.update(ingredients, results, [crystal, hq_crystal])
        if not desynth:
            synth_used.update(ingredients, results, [crystal, hq_crystal])
        if ki:
            keys[ki] = kinames.get(ki, f"Key item {ki}")
    out_items = {}
    for i in sorted(used):
        it = items[i]
        flags = (1 if it["flags"] & FLAG_RARE else 0) | (2 if it["flags"] & FLAG_EX else 0)
        shop = npc.get(i, 0)
        if shop and shop <= it["sell"]:
            shop = 0                                  # (as ah_sim: a shop price is only trusted above what an NPC pays)
        ah = 0 if (it["flags"] & (FLAG_NOAUCTION | FLAG_EX)) else auction.get(i, 0)
        out_items[i] = [pretty(it["short"] or it["name"]), it["stack"], flags, shop, ah, it["sell"]]   # the short name, as item lists show it
    recipes.sort(key=lambda r: (max(lv for _c, lv in r[2]), r[0]))
    desynths.sort(key=lambda r: (max(lv for _c, lv in r[2]), r[0]))
    data = {"v": 1, "built": datetime.date.today().isoformat(), "crafts": CRAFTS, "tags": TAGS, "hqCrystalStep": HQ_CRYSTAL_STEP,
            "items": out_items, "keyItems": keys, "recipes": recipes, "desynth": desynths}
    data["_synthItems"] = sorted(synth_used)
    return data, skipped


def lua_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(v, (list, tuple)):
        return "{" + ",".join(lua_value(x) for x in v) + "}"
    if isinstance(v, dict):
        return "{" + ",".join(f"[{lua_value(int(k) if str(k).isdigit() else k)}]={lua_value(x)}" for k, x in v.items()) + "}"
    raise TypeError(type(v))


def write_lua(data, path):
    """One statement per item and recipe (a single huge table constructor can run into LuaJIT's limits)."""
    lines = ["-- Craftzilla's data (made by dev/craftzilla/build_craft_data.py: do not edit by hand).",
             "-- items[id] = { name, stack, flags (1 Rare, 2 Ex), shop price, auction price, NPC sell price }",
             "-- recipes[n] = { id, key item, { { craft 0-7, level }, ... }, crystal, { ingredients }, { NQ, HQ1, HQ2, HQ3 }, { quantities }, tag }",
             "local items, recipes = {}, {}", "local function R(r) recipes[#recipes + 1] = r end"]
    lines += [f"items[{i}]={lua_value(v)}" for i, v in data["items"].items()]
    lines += [f"R{lua_value(r)}" for r in data["recipes"]]
    lines += ["return {", f"    v = {data['v']}, built = {lua_value(data['built'])}, hqCrystalStep = {data['hqCrystalStep']},",
              f"    crafts = {lua_value(data['crafts'])},", f"    tags = {lua_value(data['tags'])},",
              f"    keyItems = {lua_value(data['keyItems'])},", "    items = items, recipes = recipes,", "}", ""]
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", required=True)
    ap.add_argument("--app")
    args = ap.parse_args(argv)
    data, skipped = build(args.server)
    synth_items = set(data.pop("_synthItems"))
    compact = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    targets = []
    ids = sorted(int(i) for i in data["items"])
    with open(os.path.join(KIT, "craftzilla_items.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"about": "The items and key items Craftzilla's recipes know (dev/craftzilla/build_craft_data.py).",
                   "items": ids, "keys": sorted(int(k) for k in data["keyItems"])}, f, separators=(",", ":"))
    with open(os.path.join(KIT, "dev", "armory", "craft_items.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(ids, f, separators=(",", ":"))
    if args.app:
        os.makedirs(os.path.join(args.app, "src", "crafting"), exist_ok=True)
        targets.append(os.path.join(args.app, "src", "crafting", "data.json"))
    for path in targets:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(compact)
    write_lua(dict(data, items={i: v for i, v in data["items"].items() if i in synth_items}),
              os.path.join(HERE, "craftzilla_data.lua"))
    # The game's side reads the same data and rules: the add-on (addons-src/craftzilla) and the server's module
    # (modules/custom). dev/craftzilla holds the originals; the copies are made here so they cannot drift apart
    # (dev/craftzilla/test_craftzilla_game.py checks that they are the same files).
    copies = []
    addon = os.path.join(KIT, "addons-src", "craftzilla")
    if os.path.isdir(addon):
        copies += [("craftzilla_data.lua", os.path.join(addon, "data.lua")), ("craftzilla_rules.lua", os.path.join(addon, "rules.lua"))]
    custom = os.path.join(args.server, "modules", "custom")
    if os.path.isdir(os.path.join(custom, "lua")) and os.path.isdir(os.path.join(custom, "late")):
        copies += [("craftzilla_data.lua", os.path.join(custom, "lua", "craftzilla_data.lua")),
                   ("craftzilla_rules.lua", os.path.join(custom, "lua", "craftzilla_rules.lua")),
                   ("craftzilla.lua", os.path.join(custom, "late", "craftzilla.lua"))]
    for name, target in copies:
        if os.path.isfile(os.path.join(HERE, name)):
            shutil.copyfile(os.path.join(HERE, name), target)
            print("copied", name, "->", target)
    by_craft = [sum(1 for r in data["recipes"] if max(r[2], key=lambda s: s[1])[0] == c) for c in range(8)]
    shop = sum(1 for v in data["items"].values() if v[3])
    ah = sum(1 for v in data["items"].values() if v[4])
    print(f"{len(data['recipes'])} recipes, {len(data['desynth'])} desynthesis, {len(data['items'])} items ({shop} sold by NPCs or guilds, {ah} with an auction price), "
          f"{len(data['keyItems'])} key items, {len(compact) // 1024} KB")
    print("by craft: " + ", ".join(f"{n} {c}" for c, n in zip(CRAFTS, by_craft)))
    print("left out: " + ", ".join(f"{n} {k}" for k, n in skipped.items()))


if __name__ == "__main__":
    main(sys.argv[1:])
