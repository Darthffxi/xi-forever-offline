"""ah_sim.py (2026-12-14, Torvo): an HQ with a name of its own (Sheikh Manteel, the HQ of Sha'ir Manteel) is held above
its NQ, as a "+1" is. The pairs come from synth_recipes (Result, ResultHQ1-3). A stand-in database (sqlite in memory).
  python test_ah_hq_recipe_names.py
"""
import json
import os
import sqlite3
import sys
import tempfile

KIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, KIT)
import ah_sim  # noqa: E402

passed = failed = 0


def check(ok, label):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL:", label)


def run_sql(conn, sql, params=()):
    cur = conn.cursor()
    cur.execute(sql.replace("%s", "?"), params)
    return cur.fetchall()


ah_sim.query = run_sql
ah_sim.out_of_era_scrolls = lambda conn, era: set()
ah_sim.price_rate = lambda here=None: 1.0
tmp = tempfile.mkdtemp()
for name in (ah_sim.NPC_PRICE_FILE, ah_sim.FAMOUS_PRICE_FILE, ah_sim.CRAFT_PRICE_FILE):
    with open(os.path.join(tmp, name), "w") as f:
        json.dump({"items": {}}, f)
real_load = ah_sim.load_id_prices
ah_sim.load_id_prices = lambda name, here=None: real_load(name, tmp)

SPREAD = 1.15 / 0.85
ITEMS = [  # (id, name, stack, vendor price, equipment level or None)
    (14414, "shair_manteel", 1, 18500, 72), (14415, "sheikh_manteel", 1, 11896, 72),       # Torvo: 1,000,000 and 60,000
    (15309, "igqira_huaraches", 1, 5890, 71), (15310, "genie_huaraches", 1, 4805, 71),     # 250,000 and 25,000
    (13000, "amber_earring", 1, 100, 30), (13001, "stamina_earring", 1, 110, 30),          # HQ1 named, HQ2 its +1
    (13002, "stamina_earring_+1", 1, 120, 30),
    (16000, "plain_hat", 1, 100, 20), (16001, "fancy_hat", 1, 110, 20),                    # the HQ already dearer
    (16100, "odd_cape", 1, 100, 20), (16101, "odd_cape_hq", 1, 110, 20),                   # no price for the HQ at all
    (4500, "some_meat", 12, 10, None), (4501, "some_meat_hq", 12, 12, None),               # not equipment: left alone
    (17000, "desynth_result", 1, 10, 10), (17001, "desynth_hq", 1, 10, 10),                # a desynthesis: left alone
]
RECIPES = [  # (desynth, Result, HQ1, HQ2, HQ3)
    (0, 14414, 14415, 14415, 14415), (0, 15309, 15310, 15310, 15310), (0, 13000, 13001, 13002, 13002),
    (0, 16000, 16001, 16001, 16001), (0, 16100, 16101, 16101, 16101), (0, 4500, 4501, 4501, 4501), (1, 17000, 17001, 17001, 17001),
]
MARKET = {14414: [1000000, None], 14415: [60000, None], 15309: [250000, None], 15310: [25000, None],
          13000: [50000, None], 13001: [20000, None], 13002: [10000, None], 16000: [1000, None], 16001: [90000, None],
          16100: [40000, None], 4500: [500, 5000], 4501: [100, 1000], 17000: [9000, None], 17001: [10, None]}


def table(with_recipes=True):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE item_basic (itemid INT, name TEXT, stackSize INT, BaseSell INT, aH INT);
        CREATE TABLE item_equipment (itemId INT, level INT, ilevel INT, su_level INT);
    """)
    if with_recipes:
        db.execute("CREATE TABLE synth_recipes (Desynth INT, Result INT, ResultHQ1 INT, ResultHQ2 INT, ResultHQ3 INT)")
        db.executemany("INSERT INTO synth_recipes VALUES (?, ?, ?, ?, ?)", RECIPES)
    for itemid, name, size, sell, level in ITEMS:
        db.execute("INSERT INTO item_basic VALUES (?, ?, ?, ?, 1)", (itemid, name, size, sell))
        if level is not None:
            db.execute("INSERT INTO item_equipment VALUES (?, ?, 0, 0)", (itemid, level))
    settings = json.loads(json.dumps(ah_sim.DEFAULTS))
    settings["era"]["stock_all_visible"] = True
    return ah_sim.eligible_items(db, settings, {"source": "t", "fetched": 1, "items": {k: list(v) for k, v in MARKET.items()}})


it = table()
check(it[14415].fair == int(1000000 * SPREAD) + 1 and it[14415].source == "hq", f"Sheikh Manteel: above Sha'ir Manteel's 1,000,000 ({it[14415].fair})")
check(it[15310].fair == int(250000 * SPREAD) + 1, f"Genie Huaraches: above Igqira Huaraches' 250,000 ({it[15310].fair})")
check(it[13001].fair > it[13000].fair and it[13002].fair > it[13001].fair, f"a chain: NQ, its named HQ, then that HQ's +1 ({it[13000].fair}, {it[13001].fair}, {it[13002].fair})")
check(it[16001].fair == 90000 and it[16001].source == "horizon", "an HQ already dearer than its NQ is untouched")
check(it[16101].fair == 40000 * 2, f"an HQ with no price of its own: twice its NQ, as a +1 ({it[16101].fair})")
check(it[4501].fair == 100, "food and materials are left alone (only equipment)")
check(it[17001].fair == 11, f"a desynthesis recipe is not an HQ pair ({it[17001].fair} {it[17001].source})")
check(it[14414].fair == 1000000 and it[15309].fair == 250000, "the NQ prices are untouched")
plain = table(with_recipes=False)
check(plain[14415].fair == 60000, "no synth_recipes table: as before")
check("hqrecipe" in ah_sim.PRICE_RULES, "the price stamp changes, so the bots restock at the new prices")
print(f"passed {passed}, failed {failed}")
sys.exit(1 if failed else 0)
