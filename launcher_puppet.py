"""Automatons of squad Puppetmasters, for the launcher's Squad tab (no GUI code here, so it can be tested on its own).

The server's modules/custom/lua/squad_puppet.lua (from Levi Masterson's squad_puppet.lua) gives a squad mate whose
main job is Puppetmaster a real automaton and keeps her setup in character variables. This file reads and writes the
same variables and works a setup out by the same rules, so the launcher shows what the game will use:

  SQUAD_PUPS_<mate id>          0 = the preset of her Role, 1 = her own setup, 2.. = a preset you chose
  SQUAD_PUPF_<mate id> / PUPH   frame id (32..35) / head id (1..6) of her own setup
  SQUAD_PUPA_<mate id>_<1..12>  the attachments of her own setup (attachment ids, 8449..)
  SQUAD_PUPM_<mate id>          maneuvers as digits (1 fire .. 8 dark, up to three); 0 = the preset's, 9 = none
  SQUAD_PUP_OFF                 1 = this character's Puppetmasters call no automaton

Rules, as on the server: attachments are given to the squad like gear (squad_unlock holds the item you trade; what
the character itself has unlocked counts too; "Squad gets all gear" gives them all), only this world's era (the
later ones need Seekers of Adoulin switched on), and the other frames and heads from the mate's own level 10.

The map server keeps a character's variables in memory, so squad_puppet.lua reads these from the database again
every 20 seconds (PU.refresh). That read renews only the rows it finds, so a variable is set to 0 here and its row is
never deleted. Works with any DB-API connection that uses '?' placeholders (mariadb, or sqlite3 in tests).
"""
import os
import re

import launcher_squad as sq

JOB = 18        # Puppetmaster
PART_ITEM = 0x2000      # a frame's or head's item id is this plus its id (8224 Harlequin Frame, 8193 Harlequin Head)
ELEMENTS = ["fire", "ice", "wind", "earth", "thunder", "water", "light", "dark"]
ELEMENT_LABELS = [e.title() for e in ELEMENTS]
SLOTS = 12
LIVE_SECONDS = 20       # squad_puppet.lua PU.KEEP_SECS: how soon a mate who is out follows what is saved here

