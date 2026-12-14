"""(2026-12-08) The app and XITrove: app_trove.py and launcher_armory with the trove switched on.
Run: python dev/armory/test_app_trove.py"""
import os
import sys
import unittest

KIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(KIT, "dev", "craftzilla"))
sys.path.insert(0, KIT)
import app_trove as T  # noqa: E402
import launcher_armory as L  # noqa: E402
import test_craftzilla_sync as Z  # noqa: E402

TROVE = """
CREATE TABLE warehouse_account (accid INTEGER, owner_login TEXT, capacity INTEGER, rev INTEGER, lock_state TEXT, lock_detail TEXT);
CREATE TABLE warehouse_item (id INTEGER PRIMARY KEY AUTOINCREMENT, accid INTEGER, owner TEXT, itemid INTEGER, quantity INTEGER,
                             signature TEXT, extra BLOB, from_charid INTEGER);
CREATE TABLE warehouse_log (id INTEGER PRIMARY KEY AUTOINCREMENT, accid INTEGER, actor_charid INTEGER, reqid TEXT, op TEXT, params TEXT,
                            result TEXT, item_row INTEGER, inv_slot INTEGER, itemid INTEGER, quantity INTEGER, signature TEXT,
                            extra BLOB, gen INTEGER, rev INTEGER, UNIQUE (accid, reqid));
"""


def world(mode=0, lock=""):
    conn = Z.world(mode)
    conn.executescript(TROVE)
    conn.execute("INSERT INTO warehouse_account VALUES (1000, 'me', 0, 7, ?, '')", (lock,))
    rows = [("", 640, 30, "", None), ("", 640, 5, "", bytes(24)),           # copper ore, two plain stacks
            ("", 4096, 12, "", None),                                         # fire crystals
            ("", 640, 9, "Hurami", None),                                     # signed: never used
            ("", 17396, 20, "", None), ("", 17386, 1, "", None),              # bait; a rod
            ("1:5", 640, 99, "", None)]                                       # a hardcore character's own trove
    conn.executemany("INSERT INTO warehouse_item (accid, owner, itemid, quantity, signature, extra, from_charid) VALUES (1000, ?, ?, ?, ?, ?, 1)", rows)
    conn.execute("CREATE TABLE fishing_rod (rodid INTEGER)")
    conn.execute("CREATE TABLE fishing_bait (baitid INTEGER)")
    conn.executemany("INSERT INTO fishing_rod VALUES (?)", [(17386,)])
    conn.executemany("INSERT INTO fishing_bait VALUES (?)", [(17396,)])
    conn.commit()
    return conn


