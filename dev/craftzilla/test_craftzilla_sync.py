"""Craftzilla between the app, xiforever.com and the launcher (python dev/craftzilla/test_craftzilla_sync.py).

Part 1 runs the real armory service on a free local port: a card keeps its crafting part for the owner's phone only, a
crafting report is cleaned and queued, and the phone sees it as pending. Part 2 runs the launcher's own code on a
stand-in database (sqlite3 takes the same ? placeholders): the card's crafting part, and a report taken into the bags,
the delivery box, the skills and the gil."""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(KIT, "dev", "armory"))
sys.path.insert(0, KIT)
import armory_service as A  # noqa: E402
import launcher_armory as L  # noqa: E402

OWNER, PHONE = "a" * 32, "c" * 32
CRAFT = {"bags": [[640, 12], [4096, 5], [0, 3], [70000, 1], "junk"], "keys": [1986, "x"], "rate": 2.5, "hq": 99, "cap": 600, "spec": 3200,
         "modern": False, "tags": ["ROTZ", "COP", "<b>"], "ahRate": 0.5, "ah": True, "secret": "no"}


def card(**over):
    c = {"name": "Hurami", "race": 5, "face": 3, "nation": 2, "mjob": 4, "mlvl": 75, "gil": 5000, "crafts": {"Smithing": {"skill": 12.3, "rank": 1}},
         "fishing": {"skill": 1, "rank": 0, "cap": 10}, "craft": CRAFT}
    c.update(over)
    return c


class Hub(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.arm = A.Armory(tempfile.mkdtemp())
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), A.make_handler(cls.arm, os.path.join(KIT, "dev", "armory", "static")))
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def req(self, path, body=None, key=None, phone=None, raw=False):
        headers = {"Content-Type": "application/json"}
        if key:
            headers["X-Armory-Key"] = key
        if phone:
            headers["X-Armory-Phone"] = phone
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=None if body is None else json.dumps(body).encode(), headers=headers)
        try:
            with urllib.request.urlopen(r, timeout=10) as res:
                data = res.read()
                return res.status, data if raw else json.loads(data)
        except urllib.error.HTTPError as e:
            data = e.read()
            return e.code, data if raw else json.loads(data or b"{}")

    def test_1_card_and_report(self):
        self.req("/armory/api/sync", {"cards": [card()]}, key=OWNER)
        pair = self.req("/armory/api/pair", {}, key=OWNER)[1]["code"]
        self.assertTrue(self.req("/armory/api/claim", {"code": pair}, phone=PHONE)[1]["ok"])
        mine = self.req("/armory/api/me", phone=PHONE)[1]["cards"][0]["craft"]
        self.assertEqual(mine["bags"], [[640, 12], [4096, 5]])              # junk, item 0 and impossible ids are dropped
        self.assertEqual((mine["keys"], mine["rate"], mine["hq"], mine["tags"], mine["ahRate"]), ([1986], 2.5, 20.0, ["ROTZ", "COP"], 0.5))
        self.assertNotIn("secret", mine)
        code, page = self.req("/c/Hurami", raw=True)                          # strangers never see the bags
        self.assertEqual(code, 200)
        self.assertNotIn(b"4096", page.split(b"</head>")[-1].replace(b"#4096", b""))
        self.assertNotIn("craft", A.public_card(self.arm.cards["hurami"]["card"]))
        report = {"id": "craft-0001-abcd", "char": "Hurami", "catches": [], "skill": 0, "gil": 0, "gilFound": 0, "bait": [],
                  "craft": {"n": 3, "gil": 120, "made": [{"item": 649, "count": 2}, {"item": 0, "count": 5}, "x"], "used": [{"item": 640, "count": 9}],
                            "skills": {"Smithing": 4, "Woodworking": -1, "Fishing": 50, "Hacking": 3, "Cooking": "x"}, "extra": 1}}
        self.assertTrue(self.req("/armory/api/fish", report, phone=PHONE)[1]["ok"])
        got = self.req("/armory/api/fish", key=OWNER)[1]["reports"][0]["craft"]
        self.assertEqual(got, {"n": 3, "gil": 120, "made": [{"item": 649, "count": 2}], "used": [{"item": 640, "count": 9}],
                               "skills": {"Smithing": 4, "Woodworking": -1}})
        pending = self.req("/armory/api/me", phone=PHONE)[1]["pending"][0]
        self.assertEqual((pending["gil"], pending["craft"]["n"]), (120, 3))    # the phone sees its crafting on the way
        plain = {"id": "fish-0002-abcd", "char": "Hurami", "catches": [{"item": 4401, "count": 1}], "skill": 1, "gil": 7, "craft": {"n": 0}}
        self.req("/armory/api/fish", plain, phone=PHONE)
        reports = self.req("/armory/api/fish", key=OWNER)[1]["reports"]
        self.assertNotIn("craft", reports[1])                                 # an empty crafting part is no part
        self.assertEqual(self.req("/armory/api/me", phone=PHONE)[1]["pending"][1]["gil"], 7)

    def test_2_icons_of_craft_items(self):
        self.assertIn(649, self.arm.craft_items)                              # (the list the builder wrote beside the service)
        self.assertNotIn(1, self.arm.craft_items)