# ---- the game's data, as in squad_puppet.lua (dev/launcher-tests/test_puppet.py checks the two against each other) ----
# a frame or head: (id, element capacity packed 4 bits each: fire, ice, wind, earth, thunder, water, light, dark)
# an attachment:   id: (name, its element's capacity packed the same way, the item you trade, came after the era)
FRAMES = {
    "harlequin": (32, 858993459),
    "valoredge": (33, 590562084),
    "sharpshot": (34, 590623779),
    "stormwaker": (35, 1127428674),
}
FRAME_ORDER = ["harlequin", "valoredge", "sharpshot", "stormwaker"]
HEADS = {
    "harlequin": (1, 2236962),
    "valoredge": (2, 33698307),
    "sharpshot": (3, 35783427),
    "stormwaker": (4, 540025392),
    "soulsoother": (5, 53486128),
    "spiritreaver": (6, 808460848),
}
HEAD_ORDER = ["harlequin", "valoredge", "sharpshot", "stormwaker", "soulsoother", "spiritreaver"]
ATTACH = {
    8449: ("strobe", 1, 2238, False), 8450: ("tension_spring", 1, 2239, False), 8451: ("inhibitor", 1, 2240, False),
    8452: ("tension_spring_ii", 2, 2241, False), 8453: ("attuner", 2, 2322, False),
    8454: ("reactive_shield", 1, 2347, False), 8455: ("flame_holder", 1, 2409, False),
    8456: ("heat_capacitor", 1, 3307, True), 8457: ("strobe_ii", 2, 9032, True),
    8458: ("tension_spring_iii", 3, 9033, True), 8459: ("inhibitor_ii", 2, 9065, True),
    8460: ("tension_spring_iv", 4, 9131, True), 8461: ("heat_capacitor_ii", 2, 9132, True),
    8462: ("speedloader", 1, 9229, True), 8463: ("speedloader_ii", 2, 9230, True),
    8464: ("ten._spring_v", 5, 9880, True), 8465: ("magniplug", 1, 9885, True),
    8466: ("magniplug_ii", 2, 9886, True), 8481: ("mana_booster", 32, 2242, False),
    8482: ("loudspeaker", 16, 2243, False), 8483: ("scanner", 16, 2244, False),
    8484: ("loudspeaker_ii", 32, 2245, False), 8485: ("tactical_processor", 16, 2323, False),
    8486: ("tranquilizer", 16, 2348, False), 8487: ("ice_maker", 16, 2410, False),
    8488: ("power_cooler", 32, 3308, True), 8489: ("loudspeaker_iii", 48, 9034, True),
    8490: ("tranquilizer_ii", 32, 9035, True), 8491: ("amplifier", 32, 9066, True),
    8492: ("loudspeaker_iv", 64, 9133, True), 8493: ("tranquilizer_iii", 48, 9134, True),
    8494: ("amplifier_ii", 48, 9135, True), 8495: ("loudspeaker_v", 80, 9881, True),
    8496: ("tranquilizer_iv", 64, 9882, True), 8497: ("arcanoclutch", 16, 9887, True),
    8498: ("arcanoclutch_ii", 32, 9888, True), 8513: ("accelerator", 512, 2246, False),
    8514: ("scope", 256, 2247, False), 8515: ("pattern_reader", 256, 2248, False),
    8516: ("accelerator_ii", 768, 2249, False), 8517: ("drum_magazine", 512, 2324, False),
    8518: ("turbo_charger", 512, 2349, False), 8519: ("replicator", 256, 2411, False),
    8520: ("barrage_turbine", 512, 3309, True), 8521: ("turbo_charger_ii", 768, 2415, True),
    8522: ("accelerator_iii", 1024, 9037, True), 8523: ("scope_ii", 512, 9036, True),
    8524: ("repeater", 512, 9067, True), 8525: ("accelerator_iv", 1280, 9136, True),
    8526: ("scope_iii", 768, 9137, True), 8527: ("scope_iv", 1024, 9884, True),
    8528: ("truesights", 256, 9889, True), 8545: ("shock_absorber", 4096, 2250, False),
    8546: ("armor_plate", 8192, 2251, False), 8547: ("analyzer", 4096, 2252, False),
    8548: ("armor_plate_ii", 12288, 2253, False), 8549: ("equalizer", 8192, 2325, False),
    8550: ("schurzen", 4096, 2350, False), 8551: ("hammermill", 4096, 2412, False),
    8552: ("barrier_module_ii", 8192, 3310, True), 8553: ("shock_absorber_ii", 8192, 9038, True),
    8554: ("armor_plate_iii", 16384, 9039, True), 8555: ("barrier_module", 4096, 9068, True),
    8556: ("armor_plate_iv", 20480, 9138, True), 8557: ("shock_absorber_iii", 12288, 9139, True),
    8577: ("stabilizer", 65536, 2254, False), 8578: ("volt_gun", 65536, 2255, False),
    8579: ("heat_seeker", 65536, 2256, False), 8580: ("stabilizer_ii", 131072, 2257, False),
    8581: ("target_marker", 131072, 2326, False), 8582: ("dynamo", 131072, 2351, False),
    8583: ("coiler", 131072, 2413, True), 8584: ("galvanizer", 131072, 3311, True),
    8585: ("stabilizer_iii", 196608, 9040, True), 8586: ("coiler_ii", 196608, 9041, True),
    8587: ("dynamo_ii", 196608, 9069, True), 8588: ("stabilizer_iv", 262144, 9140, True),
    8589: ("dynamo_iii", 262144, 9141, True), 8590: ("stabilizer_v", 327680, 9883, True),
    8609: ("mana_jammer", 2097152, 2258, False), 8610: ("heatsink", 1048576, 2259, False),
    8611: ("stealth_screen", 1048576, 2260, False), 8612: ("mana_jammer_ii", 3145728, 2261, False),
    8613: ("mana_channeler", 2097152, 2327, False), 8614: ("condenser", 1048576, 2352, False),
    8615: ("steam_jacket", 1048576, 2414, True), 8616: ("percolator", 1048576, 3312, True),
    8617: ("mana_jammer_iii", 4194304, 9042, True), 8618: ("stealth_screen_ii", 2097152, 9043, True),
    8619: ("resister", 1048576, 9070, True), 8620: ("resister_ii", 2097152, 9071, True),
    8621: ("mana_jammer_iv", 5242880, 9142, True), 8622: ("mana_channeler_ii", 3145728, 9233, True),
    8641: ("auto-repair_kit", 33554432, 2262, False), 8642: ("flashbulb", 33554432, 2263, False),
    8643: ("damage_gauge", 16777216, 2264, False), 8644: ("auto-repair_kit_ii", 50331648, 2265, False),
    8645: ("eraser", 33554432, 2328, False), 8646: ("optic_fiber", 16777216, 2353, False),
    8648: ("vivi-valve", 33554432, 3313, True), 8649: ("vivi-valve_ii", 50331648, 2416, True),
    8650: ("auto-repair_kit_iii", 67108864, 9044, True), 8651: ("arcanic_cell", 16777216, 9072, True),
    8652: ("arcanic_cell_ii", 33554432, 9073, True), 8653: ("auto-repair_kit_iv", 83886080, 9143, True),
    8654: ("optic_fiber_ii", 33554432, 9234, True), 8655: ("damage_gauge_ii", 33554432, 9280, True),
    8673: ("mana_tank", 536870912, 2266, False), 8674: ("mana_converter", 536870912, 2267, False),
    8675: ("mana_conserver", 268435456, 2268, False), 8676: ("mana_tank_ii", 805306368, 2269, False),
    8677: ("smoke_screen", 536870912, 2329, False), 8678: ("economizer", 268435456, 2354, False),
    8680: ("disruptor", 536870912, 3314, True), 8681: ("mana_tank_iii", 1073741824, 9045, True),
    8682: ("regulator", 805306368, 9074, True), 8683: ("mana_tank_iv", 1342177280, 9144, True),
}
PRESETS = {
    "melee": {"frame": "valoredge", "head": "valoredge", "maneuvers": ["fire", "thunder", "wind"],
               "attach": ["tension_spring_ii", "tension_spring", "attuner", "inhibitor", "turbo_charger",
                          "stabilizer_ii", "dynamo", "stabilizer", "armor_plate_ii", "auto-repair_kit_ii",
                          "flame_holder", "accelerator", "heat_seeker", "armor_plate", "auto-repair_kit",
                          "shock_absorber", "volt_gun", "heatsink", "optic_fiber", "target_marker", "scope"]},
    "tank": {"frame": "valoredge", "head": "valoredge", "maneuvers": ["fire", "earth", "light"],
               "attach": ["strobe", "armor_plate_ii", "armor_plate", "shock_absorber", "schurzen",
                          "auto-repair_kit_ii", "auto-repair_kit", "mana_jammer", "heatsink", "reactive_shield",
                          "tension_spring_ii", "stabilizer_ii", "equalizer", "analyzer", "hammermill", "flashbulb",
                          "stabilizer", "attuner", "turbo_charger", "optic_fiber", "accelerator"]},
    "ranged": {"frame": "sharpshot", "head": "sharpshot", "maneuvers": ["wind", "thunder", "fire"],
               "attach": ["scope", "drum_magazine", "turbo_charger", "accelerator", "stabilizer_ii", "stabilizer",
                          "dynamo", "heat_seeker", "tension_spring_ii", "tension_spring", "attuner",
                          "flame_holder", "target_marker", "stealth_screen", "auto-repair_kit", "armor_plate",
                          "heatsink", "optic_fiber", "pattern_reader", "replicator", "inhibitor"]},
    "healer": {"frame": "stormwaker", "head": "soulsoother", "maneuvers": ["light", "light", "dark"],
               "attach": ["damage_gauge", "optic_fiber", "eraser", "auto-repair_kit", "mana_tank_ii",
                          "mana_conserver", "mana_booster", "tactical_processor", "stealth_screen", "heatsink",
                          "mana_jammer", "armor_plate", "mana_tank", "economizer", "tranquilizer",
                          "shock_absorber", "accelerator", "flashbulb", "condenser", "loudspeaker"]},
    "nuker": {"frame": "stormwaker", "head": "spiritreaver", "maneuvers": ["ice", "ice", "dark"],
               "attach": ["loudspeaker_ii", "loudspeaker", "tranquilizer", "mana_booster", "ice_maker",
                          "mana_tank_ii", "mana_tank", "mana_conserver", "economizer", "mana_channeler",
                          "stealth_screen", "optic_fiber", "scanner", "tactical_processor", "condenser",
                          "heatsink", "mana_jammer", "armor_plate", "accelerator", "mana_converter"]},
    "mage": {"frame": "stormwaker", "head": "stormwaker", "maneuvers": ["ice", "light", "dark"],
               "attach": ["mana_booster", "loudspeaker_ii", "tactical_processor", "tranquilizer", "scanner",
                          "damage_gauge", "optic_fiber", "mana_tank_ii", "mana_conserver", "economizer",
                          "mana_jammer", "stealth_screen", "loudspeaker", "heatsink", "condenser", "mana_tank",
                          "armor_plate", "shock_absorber", "accelerator", "ice_maker"]},
    "harlequin": {"frame": "harlequin", "head": "harlequin", "maneuvers": ["fire", "wind", "light"],
               "attach": ["tension_spring_ii", "attuner", "loudspeaker", "mana_booster", "accelerator",
                          "turbo_charger", "armor_plate", "shock_absorber", "stabilizer_ii", "auto-repair_kit",
                          "damage_gauge", "mana_tank", "stabilizer", "tension_spring", "heatsink", "scope",
                          "mana_conserver", "tranquilizer"]},
}
PRESET_ORDER = ["melee", "tank", "ranged", "healer", "nuker", "mage", "harlequin"]
ROLE_PRESET = {"auto": "melee", "damage": "melee", "healer": "healer", "support": "mage", "tank": "tank"}
PART_LEVEL = 10

