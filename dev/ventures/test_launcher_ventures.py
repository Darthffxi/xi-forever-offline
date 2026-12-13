"""The launcher's venture relay with a stand-in hub and game (python3 dev/ventures/test_launcher_ventures.py)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")))
import launcher_armory as A  # noqa: E402
import launcher_ventures as LV  # noqa: E402


class Relay(unittest.TestCase):
    def setUp(self):
        self.kit = tempfile.mkdtemp()
        data = A.load(self.kit)
        data["paired"] = True
        A.save(data, self.kit)
        self.calls, self.delivered = [], []
        self.hub = {"away": [{"char": "Hurami", "slot": 2, "end": 2000000000, "camp": "Qufim Island (the shore)"}],
                    "done": [{"id": "v1", "char": "Hurami", "camp": "Valkurm Dunes", "gil": 40,
                              "mates": [{"slot": 1, "name": "Ayame", "exp": 6000}], "items": [[4096, 2], [926, 1]]}]}

        def caller(path, body=None):
            self.calls.append((path, body))
            return self.hub if path.endswith("/launcher") else {"ok": True}

        LV.deliver = lambda conn, char, items, log=print: self.delivered.append((char, items)) or True
        LV.build_roster = lambda conn: {"chars": []}
        self.routes = LV.routes
        LV.routes = lambda kit=None: (False, False)            # both switches off: everything to the delivery box at once
        self.r = LV.Relay({}, self.kit, caller=caller, connector=lambda: type("C", (), {"close": lambda s: None})())

    def tearDown(self):
        LV.routes = self.routes

    def path(self, n):
        return os.path.join(self.kit, "ventures", n)

    def test_flow(self):
        self.r.look()
        self.assertIn("Hurami|2|2000000000|Qufim Island (the shore)", open(self.path("away.txt")).read())
        self.assertEqual(open(self.path("in.txt")).read(), "v1|Hurami|40|Valkurm Dunes|1:6000\n")
        self.r.look()                                          # the game hasn't taken it in yet: not written twice
        self.assertEqual(open(self.path("in.txt")).read().count("v1|"), 1)
        self.assertEqual(self.delivered, [])
        with open(self.path("out.txt"), "w") as f:
            f.write("v1|ok\n")                                 # the game took it in
        self.r.look()
        self.assertEqual(self.delivered, [("Hurami", [[4096, 2], [926, 1]])])
        self.assertIn(("/armory/api/ventures/applied", {"ids": ["v1"]}), self.calls)
        self.assertEqual(open(self.path("in.txt")).read(), "")
        self.r.look()                                          # the hub still lists it (lost answer): nothing twice
        self.assertEqual(len(self.delivered), 1)

    def test_crystals_wait_for_the_moogle(self):
        """(2026-12-12) Ephemeral Moogles on: the crystals are held for the next PLAY, the rest is delivered now."""
        LV.routes = lambda kit=None: (True, False)
        self.r.look()
        with open(self.path("out.txt"), "w") as f:
            f.write("v1|ok\n")
        self.r.look()
        self.assertEqual(self.delivered, [("Hurami", [[926, 1]])])
        self.assertEqual(A.load(self.kit)["ventures"]["held"], [{"id": "v1", "char": "Hurami", "items": [[4096, 2]]}])
        self.r.look()
        self.assertEqual(len(A.load(self.kit)["ventures"]["held"]), 1)                      # never held twice

    def test_changed_squads_go_to_the_hub_within_minutes(self):
        """(2026-12-12, Jaymz) exp earned in game reaches the hub soon, so a venture started from the phone is planned from it."""
        t = [1000000.0]
        squads = {"chars": [{"name": "Hurami", "mates": [{"slot": 1, "level": 32, "exp": 0}]}]}
        LV.build_roster = lambda conn: squads
        r = LV.Relay({}, self.kit, caller=lambda path, body=None: self.calls.append((path, body)) or {"ok": True},
                     connector=lambda: type("C", (), {"close": lambda s: None})(), clock=lambda: t[0], engine=None, ui=None)
        sent = lambda: [b for p, b in self.calls if p.endswith("/ventures/roster")]
        r.refresh_rosters()
        self.assertEqual(len(sent()), 1)                       # the first time: sent
        t[0] += 120
        r.refresh_rosters()
        self.assertEqual(len(sent()), 1)                       # nothing changed: not sent again before the ten minutes
        squads = {"chars": [{"name": "Hurami", "mates": [{"slot": 1, "level": 32, "exp": 3100}]}]}
        t[0] += 30
        r.refresh_rosters()
        self.assertEqual(len(sent()), 1)                       # compared at most once a minute
        t[0] += 61
        r.refresh_rosters()
        self.assertEqual(len(sent()), 2)                       # the exp changed: sent
        self.assertEqual(sent()[-1]["chars"][0]["mates"][0]["exp"], 3100)
        t[0] += 601
        r.refresh_rosters()
        self.assertEqual(len(sent()), 3)                       # and every ten minutes anyway

    def test_quiet_when_not_paired(self):
        data = A.load(self.kit)
        data["paired"] = False
        A.save(data, self.kit)
        self.r.look()
        self.assertEqual(self.calls, [])


class PutAway(unittest.TestCase):
    """(2026-12-12) put_away_held at PLAY: the Ephemeral Moogle, then XITrove, then the delivery box."""

    def setUp(self):
        import sqlite3
        self.kit = tempfile.mkdtemp()
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript("""
            CREATE TABLE accounts (id INTEGER, login TEXT);
            INSERT INTO accounts VALUES (1000, 'me');
            CREATE TABLE chars (charid INTEGER, accid INTEGER, charname TEXT, timecreated INTEGER);
            INSERT INTO chars VALUES (1, 1000, 'Hurami', 5);
            CREATE TABLE char_vars (charid INTEGER, varname TEXT, value INTEGER);
            CREATE TABLE char_points (charid INTEGER, fire_crystals INTEGER, ice_crystals INTEGER, wind_crystals INTEGER, earth_crystals INTEGER,
                                      lightning_crystals INTEGER, water_crystals INTEGER, light_crystals INTEGER, dark_crystals INTEGER);
            INSERT INTO char_points VALUES (1, 4990, 0, 0, 0, 0, 0, 0, 0);
            CREATE TABLE item_basic (itemid INTEGER, stackSize INTEGER, flags INTEGER);
            INSERT INTO item_basic VALUES (4096, 12, 0), (4097, 12, 0), (926, 12, 0), (13000, 1, 49152);
            CREATE TABLE delivery_box (charid INTEGER, charname TEXT, box INTEGER, slot INTEGER, itemid INTEGER, itemsubid INTEGER, quantity INTEGER,
                                       senderid INTEGER, sender TEXT);
            CREATE TABLE warehouse_account (accid INTEGER, owner_login TEXT, capacity INTEGER, rev INTEGER, lock_state TEXT, lock_detail TEXT);
            INSERT INTO warehouse_account VALUES (1000, 'me', 0, 0, '', '');
            CREATE TABLE warehouse_item (id INTEGER PRIMARY KEY AUTOINCREMENT, accid INTEGER, owner TEXT, itemid INTEGER, quantity INTEGER,
                                         signature TEXT, extra BLOB, from_charid INTEGER);
            CREATE TABLE warehouse_log (id INTEGER PRIMARY KEY AUTOINCREMENT, accid INTEGER, actor_charid INTEGER, reqid TEXT, op TEXT, params TEXT,
                                        result TEXT, item_row INTEGER, inv_slot INTEGER, itemid INTEGER, quantity INTEGER, signature TEXT,
                                        extra BLOB, gen INTEGER, rev INTEGER, UNIQUE (accid, reqid));""")
        self.has, self.routes = A._has, LV.routes
        A._has = lambda cur, table: bool(cur.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchall())
        data = A.load(self.kit)
        data["ventures"] = {"handed": {}, "delivered": ["v1"], "held": [{"id": "v1", "char": "Hurami", "items": [[4096, 30], [4097, 3], [926, 14]]}]}
        A.save(data, self.kit)
        self.said = []

    def tearDown(self):
        A._has, LV.routes = self.has, self.routes

    def q(self, sql):
        return self.conn.execute(sql).fetchall()

    def test_moogle_then_trove_then_box(self):
        LV.routes = lambda kit=None: (True, True)
        self.assertEqual(LV.put_away_held(self.conn, self.kit, self.said.append), 1)
        self.assertEqual(self.q("SELECT fire_crystals, ice_crystals FROM char_points"), [(5000, 3)])       # 10 of the 30 fit under 5000
        self.assertEqual(self.q("SELECT itemid, quantity FROM warehouse_item ORDER BY id"), [(926, 12), (926, 2), (4096, 12), (4096, 8)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM delivery_box"), [(0,)])
        self.assertEqual(A.load(self.kit)["ventures"]["held"], [])
        self.assertIn("13 crystal(s) to the Ephemeral Moogle", self.said[0])
        self.assertEqual(LV.put_away_held(self.conn, self.kit, self.said.append), 0)                          # nothing twice

    def test_moogle_only_the_rest_to_the_box(self):
        LV.routes = lambda kit=None: (True, False)
        LV.put_away_held(self.conn, self.kit, self.said.append)
        self.assertEqual(self.q("SELECT COUNT(*) FROM warehouse_item"), [(0,)])
        self.assertEqual(sorted(self.q("SELECT itemid, quantity FROM delivery_box")), [(926, 2), (926, 12), (4096, 8), (4096, 12)])

    def test_trove_only(self):
        LV.routes = lambda kit=None: (False, True)
        LV.put_away_held(self.conn, self.kit, self.said.append)
        self.assertEqual(self.q("SELECT fire_crystals FROM char_points"), [(4990,)])
        self.assertEqual(self.q("SELECT SUM(quantity) FROM warehouse_item"), [(47,)])

    def test_a_character_that_is_away_waits(self):
        self.conn.execute("UPDATE chars SET charname = 'Other'")
        LV.routes = lambda kit=None: (True, True)
        self.assertEqual(LV.put_away_held(self.conn, self.kit, self.said.append), 0)
        self.assertEqual(len(A.load(self.kit)["ventures"]["held"]), 1)

    def test_split(self):
        self.assertEqual(LV.split_held(self.conn, [[4096, 2], [926, 1], [13000, 1]], False, False), ([[4096, 2], [926, 1], [13000, 1]], []))
        self.assertEqual(LV.split_held(self.conn, [[4096, 2], [926, 1], [13000, 1]], True, False), ([[926, 1], [13000, 1]], [[4096, 2]]))
        self.assertEqual(LV.split_held(self.conn, [[4096, 2], [926, 1], [13000, 1]], False, True), ([[13000, 1]], [[4096, 2], [926, 1]]))   # Rare/Ex: now


if __name__ == "__main__":
    unittest.main(verbosity=1)
