"""launcher_puppet: a squad Puppetmaster's automaton in the launcher's Squad tab (2026-12-03).

The same rules as the server's squad_puppet.lua, on a stand-in database (sqlite3): capacity and fit, the era, the
level for the other frames and heads, presets by Role, a mate's own setup, every change and what it writes. When the
server's folder is found (XIF_SERVER_DIR, or C:\\ffxi-local\\server) the data here is checked against its
squad_puppet.lua, and its presets are read from it.
    py dev\\launcher-tests\\test_puppet.py
"""
import os
import re
import sqlite3
import sys
import unittest

KIT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, KIT)
import launcher_puppet as pp   # noqa: E402
import launcher_squad as sq    # noqa: E402

SERVER = os.environ.get("XIF_SERVER_DIR") or r"C:\ffxi-local\server"
LUA = os.path.join(SERVER, "modules", "custom", "lua", "squad_puppet.lua")
BUILT_IN = pp.rules(None)


def database():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE char_vars (charid INT, varname TEXT, value INT, expiry INT DEFAULT 0, PRIMARY KEY (charid, varname))")
    conn.execute("CREATE TABLE squad_unlock (charid INT, itemid INT)")
    conn.execute("CREATE TABLE char_pet (charid INT PRIMARY KEY, unlocked_attachments BLOB)")
    return conn


def mate(level=50, mate_id=12, name="Ayame"):
    return {"id": mate_id, "slot": 2, "name": name, "mjob": pp.JOB, "sjob": 0, "jobs": {pp.JOB: (level, 0)}}


def give(conn, *names, charid=7):
    for name in names:
        conn.execute("INSERT INTO squad_unlock VALUES (?, ?)", (charid, pp.ATTACH[pp._BY_NAME[name]][2]))


def ids(*names):
    return [pp._BY_NAME[n] for n in names]


class Data(unittest.TestCase):
    def test_counts_and_names(self):
        self.assertEqual(len(pp.ATTACH), 117)
        self.assertEqual(sum(1 for row in pp.ATTACH.values() if not row[3]), 52)      # the era's
        self.assertEqual(pp.part_name(8644), "Auto-Repair Kit II")
        self.assertEqual(pp.part_name(8464), "Ten. Spring V")
        self.assertEqual(pp.part_name(8648), "Vivi-Valve")
        self.assertEqual(pp.BY_TRADE[2238], 8449)

    def test_capacity_and_fit(self):
        self.assertEqual(pp.capacity("harlequin", "harlequin"), [5, 5, 5, 5, 5, 5, 3, 3])
        self.assertEqual(pp.capacity("valoredge", "valoredge"), [7, 2, 5, 7, 5, 3, 5, 2])
        self.assertEqual(pp.capacity("stormwaker", "spiritreaver"), [2, 7, 4, 5, 3, 6, 3, 7])
        self.assertEqual(pp.attach_element(8644), (7, 3))
        self.assertIsNone(pp.fit_reason("harlequin", "harlequin", [], 8449))
        self.assertEqual(pp.fit_reason("harlequin", "harlequin", [8449], 8449), "already on")
        self.assertEqual(pp.fit_reason("harlequin", "harlequin", [8644], 8641), "not enough light capacity (3 of 3 used, it needs 2)")
        twelve = [8449, 8450, 8451, 8482, 8483, 8485, 8514, 8515, 8519, 8545, 8547, 8550]
        self.assertEqual(pp.fit_reason("harlequin", "harlequin", twelve, 8577), "all 12 slots are full")
        self.assertEqual(pp.fit_reason("harlequin", "harlequin", [], 9999), "not an attachment")

    def test_presets_fit(self):
        everything = {"level": 75, "free": True, "later": False, "owned": set()}
        for name in BUILT_IN["order"]:
            wanted = pp.preset_wanted(name, BUILT_IN)
            frame, head, items, held, _left = pp.settle(wanted, everything, BUILT_IN)
            self.assertEqual((frame, head, held), (BUILT_IN["presets"][name]["frame"], BUILT_IN["presets"][name]["head"], False))
            self.assertEqual(items, wanted["attach"][:12], name + ": the first twelve fit together")
            self.assertTrue(all(not pp.ATTACH[i][3] for i in wanted["attach"]), name + ": era attachments only")
            self.assertEqual(len(wanted["maneuvers"]), 3)
        for role in sq.ROLES:
            self.assertIn(BUILT_IN["role_preset"][role], BUILT_IN["presets"])

    def test_maneuver_numbers(self):
        self.assertEqual(pp.pack_maneuvers([1, 5, 3]), 153)
        self.assertEqual(pp.pack_maneuvers([]), 9)
        self.assertEqual(pp.unpack_maneuvers(228), [2, 2, 8])
        self.assertEqual(pp.unpack_maneuvers(9), [])
        self.assertEqual(pp.unpack_maneuvers(0), [])
        self.assertEqual(pp.maneuver_text([7, 7, 8]), "Light, Light, Dark")

    def test_later_allowed(self):
        self.assertFalse(pp.later_allowed({}))                                        # this world: restricted, no SOA
        self.assertFalse(pp.later_allowed({"main.RESTRICT_CONTENT": 1, "main.ENABLE_SOA": 0}))
        self.assertTrue(pp.later_allowed({"main.RESTRICT_CONTENT": 1, "main.ENABLE_SOA": 1}))
        self.assertTrue(pp.later_allowed({"main.RESTRICT_CONTENT": 0, "main.ENABLE_SOA": 0}))
        self.assertFalse(pp.later_allowed(None))