SCHEMA = """
CREATE TABLE accounts (id INTEGER, login TEXT);
CREATE TABLE chars (charid INTEGER, accid INTEGER, charname TEXT, nation INTEGER, playtime INTEGER, quests BLOB, keyitems BLOB, titles BLOB, timecreated INTEGER);
CREATE TABLE char_look (charid INTEGER, race INTEGER, face INTEGER, size INTEGER);
CREATE TABLE char_stats (charid INTEGER, mjob INTEGER, sjob INTEGER, mlvl INTEGER, slvl INTEGER, hp INTEGER, mp INTEGER);
CREATE TABLE char_jobs (charid INTEGER);
CREATE TABLE char_equip (charid INTEGER, equipslotid INTEGER, slotid INTEGER, containerid INTEGER);
CREATE TABLE char_inventory (charid INTEGER, location INTEGER, slot INTEGER, itemId INTEGER, quantity INTEGER);
CREATE TABLE char_skills (charid INTEGER, skillid INTEGER, value INTEGER, `rank` INTEGER);
CREATE TABLE char_vars (charid INTEGER, varname TEXT, value INTEGER);
CREATE TABLE item_basic (itemid INTEGER, name TEXT, stackSize INTEGER);
CREATE TABLE delivery_box (charid INTEGER, charname TEXT, box INTEGER, slot INTEGER, itemid INTEGER, itemsubid INTEGER, quantity INTEGER, senderid INTEGER, sender TEXT);
"""