# The presets, the Role each belongs to and the level for the other frames and heads above are the built-in copy:
# rules(server_dir) reads them from the server's own squad_puppet.lua when it is there, so a change made in that file
# shows here too.

_BY_NAME = {row[0]: item_id for item_id, row in ATTACH.items()}
BY_TRADE = {row[2]: item_id for item_id, row in ATTACH.items()}
ATTACH_ORDER = sorted(ATTACH)


def nibble(slots, element):
    """The capacity of element 1..8 in a packed number."""
    return (int(slots) >> (4 * (element - 1))) & 15


def attach_element(item_id):
    """(element 1..8, what it costs) of an attachment; (0, 0) for anything else."""
    row = ATTACH.get(item_id)
    if not row:
        return 0, 0
    for element in range(1, 9):
        cost = nibble(row[1], element)
        if cost:
            return element, cost
    return 0, 0


def capacity(frame, head):
    f = FRAMES.get(frame, FRAMES["harlequin"])[1]
    h = HEADS.get(head, HEADS["harlequin"])[1]
    return [nibble(f, e) + nibble(h, e) for e in range(1, 9)]


def used(items):
    out = [0] * 8
    for item_id in items:
        element, cost = attach_element(item_id)
        if element:
            out[element - 1] += cost
    return out


_ROMAN = {"i", "ii", "iii", "iv", "v", "vi"}


