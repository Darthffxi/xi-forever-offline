"""ah_sim.py: rare NM drops priced by hand in ah_famous_prices.json (2026-12-13, Hurami: reprice the items the estimate
made too cheap, compared with HorizonXI). None of them has HorizonXI sales, so the estimate from their vendor prices
listed them at a few thousand gil. Reads the kit's real price files; the database is a stand-in (sqlite in memory).
  python test_ah_nm_gear.py
"""
import json
import os
import random
import sqlite3
import sys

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


class Conn:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript("""
            CREATE TABLE item_basic (itemid INT, name TEXT, stackSize INT, BaseSell INT, aH INT);
            CREATE TABLE item_equipment (itemId INT, level INT, ilevel INT, su_level INT);
        """)


def run_sql(conn, sql, params=()):
    cur = conn.db.cursor()
    cur.execute(sql.replace("%s", "?"), params)
    return cur.fetchall()


ah_sim.query = run_sql
ah_sim.out_of_era_scrolls = lambda conn, era: set()
ah_sim.price_rate = lambda here=None: 1.0

# item id: (name, vendor BaseSell, aH, level, hand price)   (names and BaseSell from the server's item_basic.sql)
WANT = {
    15322: ("heralds_gaiters", 12000, 21, 70, 15000000),
    10647: ("areion_boots", 863, 21, 20, 4500000),
    10648: ("areion_boots_+1", 0, 21, 20, 6500000),
    11379: ("hermes_sandals", 4607, 21, 70, 4000000),
    11380: ("hermes_sandals_+1", 5758, 21, 70, 5500000),
    19031: ("fire_grip", 519, 10, 70, 300000),
    19032: ("water_grip", 519, 10, 70, 300000),
    19033: ("wind_grip", 519, 10, 70, 300000),
    19034: ("ice_grip", 519, 10, 70, 300000),
    19035: ("thunder_grip", 519, 10, 70, 300000),
    19036: ("earth_grip", 519, 10, 70, 300000),
    19037: ("light_grip", 519, 10, 70, 300000),
    19038: ("dark_grip", 519, 10, 70, 300000),
    15978: ("rapture_earring", 2830, 25, 70, 500000),
    16961: ("murasame", 6362, 6, 70, 1000000),
    15175: ("revilers_helm", 12250, 18, 71, 1000000),
    18161: ("arctic_wind", 0, 11, 72, 100000),
    18162: ("east_wind", 0, 11, 72, 100000),
    18163: ("zephyr", 0, 11, 72, 100000),
    18164: ("antarctic_wind", 0, 11, 72, 100000),
}

conn = Conn()
for iid, (name, sell, ah, lvl, _) in WANT.items():
    conn.db.execute("INSERT INTO item_basic VALUES (?, ?, 1, ?, ?)", (iid, name, sell, ah))
    conn.db.execute("INSERT INTO item_equipment VALUES (?, ?, 0, 0)", (iid, lvl))
conn.db.commit()
settings = json.loads(json.dumps(ah_sim.DEFAULTS))
settings["era"]["stock_all_visible"] = True     # (Areion Boots and Hermes' Sandals are out of era: listed only with it on)

with open(os.path.join(KIT, ah_sim.FAMOUS_PRICE_FILE), encoding="utf-8-sig") as f:
    famous = json.load(f)
with open(os.path.join(KIT, "ah_prices.json"), encoding="utf-8-sig") as f:
    market = json.load(f)

items = ah_sim.eligible_items(conn, settings, {"items": {}})
rng = random.Random(7)
for iid, (name, _, _, _, want) in WANT.items():
    check(famous["items"].get(str(iid)) == want, f"{name}: ah_famous_prices.json has {want:,}")
    check(str(iid) not in famous.get("instead", {}) and str(iid) not in market["items"],
          f"{name}: no HorizonXI market price of its own (else the hand price would need 'instead')")
    it = items.get(iid)
    check(it is not None and it.fair == want and it.source == "famous",
          f"{name}: fair price {want:,} from the famous list ({it and it.fair}, {it and it.source})")
    if it is not None:
        prices = [ah_sim.listing_price(it, False, settings, rng) for _ in range(100)]
        check(min(prices) > want // 2, f"{name}: every listing near its hand price (lowest {min(prices):,})")

for nq, hq in ((10647, 10648), (11379, 11380)):
    check(items[hq].fair > items[nq].fair, f"{WANT[hq][0]} stays above {WANT[nq][0]}")

check("+nmgear" in ah_sim.PRICE_RULES and ah_sim.PRICE_RULES in ah_sim.price_stamp({"source": "x", "fetched": 1}),
      "the price stamp changed, so the old cheap listings are restocked")

print(f"{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
