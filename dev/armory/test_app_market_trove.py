"""(2026-12-13, Hasuko: "App is also eating AH items"; koaka_koala: Craftzilla didn't see what the app bought) The app's
auction house with XITrove switched on: a sell from the phone's XITrove bag comes out of the trove, never the Inventory;
a bag the launcher doesn't know lists nothing; what is bought goes into the trove first.
Run: python dev/armory/test_app_market_trove.py"""
import os
import sys
import unittest

KIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(KIT, "dev", "craftzilla"))
sys.path.insert(0, os.path.join(KIT, "dev", "armory"))
sys.path.insert(0, KIT)
import launcher_armory as L  # noqa: E402
import launcher_market as M  # noqa: E402
import test_app20_market as W  # noqa: E402
import test_app_trove as T  # noqa: E402


def world():
    conn = W.world()
    conn.executescript(T.TROVE)
    conn.execute("INSERT INTO warehouse_account VALUES (1000, 'me', 0, 7, '', '')")
    conn.execute("INSERT INTO warehouse_item (accid, owner, itemid, quantity, signature, extra, from_charid) "
                 "VALUES (1000, '', 4509, 12, '', ?, 1)", (bytes(24),))           # a stack of distilled water in the trove
    conn.commit()
    return conn


def q(conn, sql, params=()):
    return conn.execute(sql, params).fetchall()


class MarketTrove(unittest.TestCase):
    def setUp(self):
        saved = L._has
        L._has = lambda cur, table: bool(cur.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchall())
        self.addCleanup(setattr, L, "_has", saved)

    def rep(self, rid, market):
        return {"id": rid, "char": "Hurami", "catches": [], "skill": 0, "gil": 0, "gilFound": 0, "bait": [], "market": market}

    def test_sell_from_trove(self):
        conn = world()
        bag_before = q(conn, "SELECT SUM(quantity) FROM char_inventory WHERE charid = 1 AND itemId = 4509")
        news = []
        rep = self.rep("t-1", {"sells": [{"item": 4509, "stack": 0, "price": 300, "count": 2, "bag": "XITrove"}]})
        self.assertEqual(L.apply_reports(conn, [rep], lambda s: None, news=news, trove=True), ["t-1"])
        self.assertEqual([n[2] for n in news], ["Listed Distilled Water for 300 gil (fee 4)."] * 2)
        self.assertEqual(q(conn, "SELECT SUM(quantity) FROM char_inventory WHERE charid = 1 AND itemId = 4509"), bag_before)   # untouched
        self.assertEqual(q(conn, "SELECT quantity FROM warehouse_item WHERE itemid = 4509"), [(10,)])
        self.assertEqual(q(conn, "SELECT COUNT(*) FROM auction_house WHERE itemid = 4509 AND seller = 1 AND sale = 0"), [(2,)])
        self.assertEqual(W.gil(conn), 5000 - 8)

    def test_trove_short_or_off(self):
        conn = world()
        news = []
        rep = self.rep("t-2", {"sells": [{"item": 4509, "stack": 1, "price": 3000, "bag": "XITrove"},
                                         {"item": 640, "stack": 0, "price": 300, "bag": "XITrove"}]})
        L.apply_reports(conn, [rep], lambda s: None, news=news, trove=True)
        self.assertEqual(news[0][2], "Listed Distilled Water (stack) for 3,000 gil (fee 19).")
        self.assertEqual(news[1][2], "Not listed: Copper Ore - not enough left in your XITrove.")     # copper ore only in the bags
        self.assertEqual(q(conn, "SELECT COUNT(*) FROM warehouse_item WHERE itemid = 4509"), [(0,)])
        off = world()
        news = []
        L.apply_reports(off, [self.rep("t-3", {"sells": [{"item": 4509, "price": 300, "bag": "XITrove"}]})], lambda s: None, news=news)
        self.assertIn("XITrove is switched off", news[0][2])
        self.assertEqual(q(off, "SELECT COUNT(*) FROM auction_house WHERE seller = 1 AND itemid = 4509"), [(0,)])

    def test_unknown_bag(self):
        conn = world()
        lines = M.apply(conn.cursor(), 1, "Hurami", {"sells": [{"item": 4509, "price": 300, "bag": "Gobbiebag"}]},
                        lambda *a: 0, str, W.FEES)
        self.assertEqual(lines, ['Not listed: 4509 - the launcher doesn\'t know the bag "Gobbiebag".'])

    def test_bought_into_trove(self):
        conn = world()
        rep = self.rep("t-4", {"buys": [{"item": 640, "stack": 0, "price": 300, "count": 2}]})
        self.assertEqual(L.apply_reports(conn, [rep], lambda s: None, trove=True), ["t-4"])
        self.assertEqual(q(conn, "SELECT SUM(quantity) FROM warehouse_item WHERE itemid = 640"), [(2,)])
        self.assertEqual(q(conn, "SELECT COUNT(*) FROM delivery_box WHERE itemid = 640"), [(0,)])
        self.assertEqual(q(conn, "SELECT extra FROM warehouse_item WHERE itemid = 640"), [(bytes(24),)])


if __name__ == "__main__":
    unittest.main()