def pretty(name):
    """'auto-repair_kit_ii' -> 'Auto-Repair Kit II'."""
    words = []
    for word in str(name).replace("_", " ").split():
        words.append(word.upper() if word.lower() in _ROMAN else "-".join(p[:1].upper() + p[1:] for p in word.split("-")))
    return " ".join(words)


def part_name(item_id):
    row = ATTACH.get(item_id)
    return pretty(row[0]) if row else f"attachment {item_id}"


def fit_reason(frame, head, items, item_id):
    """The way the map server checks an attachment: None when it fits, else the reason."""
    if item_id not in ATTACH:
        return "not an attachment"
    if item_id in items:
        return "already on"
    if len(items) >= SLOTS:
        return f"all {SLOTS} slots are full"
    element, cost = attach_element(item_id)
    have, room = used(items)[element - 1], capacity(frame, head)[element - 1]
    if have + cost > room:
        return f"not enough {ELEMENTS[element - 1]} capacity ({have} of {room} used, it needs {cost})"
    return None


# ---------------------------------------------------------------- the presets, from the server's own file
def _block(text, start):
    """The text between the braces that open at `start` (a regular expression ending in the opening brace)."""
    m = re.search(start, text)
    if not m:
        return None
    depth, i = 1, m.end()
    while i < len(text) and depth:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return text[m.end():i - 1] if depth == 0 else None