class AppTrove(unittest.TestCase):
    def test_counts(self):
        cur = world().cursor()
        self.assertEqual(T.counts(cur, 1), {640: 35, 4096: 12, 17396: 20, 17386: 1})      # signed stack left out, own trove not shared
        self.assertEqual(T.counts(world(mode=1).cursor(), 1), {640: 99})                   # Iron: only its own
        self.assertEqual(T.counts(world(lock="locked").cursor(), 1), {})
        self.assertEqual(T.counts(Z.world().cursor(), 1), {})                              # no XITrove tables

    def test_take_logs_and_bumps(self):
        conn = world()
        cur = conn.cursor()
        self.assertEqual(T.take(cur, 1, 640, 33, "rep-1", "c0"), 33)
        self.assertEqual(sorted(r[0] for r in cur.execute("SELECT quantity FROM warehouse_item WHERE itemid = 640 AND owner = ''")), [2, 9])
        log = cur.execute("SELECT op, itemid, quantity, rev, actor_charid FROM warehouse_log ORDER BY id").fetchall()
        self.assertEqual(log, [("app", 640, 5, 8, 1), ("app", 640, 28, 9, 1)])
        self.assertEqual(cur.execute("SELECT rev FROM warehouse_account").fetchone(), (9,))
        self.assertEqual(T.take(cur, 1, 640, 50, "rep-1", "c0"), 0)                         # the same request again: nothing
        self.assertEqual(T.take(cur, 1, 640, 50, "rep-2", "c0"), 2)                         # only the plain stack is left to use
        self.assertEqual(T.take(world(lock="x").cursor(), 1, 640, 5, "r", "c"), 0)

    def test_card_and_reports(self):
        conn = world()
        saved = L._has                                    # (launcher_armory asks MariaDB's information_schema)
        L._has = lambda cur, table: bool(cur.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchall())
        self.addCleanup(setattr, L, "_has", saved)
        off = L.build_card(conn, 1, craft=Z.CRAFT_WORLD)
        on = L.build_card(conn, 1, craft=Z.CRAFT_WORLD, trove=True)
        self.assertEqual(dict(off["craft"]["bags"])[640], 60)
        self.assertEqual(dict(on["craft"]["bags"])[640], 95)
        self.assertEqual(dict(on["craft"]["bags"])[4096], 18)
        self.assertEqual([b["qty"] for b in on["fishing"]["bait"]], [29])                   # 9 in the bag + 20 in the trove
        self.assertEqual([r["id"] for r in on["fishing"]["rods"]], [17386])
        self.assertEqual(off["fishing"]["rods"], [])
        rep = {"id": "t-1", "char": "Hurami", "catches": [], "skill": 0, "gil": 0, "gilFound": 0, "bait": [{"item": 17396, "count": 15}],
               "craft": {"n": 1, "used": [{"item": 640, "count": 70}, {"item": 4096, "count": 10}]}}
        self.assertEqual(L.apply_reports(conn, [rep], lambda s: None, trove=True), ["t-1"])
        q = lambda sql: conn.execute(sql).fetchall()
        self.assertEqual(q("SELECT COUNT(*) FROM char_inventory WHERE itemId IN (640, 4096, 17396)"), [(0,)])   # the bags first
        self.assertEqual(q("SELECT itemid, SUM(quantity) FROM warehouse_item WHERE owner = '' AND signature = '' GROUP BY itemid ORDER BY itemid"),
                         [(640, 25), (4096, 8), (17386, 1), (17396, 14)])
        self.assertEqual(q("SELECT COUNT(*) FROM warehouse_log WHERE op = 'app'"), [(4,)])

    def test_trove_off_leaves_it_alone(self):
        conn = world()
        rep = {"id": "t-2", "char": "Hurami", "bait": [{"item": 17396, "count": 15}], "craft": {"n": 1, "used": [{"item": 640, "count": 70}]}}
        L.apply_reports(conn, [rep], lambda s: None)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM warehouse_log").fetchone(), (0,))


class AppTrovePut(unittest.TestCase):
    """(2026-12-12) what the phone caught goes into the trove (app_trove.put, launcher_armory.deliver(trove=...))."""

    def test_put_fills_then_adds_and_logs(self):
        conn = world()
        cur = conn.cursor()
        self.assertEqual(T.put(cur, 1, 640, 20, 12, "rep-9", "f640"), 20)
        got = sorted(r[0] for r in cur.execute("SELECT quantity FROM warehouse_item WHERE itemid = 640 AND owner = '' AND signature = ''"))
        self.assertEqual(got, [1, 12, 12, 30])            # the stack of 5 is filled to 12, one new 12, one new 1; the 30 is over-full and left alone
        self.assertEqual(cur.execute("SELECT quantity FROM warehouse_item WHERE signature = 'Hurami'").fetchone(), (9,))   # signed: untouched
        log = cur.execute("SELECT op, itemid, quantity, rev, params FROM warehouse_log ORDER BY id").fetchall()
        self.assertEqual([r[:4] for r in log], [("app", 640, 7, 8), ("app", 640, 12, 9), ("app", 640, 1, 10)])
        self.assertTrue(all("dir=in" in r[4] for r in log))
        self.assertEqual(cur.execute("SELECT rev FROM warehouse_account").fetchone(), (10,))
        self.assertEqual(T.put(cur, 1, 640, 20, 12, "rep-9", "f640"), 0)                     # the same report again: nothing

    def test_put_respects_room_lock_and_own_trove(self):
        conn = world()
        cur = conn.cursor()
        cur.execute("UPDATE warehouse_account SET capacity = 7")     # 6 stacks of the account's trove are there
        self.assertEqual(T.put(cur, 1, 4401, 30, 12, "rep-1", "f4401"), 12)                 # room for one more stack only
        self.assertEqual(T.put(world(lock="locked").cursor(), 1, 4401, 5, 12, "r", "f"), 0)
        self.assertEqual(T.put(Z.world().cursor(), 1, 4401, 5, 12, "r", "f"), 0)             # no XITrove tables
        iron = world(mode=1).cursor()
        self.assertEqual(T.put(iron, 1, 4401, 5, 12, "r", "f"), 5)
        self.assertEqual(iron.execute("SELECT owner FROM warehouse_item WHERE itemid = 4401").fetchone()[0], "1:5")   # a hardcore character's own trove

    def test_single_items_one_per_stack(self):
        cur = world().cursor()
        self.assertEqual(T.put(cur, 1, 17386, 2, 1, "rep-2", "f17386"), 2)
        self.assertEqual(sorted(r[0] for r in cur.execute("SELECT quantity FROM warehouse_item WHERE itemid = 17386")), [1, 1, 1])


