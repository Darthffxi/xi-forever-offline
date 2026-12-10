"""(2026-12-09, app 2.0) The app's Auction House: launcher_market (snapshot, orders) and launcher_armory taking the orders
in, and the armory keeping the snapshot. Run: python dev/armory/test_app20_market.py"""
import os
import sys
import tempfile
import unittest

KIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(KIT, "dev", "craftzilla"))
sys.path.insert(0, os.path.join(KIT, "dev", "armory"))
sys.path.insert(0, KIT)
import launcher_market as M  # noqa: E402
import launcher_armory as L  # noqa: E402
import test_craftzilla_sync as Z  # noqa: E402
import armory_service as A  # noqa: E402

FEES = dict(M.FEES, AH_LIST_LIMIT=0)


def world(mode=0):
    conn = Z.world(mode)
    conn.execute("ALTER TABLE item_basic ADD COLUMN flags INTEGER DEFAULT 0")
    conn.execute("INSERT INTO item_basic VALUES (4509, 'distilled_water', 12, 0)")
    conn.execute("INSERT INTO item_basic VALUES (9999, 'rare_thing', 1, 64)")              # NoAuction
    conn.execute("INSERT INTO accounts VALUES (1001, 'friend')")
    conn.execute("INSERT INTO chars VALUES (2, 1001, 'Other', 2, 100, NULL, NULL, NULL, 5)")
    conn.execute("""CREATE TABLE auction_house (id INTEGER PRIMARY KEY AUTOINCREMENT, itemid INTEGER, stack INTEGER, seller INTEGER,
                    seller_name TEXT, date INTEGER, price INTEGER, buyer INTEGER DEFAULT 0, buyer_name TEXT, sale INTEGER DEFAULT 0,
                    sell_date INTEGER DEFAULT 0)""")
    rows = [(640, 0, 0, "Melnina", 10, 300, None, 0, 0), (640, 0, 0, "Melnina", 11, 200, None, 0, 0),
            (640, 1, 0, "Melnina", 12, 2000, None, 0, 0), (4096, 1, 2, "Other", 13, 900, None, 0, 0),
            (640, 0, 0, "Melnina", 5, 150, "Bob", 150, 100), (640, 0, 1, "Hurami", 20, 500, None, 0, 0)]
    conn.executemany("INSERT INTO auction_house (itemid, stack, seller, seller_name, date, price, buyer_name, sale, sell_date) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    return conn


def gil(conn, charid=1):
    return conn.execute("SELECT quantity FROM char_inventory WHERE charid = ? AND itemId = 65535", (charid,)).fetchone()[0]


class Market(unittest.TestCase):
    def setUp(self):
        saved = L._has
        L._has = lambda cur, table: bool(cur.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchall())
        self.addCleanup(setattr, L, "_has", saved)

    def test_fee(self):
        self.assertEqual(M.listing_fee(1000, 0, M.FEES), 11)          # 1 + 1%
        self.assertEqual(M.listing_fee(1000, 1, M.FEES), 9)           # 4 + 0.5%
        self.assertEqual(M.listing_fee(10 ** 8, 0, M.FEES), 10000)    # at most AH_MAX_FEE
        self.assertEqual(M.fees_from_settings("AH_MAX_FEE = 500\n AH_TAX_RATE_SINGLE = 2.5")["AH_MAX_FEE"], 500)

    def test_snapshot(self):
        conn = world()
        cur = conn.cursor()
        snap = M.snapshot(cur, [(1, "Hurami")], lambda ids: L.item_names(cur, ids), FEES, [4509], now=99)
        on = {(i, s): (p, n) for i, s, p, n in snap["on"]}
        self.assertEqual(on[(640, 0)], (200, 3))                      # cheapest single, three for sale (one is Hurami's)
        self.assertEqual(on[(4096, 1)], (900, 1))
        self.assertEqual([r[:4] for r in snap["mine"]], [["Hurami", 640, 0, 500]])
        self.assertEqual(snap["sold"], [[640, 0, 150, 100]])
        self.assertEqual(snap["items"]["9999" if False else "640"], [12, 1])
        self.assertEqual(snap["names"]["4509"], "Distilled Water")

    def test_buy(self):
        conn = world()
        cur = conn.cursor()
        lines = M.apply(cur, 1, "Hurami", {"buys": [{"item": 640, "stack": 0, "price": 250, "count": 3}]},
                        lambda c, cid, n, st: L.deliver(c, cid, n, st, "Auction House"), lambda i: L.item_names(cur, [i]).get(i, "?"), FEES)
        self.assertEqual(lines, ["Bought Copper Ore for 200 gil.", "Only 1 Copper Ore were left at 250 gil or less."])
        self.assertEqual(gil(conn), 4800)
        self.assertEqual(cur.execute("SELECT buyer, buyer_name, sale FROM auction_house WHERE price = 200").fetchone(), (1, "Hurami", 200))
        self.assertEqual(cur.execute("SELECT buyer_name FROM auction_house WHERE price = 500").fetchone(), (None,))   # never your own
        lines = M.apply(cur, 1, "Hurami", {"buys": [{"item": 4096, "stack": 1, "price": 99999}]},
                        lambda c, cid, n, st: L.deliver(c, cid, n, st, "Auction House"), str, FEES)
        self.assertEqual(lines, ["Bought 4096 (stack) for 900 gil."])
        self.assertEqual(gil(conn), 3900)
        got = cur.execute("SELECT SUM(quantity) FROM char_inventory WHERE charid = 1 AND itemId = 4096").fetchone()[0] or 0
        box = cur.execute("SELECT SUM(quantity) FROM delivery_box WHERE charid = 1 AND itemid = 4096").fetchone()[0] or 0
        self.assertEqual(got + box, 6 + 12)                              # the stack came home

    def test_buy_needs_gil(self):
        conn = world()
        cur = conn.cursor()
        cur.execute("UPDATE char_inventory SET quantity = 100 WHERE charid = 1 AND itemId = 65535")
        lines = M.apply(cur, 1, "Hurami", {"buys": [{"item": 640, "stack": 0, "price": 300}]}, lambda *a: 0, str, FEES)
        self.assertEqual(lines, ["Not bought: 640 for 200 gil - you have 100."])
        self.assertEqual(cur.execute("SELECT COUNT(*) FROM auction_house WHERE buyer_name = 'Hurami'").fetchone(), (0,))

    def test_sell(self):
        conn = world()
        cur = conn.cursor()
        nm = lambda i: L.item_names(cur, [i]).get(i, "?")
        lines = M.apply(cur, 1, "Hurami", {"sells": [{"item": 640, "stack": 1, "price": 1000, "bag": "Inventory"},
                                                     {"item": 4509, "stack": 0, "price": 1000, "count": 2, "bag": "Inventory"},
                                                     {"item": 9999, "stack": 0, "price": 5},
                                                     {"item": 12432, "stack": 0, "price": 50, "count": 3, "bag": "Inventory"}]},
                        lambda *a: 0, nm, FEES, now=77)
        self.assertEqual(lines, ["Listed Copper Ore (stack) for 1,000 gil (fee 9).",
                                 "Listed Distilled Water for 1,000 gil (fee 11).", "Listed Distilled Water for 1,000 gil (fee 11).",
                                 "Not listed: Rare Thing can't go on the auction house.",
                                 "Listed Faceguard for 50 gil (fee 1).",
                                 "Not listed: Faceguard - not enough left in your Inventory."])    # the worn one stays
        self.assertEqual(gil(conn), 5000 - 32)
        self.assertEqual(cur.execute("SELECT slot, quantity FROM char_inventory WHERE charid = 1 AND location = 0 AND itemId = 640").fetchall(),
                         [(2, 5)])                                    # the full stack in slot 1 went, the 5 stayed
        again = M.apply(cur, 1, "Hurami", {"sells": [{"item": 640, "stack": 1, "price": 1000}]}, lambda *a: 0, nm, FEES)
        self.assertEqual(again, ["Not listed: Copper Ore (stack) - not enough left in your Inventory."])   # 5 + 5 is no stack
        self.assertEqual(cur.execute("SELECT quantity FROM char_inventory WHERE charid = 1 AND itemId = 4509").fetchone(), (10,))
        self.assertEqual(cur.execute("SELECT COUNT(*) FROM auction_house WHERE seller = 1 AND date = 77 AND buyer_name IS NULL").fetchone(), (4,))
        self.assertEqual(cur.execute("SELECT COUNT(*) FROM char_equip WHERE charid = 1").fetchone(), (1,))

    def test_list_limit(self):
        conn = world()
        cur = conn.cursor()
        lines = M.apply(cur, 1, "Hurami", {"sells": [{"item": 4509, "stack": 0, "price": 10, "count": 3}]}, lambda *a: 0, str,
                        dict(FEES, AH_LIST_LIMIT=2))
        self.assertEqual(lines[0], "Listed 4509 for 10 gil (fee 1).")
        self.assertIn("the game's limit", lines[1])

    def test_hardcore(self):
        cur = world(1).cursor()
        self.assertIn("hardcore", M.apply(cur, 1, "Hurami", {"buys": [{"item": 640, "price": 999}]}, lambda *a: 0, str, FEES, hardcore=1)[0])

    def test_reports(self):
        conn = world()
        news = []
        rep = {"id": "m-1", "char": "Hurami", "catches": [], "skill": 0, "gil": 0, "gilFound": 0, "bait": [],
               "market": {"buys": [{"item": 640, "stack": 0, "price": 200}], "sells": [{"item": 4509, "price": 300}]}}
        logs = []
        self.assertEqual(L.apply_reports(conn, [rep], logs.append, news=news), ["m-1"])
        self.assertEqual([n[2] for n in news], ["Listed Distilled Water for 300 gil (fee 4).", "Bought Copper Ore for 200 gil."])
        self.assertEqual(logs, ["Hurami: Listed Distilled Water for 300 gil (fee 4).", "Hurami: Bought Copper Ore for 200 gil."])
        self.assertEqual(gil(conn), 5000 - 4 - 200)
        hc = world(2)
        self.assertEqual(L.apply_reports(hc, [dict(rep, id="m-2")], lambda s: None, news=news), ["m-2"])
        self.assertIn("hardcore", news[-1][2])
        self.assertEqual(gil(hc), 5000)


class Armory(unittest.TestCase):
    def test_clean(self):
        snap = {"at": 5, "on": [[640, 0, 200, 3], ["x"]], "sold": [], "mine": [["Hurami", 640, 0, 500, 20]], "sales": [],
                "news": [[1, "Hurami", "Bought it."]], "fees": {"AH_MAX_FEE": 10000, "evil": 1}, "items": {"640": [12, 1], "x": 1},
                "names": {"640": "Copper Ore"}}
        c = A.clean_market(snap)
        self.assertEqual(c["on"], [[640, 0, 200, 3]])
        self.assertEqual(c["fees"], {"AH_MAX_FEE": 10000.0})
        self.assertEqual(c["items"], {"640": [12, 1]})
        self.assertEqual(c["news"], [[1, "Hurami", "Bought it."]])
        self.assertIsNone(A.clean_market("no"))
        o = A.clean_market_orders({"buys": [{"item": 640, "price": 200, "count": 99}, {"item": 0, "price": 1}],
                                   "sells": [{"item": 4509, "price": 3, "bag": "Mog Safe"}]})
        self.assertEqual(o["buys"], [{"item": 640, "stack": 0, "price": 200, "count": 12, "name": ""}])
        self.assertEqual(o["sells"][0]["bag"], "Mog Safe")
        self.assertIsNone(A.clean_market_orders({"buys": []}))

    def test_store_and_me(self):
        folder = tempfile.mkdtemp()
        arm = A.Armory(folder)
        arm.sync("owner-1", {"cards": [], "market": {"at": 7, "on": [[640, 0, 200, 3]]}})
        self.assertEqual(arm.me("owner-1")["market"]["on"], [[640, 0, 200, 3]])
        self.assertIsNone(arm.me("owner-2")["market"])
        again = A.Armory(folder)                                     # kept on disk
        self.assertEqual(again.me("owner-1")["market"]["at"], 7)


class NoLevel99(unittest.TestCase):
    """(2026-12-09, Hurami) characters above 75 stay off the site; the phone still has them."""
    def test_hidden(self):
        arm = A.Armory(tempfile.mkdtemp())
        mk = lambda name, lvl, jobs: {"card": {"name": name, "mlvl": lvl, "jobs": jobs}, "owner": "o", "vis": "public", "token": "t", "synced": 1}
        arm.cards = {"gm": mk("Gm", 99, {"WAR": 99}), "sneaky": mk("Sneaky", 75, {"WAR": 75, "BLM": 99}), "ok": mk("Ok", 75, {"WAR": 75})}
        self.assertEqual([r["card"]["name"] for r in arm.public()], ["Ok"])
        self.assertIsNone(arm.visible("Gm"))
        self.assertIsNone(arm.visible("Sneaky"))
        self.assertIsNotNone(arm.visible("Ok"))
        self.assertEqual(len(arm.me("o")["cards"]), 3)


class Memorial(unittest.TestCase):
    """(2026-12-10, Hasuko) a fallen hardcore character deleted from its world stays on the site's Silver memorial."""
    def test_kept(self):
        arm = A.Armory(tempfile.mkdtemp())
        card = lambda name, dead: {"name": name, "race": 1, "face": 1, "mjob": 1, "mlvl": 30, "jobs": {"WAR": 30},
                                   "hardcore": {"mode": 3, "dead": dead, "deaths": 1, "resets": 0, "start": 1}}
        arm.sync("o", {"cards": [card("Satsuki", True), card("Alive", False)]})
        out = arm.sync("o", {"cards": [], "remove": ["Satsuki", "Alive"]})
        self.assertEqual(out["results"], {"Satsuki": "kept on the memorial", "Alive": "removed"})
        self.assertEqual(out["yours"], [])                                   # the launcher is not asked again
        self.assertEqual([r["card"]["name"] for r in arm.public()], ["Satsuki"])   # still on the site
        self.assertEqual(arm.me("o")["cards"], [])                           # not on the phone
        again = A.Armory(arm.folder)                                         # kept on disk
        self.assertTrue(again.cards["satsuki"].get("memorial"))

    def test_sent_back(self):
        """(2026-12-10, Hurami: "we want them forever") a card lost before the fix is sent again by the launcher, named in
        "memorial": it goes on the memorial with a link, stays there when sent again, and no one else can take the name."""
        arm = A.Armory(tempfile.mkdtemp())
        card = lambda name, dead: {"name": name, "race": 1, "face": 1, "mjob": 1, "mlvl": 30, "jobs": {"WAR": 30},
                                   "hardcore": {"mode": 3, "dead": dead, "deaths": 1, "resets": 0, "start": 1}}
        out = arm.sync("o", {"cards": [card("Satsuki", True), card("Alive", False)], "memorial": ["Satsuki", "Alive"]})
        self.assertEqual(out["results"], {"Satsuki": "kept on the memorial", "Alive": "ok"})   # only a fallen one
        self.assertEqual(sorted(out["links"]), ["Alive", "Satsuki"])                         # the launcher keeps its link
        self.assertEqual(out["yours"], ["Alive"])
        self.assertTrue(arm.cards["satsuki"]["memorial"] and not arm.cards["alive"].get("memorial"))
        self.assertIn("Satsuki", [r["card"]["name"] for r in arm.public()])
        out = arm.sync("o", {"cards": [card("Satsuki", True)]})                              # sent again without the list
        self.assertTrue(arm.cards["satsuki"]["memorial"])
        arm.cards["satsuki"]["synced"] = 0                                                   # long idle
        out = arm.sync("someone else", {"cards": [card("Satsuki", False)]})
        self.assertIn("taken", out["results"]["Satsuki"])
        self.assertEqual(arm.cards["satsuki"]["owner"], "o")


class FishingBoard(unittest.TestCase):
    """(2026-12-10, Hurami: "fishers above 100 are showing") the Master anglers board stops at the era's cap of 100."""
    def test_cap(self):
        arm = A.Armory(tempfile.mkdtemp())
        card = lambda name, skill: {"name": name, "race": 1, "face": 1, "mjob": 1, "mlvl": 30, "jobs": {"WAR": 30},
                                    "fishing": {"skill": skill, "rank": 9}}
        arm.sync("o", {"cards": [card("Angler", 99.5), card("Toohigh", 105.0), card("Capped", 100.0)]})
        page = A.fame_page(arm)
        board = page.split("Master anglers", 1)[1].split("</ol>", 1)[0]
        self.assertIn("Angler", board)
        self.assertIn("Capped", board)
        self.assertNotIn("Toohigh", board)


if __name__ == "__main__":
    unittest.main()