def world(mode=0):
    conn = sqlite3.connect(":memory:")
    conn.create_function("UNIX_TIMESTAMP", 1, lambda v: int(v or 0))
    conn.executescript(SCHEMA)
    keys = bytearray(128 * 7)
    for ki in (1986, 2018):                                                   # Lumberjack and Tanning
        keys[(ki // 512) * 128 + (ki % 512) // 8] |= 1 << (ki % 8)
    keys[(1987 // 512) * 128 + 64 + (1987 % 512) // 8] |= 1 << (1987 % 8)     # Boltmaker only "seen", not had
    conn.execute("INSERT INTO accounts VALUES (1000, 'me')")
    conn.execute("INSERT INTO chars VALUES (1, 1000, 'Hurami', 2, 100, NULL, ?, NULL, 5)", (bytes(keys),))
    conn.execute("INSERT INTO char_look VALUES (1, 5, 3, 0)")
    conn.execute("INSERT INTO char_stats VALUES (1, 3, 4, 40, 20, 500, 400)")
    rows = [(0, 0, 65535, 5000),            # gil
            (0, 1, 640, 12), (0, 2, 640, 5), (5, 1, 640, 3),                # copper ore: inventory twice, the satchel
            (1, 1, 640, 40),                                                # ...and the Mog Safe (seen since 2026-12-08, FalconX51)
            (0, 3, 4096, 6), (0, 4, 12432, 1), (0, 5, 12432, 1),            # crystals; two Faceguards, one of them worn
            (0, 6, 4509, 12), (0, 7, 17396, 9)]                             # distilled water; bait (not a craft material)
    conn.executemany("INSERT INTO char_inventory VALUES (1, ?, ?, ?, ?)", rows)
    conn.execute("INSERT INTO char_equip VALUES (1, 4, 4, 0)")              # head: the Faceguard in inventory slot 4
    conn.executemany("INSERT INTO char_skills VALUES (1, ?, ?, ?)", [(50, 95, 0), (49, 650, 6)])
    conn.executemany("INSERT INTO item_basic VALUES (?, ?, ?)", [(649, "bronze_ingot", 12), (640, "copper_ore", 12), (12432, "faceguard", 1),
                                                                 (4096, "fire_crystal", 12), (4401, "moat_carp", 12)])
    if mode:
        conn.execute("INSERT INTO char_vars VALUES (1, '[HC]Mode', ?)", (mode,))
    conn.commit()
    return conn


def kit(all_crafts=True, **rates):
    folder = tempfile.mkdtemp()
    with open(os.path.join(folder, "craftzilla_items.json"), "w") as f:
        json.dump({"items": [640, 4096, 12432, 4509, 649], "keys": [1986, 1987, 2018, 2041]}, f)
    return folder


CRAFT_WORLD = {"items": frozenset([640, 4096, 12432, 4509, 649]), "keys": [1986, 1987, 2018, 2041], "rate": {0: 2.0, 2: 3.0}, "hq": {0: 1.0},
               "ahRate": {0: 1.0, 4: 0.8}, "cap": 600, "spec": 3200, "modern": False, "tags": ["ROTZ", "COP", "TOAU"], "ah": True}


class Launcher(unittest.TestCase):
    def test_1_card(self):
        c = L.build_card(world(), 1, craft=CRAFT_WORLD)["craft"]
        self.assertEqual(c["bags"], [[640, 60], [4096, 6], [4509, 12], [12432, 1]])     # carried and Mog House bags; never gil, bait or what is worn
        self.assertEqual(c["keys"], [1986, 2018])                                       # had, not merely seen
        self.assertEqual((c["rate"], c["ahRate"], c["ah"], c["spec"], c["tags"]), (2.0, 1.0, True, 3200, ["ROTZ", "COP", "TOAU"]))
        steel = L.build_card(world(2), 1, craft=CRAFT_WORLD)["craft"]
        self.assertEqual((steel["rate"], steel["ah"]), (3.0, False))                    # a hardcore profile's rate; no auction house
        self.assertEqual(L.build_card(world(4), 1, craft=CRAFT_WORLD)["craft"]["ahRate"], 0.8)
        self.assertNotIn("craft", L.build_card(world(), 1))                             # no data file: no crafting part

    def test_2_world(self):
        folder = kit()
        w = L.craft_world(folder)
        self.assertEqual((sorted(w["items"]), w["keys"], w["cap"]), ([640, 649, 4096, 4509, 12432], [1986, 1987, 2018, 2041], 600))
        self.assertIn("ROTZ", w["tags"])
        self.assertIsNone(L.craft_world(tempfile.mkdtemp()))

    def test_3_apply(self):
        conn = world()
        rep = {"id": "craft-1", "char": "Hurami", "catches": [], "skill": 0, "gil": 0, "gilFound": 0, "bait": [],
               "craft": {"n": 6, "gil": 700, "made": [{"item": 649, "count": 14}, {"item": 99999, "count": 1}],
                         "used": [{"item": 640, "count": 19}, {"item": 4096, "count": 6}, {"item": 12432, "count": 2}],
                         "skills": {"Smithing": 12, "Woodworking": 100, "Cooking": 3}}}
        lines = []
        self.assertEqual(L.apply_reports(conn, [rep], lines.append), ["craft-1"])
        q = lambda sql, *p: conn.execute(sql, p).fetchall()
        self.assertEqual(q("SELECT location, slot, quantity FROM char_inventory WHERE itemId = 640 ORDER BY location, slot"),
                         [(1, 1, 40), (5, 1, 1)])                              # 19 from the carried bags in order; the Mog Safe untouched
        self.assertEqual(q("SELECT COUNT(*) FROM char_inventory WHERE itemId = 4096"), [(0,)])
        self.assertEqual(q("SELECT slot FROM char_inventory WHERE itemId = 12432"), [(4,)])      # the worn Faceguard stays; the other went
        self.assertEqual(q("SELECT quantity FROM char_inventory WHERE itemId = 65535"), [(4300,)])
        self.assertEqual(q("SELECT slot, itemid, quantity, sender FROM delivery_box ORDER BY slot"),
                         [(8, 649, 12, "Craftzilla"), (9, 649, 2, "Craftzilla")])
        self.assertEqual(dict(q("SELECT skillid, value FROM char_skills")), {50: 100, 49: 700, 56: 3})   # each up to its guild rank's cap
        self.assertEqual(len(lines), 1)
        for part in ("Craftzilla: 6 crafts", "14 items in the delivery box", "Smithing +0.5 (now 10.0)", "gil -700", "1 material had already left"):
            self.assertIn(part, lines[0])
        # the next report fills the waiting stack first; the specialization rule can take skill away
        rep2 = {"id": "craft-2", "char": "Hurami", "craft": {"n": 1, "made": [{"item": 649, "count": 11}], "skills": {"Woodworking": -4}}}
        L.apply_reports(conn, [rep2], lines.append)
        self.assertEqual(q("SELECT slot, quantity FROM delivery_box ORDER BY slot"), [(8, 12), (9, 12), (10, 1)])
        self.assertEqual(q("SELECT value FROM char_skills WHERE skillid = 49"), [(696,)])
        # fishing still arrives as before, from its own sender, in the same report as crafting
        both = {"id": "both-3", "char": "Hurami", "catches": [{"item": 4401, "count": 3}], "skill": 5, "gil": 100, "gilFound": 0, "bait": [],
                "craft": {"n": 1, "gil": 50, "made": [{"item": 649, "count": 1}]}}
        L.apply_reports(conn, [both], lines.append)
        self.assertEqual(q("SELECT itemid, quantity, sender FROM delivery_box WHERE slot >= 10 ORDER BY slot"),
                         [(649, 2, "Craftzilla"), (4401, 3, "Phone Fishing")])
        self.assertEqual(q("SELECT quantity FROM char_inventory WHERE itemId = 65535"), [(4150,)])
        self.assertIn("3 catches", lines[-1])
        self.assertIn("Craftzilla: 1 craft on your phone", lines[-2])
        # a character that is not here: nothing happens, the report waits
        self.assertEqual(L.apply_reports(conn, [dict(rep, id="x", char="Nobody")], lines.append), [])

    def test_4_sold_in_the_app(self):
        """(2026-12-06, notsensible) results sold in the app: the gil comes first, so a gil spend made with it never clips"""
        conn = world()
        rep = {"id": "sell-1", "char": "Hurami", "craft": {"n": 2, "gil": 6000, "earned": 2500, "sold": [{"item": 649, "count": 2}]}}
        lines = []
        self.assertEqual(L.apply_reports(conn, [rep], lines.append), ["sell-1"])
        self.assertEqual(conn.execute("SELECT quantity FROM char_inventory WHERE itemId = 65535").fetchall(), [(1500,)])   # 5000 + 2500 - 6000
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM delivery_box").fetchall(), [(0,)])                         # sold: nothing comes home
        self.assertIn("sold for 2500 gil", lines[0])
        rich = {"id": "sell-2", "char": "Hurami", "craft": {"n": 1, "earned": 10 ** 9}}
        L.apply_reports(conn, [rich], lines.append)
        self.assertEqual(conn.execute("SELECT quantity FROM char_inventory WHERE itemId = 65535").fetchall(), [(999999999,)])


if __name__ == "__main__":
    unittest.main(verbosity=1)