class AppTroveExtraBytes(unittest.TestCase):
    """(2026-12-13, Hasuko, Amikron) XITrove calls a stack with anything but 24 extra bytes invalid ("corrupt") and never
    hands it out: what the app puts in must carry them, and what it put in before is mended at PLAY."""

    def test_put_writes_24_zero_bytes(self):
        cur = world().cursor()
        self.assertEqual(T.put(cur, 1, 4401, 30, 12, "rep-3", "f4401"), 30)
        extras = [bytes(r[0]) if r[0] is not None else None for r in cur.execute("SELECT extra FROM warehouse_item WHERE itemid = 4401")]
        self.assertEqual(extras, [bytes(24)] * 3)
        T.put(cur, 1, 640, 7, 12, "rep-4", "f640")                         # fills the plain stack of 5 (and its NULL neighbour is over-full)
        for qty, extra in cur.execute("SELECT quantity, extra FROM warehouse_item WHERE itemid = 640 AND owner = '' AND signature = ''"):
            if qty == 12:
                self.assertEqual(bytes(extra), bytes(24))

    def _broken(self, lock=""):
        """A trove as v0.4.24 left it: two app-made stacks with NULL extra, one of them in a hardcore trove."""
        conn = world(lock=lock)
        cur = conn.cursor()
        for owner, item, qty in (("", 4401, 12), ("1:5", 4402, 3)):
            cur.execute("INSERT INTO warehouse_item (accid, owner, itemid, quantity, signature, extra, from_charid) VALUES (1000, ?, ?, ?, '', NULL, 1)",
                        (owner, item, qty))
            cur.execute("INSERT INTO warehouse_log (accid, actor_charid, reqid, op, params, result, item_row, inv_slot, itemid, quantity, "
                        "signature, extra, gen, rev) VALUES (1000, 1, ?, 'app', ?, 'x', ?, 0, ?, ?, '', NULL, 0, 7)",
                        (f"appold-{item}", f"char=1|item={item}|qty={qty}|src=xifo-app|dir=in", cur.lastrowid, item, qty))
        conn.commit()
        return conn

    def test_repair_mends_only_app_rows(self):
        conn = self._broken()
        cur = conn.cursor()
        self.assertEqual(T.repair(cur), 2)
        mended = {r[0]: bytes(r[1]) for r in cur.execute("SELECT itemid, extra FROM warehouse_item WHERE itemid IN (4401, 4402)")}
        self.assertEqual(mended, {4401: bytes(24), 4402: bytes(24)})
        untouched = cur.execute("SELECT COUNT(*) FROM warehouse_item WHERE extra IS NULL AND itemid IN (640, 4096, 17396, 17386)").fetchone()
        self.assertEqual(untouched, (6,))                                  # rows the app never wrote stay as they are
        log = cur.execute("SELECT op, actor_charid, reqid, itemid, rev FROM warehouse_log WHERE reqid LIKE 'appfix-%' ORDER BY id").fetchall()
        self.assertEqual([r[:2] + r[3:] for r in log], [("app", 1, 4401, 8), ("app", 1, 4402, 9)])
        self.assertEqual(cur.execute("SELECT rev FROM warehouse_account").fetchone(), (9,))
        self.assertEqual(T.repair(cur), 0)                                 # once only

    def test_repair_leaves_locked_and_counts_still_work(self):
        cur = self._broken(lock="locked").cursor()
        self.assertEqual(T.repair(cur), 0)
        cur = self._broken().cursor()
        T.repair(cur)
        self.assertEqual(T.counts(cur, 1)[4401], 12)                       # still a plain stack for the app

    def test_repair_world_commits_and_says_so(self):
        conn = self._broken()
        said = []
        self.assertEqual(T.repair_world(conn, said.append), 2)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM warehouse_item WHERE itemid IN (4401, 4402) AND extra IS NULL").fetchone(), (0,))
        self.assertIn("2 stacks", said[0])
        self.assertEqual(T.repair_world(Z.world(), said.append), 0)          # no XITrove tables: nothing, no error


if __name__ == "__main__":
    unittest.main()