def read_server_rules(server_dir):
    """PU.PRESETS, PU.PRESET_ORDER, PU.ROLE_PRESET and PU.PART_LEVEL from the server's squad_puppet.lua, or None when
    the file is missing or anything in it is not what this file knows (then the built-in copy is used)."""
    path = os.path.join(server_dir or "", "modules", "custom", "lua", "squad_puppet.lua")
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = re.sub(r"--[^\n]*", "", f.read())       # (no name in these tables holds two dashes)
    except OSError:
        return None
    try:
        block = _block(text, r"PU\.PRESETS\s*=\s*\{")
        presets, i = {}, 0
        while True:
            m = re.compile(r"\s*,?\s*(\w+)\s*=\s*\{").match(block, i)
            if not m:
                break
            depth, j = 1, m.end()
            while j < len(block) and depth:
                depth += {"{": 1, "}": -1}.get(block[j], 0)
                j += 1
            entry = block[m.end():j - 1]
            frame = re.search(r"frame\s*=\s*'(\w+)'", entry).group(1)
            head = re.search(r"head\s*=\s*'(\w+)'", entry).group(1)
            maneuvers = re.findall(r"'([^']+)'", _block(entry, r"maneuvers\s*=\s*\{"))
            attach = re.findall(r"'([^']+)'", _block(entry, r"attach\s*=\s*\{"))
            presets[m.group(1)] = {"frame": frame, "head": head, "maneuvers": maneuvers, "attach": attach}
            i = j
        order = re.findall(r"'([^']+)'", _block(text, r"PU\.PRESET_ORDER\s*=\s*\{"))
        roles = dict(re.findall(r"(\w+)\s*=\s*'(\w+)'", _block(text, r"PU\.ROLE_PRESET\s*=\s*\{")))
        level = int(re.search(r"PU\.PART_LEVEL\s*=\s*(\d+)", text).group(1))
        keep = re.search(r"PU\.KEEP_SECS\s*=\s*(\d+)", text)
    except (AttributeError, TypeError, ValueError):
        return None
    good = bool(presets) and bool(order) and all(name in presets for name in order) and len(order) == len(presets)
    for preset in presets.values():
        good = (good and preset["frame"] in FRAMES and preset["head"] in HEADS and len(preset["maneuvers"]) <= 3
                and all(e in ELEMENTS for e in preset["maneuvers"]) and all(a in _BY_NAME for a in preset["attach"]))
    good = good and all(roles.get(role) in presets for role in sq.ROLES) and 1 <= level <= 99
    if not good:
        return None
    return {"presets": presets, "order": order, "role_preset": roles, "part_level": level, "source": "server",
            "live_seconds": int(keep.group(1)) if keep else LIVE_SECONDS}


def rules(server_dir=None):
    """The presets and levels in force: the server's own when its file can be read, else the built-in copy."""
    found = read_server_rules(server_dir) if server_dir else None
    return found or {"presets": PRESETS, "order": list(PRESET_ORDER), "role_preset": dict(ROLE_PRESET),
                     "part_level": PART_LEVEL, "source": "built-in", "live_seconds": LIVE_SECONDS}


# ---------------------------------------------------------------- the database
def var(mate_id, part, n=None):
    return f"SQUAD_PUP{part}_{int(mate_id)}" + (f"_{int(n)}" if n is not None else "")


def write_var(conn, charid, name, value):
    """Sets a character variable. A 0 is written, not deleted: see the top of this file."""
    sq._run(conn, "REPLACE INTO char_vars (charid, varname, value) VALUES (?, ?, ?)", (int(charid), name, int(value)))


def read_vars(conn, charid, mate_id):
    """What is saved for one mate: {'S', 'F', 'H', 'M': numbers, 'A': twelve attachment ids (0 = empty)}."""
    # (the _ is LIKE's any-one-character: a few names too many may come back, and only the exact ones are used)
    rows = sq._all(conn, "SELECT varname, value FROM char_vars WHERE charid = ? AND varname LIKE ?", (int(charid), "SQUAD_PUP%"))
    have = {str(name): int(value or 0) for name, value in rows}
    return {"S": have.get(var(mate_id, "S"), 0), "F": have.get(var(mate_id, "F"), 0), "H": have.get(var(mate_id, "H"), 0),
            "M": have.get(var(mate_id, "M"), 0), "A": [have.get(var(mate_id, "A", n), 0) for n in range(1, SLOTS + 1)]}


def is_on(conn, charid):
    rows = sq._all(conn, "SELECT value FROM char_vars WHERE charid = ? AND varname = 'SQUAD_PUP_OFF'", (int(charid),))
    return not (rows and int(rows[0][0] or 0) == 1)


def set_on(conn, charid, on):
    write_var(conn, charid, "SQUAD_PUP_OFF", 0 if on else 1)


def squad_parts(conn, charid):
    """The attachments this character's squad was given (traded to a mate, or !squad give)."""
    rows = sq._all(conn, "SELECT itemid FROM squad_unlock WHERE charid = ? AND itemid < 60000", (int(charid),))
    return {BY_TRADE[int(r[0])] for r in rows if int(r[0]) in BY_TRADE}


