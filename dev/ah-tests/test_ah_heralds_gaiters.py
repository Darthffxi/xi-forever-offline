"""ah_sim.py: Herald's Gaiters (15322) are priced by hand in ah_famous_prices.json (2026-12-13, Hurami: far too cheap).
HorizonXI has no sales of them, so the estimate from the 12,000 gil vendor price listed them at tens of thousands.
Reads the kit's real price files; the database is a stand-in (sqlite in memory).
  python test_ah_heralds_gaiters.py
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

GAITERS = 15322
conn = Conn()
conn.db.execute("INSERT INTO item_basic VALUES (?, ?, ?, ?, ?)", (GAITERS, "heralds_gaiters", 1, 12000, 21))
conn.db.execute("INSERT INTO item_equipment VALUES (?, ?, 0, 0)", (GAITERS, 70))
conn.db.commit()
settings = json.loads(json.dumps(ah_sim.DEFAULTS))
settings["era"]["stock_all_visible"] = True

with open(os.path.join(KIT, ah_sim.FAMOUS_PRICE_FILE), encoding="utf-8-sig") as f:
    famous = json.load(f)
check(famous["items"].get(str(GAITERS)) == 15000000, "ah_famous_prices.json prices Herald's Gaiters at 15,000,000")
check(str(GAITERS) not in famous.get("instead", {}), "not in 'instead' (HorizonXI has no price of its own for them)")

with open(os.path.join(KIT, "ah_prices.json"), encoding="utf-8-sig") as f:
    market = json.load(f)
check(str(GAITERS) not in market["items"], "the HorizonXI market file has no price for them (else the famous price would not be used)")

items = ah_sim.eligible_items(conn, settings, {"items": {}})
g = items.get(GAITERS)
check(g is not None and g.fair == 15000000 and g.source == "famous", f"fair price 15,000,000 from the famous list ({g and g.fair}, {g and g.source})")
check(g is not None and g.cap is None, "no NPC shop caps it")

rng = random.Random(7)
prices = [ah_sim.listing_price(g, False, settings, rng) for _ in range(200)]
check(min(prices) > 10000000, f"every listing is in the millions (lowest {min(prices)})")

check("+herald" in ah_sim.PRICE_RULES and ah_sim.PRICE_RULES in ah_sim.price_stamp({"source": "x", "fetched": 1}),
      "the price stamp changed, so the old cheap listings are restocked")

print(f"{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
