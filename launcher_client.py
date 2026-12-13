"""Game-file changes XI: Forever Offline makes to the player's FINAL FANTASY XI folder, after the era game files.

  1. Home Point teleport window: the era files only offer "Set home point"; 11 bytes per Home Point are put back
     (client-patches\\homepoints.json; only when the era files are installed, i.e. <kit>\\dat-backup exists).
  2. Crystal Boy items: the Crystal Boy and the four Recollections (ROM\\118\\107.DAT), the four Memory key items
     (ROM\\175\\35.DAT) and the Anniversary Ring made stackable (ROM\\118\\109.DAT) (install_crystalboy_items.py).
  3. Experience bands (Empress, Emperor, Chariot): their descriptions, charges and recasts as on HorizonXI
     (client-patches\\exp_bands.json; it replaces the older Chariot-only chariot_band.json), and the Forever Ring
     (Kupofried's Ring renamed, +67% / 24 hrs / 8000, 3 charges, a purple icon with a blue crystal; client-patches\\forever_ring.json),
     and the tutorial NPCs' lines (Alaune, Gulldago, Selele) in the three towns' English text files (client-patches\\tutorial_text.json).
  3b. Forever weapons: Stringcutter (item 23030), Carbuncle's Crescent (23031), Ferrywake (23032) and ForeverPole (23033),
     their own items, icons and looks: model files in ROM\\508, the file tables, and the English and Japanese item
     entries (weapons\\client_items.py, weapons\\Ferrywake, weapons\\ForeverPole).
  4. Item stacks: today's stack sizes or the era's, to match the server (the "Modern item stacks" switch; stack_mode.py).
  5. Forever Beta Shirt (item 25725): its look (body model 399) and its item entry in ROM\\286\\73.DAT (forever_beta_shirt.py).
  6. Spells on squad mates: the party-only spells (Regen, Refresh, Erase, Curaga, Phalanx II, the Etudes, Wild Carrot,
     Magic Fruit) and job abilities (Cover, Accomplice, Collaborator, Martyr, Devotion, Shikikoyo, Healing Waltz,
     Healing Ruby) get the "NPC" target, so the game lets you aim them at a squad mate (the game's spell and ability
     tables in ROM\\118\\114.DAT; client-patches\\spell_targets.json).
  7. Mode titles: the four game-mode titles (Iron, Steel, Silver, Randomized) in empty slots 1078 - 1081 of the game's
     English title list (ROM\\180\\78.DAT), so the title the server puts on those characters has a name.
  8. Mode marks: the four mode shields and XI: Forever's own new-player "?" in the game's icon sheet ("ustats" in
     ROM\\0\\1.DAT and three more copies), the marks the game draws beside a name (client-patches\\mode_marks.json).

  9. Mount files: the skateboard mount (the game's mount 50): its model in ROM\\508, the file tables, the mount name
     and help rows and the key item row for 3122, English and Japanese (forever_skateboard.py). A surprise for
     players (found on Ventures, in no patch note): the step is silent when it works.

Every step checks first and only writes what is missing, so this runs at the end of first-run setup and again on
every PLAY of a player install (an update or a reinstalled era pack is caught the next time). A step that cannot be
done (a folder Windows won't let the launcher write, a file that is not the expected one) is reported and skipped;
it never stops the game from starting. Originals are kept in <kit>\\backups.
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _kit_module(kit, name):
    if kit not in sys.path:
        sys.path.insert(0, kit)
    return __import__(name)


# ----- 1. Home Points -----
def _entry_starts(data):
    """{NPC id: start} for an event file (count, table of entry sizes, entries that begin with the NPC id)."""
    import struct
    if len(data) < 8:
        return {}
    count = struct.unpack_from("<I", data, 0)[0]
    if count == 0 or count > 5000 or 4 + 4 * count > len(data):
        return {}
    sizes = struct.unpack_from("<%dI" % count, data, 4)
    if 4 + 4 * count + sum(sizes) != len(data):
        return {}
    out, off = {}, 4 + 4 * count
    for size in sizes:
        if size >= 4:
            out[struct.unpack_from("<I", data, off)[0]] = off
        off += size
    return out


def homepoints(kit, game, server=None, log=print):
    """Puts the Home Point teleport window back with the 11-byte table in client-patches\\homepoints.json. It never
    copies from the player's own game files: an older launcher copied whole retail entries from them, which breaks
    with a game version newer than the era files (the crystal shows a Chains of Promathia message and waits). Files
    that older launcher changed are rebuilt from the untouched era file it saved in backups\\homepoint-events."""
    if not os.path.isdir(os.path.join(kit, "dat-backup")):
        return "Home Points: the era game files are not installed, so they are already retail."
    # (2026-12-02, Syfin's launcher.log, Wolf, Hexblood) the untouched era files kept in backups\homepoint-events still had
    # the old NPC numbers, so every PLAY rebuilt Northern San d'Oria and Lower Jeuno from them and undid the November
    # renumbering launcher_era_shift had just made (menus and Home Points of the wrong NPC). Renumber the kept copies too.
    keep_root = os.path.join(kit, "backups", "homepoint-events")
    if os.path.isdir(keep_root):
        try:
            _kit_module(kit, "launcher_era_shift").fix_folder(keep_root, log=lambda _line: None)
        except Exception:
            pass
    with open(os.path.join(kit, "client-patches", "homepoints.json"), encoding="utf-8") as handle:
        table = json.load(handle)
    retail = bytes.fromhex(table["retail"])
    by_file = {}
    for row in table["entries"]:
        by_file.setdefault(row["file"], []).append(row)
    fixed = files = repaired = 0
    unknown = []
    for rel, rows in sorted(by_file.items()):
        parts = rel.split("/")
        path = os.path.join(game, *parts)
        keep = os.path.join(kit, "backups", "homepoint-events", *parts)
        if not os.path.isfile(path):
            continue
        with open(path, "rb") as handle:
            current = handle.read()
        source = current
        if os.path.isfile(keep):
            with open(keep, "rb") as handle:
                source = handle.read()             # the untouched era file
        data = bytearray(source)
        starts = _entry_starts(data)
        changed = 0
        for row in rows:
            start = starts.get(row["npc"])
            if start is None:
                unknown.append(row["npc"])
                continue
            at = start + row["at"]
            here = bytes(data[at:at + len(retail)])
            if here == retail:
                continue
            if here != bytes.fromhex(row["era"]):
                unknown.append(row["npc"])
                continue
            data[at:at + len(retail)] = retail
            changed += 1
        if bytes(data) == current:
            continue
        if not os.path.isfile(keep):
            os.makedirs(os.path.dirname(keep), exist_ok=True)
            with open(keep, "wb") as handle:
                handle.write(current)
        tmp = path + ".hp-tmp"
        with open(tmp, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
        files += 1
        fixed += changed
        if source is not current:
            repaired += 1
    notes = []
    if files:
        notes.append(f"Home Points: the teleport window is back on {fixed} crystal(s) in {files} file(s)"
                     + (f" ({repaired} file(s) rebuilt from the era originals)" if repaired else "") + ".")
    if unknown:
        notes.append(f"Home Points: {len(unknown)} crystal(s) skipped (their event file is not the expected era file).")
    return " ".join(notes) or None


# ----- 2. Crystal Boy items -----
def crystalboy(kit, game, log=print):
    icb = _kit_module(kit, "install_crystalboy_items")
    done = []
    path = os.path.join(game, icb.DAT_REL)
    rs = icb.record_size(path)
    with open(path, "rb") as handle:
        data = handle.read()
    if any(icb.item_name(icb.read_record(data, rs, it["id"])) != it["name"] for it in icb.ITEMS):
        icb.dat_install(game)
        done.append("items")
    with open(os.path.join(game, icb.KI_REL), "rb") as handle:
        index, body = icb.ki_entries(handle.read())
    def ki_name(kid):
        j = index.get(kid)
        return None if j is None else icb.ki_parse(body[j * icb.KI_ENTRY:(j + 1) * icb.KI_ENTRY])[4]
    if any(ki_name(k["id"]) != k["name"] for k in icb.KEY_ITEMS):
        icb.ki_install(game)
        done.append("key items")
    ring = icb.ring_install(game)
    if "already" not in ring:
        done.append("Anniversary Ring")
    return ("Crystal Boy: game files updated (" + ", ".join(done) + ").") if done else None


# ----- 3. Experience bands and the Forever Ring -----
def _byte_patch(kit, game, name, label, done_text, backup):
    """One client-patches json ([offset, era value, new value] bytes, optional "was" = an older patch's values)."""
    with open(os.path.join(kit, "client-patches", name), encoding="utf-8") as handle:
        patch = json.load(handle)
    was = {int(at): v for at, v in patch.get("was", {}).items()}
    path = os.path.join(game, *patch["file"].split("/"))
    wrong = label + ": the game's armor file is not the expected one; it was left as it is."
    if os.path.getsize(path) != patch["size"]:
        return wrong
    with open(path, "rb") as handle:
        data = bytearray(handle.read())
    if all(data[at] == new for at, _old, new in patch["bytes"]):
        return None
    if not all(data[at] in (old, new, was.get(at, old)) for at, old, new in patch["bytes"]):
        return wrong
    keep = os.path.join(kit, "backups", backup, os.path.basename(path) + ".before")
    if not os.path.exists(keep):
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        with open(keep, "wb") as handle:
            handle.write(data)
    for at, _old, new in patch["bytes"]:
        data[at] = new
    tmp = path + ".xb-tmp"
    with open(tmp, "wb") as handle:
        handle.write(data)
    os.replace(tmp, path)
    return label + ": " + done_text


def exp_bands(kit, game, log=print):
    """(2026-11-29) The Empress, Emperor and Chariot Bands as on HorizonXI. A file with the older Chariot-only patch
    (its bytes are the patch's "was") is moved on to this one."""
    return _byte_patch(kit, game, "exp_bands.json", "Experience bands",
                       "their descriptions now match this server (Empress, Emperor and Chariot, as on HorizonXI).",
                       "exp-bands-dat")


def forever_ring(kit, game, log=print):
    """(2026-11-29) Kupofried's Ring as the Forever Ring: name, description, 3 charges, purple icon, blue crystal."""
    return _byte_patch(kit, game, "forever_ring.json", "Forever Ring",
                       "Kupofried's Ring is now the Forever Ring in the game files.", "forever-ring-dat")


def tutorial_text(kit, game, log=print):
    """(2026-11-29) What Alaune, Gulldago and Selele say, for this server's tutorial (modules/custom/lua/tutorial_forever.lua):
    no Records of Eminence, squad mates instead of Trust, the Forever Ring at the end. Same-size edits of three English
    text files (ROM/25/39, 44, 50); a file that is not the expected one is left alone."""
    with open(os.path.join(kit, "client-patches", "tutorial_text.json"), encoding="utf-8") as handle:
        patches = json.load(handle)["patches"]
    def fresh_rows(data, rel):
        """(2026-12-05, PikaFox, Frost, bleebar: "3 town text files were not the expected ones", so Selele and Alaune
        still sent players for a Trust permit) the saved patch fits one version of the files; the era files follow the
        game's version now, so a file of another version is patched by finding the tutorial lines in it, as
        dev/client/make_tutorial_text_patch.py does. None when that can't be done."""
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "make_tutorial_text_patch", os.path.join(kit, "dev", "client", "make_tutorial_text_patch.py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod.build(bytes(data), rel)
        except BaseException:             # (it raises SystemExit when the lines are not found)
            return None

    changed, skipped = 0, 0
    for patch in patches:
        path = os.path.join(game, *patch["file"].split("/"))
        if not os.path.exists(path):
            skipped += 1
            continue
        with open(path, "rb") as handle:
            data = bytearray(handle.read())
        rows = patch["bytes"] if len(data) == patch["size"] else None
        if rows is not None and all(data[at] == new for at, _old, new in rows):
            continue
        if rows is None or not all(data[at] in (old, new) for at, old, new in rows):
            rows = fresh_rows(data, patch["file"])
            if not rows:
                ours = bytes(b ^ 0x80 for b in b"there is one more thing every adventurer should know about")
                if ours not in data:   # (a file patched this way before has our line in it: nothing to do)
                    skipped += 1
                continue
        patch = dict(patch, bytes=rows)
        keep = os.path.join(kit, "backups", "tutorial-text", patch["file"].replace("/", "_") + ".before")
        if not os.path.exists(keep):
            os.makedirs(os.path.dirname(keep), exist_ok=True)
            with open(keep, "wb") as handle:
                handle.write(data)
        for at, _old, new in patch["bytes"]:
            data[at] = new
        tmp = path + ".xb-tmp"
        with open(tmp, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
        changed += 1
    if not changed and not skipped:
        return None
    text = "Tutorial: the NPCs' lines updated in %d town(s)." % changed if changed else "Tutorial:"
    if skipped:
        text += " %d town text file(s) were not the expected ones and were left as they are." % skipped
    return text


FOREVER_WEAPON_PACKAGES = [
    ("", "Stringcutter and Carbuncle's Crescent"),     # weapons/ itself (2026-11-29)
    ("Ferrywake", "Ferrywake"),                         # weapons/Ferrywake (2026-11-29)
    ("ForeverPole", "ForeverPole"),                     # weapons/ForeverPole (2026-11-29, made as "Everwake")
    ("FOXI_Polo", "FOXI Polo"),                         # weapons/FOXI_Polo (2026-11-30): body piece 25723, model 500
]


def forever_weapons(kit, game, log=print):
    """(2026-11-29) XI: Forever Offline's own weapons, each package in its own folder under <kit>/weapons with its
    client_items.py (made in another chat, brought into the kit). Each one checks every file and entry first and
    writes nothing when one is taken by something else."""
    import importlib.util
    from pathlib import Path
    done, problems = [], []
    for sub, label in FOREVER_WEAPON_PACKAGES:
        script = os.path.join(kit, "weapons", sub, "client_items.py")
        if not os.path.exists(script):
            continue
        spec = importlib.util.spec_from_file_location("xifo_weapons_" + (sub or "first").lower(), script)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
            if not module.plan(Path(game)):
                continue
            module.run(Path(game), "install")
            done.append(label)
        except (OSError, ValueError) as problem:
            problems.append("%s (%s)" % (label, problem))
    text = []
    if done:
        text.append("Forever weapons: " + ", ".join(done) + " in the game files.")
    if problems:
        text.append("Forever weapons not added: " + "; ".join(problems) + ".")
    return " ".join(text) or None


# ----- 4. Item stacks -----
def item_stacks(kit, game, server, log=print):
    """The game's item files say how far each item stacks, and they have to agree with the server's item table.
    The switch is "modern_stacks" in the launcher's rates (on = today's sizes, the default; off = the era's)."""
    sm = _kit_module(kit, "stack_mode")
    core = _kit_module(kit, "launcher_core")
    rows = sm.overrides(server) if server else []
    if not rows:
        return None
    modern = bool(core.load_rates(kit).get("modern_stacks", True))
    changed, _right, skipped = sm.apply_dats(game, rows, modern, os.path.join(kit, "backups", "stacking-dat"))
    if not changed:
        return None
    return "Item stacks: %d item(s) in the game files now stack %s%s." % (
        changed, "as in today's game (12 / 99)" if modern else "as in the era",
        (" (%d left alone)" % skipped) if skipped else "")


# ----- 4b. Dynamis currency on the auction house (2026-12-08, Torvo) -----
def dyna_currency(kit, game, log=print):
    """The game's item file marks the nine ancient currencies "no auction"; the server takes them. The switch is
    "dyna_currency_ah" in the launcher's rates (off = the era, the default). See dyna_ah.py."""
    da = _kit_module(kit, "dyna_ah")
    core = _kit_module(kit, "launcher_core")
    on = bool(core.load_rates(kit).get("dyna_currency_ah", False))
    changed, _right, _skipped = da.apply_dat(game, on, os.path.join(kit, "backups", "dyna-ah-dat"))
    if not changed:
        return None
    return "Dynamis currency: %s the auction house in the game file." % ("can go on" if on else "kept off")


# ----- 4c. The level-1 crossbow and bolts for every job (2026-12-09, Hurami) -----
def all_jobs_crossbow(kit, game, log=print):
    """The game's item file lists the jobs that may wear each item; the Light Crossbow and the level-1 bolts get every
    job, as the server gives them (modules/custom/sql/all_jobs_crossbow.sql). See all_jobs_crossbow.py."""
    changed, _right, _skipped = _kit_module(kit, "all_jobs_crossbow").apply_dat(game, os.path.join(kit, "backups", "crossbow-dat"))
    if not changed:
        return None
    return "Crossbow: the Light Crossbow and the level-1 bolts can be worn by every job."


# ----- 4d. The Fisher's Torque at level 75 (2026-12-12, Hurami) -----
def fishers_torque(kit, game, log=print):
    """The game's item file says level 81; this world stops at 75 and the server's table says 75 (house_rules.py), so
    the game file gets 75 too. See fishers_torque.py."""
    if _kit_module(kit, "fishers_torque").apply_dat(game, os.path.join(kit, "backups", "fishers-torque-dat")) != "changed":
        return None
    return "Fisher's Torque: level 75 in the game file."


# ----- 5. Forever Beta Shirt -----
def forever_beta_shirt(kit, game, log=print):
    """Its own look and item entry. Checks first; rebuilds only what an update or the era pack replaced."""
    fbs = _kit_module(kit, "forever_beta_shirt")
    return fbs.apply(game, log=log)


# ----- 5b. Forever Patch (2026-11-25) -----
def forever_patch(kit, game, log=print):
    """The Forever Patch's look (head model 517) and item entry (23867 in ROM\\286\\73.DAT); see forever_patch.py."""
    fp = _kit_module(kit, "forever_patch")
    return fp.apply(game, log=log)


# ----- 5c. Forever Jeans (2026-11-25) -----
def forever_jeans(kit, game, log=print):
    """The Forever Jeans' look (legs model 517) and item entry (23868 in ROM\\286\\73.DAT); see forever_jeans.py."""
    fj = _kit_module(kit, "forever_jeans")
    return fj.apply(game, log=log)


# ----- 5d. Forever Gloves (2026-11-27) -----
def forever_skateboard(kit, game, log=print):
    """(2026-12-03) The skateboard mount (the game's mount 50, key item 3122): its model in ROM\\508, the file tables,
    the mount name and help rows and the key item row, English and Japanese; see forever_skateboard.py. At every PLAY
    because the English key item file is one of the Era-DATs: the era check puts the era file back when it changed
    between two PLAYs, and this step adds the row again after it (as the Crystal Boy's key items are)."""
    if not game or not os.path.exists(os.path.join(game, "FTABLE.DAT")):
        return None
    # A surprise (the user: "we wont mention it in the notes"): nothing is said when it goes in, and the step's name
    # and the module's own problem lines don't name it either.
    _kit_module(kit, "forever_skateboard").apply(game, log=lambda *_: None)
    return None


def forever_whistle(kit, game, log=print):
    """(2026-11-29) The Forever Whistle's item entry (23875 in ROM\\286\\73.DAT); see forever_whistle.py."""
    return _kit_module(kit, "forever_whistle").apply(game, log=log)


def forever_gloves(kit, game, log=print):
    """The Forever Gloves' look (hands model 517) and item entry (23869 in ROM\\286\\73.DAT); see forever_gloves.py."""
    fg = _kit_module(kit, "forever_gloves")
    return fg.apply(game, log=log)


# ----- 6. Spells you can aim at a squad mate -----
# (2026-11-22, Yache: Wild Carrot and Magic Fruit cannot be aimed at a squad mate) The server accepts them; the game
# itself refuses the target. To the game a squad mate is an NPC in your party, like a Trust, and it only offers one as
# a target for spells whose own target list includes NPCs (Cure, Protect, Haste do; these two are party-only).
# The spell table is the "mgc_" part of ROM\118\114.DAT: 100 bytes a spell, in spell id order. Each entry is stored
# with every byte turned by a few bits; how many is worked out from three bytes that are stored as they are.
SPELL_FILE = ("ROM", "118", "114.DAT")
SPELL_ENTRY = 100
SPELL_TARGETS_AT = 6          # the low byte of the entry's target list
TARGET_NPC = 0x10
_BITS = [bin(n).count("1") for n in range(256)]


def _spell_turn(entry):
    """How many bits each byte of this entry is turned by (bytes 2, 11 and 12 are stored unturned and decide it)."""
    return (7, 1, 6, 2, 5)[abs(_BITS[entry[2]] - _BITS[entry[11]] + _BITS[entry[12]]) % 5]


def _turn_right(value, bits):
    return ((value >> bits) | (value << (8 - bits))) & 0xFF


def _turn_left(value, bits):
    return ((value << bits) | (value >> (8 - bits))) & 0xFF


# the two tables of that file the launcher changes: (the part's name, bytes an entry, where the low byte of its target
# list is, what a listed id has to be raised by to get its entry)
_TARGET_TABLES = {"spells": (b"mgc_", SPELL_ENTRY, SPELL_TARGETS_AT, 0),
                  "abilities": (b"comm", 48, 10, 512)}        # (2026-11-22) job abilities: the same idea, their own table


def _game_table(data, name, entry_size):
    """(where the first entry starts, how many entries) of one table in the game's file, or None."""
    at = 0
    while at + 16 <= len(data):
        packed = int.from_bytes(data[at + 4:at + 8], "little")
        size = ((packed >> 7) & 0x7FFFF) * 16
        if size <= 0 or at + size > len(data):
            return None
        if bytes(data[at:at + 4]) == name:
            return at + 16, (size - 16) // entry_size
        at += size
    return None


def _table_field(data, start, entry_size, index, offset):
    """A byte of an entry as the game reads it, after checking the entry really is the one with that number."""
    at = start + index * entry_size
    entry = data[at:at + entry_size]
    turn = _spell_turn(entry)
    if _turn_right(entry[0], turn) | (_turn_right(entry[1], turn) << 8) != index:
        raise ValueError("not the expected table")
    return _turn_right(entry[offset], turn), turn


def _spell_table(data):
    return _game_table(data, b"mgc_", SPELL_ENTRY)


def _spell_field(data, start, spell_id, offset):
    return _table_field(data, start, SPELL_ENTRY, spell_id, offset)


def spell_targets(kit, game, log=print):
    """Adds the NPC target to the listed spells and job abilities. Each one is checked by itself: what is already done
    is skipped, what does not have the target list we know is left alone."""
    with open(os.path.join(kit, "client-patches", "spell_targets.json"), encoding="utf-8") as handle:
        listed = json.load(handle)
    path = os.path.join(game, *SPELL_FILE)
    with open(path, "rb") as handle:
        data = bytearray(handle.read())
    unexpected = "Spells on squad mates: the game's spell file is not the expected one; it was left as it is."
    changes, done, odd = [], 0, 0
    for key, (part, entry_size, targets_at, raise_by) in _TARGET_TABLES.items():
        wanted = listed.get(key) or []
        if not wanted:
            continue
        table = _game_table(data, part, entry_size)
        if table is None:
            if key == "spells":
                return unexpected
            odd += len(wanted)
            continue
        start, count = table
        try:
            _table_field(data, start, entry_size, 1, targets_at)      # (the table reads as one of the game's at all)
        except (ValueError, IndexError):
            if key == "spells":
                return unexpected
            odd += len(wanted)
            continue
        for one in wanted:
            index = one["id"] + raise_by
            try:
                if index >= count:
                    raise IndexError(index)
                targets, turn = _table_field(data, start, entry_size, index, targets_at)
            except (ValueError, IndexError):
                if key == "spells":
                    return unexpected
                odd += 1
                continue
            if targets == one["targets"] | TARGET_NPC:
                done += 1                                              # already done
            elif targets != one["targets"]:
                odd += 1                                               # not the target list we know: it stays as it is
            else:
                changes.append((start + index * entry_size + targets_at, _turn_left(targets | TARGET_NPC, turn), one["name"]))
    if not changes:
        return None if done else unexpected
    keep = os.path.join(kit, "backups", "spell-targets-dat", "114.DAT.original")
    if not os.path.exists(keep):
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        with open(keep, "wb") as handle:
            handle.write(data)
    for at, value, _name in changes:
        data[at] = value
    tmp = path + ".st-tmp"
    with open(tmp, "wb") as handle:
        handle.write(data)
    os.replace(tmp, path)
    names = [name for _at, _value, name in changes]
    shown = " and ".join(names) if len(names) <= 3 else "%s and %d more" % (", ".join(names[:3]), len(names) - 3)
    return "Spells on squad mates: %s can now be aimed at a squad mate%s." % (
        shown, (" (%d left as they were)" % odd) if odd else "")


# ----- 7. Mode titles -----
# (2026-11-23) The game's English title list is a "d_msg" file: a 0x40-byte header, then one 0x100-byte entry a title,
# in title id order, every byte XOR 0xFF. An entry holds one text: [count 1][where it is, kind 0][1, 24 zero bytes,
# the text]. Slots 1078 - 1115 are empty in the game's own file and the server uses none of them; the server gives
# these four to the game modes (hardcoreutils::modeTitle) and keeps them on.
TITLE_FILE = ("ROM", "180", "78.DAT")
TITLE_ENTRY = 0x100
MODE_TITLES = {1078: "Forged in Solitude", 1079: "Tempered by Ruin", 1080: "Bearer of a Single Flame",
               1081: "Altana's Wild Card"}


def _title_text(data, title_id):
    """The text of one title, or None when the entry is not laid out as expected."""
    at = 0x40 + title_id * TITLE_ENTRY
    entry = bytes(c ^ 0xFF for c in data[at:at + TITLE_ENTRY])
    if len(entry) != TITLE_ENTRY:
        return None
    count, offset, kind = struct.unpack_from("<III", entry, 0)
    if count != 1 or kind != 0 or offset + 0x1C >= TITLE_ENTRY:
        return None
    start = offset + 0x1C
    end = entry.find(b"\0", start)
    return entry[start:end if end >= 0 else TITLE_ENTRY].decode("latin-1")


def _title_entry(text):
    blob = struct.pack("<IIII", 1, 0x0C, 0, 1) + b"\0" * 24 + text.encode("latin-1") + b"\0"
    if len(blob) > TITLE_ENTRY:
        raise ValueError("title too long: " + text)
    return bytes(c ^ 0xFF for c in blob.ljust(TITLE_ENTRY, b"\0"))


def mode_titles(kit, game, log=print):
    path = os.path.join(game, *TITLE_FILE)
    if not os.path.exists(path):
        return "Mode titles: the game's title file is missing, so the game-mode titles show without a name."
    with open(path, "rb") as handle:
        data = bytearray(handle.read())
    if (data[:5] != b"d_msg" or struct.unpack_from("<I", data, 0x20)[0] != TITLE_ENTRY
            or len(data) < 0x40 + (max(MODE_TITLES) + 1) * TITLE_ENTRY or _title_text(data, 1) != "Fodderchief Flayer"):
        return "Mode titles: the game's title file is not the expected one; it was left as it is."
    # the layout is understood: an entry rebuilt from its own text gives the same bytes
    if bytes(data[0x40 + TITLE_ENTRY:0x40 + 2 * TITLE_ENTRY]) != _title_entry("Fodderchief Flayer"):
        return "Mode titles: the game's title file is laid out differently; it was left as it is."
    todo = []
    for title_id, text in sorted(MODE_TITLES.items()):
        now = _title_text(data, title_id)
        if now == text:
            continue
        if now != "" and now not in MODE_TITLES.values():
            return "Mode titles: slot %d of the game's title list is already used by '%s'; nothing was changed." % (title_id, now)
        todo.append((title_id, text))
    if not todo:
        return None
    keep = os.path.join(kit, "backups", "mode-titles-dat", "78.DAT.original")
    if not os.path.exists(keep):
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        with open(keep, "wb") as handle:
            handle.write(data)
    for title_id, text in todo:
        at = 0x40 + title_id * TITLE_ENTRY
        data[at:at + TITLE_ENTRY] = _title_entry(text)
    tmp = path + ".mt-tmp"
    with open(tmp, "wb") as handle:
        handle.write(data)
    os.replace(tmp, path)
    with open(path, "rb") as handle:
        back = handle.read()
    if any(_title_text(back, title_id) != text for title_id, text in MODE_TITLES.items()):
        return "Mode titles: the title file did not read back as written; restore it from %s." % keep
    return "Mode titles: %s are in the game's title list." % ", ".join('"%s"' % t for _i, t in todo)


def restore_mode_titles(kit, game):
    keep = os.path.join(kit, "backups", "mode-titles-dat", "78.DAT.original")
    if os.path.exists(keep):
        import shutil
        shutil.copy2(keep, os.path.join(game, *TITLE_FILE))
        return True
    return False


# ----- 8. Mode marks beside the name -----
# (2026-11-23) The game draws its own marks beside a name from one icon sheet, the texture "ustats" in ROM\0\1.DAT:
# 128x64 pixels of 16x16 cells, DXT3. The server shows four marks the era never uses on the mode characters
# (hardcoreutils::modeMarks): Iron the trial-account leaf, Steel the PlayOnline orb, Silver the mentor globe,
# Randomized the "accepting party requests" goblet; and every new character's "?" becomes XI: Forever's own.
# client-patches\mode_marks.json holds the five pictures already in the game's format (art-src\scripts\mode_marks_art.py).
MARKS_FILES = (("ROM", "0", "1.DAT"), ("ROM", "0", "13.DAT"), ("ROM", "118", "111.DAT"), ("ROM", "280", "15.DAT"))
# the high-resolution copy "ustatshd" (256x256): large nameplates draw from it. Its 32x32 cells get mode_marks.json's
# "hd" pictures, and its top-left 128x64 is the 16x16 sheet again, which gets the 16x16 ones.
MARKS_HD_FILES = (("ROM", "119", "51.DAT"), ("ROM", "91", "15.DAT"), ("ROM", "176", "75.DAT"), ("ROM", "178", "14.DAT"))


def _marks_texture(data, name=b"ustats", size=(128, 64)):
    """Where an icon picture's blocks start ("ustats" 128x64, or "ustatshd" 256x256), or None when the file is not
    laid out as expected."""
    at = 0
    while at + 16 <= len(data):
        packed = int.from_bytes(data[at + 4:at + 8], "little")
        block = ((packed >> 7) & 0x7FFFF) * 16
        if block <= 0 or at + block > len(data):
            return None
        if packed & 0x7F == 0x20 and bytes(data[at + 17:at + 33]).split() == [b"menu", name]:
            width, height = struct.unpack_from("<ii", data, at + 37)
            if data[at + 16] == 0xA1 and (width, height) == tuple(size) and bytes(data[at + 73:at + 77]) == b"3TXD" \
                    and at + 85 + width * height <= at + block:
                return at + 85
            return None
        at += block
    return None


def _cell_offsets(start, row, col, width=128, cell=16):
    """The block offsets (4x4-pixel blocks of 16 bytes) of one cell, in the order the picture lists them."""
    per_row, n = width // 4, cell // 4
    return [start + ((row * n + y) * per_row + col * n + x) * 16 for y in range(n) for x in range(n)]


def _keep_name(parts):
    """The backup's name: 1.DAT.original and 13.DAT.original as before, ROM-118-111.DAT.original for the others."""
    return (parts[-1] if parts[1] == "0" else "-".join(parts)) + ".original"


def _mark_one(kit, game, parts, marks, hd=None):
    """Draws the marks into one copy of the icon sheet (hd: the "hd" pictures for a "ustatshd" copy): True when
    changed, None when already done, else a message."""
    path = os.path.join(game, *parts)
    if not os.path.exists(path):
        return "missing"
    with open(path, "rb") as handle:
        data = bytearray(handle.read())
    if hd is None:
        start = _marks_texture(data)
        jobs = [(mark, 128, 16) for mark in marks]
    else:
        start = _marks_texture(data, b"ustatshd", (256, 256))
        jobs = [(mark, 256, 16) for mark in marks] + [(mark, 256, 32) for mark in hd]
    if start is None:
        return "not the expected file"
    todo = []
    for mark, width, cell in jobs:
        blocks = bytes.fromhex(mark["dxt3"])
        offsets = _cell_offsets(start, mark["row"], mark["col"], width, cell)
        if len(blocks) != cell * cell:
            return "the marks file is damaged"
        if any(bytes(data[o:o + 16]) != blocks[i * 16:(i + 1) * 16] for i, o in enumerate(offsets)):
            todo.append((mark, blocks, offsets))
    if not todo:
        return None
    keep = os.path.join(kit, "backups", "mode-marks-dat", _keep_name(parts))
    if not os.path.exists(keep):
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        with open(keep, "wb") as handle:
            handle.write(data)
    for _mark, blocks, offsets in todo:
        for i, o in enumerate(offsets):
            data[o:o + 16] = blocks[i * 16:(i + 1) * 16]
    tmp = path + ".mm-tmp"
    with open(tmp, "wb") as handle:
        handle.write(data)
    os.replace(tmp, path)
    with open(path, "rb") as handle:
        back = handle.read()
    if any(back[o:o + 16] != blocks[i * 16:(i + 1) * 16] for _m, blocks, offsets in todo for i, o in enumerate(offsets)):
        return "did not read back as written; restore it from %s" % keep
    return True


def mode_marks(kit, game, log=print):
    # (2026-11-24) the game keeps four identical copies of "ustats" (ROM\0\1.DAT, ROM\0\13.DAT, ROM\118\111.DAT,
    # ROM\280\15.DAT; found by searching every game file for the goblet's pixels), and the current client draws the
    # marks from a later one, so all four are patched (only 1.DAT was, and the retail goblet kept showing)
    with open(os.path.join(kit, "client-patches", "mode_marks.json"), encoding="utf-8") as handle:
        sheet = json.load(handle)
    marks, hd = sheet["cells"], sheet.get("hd", {}).get("cells", [])
    changed, problems, found = False, [], 0
    for parts, pictures in [(p, None) for p in MARKS_FILES] + [(p, hd) for p in (MARKS_HD_FILES if hd else ())]:
        if not os.path.exists(os.path.join(game, *parts)):
            continue                            # not every game has every copy (an older one has no high-resolution sheet)
        found += 1
        result = _mark_one(kit, game, parts, marks, pictures)
        if result is True:
            changed = True
        elif result is not None:
            problems.append("%s: %s" % (parts[-1], result))
    if not found:
        return "Mode marks: the game's icon file is missing; hardcore characters show no mark beside their name."
    if problems and not changed:
        return "Mode marks: the game's icon files were left as they are (%s)." % "; ".join(problems)
    if not changed:
        return None
    note = (" (%s)" % "; ".join(problems)) if problems else ""
    return "Mode marks: the hardcore and Randomized shields and the new-player mark are in the game's icon sheet." + note


def restore_mode_marks(kit, game):
    import shutil
    done = False
    for parts in MARKS_FILES + MARKS_HD_FILES:
        keep = os.path.join(kit, "backups", "mode-marks-dat", _keep_name(parts))
        if os.path.exists(keep):
            shutil.copy2(keep, os.path.join(game, *parts))
            done = True
    return done


# (2026-11-29) The Forever crab: the Bubble Crab mount's body texture ("tim kani", 128x256 DXT3 in ROM\384\109.DAT,
# the mount's own file, so the plain Crab and Red Crab keep their looks) repainted purple, with a crystal on the claw
# and a crystal star on the back. client-patches\forever_crab.json is made by art-src\scripts\forever_crab_art.py.
CRAB_FILE = ("ROM", "384", "109.DAT")


def _crab_texture(data, name=b"tim     kani    "):
    at = 0
    while at + 16 <= len(data):
        packed = int.from_bytes(data[at + 4:at + 8], "little")
        block = ((packed >> 7) & 0x7FFFF) * 16
        if block <= 0 or at + block > len(data):
            return None
        if packed & 0x7F == 0x20 and bytes(data[at + 17:at + 33]) == name:
            width, height = struct.unpack_from("<ii", data, at + 37)
            if data[at + 16] == 0xA1 and bytes(data[at + 73:at + 77]) == b"3TXD" and at + 85 + width * height <= at + block:
                return at + 85, width, height
            return None
        at += block
    return None


def forever_crab(kit, game, log=print):
    with open(os.path.join(kit, "client-patches", "forever_crab.json"), encoding="utf-8") as handle:
        patch = json.load(handle)
    path = os.path.join(game, *CRAB_FILE)
    if not os.path.exists(path):
        return None                                 # an older game without the Bubble Crab: nothing to paint
    with open(path, "rb") as handle:
        data = bytearray(handle.read())
    found = _crab_texture(data)
    blocks = bytes.fromhex(patch["dxt3"])
    if found is None or [found[1], found[2]] != list(patch["size"]) or len(blocks) != found[1] * found[2]:
        return "Forever Crab: the game's crab file is not laid out as expected; the crab keeps its retail look."
    start = found[0]
    if bytes(data[start:start + len(blocks)]) == blocks:
        return None
    keep = os.path.join(kit, "backups", "forever-crab", "-".join(CRAB_FILE) + ".original")
    if not os.path.exists(keep):
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        with open(keep, "wb") as handle:
            handle.write(data)
    data[start:start + len(blocks)] = blocks
    tmp = path + ".fc-tmp"
    with open(tmp, "wb") as handle:
        handle.write(data)
    os.replace(tmp, path)
    with open(path, "rb") as handle:
        back = handle.read()
    if back[start:start + len(blocks)] != blocks:
        return "Forever Crab: the game file did not read back as written; restore it from %s" % keep
    return "Forever Crab: the Bubble Crab mount is XI: Forever Offline's purple beta crab now."


def restore_forever_crab(kit, game):
    import shutil
    keep = os.path.join(kit, "backups", "forever-crab", "-".join(CRAB_FILE) + ".original")
    if os.path.exists(keep):
        shutil.copy2(keep, os.path.join(game, *CRAB_FILE))
        return True
    return False


def forever_files(kit, game):
    """The game files our Forever items are drawn from (their models for every race, and the item file), as
    "ROM/334/92.DAT" paths."""
    out = set()
    fbs = _kit_module(kit, "forever_beta_shirt")
    sets = [lambda: fbs.model_files(game, fbs.NEW_MODEL),
            lambda: _kit_module(kit, "forever_patch").model_files(game),
            lambda: _kit_module(kit, "forever_jeans").model_files(game, _kit_module(kit, "forever_jeans").NEW_MODEL),
            lambda: _kit_module(kit, "forever_gloves").model_files(game)]
    for get in sets:
        try:
            out.update(rel if rel.upper().endswith(".DAT") else rel + ".DAT" for rel in get().values())
        except Exception:
            pass
    out.add(fbs.ITEM_FILE if fbs.ITEM_FILE.upper().endswith(".DAT") else fbs.ITEM_FILE + ".DAT")
    out.add("ROM/286/72.DAT")                     # Japanese armor names and icons
    out.add("/".join(CRAB_FILE))                  # (2026-11-29) the Forever crab
    try:                                          # (2026-11-30) the seven wyvern colours (wyvern_colours.py)
        out.update(_kit_module(kit, "wyvern_colours").model_files(kit, game).values())
    except Exception:
        pass
    # (2026-11-29, the user: "players are still reporting issues with their beta items, their HD packs might be
    # overwriting them") the Forever weapons and the FOXI Polo too: the item files their names and icons are in
    # (ROM/118/108 and ROM/0/6 for the weapons, ROM/286/73 and 72 for the polo; texture and icon packs carry their own
    # copies of these) and their models in ROM/508
    import json
    for sub, _label in FOREVER_WEAPON_PACKAGES:
        try:
            with open(os.path.join(kit, "weapons", sub, "payload", "manifest.json"), encoding="utf-8") as handle:
                manifest = json.load(handle)
        except (OSError, ValueError):
            continue
        out.update(item["path"] for item in manifest.get("items", []) if item.get("path"))
        out.update("ROM/508/%d.DAT" % row["n"] for row in manifest.get("models", []) if "n" in row)
    return out


def hide_forever_in_packs(kit, game, ashita, log=print):
    """(2026-11-28, Sunie, Hasuko) a texture pack (XIPivot) with its own copy of one of those files showed the game's
    other model in place of the Forever item: such copies are moved out of the packs (launcher_hd.hide_files)."""
    if not ashita or not game:
        return None
    hd = _kit_module(kit, "launcher_hd")
    moved = hd.hide_files(ashita, forever_files(kit, game), kit, log=log)
    if not moved:
        return None
    return ("Forever items: %d file(s) in your texture packs covered their look; moved to backups\\hd-hidden." % moved)


def beta_gear_steps(kit, game, log):
    return (("Forever Beta Shirt", lambda: forever_beta_shirt(kit, game, log)),
            ("Forever Patch", lambda: forever_patch(kit, game, log)),
            ("Forever Track Pants", lambda: forever_jeans(kit, game, log)),
            ("Forever Gloves", lambda: forever_gloves(kit, game, log)),
            ("Forever Whistle", lambda: forever_whistle(kit, game, log)))


def apply_beta_gear(kit, game, log=print):
    return run_steps(beta_gear_steps(kit, game, log), game, log)


def apply_all(kit, game, server, log=print, ashita=None):
    """Runs the eight steps; returns the messages. Never raises."""
    messages = []
    if ashita:
        try:
            note = hide_forever_in_packs(kit, game, ashita, log=log)
            if note:
                messages.append(note)
                log(note)
        except Exception as problem:
            log(f"Forever items: texture packs not checked ({problem}).")
    steps = (("Era files for this game version", lambda: _kit_module(kit, "launcher_era_pack").apply(kit, game, log)),   # (2026-12-03, Wolf,
             # Hexblood) before everything else: the era set made for this game version; the steps below patch those files
             ("Era-DATs in place", lambda: _kit_module(kit, "launcher_era_paths").apply(kit, game, log)),   # (2026-12-03)
             # an update that moved files to new places leaves the era files unread; the steps below patch the era ones
             ("Home Points", lambda: homepoints(kit, game, server, log)),
             ("Crystal Boy", lambda: crystalboy(kit, game, log)),
             ("Experience bands", lambda: exp_bands(kit, game, log)),
             ("Forever Ring", lambda: forever_ring(kit, game, log)),
             ("Tutorial", lambda: tutorial_text(kit, game, log)),
             ("Forever weapons", lambda: forever_weapons(kit, game, log)),
             ("Item stacks", lambda: item_stacks(kit, game, server, log)),
             ("Dynamis currency", lambda: dyna_currency(kit, game, log)),
             ("Crossbow for every job", lambda: all_jobs_crossbow(kit, game, log)),
             ("Fisher's Torque", lambda: fishers_torque(kit, game, log)),
             *beta_gear_steps(kit, game, log),
             ("Pankration skill rings", lambda: _kit_module(kit, "pankration_rings").apply(game, log=log)),   # (2026-12-12)
             # Zandjarl's rings, items 23876-23886 (pankration_rings.py)
             ("Pankration experience rings", lambda: _kit_module(kit, "pankration_exp_rings").apply(game, log=log)),   # (2026-12-12)
             # Zandjarl's experience rings, items 23887-23890 (pankration_exp_rings.py)
             ("Spells on squad mates", lambda: spell_targets(kit, game, log)),
             ("Mode titles", lambda: mode_titles(kit, game, log)),
             ("Mode marks", lambda: mode_marks(kit, game, log)),
             ("Forever Crab", lambda: forever_crab(kit, game, log)),
             ("Wyvern colours", lambda: wyvern_colours_step(kit, game, server, log)),
             ("Mount files", lambda: forever_skateboard(kit, game, log)))
    return messages + run_steps(steps, game, log)


def wyvern_colours_step(kit, game, server, log=print):
    """(2026-12-04, Birkin07: his gold wyvern was another monster) puts the colours in the game, then tells the server
    which ones are there (modules/custom/lua/wyvern_colours_config.lua), so a colour that is not shows as blue."""
    module = _kit_module(kit, "wyvern_colours")
    message = None
    try:
        message = module.apply(kit, game, log)
    finally:
        if server:
            try:
                folder = os.path.join(server, "modules", "custom", "lua")
                if os.path.isdir(folder):
                    with open(os.path.join(folder, "wyvern_colours_config.lua"), "w", encoding="utf-8", newline="\n") as f:
                        f.write(module.ready_lua(game))
            except OSError as problem:
                log(f"Wyvern colours: the server's list was not written ({problem}).")
    return message


def run_steps(steps, game, log):
    messages = []
    for name, step in steps:
        try:
            message = step()
        except PermissionError:
            message = (f"{name}: Windows did not let the launcher change the game files in {game}. "
                       "Run the launcher as administrator once (right-click > Run as administrator).")
        except Exception as problem:            # a game file that is not what we expect: leave it alone
            message = f"{name}: skipped ({problem})."
        if message:
            messages.append(message)
            log(message)
    return messages
