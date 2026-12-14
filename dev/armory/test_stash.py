"""(2026-12-04, Quaiton; Hurami: yes) What the app sends home goes into the Mog House storage first, the rest into the
delivery box (launcher_armory.deliver / stash). A sqlite stand-in (the same ? placeholders).
    python dev\\armory\\test_stash.py"""
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import launcher_armory as la      # noqa: E402

CARP, RING, RARE_FISH, ROD = 4426, 13465, 5555, 17386


def world(safe=3, locker=0, sack=2, case=0, satchel=0):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE item_basic (itemid INT, stackSize INT, flags INT);
        CREATE TABLE char_storage (charid INT, safe INT, locker INT, sack INT, `case` INT, satchel INT);
        CREATE TABLE char_inventory (charid INT, location INT, slot INT, itemId INT, quantity INT, PRIMARY KEY (charid, location, slot));
        CREATE TABLE delivery_box (charid INT, charname TEXT, box INT, slot INT, itemid INT, itemsubid INT, quantity INT,
                                   senderid INT, sender TEXT);
    """)
    db.executemany("INSERT INTO item_basic VALUES (?, ?, ?)", [(CARP, 12, 0), (RING, 1, 0), (RARE_FISH, 1, la.RARE), (ROD, 1, 0)])
    db.execute("INSERT INTO char_storage VALUES (1, ?, ?, ?, ?, ?)", (safe, locker, sack, case, satchel))
    return db


class Stash(unittest.TestCase):
    def setUp(self):
        self.has = la._has
        la._has = lambda cur, table: True

    def tearDown(self):
        la._has = self.has

    def rows(self, db, where):
        return db.execute(f"SELECT location, slot, itemId, quantity FROM char_inventory WHERE {where} ORDER BY location, slot").fetchall()

    def test_storage_first_then_the_box(self):
        db = world(safe=3, sack=2)
        db.execute("INSERT INTO char_inventory VALUES (1, 1, 1, ?, 5)", (CARP,))        # a part stack in the Mog Safe
        db.execute("INSERT INTO char_inventory VALUES (1, 1, 2, ?, 1)", (ROD,))         # a slot taken
        cur = db.cursor()
        n = la.deliver(cur, 1, "Castle", {CARP: 31, RING: 3}, "Phone Fishing")
        self.assertEqual(n, 34)
        safe = self.rows(db, "location = 1")
        self.assertEqual(safe[0], (1, 1, CARP, 12))                                     # the part stack topped up first
        self.assertEqual(safe[2], (1, 3, CARP, 12))                                     # the free slot of the Safe
        self.assertEqual(self.rows(db, "location = 6"), [(6, 1, CARP, 12), (6, 2, RING, 1)])   # then the Sack
        box = db.execute("SELECT itemid, quantity FROM delivery_box ORDER BY slot").fetchall()
        self.assertEqual(box, [(RING, 1), (RING, 1)])                                    # what didn't fit
        self.assertEqual(la.where_text(n), "19 in the Mog Safe, 13 in the Mog Sack, 2 in the delivery box")
        self.assertEqual(self.rows(db, "location = 0"), [])                              # never the inventory

    def test_mog_locker_only_while_its_lease_runs(self):
        # (2026-12-14, Miraglyth) a locker whose rent ran out keeps its size, but the game won't open it
        import time
        for expiry, where in ((int(time.time()) - la.VANADIEL_EPOCH + 86400, 4), (int(time.time()) - la.VANADIEL_EPOCH - 60, None),
                              (None, None)):
            db = world(safe=0, locker=5, sack=0)
            db.execute("CREATE TABLE char_vars (charid INT, varname TEXT, value INT)")
            if expiry is not None:
                db.execute("INSERT INTO char_vars VALUES (1, 'mog-locker-expiry-timestamp', ?)", (expiry,))
            la.deliver(db.cursor(), 1, "Castle", {CARP: 12}, "Phone Fishing")
            locker = self.rows(db, "location = 4")
            box = db.execute("SELECT itemid, quantity FROM delivery_box").fetchall()
            if where == 4:
                self.assertEqual((locker, box), ([(4, 1, CARP, 12)], []))
            else:
                self.assertEqual((locker, box), ([], [(CARP, 12)]))

    def test_rare_goes_to_the_box(self):
        db = world(safe=10)
        la.deliver(db.cursor(), 1, "Castle", {RARE_FISH: 1}, "Craftzilla")
        self.assertEqual(self.rows(db, "1 = 1"), [])
        self.assertEqual(db.execute("SELECT itemid FROM delivery_box").fetchall(), [(RARE_FISH,)])

    def test_no_room_anywhere(self):
        db = world(safe=0, sack=0)
        n = la.deliver(db.cursor(), 1, "Castle", {CARP: 12}, "Craftzilla")
        self.assertEqual((n, la.where_text(n)), (12, "in the delivery box"))

    def test_storage_off(self):
        db = world(safe=10)
        la.deliver(db.cursor(), 1, "Castle", {CARP: 12}, "Craftzilla", storage=False)
        self.assertEqual(self.rows(db, "1 = 1"), [])


if __name__ == "__main__":
    unittest.main()