class WhatTheSquadHas(unittest.TestCase):
    def test_given_and_own(self):
        conn = database()
        give(conn, "strobe", "tension_spring_ii")
        conn.execute("INSERT INTO squad_unlock VALUES (7, 12440)")        # gear
        conn.execute("INSERT INTO squad_unlock VALUES (7, 60123)")        # a learned spell
        conn.execute("INSERT INTO squad_unlock VALUES (8, ?)", (pp.ATTACH[8513][2],))     # another character's squad
        self.assertEqual(pp.squad_parts(conn, 7), {8449, 8452})
        self.assertEqual(pp.own_parts(conn, 7), set())                    # no automaton of its own
        blob = bytearray(36)
        blob[0], blob[1] = 0xFF, 0xFF                                     # heads and frames: not attachments
        for item_id in (8453, 8644):                                      # Attuner, Auto-Repair Kit II
            blob[4 + ((item_id & 0xFF) >> 3)] |= 1 << ((item_id & 0xFF) % 8)
        conn.execute("INSERT INTO char_pet VALUES (7, ?)", (bytes(blob),))
        self.assertEqual(pp.own_parts(conn, 7), {8453, 8644})
        ctx = pp.context(conn, 7, mate(), False, False)
        self.assertEqual(ctx["owned"], {8449, 8452, 8453, 8644})
        self.assertEqual(ctx["level"], 50)
        self.assertTrue(pp.has(ctx, 8449) and not pp.has(ctx, 8450))
        self.assertTrue(pp.has(pp.context(conn, 7, mate(), True, False), 8450))       # "Squad gets all gear"

    def test_a_database_without_the_pet_table(self):
        conn = sqlite3.connect(":memory:")
        self.assertEqual(pp.own_parts(conn, 7), set())