def own_parts(conn, charid):
    """The attachments the character itself has unlocked for its own automaton (char_pet.unlocked_attachments: the
    heads byte, the frames byte, two unused bytes, then 256 bits, one per attachment id & 0xFF)."""
    try:
        rows = sq._all(conn, "SELECT unlocked_attachments FROM char_pet WHERE charid = ?", (int(charid),))
        blob = bytes(rows[0][0]) if rows and rows[0][0] else b""
    except Exception:       # (a database without that table: none)
        return set()
    if len(blob) < 36:
        return set()
    bits = blob[4:36]
    return {item_id for item_id in ATTACH if bits[(item_id & 0xFF) >> 3] & (1 << ((item_id & 0xFF) % 8))}


def later_allowed(rates):
    """Attachments from after the era may be used: squad.lua squadContentOn('soa')."""
    def on(key, default):
        try:
            return int((rates or {}).get(key, default) or 0) != 0
        except (TypeError, ValueError):
            return bool(default)
    return (not on("main.RESTRICT_CONTENT", 1)) or on("main.ENABLE_SOA", 0)


# ---------------------------------------------------------------- the setup in force
def context(conn, charid, mate, free, later):
    """What this world and this squad allow for one mate: her own level, the two switches, and what the squad has."""
    owned = set() if free else squad_parts(conn, charid) | own_parts(conn, charid)
    return {"level": sq.job_level(mate, mate["mjob"]), "free": bool(free), "later": bool(later), "owned": owned}


def has(ctx, item_id):
    return item_id in ATTACH and (ctx["free"] or item_id in ctx["owned"])


def part_allowed(name, ctx, R):
    return name == "harlequin" or ctx["free"] or ctx["level"] >= R["part_level"]


def attach_why(frame, head, items, item_id, ctx):
    """(None, None) when the attachment may go on, else a code ('later', 'locked', 'fit') and the words for it."""
    row = ATTACH.get(item_id)
    if not row:
        return "fit", "not an attachment"
    if row[3] and not ctx["later"]:
        return "later", "it is from after this world's era"
    if not has(ctx, item_id):
        return "locked", "your squad does not have one yet (trade one to a squad mate)"
    why = fit_reason(frame, head, items, item_id)
    return ("fit", why) if why else (None, None)


def settle(wanted, ctx, R):
    """What a wanted setup {'frame', 'head', 'attach': ids} really is here: the frame and head her level allows and the
    attachments that are allowed and fit, in order. Returns frame, head, items, held (a part was held back), left."""
    frame = wanted.get("frame") if wanted.get("frame") in FRAMES else "harlequin"
    head = wanted.get("head") if wanted.get("head") in HEADS else "harlequin"
    held = False
    if not part_allowed(frame, ctx, R):
        frame, held = "harlequin", True
    if not part_allowed(head, ctx, R):
        head, held = "harlequin", True
    items, left = [], []
    for item_id in wanted.get("attach", []):
        code, words = attach_why(frame, head, items, item_id, ctx)
        if code is None:
            items.append(item_id)
        else:
            left.append((item_id, code, words))
    return frame, head, items, held, left


def preset_wanted(name, R):
    p = R["presets"].get(name) or R["presets"][R["order"][0]]
    return {"frame": p["frame"], "head": p["head"], "attach": [_BY_NAME[a] for a in p["attach"] if a in _BY_NAME],
            "maneuvers": [ELEMENTS.index(e) + 1 for e in p["maneuvers"] if e in ELEMENTS]}


def pack_maneuvers(elements):
    elements = [int(e) for e in elements if 1 <= int(e) <= 8][:3]
    return int("".join(str(e) for e in elements)) if elements else 9


def unpack_maneuvers(value):
    if value == 9 or value <= 0:
        return []
    return [int(d) for d in str(int(value)) if "1" <= d <= "8"][:3]


def _name_of(table, part_id):
    for name, row in table.items():
        if row[0] == part_id:
            return name
    return "harlequin"