class SetupInForce(unittest.TestCase):
    def setUp(self):
        self.conn = database()
        give(self.conn, "tension_spring_ii", "attuner", "strobe")

    def rec(self, m=None, free=False, later=False):
        m = m or mate()
        ctx = pp.context(self.conn, 7, m, free, later)
        return pp.record(self.conn, 7, m, ctx, BUILT_IN), ctx

    def test_follows_the_role(self):
        rec, _ctx = self.rec()
        self.assertEqual((rec["preset"], rec["custom"], rec["chosen"], rec["role_preset"]), ("melee", False, False, "melee"))
        self.assertEqual((rec["frame"], rec["head"]), ("valoredge", "valoredge"))
        self.assertEqual(rec["attach"], ids("tension_spring_ii", "attuner"))          # Strobe is not in the melee preset
        self.assertEqual((rec["maneuvers"], rec["man_from"]), ([1, 5, 3], "preset"))
        # (2026-12-08) a stored Role no longer chooses the preset (the server stopped reading it): still the default
        sq.set_behavior(self.conn, 7, 12, "tank", "balanced")
        rec, _ctx = self.rec()
        self.assertEqual((rec["preset"], rec["role"], rec["maneuvers"]), ("melee", "auto", [1, 5, 3]))
        self.assertEqual(rec["attach"], ids("tension_spring_ii", "attuner"))
        rec, _ctx = self.rec(free=True)
        self.assertEqual(len(rec["attach"]), 12)

    def test_level_for_the_other_parts(self):
        rec, ctx = self.rec(mate(level=9))
        self.assertEqual((rec["frame"], rec["head"], rec["held"]), ("harlequin", "harlequin", True))
        self.assertFalse(pp.part_allowed("valoredge", ctx, BUILT_IN))
        rec, ctx = self.rec(mate(level=10))
        self.assertEqual((rec["frame"], rec["held"]), ("valoredge", False))
        rec, _ctx = self.rec(mate(level=1), free=True)
        self.assertEqual(rec["frame"], "valoredge")

    def test_rows_to_add_from(self):
        rec, ctx = self.rec()
        rows = pp.part_rows(rec, ctx)
        self.assertEqual(len(rows), 52)
        self.assertEqual([r[4] for r in rows[:4]], ["on", "on", "fits", "locked"])
        self.assertEqual(rows[2][:4], (8449, "Strobe", 1, 1))
        self.assertEqual(len(pp.part_rows(rec, ctx, element=1)), 7)
        self.assertEqual([r[1] for r in pp.part_rows(rec, ctx, text="tension")], ["Tension Spring II", "Tension Spring"])
        self.assertEqual(len(pp.part_rows(rec, pp.context(self.conn, 7, mate(), False, True))), 117)
        self.assertEqual(pp.state_text(rec, rows[2]), "fits")
        self.assertEqual(pp.state_text(rec, rows[3]), "your squad has none yet")
        big = dict(rec, attach=ids("tension_spring_ii", "attuner", "tension_spring", "inhibitor"))      # fire 6 of 7
        self.assertEqual(pp.part_state(big, dict(ctx, free=True), pp._BY_NAME["flame_holder"]), "fits")
        full = dict(rec, attach=ids("attuner", "tension_spring", "inhibitor", "flame_holder", "strobe"))  # fire 6 of 7
        row = (8452, "Tension Spring II", 1, 2, pp.part_state(full, dict(ctx, free=True), 8452))
        self.assertEqual(row[4], "cap")
        self.assertEqual(pp.state_text(full, row), "needs 2 Fire, 1 free")


class Changes(unittest.TestCase):
    def setUp(self):
        self.conn = database()
        give(self.conn, "tension_spring_ii", "attuner", "strobe")
        self.mate = mate()

    def state(self, free=False, later=False):
        ctx = pp.context(self.conn, 7, self.mate, free, later)
        return pp.record(self.conn, 7, self.mate, ctx, BUILT_IN), ctx

    def change(self, verb, value=None, free=False, later=False):
        rec, ctx = self.state(free, later)
        return pp.change(self.conn, 7, self.mate, rec, ctx, BUILT_IN, verb, value)

    def saved(self):
        return dict(self.conn.execute("SELECT varname, value FROM char_vars WHERE varname LIKE 'SQUAD_PUP%'"))

    def test_preset_and_reset(self):
        self.assertEqual(self.change("preset", "healer"), (True, "Ayame's automaton follows the healer preset."))
        rec, _ = self.state()
        self.assertEqual((rec["preset"], rec["chosen"], rec["custom"], rec["frame"], rec["head"]),
                         ("healer", True, False, "stormwaker", "soulsoother"))
        self.assertEqual(rec["maneuvers"], [7, 7, 8])
        self.assertEqual(self.saved()["SQUAD_PUPS_12"], BUILT_IN["order"].index("healer") + 2)
        ok, text = self.change("preset", "nonsense")
        self.assertFalse(ok)
        self.assertTrue(text.startswith("Presets: role melee tank"))
        self.assertEqual(self.change("preset", "role"), (True, "Ayame's automaton uses the default again (the melee preset)."))
        self.assertEqual(self.state()[0]["preset"], "melee")

    def test_frame_head_attach_detach(self):
        self.assertEqual(self.change("frame", "sharpshot"), (True, "Ayame: Sharpshot frame."))
        rec, _ = self.state()
        self.assertEqual((rec["custom"], rec["frame"], rec["head"], rec["attach"]),
                         (True, "sharpshot", "valoredge", ids("tension_spring_ii", "attuner")))
        self.assertEqual((rec["maneuvers"], rec["man_from"]), ([1, 5, 3], "own"))     # the preset's are kept as her own
        self.assertEqual(self.change("attach", 8449), (True, "Ayame: Strobe attached (3/12)."))
        self.assertEqual(self.change("attach", 8449), (False, "Ayame can't take Strobe: already on."))
        self.assertEqual(self.change("attach", pp._BY_NAME["turbo_charger"]),
                         (False, "Ayame can't take Turbo Charger: your squad does not have one yet (trade one to a squad mate)."))
        self.assertEqual(self.change("attach", pp._BY_NAME["coiler"]), (False, "Ayame can't take Coiler: it is from after this world's era."))
        self.assertEqual(self.change("detach", pp._BY_NAME["attuner"]), (True, "Ayame: Attuner off (2/12)."))
        self.assertEqual(self.change("detach", pp._BY_NAME["attuner"]), (False, "Attuner is not on Ayame's automaton."))
        self.assertEqual(self.state()[0]["attach"], ids("tension_spring_ii", "strobe"))
        self.assertEqual(self.change("detach", "all"), (True, "Ayame: all attachments off (0/12)."))
        ok, text = self.change("head", "nothing")
        self.assertEqual((ok, text), (False, "head: harlequin valoredge sharpshot stormwaker soulsoother spiritreaver"))

    def test_a_smaller_frame_takes_off_what_no_longer_fits(self):
        self.change("frame", "valoredge", free=True)
        for name in ("tension_spring_ii", "tension_spring", "attuner", "inhibitor", "flame_holder"):
            self.change("attach", pp._BY_NAME[name], free=True)
        ok, text = self.change("frame", "stormwaker", free=True)
        self.assertTrue(ok and "No longer fits, taken off: " in text, text)
        rec, _ = self.state(free=True)
        self.assertLessEqual(pp.used(rec["attach"])[0], pp.capacity(rec["frame"], rec["head"])[0])

    def test_level(self):
        self.mate = mate(level=9)
        self.assertEqual(self.change("frame", "valoredge"),
                         (False, "Ayame is level 9: the Valoredge frame is for level 10 and up (the Harlequin until then)."))
        self.assertTrue(self.change("frame", "harlequin")[0])

    def test_maneuvers(self):
        self.assertEqual(self.change("maneuvers", [2, 2, 8]), (True, "Ayame's maneuvers in a fight: Ice, Ice, Dark."))
        self.assertEqual(self.saved()["SQUAD_PUPM_12"], 228)
        self.assertEqual(self.change("maneuvers", "off"), (True, "Ayame's maneuvers in a fight: none."))
        self.assertEqual((self.state()[0]["maneuvers"], self.state()[0]["man_from"]), ([], "off"))
        self.assertEqual(self.change("maneuvers", "preset"), (True, "Ayame's maneuvers in a fight: Fire, Thunder, Wind."))
        self.assertEqual(self.state()[0]["man_from"], "preset")
        self.assertEqual(self.change("maneuvers", []), (True, "Ayame's maneuvers in a fight: none."))

    def test_a_zero_is_written_never_deleted(self):
        # the map server reads these rows again while you play, and that read renews only the rows it finds
        self.change("frame", "sharpshot")
        self.change("attach", 8449)
        self.change("reset")
        saved = self.saved()
        for name in ["SQUAD_PUPS_12", "SQUAD_PUPF_12", "SQUAD_PUPH_12", "SQUAD_PUPM_12"] + [f"SQUAD_PUPA_12_{n}" for n in range(1, 13)]:
            self.assertEqual(saved.get(name, "no row"), 0, name)
        self.assertEqual(self.state()[0]["preset"], "melee")
        self.assertTrue(pp.is_on(self.conn, 7))
        pp.set_on(self.conn, 7, False)
        self.assertFalse(pp.is_on(self.conn, 7))
        pp.set_on(self.conn, 7, True)
        self.assertTrue(pp.is_on(self.conn, 7))
        self.assertEqual(self.saved()["SQUAD_PUP_OFF"], 0)

    def test_names_the_passport_and_the_squad_backup_carry(self):
        self.change("frame", "sharpshot")
        for name in self.saved():
            if name != "SQUAD_PUP_OFF":
                self.assertRegex(name, r"^SQUAD_[A-Z_]*_\d+(?:_\d+)?$")

    def test_an_unknown_change(self):
        self.assertFalse(self.change("dance")[0])