def record(conn, charid, mate, ctx, R):
    """The setup in force for one mate, as squad_puppet.lua PU.record works it out:
    {'frame', 'head' (names), 'attach' (ids), 'maneuvers' (elements 1..8), 'man_from' ('preset', 'own', 'off'),
     'custom', 'preset' (the one followed, None with her own setup), 'chosen', 'role_preset', 'held', 'left', 'level'}"""
    saved = read_vars(conn, charid, mate["id"])
    # (2026-12-08) the server no longer reads a mate's Role (squad_puppet.lua PU.roleOf answers 'auto'): the preset a
    # mate follows without a choice of its own is the default one, whatever SQUAD_AI_ still holds
    role = "auto"
    role_preset = R["role_preset"].get(role) or R["order"][0]
    state, preset = saved["S"], None
    if state == 1:
        wanted = {"frame": _name_of(FRAMES, saved["F"]), "head": _name_of(HEADS, saved["H"]),
                  "attach": [a for a in saved["A"] if a > 0]}
    else:
        chosen = R["order"][state - 2] if 2 <= state < len(R["order"]) + 2 else None
        preset = chosen or role_preset
        wanted = preset_wanted(preset, R)
    frame, head, items, held, left = settle(wanted, ctx, R)
    rec = {"frame": frame, "head": head, "attach": items, "held": held, "left": left, "custom": state == 1,
           "preset": preset, "chosen": state != 1 and 2 <= state < len(R["order"]) + 2, "role_preset": role_preset,
           "role": role, "level": ctx["level"], "saved": saved}
    if saved["M"] == 0:
        rec["maneuvers"], rec["man_from"] = preset_wanted(preset or role_preset, R)["maneuvers"], "preset"
    elif saved["M"] == 9:
        rec["maneuvers"], rec["man_from"] = [], "off"
    else:
        rec["maneuvers"], rec["man_from"] = unpack_maneuvers(saved["M"]), "own"
    return rec


def part_state(rec, ctx, item_id):
    """What an attachment is to this setup: 'on', 'locked' (the squad has none), 'full', 'cap' (no room of its
    element) or 'fits'."""
    if item_id in rec["attach"]:
        return "on"
    if not has(ctx, item_id):
        return "locked"
    if len(rec["attach"]) >= SLOTS:
        return "full"
    element, cost = attach_element(item_id)
    if used(rec["attach"])[element - 1] + cost > capacity(rec["frame"], rec["head"])[element - 1]:
        return "cap"
    return "fits"


_RANK = {"on": 1, "fits": 2, "cap": 3, "full": 3, "locked": 4}


def part_rows(rec, ctx, element=0, text=""):
    """The list an attachment is added from: (id, name, element, cost, state), what is on first, then what fits, what
    needs room, and last what the squad does not have. Later attachments only where this world allows them."""
    needle = str(text or "").strip().lower()
    rows = []
    for item_id in ATTACH_ORDER:
        if ATTACH[item_id][3] and not ctx["later"]:
            continue
        el, cost = attach_element(item_id)
        name = part_name(item_id)
        if (element and el != element) or (needle and needle not in name.lower()):
            continue
        rows.append((item_id, name, el, cost, part_state(rec, ctx, item_id)))
    rows.sort(key=lambda r: (_RANK[r[4]], r[0]))
    return rows


def state_text(rec, row):
    """A row's state in a few words."""
    _id, _name, element, cost, state = row
    if state == "cap":
        free = capacity(rec["frame"], rec["head"])[element - 1] - used(rec["attach"])[element - 1]
        return f"needs {cost} {ELEMENT_LABELS[element - 1]}, {max(0, free)} free"
    return {"on": "attached", "fits": "fits", "full": "all 12 slots are used", "locked": "your squad has none yet"}[state]


def why_text(rec, row, who):
    """The same in a full sentence, for the row that is selected."""
    item_id, name, element, cost, state = row
    label = ELEMENT_LABELS[element - 1]
    if state == "on":
        return f"On {who}'s automaton."
    if state == "fits":
        return f"{name} fits: {label} capacity {cost}."
    if state == "full":
        return "All 12 slots are used: take an attachment off first."
    if state == "cap":
        have, room = used(rec["attach"])[element - 1], capacity(rec["frame"], rec["head"])[element - 1]
        return (f"Not enough {label} capacity: {have} of {room} used, {name} needs {cost}. Take a {label} attachment "
                f"off, or choose a frame or head with more {label}.")
    return (f"Your squad does not have {name} yet. In the game, trade one to a squad mate (or !squad give): every "
            "Puppetmaster of the squad can attach it then.")


# ---------------------------------------------------------------- changes (saved right away)
def _save_own(conn, charid, mate_id, frame, head, items):
    write_var(conn, charid, var(mate_id, "S"), 1)
    write_var(conn, charid, var(mate_id, "F"), FRAMES[frame][0])
    write_var(conn, charid, var(mate_id, "H"), HEADS[head][0])
    for n in range(1, SLOTS + 1):
        write_var(conn, charid, var(mate_id, "A", n), items[n - 1] if n <= len(items) else 0)


def _clear_own(conn, charid, mate_id):
    for part in ("F", "H"):
        write_var(conn, charid, var(mate_id, part), 0)
    for n in range(1, SLOTS + 1):
        write_var(conn, charid, var(mate_id, "A", n), 0)


def _own_from(conn, charid, mate_id, rec):
    """Her own setup starts from what is in force now; the maneuvers of the preset stay as they were."""
    if not rec["custom"] and rec["saved"]["M"] == 0:
        write_var(conn, charid, var(mate_id, "M"), pack_maneuvers(rec["maneuvers"]))
    return rec["frame"], rec["head"], list(rec["attach"])


def maneuver_text(elements):
    return ", ".join(ELEMENT_LABELS[e - 1] for e in elements) if elements else "none"


def change(conn, charid, mate, rec, ctx, R, verb, value=None):
    """One change to a mate's setup, as squad_puppet.lua PU.change makes it. verb: 'reset', 'preset' (a name, or
    'role'), 'frame', 'head' (a name), 'attach', 'detach' (an attachment id, or 'all'), 'maneuvers' (a list of
    elements 1..8, or 'off', or 'preset'). Returns (ok, the words for the player)."""
    mate_id, name = mate["id"], mate["name"]
    if verb == "preset" and value == "role":
        verb = "reset"
    if verb == "reset":
        write_var(conn, charid, var(mate_id, "S"), 0)
        write_var(conn, charid, var(mate_id, "M"), 0)
        _clear_own(conn, charid, mate_id)
        return True, f"{name}'s automaton uses the default again (the {rec['role_preset']} preset)."
    if verb == "preset":
        if value not in R["order"]:
            return False, "Presets: role " + " ".join(R["order"])
        write_var(conn, charid, var(mate_id, "S"), R["order"].index(value) + 2)
        write_var(conn, charid, var(mate_id, "M"), 0)
        _clear_own(conn, charid, mate_id)
        return True, f"{name}'s automaton follows the {value} preset."
    if verb in ("frame", "head"):
        table = FRAMES if verb == "frame" else HEADS
        if value not in table:
            return False, f"{verb}: " + " ".join(FRAME_ORDER if verb == "frame" else HEAD_ORDER)
        if not part_allowed(value, ctx, R):
            return False, (f"{name} is level {rec['level']}: the {pretty(value)} {verb} is for level {R['part_level']} "
                           "and up (the Harlequin until then).")
        frame, head, items = _own_from(conn, charid, mate_id, rec)
        frame, head = (value, head) if verb == "frame" else (frame, value)
        kept, dropped = [], []
        for item_id in items:
            (kept if fit_reason(frame, head, kept, item_id) is None else dropped).append(item_id)
        _save_own(conn, charid, mate_id, frame, head, kept)
        off = (" No longer fits, taken off: " + ", ".join(part_name(i) for i in dropped) + ".") if dropped else ""
        return True, f"{name}: {pretty(value)} {verb}.{off}"
    if verb == "attach":
        item_id = int(value)
        code, why = attach_why(rec["frame"], rec["head"], rec["attach"], item_id, ctx)
        if code is not None:
            return False, f"{name} can't take {part_name(item_id)}: {why}."
        frame, head, items = _own_from(conn, charid, mate_id, rec)
        items.append(item_id)
        _save_own(conn, charid, mate_id, frame, head, items)
        return True, f"{name}: {part_name(item_id)} attached ({len(items)}/{SLOTS})."
    if verb == "detach":
        frame, head, items = _own_from(conn, charid, mate_id, rec)
        if value == "all":
            keep = []
        else:
            item_id = int(value)
            if item_id not in items:
                return False, f"{part_name(item_id)} is not on {name}'s automaton."
            keep = [i for i in items if i != item_id]
        _save_own(conn, charid, mate_id, frame, head, keep)
        what = "all attachments off" if value == "all" else part_name(int(value)) + " off"
        return True, f"{name}: {what} ({len(keep)}/{SLOTS})."
    if verb == "maneuvers":
        if value == "off":
            code = 9
        elif value == "preset":
            code = 0
        else:
            elements = [int(e) for e in (value or []) if 1 <= int(e) <= 8][:3]
            code = pack_maneuvers(elements)
        write_var(conn, charid, var(mate_id, "M"), code)
        now = (preset_wanted(rec["preset"] or rec["role_preset"], R)["maneuvers"] if code == 0
               else [] if code == 9 else unpack_maneuvers(code))
        return True, f"{name}'s maneuvers in a fight: {maneuver_text(now)}."
    return False, "The launcher asked for a change this file does not know."