class TheServersOwnFile(unittest.TestCase):
    def test_built_in_when_there_is_no_server(self):
        self.assertEqual(pp.rules(None)["source"], "built-in")
        self.assertEqual(pp.rules(os.path.join(KIT, "no-such-folder"))["source"], "built-in")

    def test_a_file_this_does_not_understand(self):
        import tempfile
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, "modules", "custom", "lua"))
        path = os.path.join(root, "modules", "custom", "lua", "squad_puppet.lua")
        with open(path, "w") as f:
            f.write("PU.PRESETS = { melee = { frame = 'tank_tread', head = 'valoredge', maneuvers = { 'fire' }, attach = { 'strobe' } } }\n"
                    "PU.PRESET_ORDER = { 'melee' }\nPU.ROLE_PRESET = { auto = 'melee', tank = 'melee', damage = 'melee', healer = 'melee', support = 'melee' }\n"
                    "PU.PART_LEVEL = 10\n")
        self.assertEqual(pp.rules(root)["source"], "built-in")                        # a frame this file does not know
        with open(path, "w") as f:
            f.write("PU.PRESETS = {\n    brawler = { -- a note\n        frame = 'valoredge', head = 'harlequin', maneuvers = { 'fire', 'fire' },\n"
                    "        attach = { 'strobe',\n                   'attuner' }, -- two\n    },\n}\n"
                    "PU.PRESET_ORDER = { 'brawler' }\nPU.ROLE_PRESET = { auto = 'brawler', tank = 'brawler', damage = 'brawler', healer = 'brawler', support = 'brawler' }\n"
                    "PU.PART_LEVEL    = 25\nPU.KEEP_SECS     = 30   -- seconds\n")
        got = pp.rules(root)
        self.assertEqual((got["source"], got["order"], got["part_level"], got["live_seconds"]), ("server", ["brawler"], 25, 30))
        self.assertEqual(got["presets"]["brawler"], {"frame": "valoredge", "head": "harlequin", "maneuvers": ["fire", "fire"], "attach": ["strobe", "attuner"]})
        conn = database()
        give(conn, "strobe")
        m = mate(level=20)
        rec = pp.record(conn, 7, m, pp.context(conn, 7, m, False, False), got)
        self.assertEqual((rec["preset"], rec["frame"], rec["head"], rec["held"], rec["attach"]), ("brawler", "harlequin", "harlequin", True, [8449]))

    @unittest.skipUnless(os.path.isfile(LUA), "the server's squad_puppet.lua was not found (set XIF_SERVER_DIR)")
    def test_the_data_is_the_servers(self):
        with open(LUA, encoding="utf-8") as f:
            text = f.read()
        rows = re.findall(r"\[(\d+)\] = \{ '([^']+)', (\d+), (\d+)(, true)? \}", text)
        self.assertEqual(len(rows), 117)
        for item_id, name, slots, trade, later in rows:
            self.assertEqual(pp.ATTACH[int(item_id)], (name, int(slots), int(trade), bool(later)), name)
        for name, part_id, slots in re.findall(r"(\w+)\s*=\s*\{ id = (\d+), slots = (\d+) \}", text):
            table = pp.FRAMES if int(part_id) >= 32 else pp.HEADS
            self.assertEqual(table[name], (int(part_id), int(slots)), name)
        got = pp.rules(SERVER)
        self.assertEqual(got["source"], "server", "the presets in the server's file could not be read")
        if (got["presets"], got["order"], got["role_preset"], got["part_level"]) != (pp.PRESETS, pp.PRESET_ORDER, pp.ROLE_PRESET, pp.PART_LEVEL):
            print("\nnote: the server's presets differ from the built-in copy in launcher_puppet.py (the launcher uses the server's).")


if __name__ == "__main__":
    unittest.main(verbosity=1)
