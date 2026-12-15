#!/usr/bin/env python3
"""Auction house simulator for the solo server.

  python ah_sim.py report   show what would be stocked (counts, newest items) - changes nothing
  python ah_sim.py seed     stock the auction house now
  python ah_sim.py run      keep running: restock, and buy what you list at fair prices (the launcher starts this)
  python ah_sim.py clear    remove everything the simulator listed
  python ah_sim.py status   count the simulator's listings and check the game can see them - changes nothing
  python ah_sim.py prices   download current HorizonXI auction prices from PSXI (psxi.gg) into ah_prices.json
  python ah_sim.py unhide   put every item hidden from the auction house menus back (undo for browse.hide_above_level)

Settings live in ah_sim.json (created on first run). The era filter, prices, stock depth and buying rules are all there.
Every item the auction house menus can show is stocked; items with no vendor or market price use prices.no_price_fallback.
"""
import argparse
import json
import os
import random
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# (2026-11-30, blitz: no Corsair Bullets on the auction house) Aht Urhgan weapons and ammo whose item numbers sit above
# weapon_max_id; the range above it also holds later items, so these are named one by one (as the grips are)
TOAU_WEAPON_IDS = frozenset({
    18235,  # Corsair Bullet
    18254,  # Tiphia Sting
    18405, 18406,  # Jadagna, Jadagna +1
    18681,  # Aht Urhgan Dart
    18687,  # Hexagun +1
    18704, 18705,  # Darksteel Hexagun, +1
    18707,  # Fire Bomblet
    18715, 18716,  # Mars's Hexagun, +1
    18723,  # Steel Bullet
    18848, 18849,  # Brass Jadagna, +1
})

# (2026-12-03, Hurami: automaton parts out of era, "can we remove them from the auction all together") attachments that
# came after the era. While the launcher's "Out of era items" switch is off they are never stocked and are taken out of
# the auction house menus; switching it on puts them back.
# (2026-12-14, tealeah_: Ancient Torque on the auction house with "Out of era items" off) gear whose number sits inside
# the era's id ranges but came later. Found from the server's own drop data: items that drop only in zones of Wings of
# the Goddess or later (Everbloom Hollow, Ruhotz Silvermines, Ghoyu's Reverie) and have no era recipe. Off the auction
# house unless "Out of era items" is on, like the later automaton attachments below. Add more here as they turn up.
LATER_GEAR_IDS = frozenset({
    11285, 11286, 11287, 11288,  # Morrigan's Cotehardie, Avalon Breastplate, Antares Harness, Zahak's Mail
    16178, 16275, 16344,         # Avalon Shield, Ancient Torque, Oily Trousers
    16767, 17751,                # Triple Dagger, Fragarach
    19212, 19213,                # Black Tathlum, White Tathlum
})
LATER_AUTOMATON_IDS = frozenset({
    2413, 2414,  # Coiler, Steam Jacket (Ob, June 2008)
    2415, 2416,  # Turbo Charger II, Vivi-Valve II (2014)
    3307, 3308, 3309, 3311,  # Heat Capacitor, Power Cooler, Barrage Turbine, Galvanizer (May 2011)
    3310, 3312, 3313, 3314,  # Barrier Module II, Percolator, Vivi-Valve, Disruptor (July 2011)
    *range(9032, 9046),      # Strobe II ... Mana Tank III (Abyssea era)
    *range(9065, 9075),      # Inhibitor II ... Regulator
    *range(9131, 9145),      # Tension Spring IV ... Mana Tank IV
    9229, 9230, 9233, 9234,  # Speedloader, Speedloader II, Mana Channeler II, Optic Fiber II
    *range(9880, 9890),      # Tension Spring V ... Truesights
})

DEFAULTS = {
    "seller_name": "AHBot",
    "cycle_seconds": 60,
    "era": {
        # Items newer than the 75 era are left out. Item ids grow roughly with release date, so this is a ceiling per kind of item.
        "other_max_id": 5800,        # materials, food, potions, scrolls...
        "armor_min_id": 12000,
        "armor_max_id": 15999,       # armor and jewelry
        "weapon_max_id": 18199,      # weapons and ammo (from 16000 up)
        "equipment_max_level": 75,
        "allow_ids": [],             # always stock these item ids
        # Spell scrolls: the scroll's spell (item_basic.subid = spell_list.spellid) must be from these expansions (spell_list.content_tag;
        # "" = the original game) and learnable at level 1-75 by a job of the era (WAR..PUP). Everything else is left out and hidden.
        "spell_tags": ["", "ROTZ", "COP", "TOAU"],
        "spell_max_level": 75,
        "spell_max_job": 18,         # job ids 1-18: WAR MNK WHM BLM RDM THF PLD DRK BST BRD RNG SAM NIN DRG SMN BLU COR PUP
        "deny_ids": [],              # never stock these item ids
        "stock_all_visible": False,   # stock every item the auction house menus can show, not just the era ranges above
                                      # (set from the launcher's "Out of era items" switch, rates.json main.AH_OUT_OF_ERA)
    },
    "prices": {
        "default_multiplier": 4.0,           # fair price = vendor sell price x this
        "equipment_base_multiplier": 3.0,    # equipment: base multiplier ...
        "equipment_level_multiplier": 0.12,  # ... plus this per item level
        "min_over_vendor": 1.5,              # never below this x the vendor price
        "no_price_fallback": 1000,           # items with no vendor and no market price are listed at this (gear: level x 100)
        "stack_discount": 0.9,
        "use_price_file": True,              # price items from ah_prices.json (HorizonXI market data) when it exists
        "price_file": "ah_prices.json",
        "psxi_url": "https://www.psxi.gg/api/v1/market/horizonxi",
    },
    "stock": {
        "cheap_below": 200, "mid_below": 2000, "pricey_below": 20000,
        "depth_cheap": 6, "depth_mid": 4, "depth_pricey": 2, "depth_luxury": 1,
        "luxury_chance": 0.5,
        "max_stack_unit_price": 3000,        # stackable items also get one full stack up to this unit price
        "price_jitter": 0.15,
    },
    "history": {
        "keep_per_item": 10,                 # past sales kept per item (the game shows the newest 10)
        "seed_min": 3,                       # items with no history get this many made-up past sales ...
        "seed_max": 7,                       # ... up to this many
        "seed_days": 7,                      # spread over this many days
        "market_sales_per_cycle": 15,        # the market buys this many of the simulator's own listings each cycle
    },
    "browse": {
        "hide_above_level": True,            # hide equipment above equipment_max_level (and item-level gear) from the auction house menus
    },
    "buying": {
        "min_delay_seconds": 120,            # a listing waits at least this long before the market buys it
        "max_delay_seconds": 1200,
        "max_price_ratio": 1.5,              # prices above this x fair value are never bought
    },
    "bot_listings": {                        # (2026-12-03) bot players' unsold listings that never sell (reprice_bot_listings)
        "fix_above_shop": True,              # priced above what an NPC shop sells it for: down to the shop's price at once
        # (2026-12-06) 2, was 7: the search server sends a listing back after EXPIRE_DAYS (3 by default,
        # settings/default/search.lua), so at 7 a bot's listing went back unsold before it was ever priced lower. A
        # reprice is a relist (the date is reset): a listing still not selling stays up and gets cheaper.
        "reprice_after_days": 2,             # unsold this long: down to the fair price, then lower again each further period
        "weekly_drop": 0.10,                 # ... by this share each time (never at or below what a shop pays for it)
    },
}

REQUIRED_COLUMNS = {"itemid", "stack", "seller", "seller_name", "date", "price", "buyer_name", "sale", "sell_date"}


# Made-up names for the market's buyers and sellers in the sale history.
MARKET_NAMES = [
    "Aldric", "Bellamy", "Corvina", "Dashiel", "Elowen", "Fennick", "Galbrin", "Haleth", "Isolde", "Jorvan",
    "Kestrel", "Lumira", "Marrow", "Nerissa", "Orrin", "Pellam", "Quillon", "Rowenna", "Sable", "Tamsin",
    "Ulric", "Vesper", "Wynne", "Yarrow", "Zephra", "Brannoc", "Cressida", "Dorin", "Emberly", "Faelan",
    "Gwendal", "Hollis", "Ivarra", "Jessamy", "Kordin", "Lisette", "Mabry", "Nolwen", "Oswin", "Perrin",
    "Riona", "Soren", "Thessaly", "Varick", "Wrenna", "Alvise", "Bryndis", "Caelum", "Delphine", "Eamon",
    "Tarumi", "Pokiroko", "Nanapiri", "Kopuru", "Mithrin", "Raelani", "Zalbak", "Gorrund", "Haruki", "Seren",
]


def market_name(rng):
    return rng.choice(MARKET_NAMES)


def merge(base, extra):
    out = dict(base)
    for key, value in (extra or {}).items():
        out[key] = merge(base[key], value) if isinstance(base.get(key), dict) and isinstance(value, dict) else value
    return out


def out_of_era_wanted(here=HERE):
    """(2026-11-26, Ziegh: Altana's Repast on the auction house) the launcher's "Out of era items" switch (rates.json
    main.AH_OUT_OF_ERA, off by default). Off: only the era's own items are stocked (the id ceilings in ah_sim.json's
    "era" block). On: every item the auction house menus can show, as before. None when the launcher never set it."""
    try:
        with open(os.path.join(here, "rates.json"), "r", encoding="utf-8-sig") as f:
            value = json.load(f).get("main.AH_OUT_OF_ERA")
        return None if value is None else bool(int(value))
    except (OSError, ValueError, TypeError):
        return None


def load_settings(path=None, here=HERE):
    path = path or os.path.join(HERE, "ah_sim.json")
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(DEFAULTS, f, indent=2)
    with open(path, "r", encoding="utf-8-sig") as f:
        settings = merge(DEFAULTS, json.load(f))
    wanted = out_of_era_wanted(here)
    settings["era"]["stock_all_visible"] = bool(wanted)      # (not set yet = off: the era)
    return settings


def connect():
    import mariadb

    with open(os.path.join(HERE, "config.json"), "r", encoding="utf-8-sig") as f:
        cfg = json.load(f)
    return mariadb.connect(host=cfg.get("db_host", "127.0.0.1"), port=int(cfg.get("db_port", 3306)),
                           user=cfg["db_user"], password=cfg["db_pass"], database=cfg["db_name"])


def query(conn, sql, params=()):
    cur = conn.cursor()
    cur.execute(sql, params)
    rows = cur.fetchall()
    cur.close()
    return rows


def execute(conn, sql, params=()):
    cur = conn.cursor()
    cur.execute(sql, params)
    conn.commit()
    cur.close()


def table_columns(conn):
    try:
        return {str(r[0]).lower() for r in query(conn, "SHOW COLUMNS FROM auction_house")}
    except Exception:
        return {str(r[1]).lower() for r in query(conn, "PRAGMA table_info(auction_house)")}  # sqlite, for tests


def buyer_name_nullable(conn):
    """The game server counts a listing as for sale only while buyer_name IS NULL (that is how it writes a player's own listing)."""
    try:
        for row in query(conn, "SHOW COLUMNS FROM auction_house"):
            if str(row[0]).lower() == "buyer_name":
                return str(row[2]).upper() == "YES"
    except Exception:
        for row in query(conn, "PRAGMA table_info(auction_house)"):  # sqlite, for tests
            if str(row[1]).lower() == "buyer_name":
                return not row[3]
    return True


def unsold_buyer(conn):
    return None if buyer_name_nullable(conn) else ""


def repair_listings(conn):
    """Older versions wrote buyer_name = '' on the simulator's unsold listings, which hides them in the game. Put NULL back."""
    if not buyer_name_nullable(conn):
        return 0
    cur = conn.cursor()
    cur.execute("UPDATE auction_house SET buyer_name = NULL WHERE seller = 0 AND sale = 0 AND buyer_name = ''")
    fixed = cur.rowcount
    conn.commit()
    cur.close()
    return max(0, int(fixed or 0))


def check_schema(conn):
    cols = table_columns(conn)
    missing = REQUIRED_COLUMNS - cols
    if missing:
        raise SystemExit("The auction_house table does not look as expected. Missing columns: " + ", ".join(sorted(missing))
                         + "\nColumns found: " + ", ".join(sorted(cols)) + "\nNothing was changed. Send this to Claude.")


class Item:
    __slots__ = ("itemid", "name", "stack_size", "basesell", "level", "equipment", "fair", "stack_fair", "source", "cap")

    def __init__(self, itemid, name, stack_size, basesell, level, equipment, fair, stack_fair=None, source="formula", cap=None):
        self.itemid, self.name, self.stack_size, self.basesell = itemid, name, stack_size, basesell
        self.level, self.equipment, self.fair = level, equipment, fair
        self.stack_fair, self.source = stack_fair, source
        self.cap = cap     # (2026-11-27) what an NPC shop sells one for: never priced or bought above it


# (2026-11-27, the user: "prices should be era-ish accurate or comparable to Horizon ... some items sold cheap from npcs
# were selling a lot on the ah, we need to fix that")
NPC_PRICE_FILE = "ah_npc_prices.json"         # dev/ah/make_npc_prices.py: the lowest NPC shop price per item
# (2026-12-14, Hurami: "for pup attachments the prices were super low, let's match Horizon") auction house categories
# whose HorizonXI market price stands even where an NPC shop sells the item for less: 61 = Others > Automaton (the
# Puppetmaster attachments). The shop cap below still holds when Horizon has no price for one.
MARKET_OVER_NPC_AH = (61,)
FAMOUS_PRICE_FILE = "ah_famous_prices.json"   # famous era items Horizon's market has no price for (edit freely); its "instead" part: hand prices used instead of the market's
CRAFT_PRICE_FILE = "ah_craft_prices.json"     # dev/ah/make_craft_prices.py: prices that close the gap where a recipe's result sold for far more than its materials
PRICE_RULES = "npc2+dyna10k+hqera+cursed+stacks+hqall+craft+herald+nmgear+hqrecipe+pupmarket"   # part of the price stamp: a change restocks at the new prices (dyna10k: the 10,000 pieces, ah_famous_prices.json; herald, nmgear: Herald's Gaiters and other rare NM drops priced by hand, same file; cursed, hqall, hqrecipe: hq_floor; stacks: market_pair; craft: ah_craft_prices.json)


def load_id_prices(name, here=HERE):
    """{itemid: price} from one of the price files above ("file.json#part": that part of the file, not its "items");
    {} when it is missing or broken."""
    name, _, part = name.partition("#")
    try:
        with open(os.path.join(here, name), "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return {int(k): int(v) for k, v in data.get(part or "items", {}).items() if int(v) > 0}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


# (2026-11-28, Rysan; the user: "remove the tier 2 rdm spells and any out of era spells") In the era these were merit
# spells: learned by spending merit points, never from a scroll (the scrolls came after the level cap rose). Their
# scrolls are not stocked. The list is Phoenix's modules/era/data/merits.yaml.
MERIT_SPELLS = {"protectra_v", "shellra_v", "flare_ii", "freeze_ii", "tornado_ii", "quake_ii", "burst_ii", "flood_ii",
                "dia_iii", "slow_ii", "paralyze_ii", "phalanx_ii", "bio_iii", "blind_ii", "foe_sirvente",
                "adventurers_dirge", "katon_san", "hyoton_san", "huton_san", "doton_san", "raiton_san", "suiton_san"}


def spell_in_era(jobs, tag, era, name=None):
    """jobs: spell_list.jobs, one byte per job (byte 0 = WAR); 0 = that job never learns it."""
    if name is not None and str(name) in set(era.get("merit_spells", MERIT_SPELLS)):
        return False
    if (tag or "") not in era.get("spell_tags", ["", "ROTZ", "COP", "TOAU"]):
        return False
    levels = bytes(jobs or b"")[:era.get("spell_max_job", 18)]
    return any(1 <= level <= era.get("spell_max_level", 75) for level in levels)


def out_of_era_scrolls(conn, era):
    """{itemid: aH} for every spell scroll whose spell is not from the era (newer expansion, only above level 75, or only for newer jobs).
    Scrolls without a spell (instant warp, instant reraise...) are not spell scrolls and are left to the other rules."""
    spells_by_id, spells_by_name = {}, {}
    import server_spells                          # (2026-12-10) the spell_list table, or data/spells.yaml once LSB dropped it
    for spellid, name, jobs, tag in server_spells.spells(conn):
        spells_by_id[int(spellid)] = (str(name), jobs, tag)
        spells_by_name[str(name)] = (str(name), jobs, tag)
    out = {}
    # Spell items come in three spellings: scroll_of_<spell>, <spell>_schema (Scholar) and plate_of_<spell> (Geomancer)
    for itemid, name, subid, ah in query(conn, "SELECT itemid, name, subid, aH FROM item_basic "
                                               "WHERE name LIKE 'scroll_of_%' OR name LIKE '%_schema' OR name LIKE 'plate_of_%'"):
        itemid, name, subid = int(itemid), str(name), int(subid or 0)
        if itemid in era["allow_ids"] or subid == 0:
            continue
        if name.startswith("scroll_of_"):
            wanted = name[len("scroll_of_"):]
        elif name.startswith("plate_of_"):
            wanted = name[len("plate_of_"):]
        else:
            wanted = name[:-len("_schema")]
        spell = spells_by_id.get(subid)
        if spell is None or spell[0] != wanted:              # a few scrolls have an odd sub id: go by the spell's name
            spell = spells_by_name.get(wanted, spell)
        if spell is None or not spell_in_era(spell[1], spell[2], era, spell[0]):
            out[itemid] = int(ah or 0)
    return out


def fair_price(basesell, level, equipment, prices):
    mult = (prices["equipment_base_multiplier"] + prices["equipment_level_multiplier"] * level) if equipment else prices["default_multiplier"]
    return max(int(round(basesell * mult)), int(round(basesell * prices["min_over_vendor"])), basesell + 1)


def in_era(itemid, equipment, level, ilevel, su_level, era):
    if itemid in era["deny_ids"]:
        return False
    if itemid in era["allow_ids"]:
        return True
    if (itemid in LATER_AUTOMATON_IDS or itemid in LATER_GEAR_IDS) and not era.get("stock_all_visible", True):
        return False
    if equipment:
        # Gear the era does not have (above the cap, item-level gear) is hidden from the menus as well, so it is
        # never stocked even with stock_all_visible on.
        if level > era["equipment_max_level"] or ilevel > 0 or su_level > 0:
            return False
        if era.get("stock_all_visible", True):
            return True
        # (2026-11-28, Albe: no grips at all) grips and straps came with Aht Urhgan and sit above the weapon range:
        # Brass Grip (19009) to the elemental grips (Dark Grip, 19038)
        return (era["armor_min_id"] <= itemid <= era["armor_max_id"] or (16000 <= itemid <= era["weapon_max_id"])
                or (era.get("grip_min_id", 19009) <= itemid <= era.get("grip_max_id", 19038))
                or itemid in TOAU_WEAPON_IDS or itemid in era.get("later_ok_ids", ()))
    if era.get("stock_all_visible", True):
        return True
    return itemid <= era["other_max_id"]


# ---- HorizonXI prices (PSXI) ----

def _pick(stats):
    """From one PSXI price block (single or stack), take the 7-day median, else the 7-day average, else the last sale."""
    if not isinstance(stats, dict):
        return None
    for key in ("median", "avg", "lastSale"):
        value = stats.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return int(round(value))
    return None


def parse_psxi(payload):
    """PSXI market snapshot -> {itemid: [single price or None, stack price or None]}."""
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError("no 'data' list in the PSXI answer")
    out = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("itemId") is None:
            continue
        ah = row.get("ah") or {}
        single, stack = _pick(ah.get("single")), _pick(ah.get("stack"))
        if single or stack:
            out[int(row["itemId"])] = [single, stack]
    return out


def thin_sides(payload):
    """For each item the PSXI snapshot has both a single and a stack price for: which of the two rests on fewer sales
    in its last 7 days (a tie: the older last sale; still a tie: the stack). {"single": [item ids], "stack": [item ids]};
    kept in the price file as "thin", for market_pair below."""
    rows = payload.get("data") if isinstance(payload, dict) else payload
    out = {"single": [], "stack": []}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get("itemId") is None:
            continue
        ah = row.get("ah") or {}
        single, stack = ah.get("single"), ah.get("stack")
        if not _pick(single) or not _pick(stack):
            continue
        a = (single.get("volume") or 0, str(single.get("lastSaleDate") or ""))
        b = (stack.get("volume") or 0, str(stack.get("lastSaleDate") or ""))
        out["single" if a < b else "stack"].append(int(row["itemId"]))
    return out


def fetch_prices(settings, here=HERE):
    import urllib.request

    url = settings["prices"]["psxi_url"]
    request = urllib.request.Request(url, headers={"User-Agent": "FFXI-Offline-ah_sim/1.0 (single-player private server)",
                                                   "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        raw = answer.read()
    with open(os.path.join(here, "ah_prices_raw.json"), "wb") as f:
        f.write(raw)  # kept for checking, if the format ever changes
    payload = json.loads(raw.decode("utf-8"))
    prices = parse_psxi(payload)
    if not prices:
        raise SystemExit("PSXI answered but no prices were found in it. The answer is saved in ah_prices_raw.json - send it to Claude.")
    data = {"source": url, "fetched": int(time.time()), "items": {str(k): v for k, v in sorted(prices.items())},
            "thin": thin_sides(payload)}
    with open(os.path.join(here, settings["prices"]["price_file"]), "w", encoding="utf-8") as f:
        json.dump(data, f)
    return data


def load_price_file(settings, here=HERE):
    if not settings["prices"]["use_price_file"]:
        return None
    path = os.path.join(here, settings["prices"]["price_file"])
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
    data["items"] = {int(k): v for k, v in data.get("items", {}).items()}
    return data


def _median(values):
    values = sorted(values)
    n = len(values)
    return None if not n else (values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2)


def calibrate(rows, market, prices):
    """For items Horizon has no price for: learn 'market price / vendor price' from the items it does have, per kind and level band."""
    groups = {}
    for itemid, basesell, equipment, level in rows:
        single = (market.get(itemid) or [None, None])[0]
        if single and basesell > 0:
            key = ("eq", level // 10) if equipment else ("other", 0)
            groups.setdefault(key, []).append(single / basesell)
            groups.setdefault(("eq",) if equipment else ("other",), []).append(single / basesell)
    ratios = {k: _median(v) for k, v in groups.items() if len(v) >= 10}
    lo = prices["min_over_vendor"]
    return {k: max(lo, min(200.0, r)) for k, r in ratios.items()}


def estimate(basesell, equipment, level, ratios, prices):
    key = ("eq", level // 10) if equipment else ("other", 0)
    ratio = ratios.get(key) or ratios.get(("eq",) if equipment else ("other",))
    if ratio is None:
        return fair_price(basesell, level, equipment, prices)
    return max(int(round(basesell * ratio)), basesell + 1)


def price_rate(here=HERE):
    """(2026-11-21, Tasou) the launcher's "Auction house prices" rate (rates.json main.AH_PRICE_RATE): 1 = the prices as
    they are, 0.5 = half, 2 = double. Never below the vendor price + 1 (the item checks below keep that floor)."""
    try:
        with open(os.path.join(here, "rates.json"), "r", encoding="utf-8-sig") as f:
            value = float(json.load(f).get("main.AH_PRICE_RATE", 1.0))
        return max(0.1, min(10.0, value))
    except (OSError, ValueError, TypeError):
        return 1.0


# (2026-12-04, peachy_lili, Meli: "single prices on ah" - 99 Gysahl Greens for less than a few of them go for one by one)
# HorizonXI's single price and stack price are two separate numbers, and either can rest on one old or odd sale (a stack
# of 12 Megalobugard Tusks "sold" for 102 million while one goes for 790,000; one Acid Bolt Head for 26,500 while 99 go
# for 22,000). The market here buys whatever is listed at its price, so every such gap was free gil: buy the stack and
# list the pieces, or the other way round. A stack is now always worth STACK_LOW to STACK_HIGH of its pieces. When the
# two prices are further apart than that, the one with fewer recent sales behind it (the price file's "thin" list;
# without one, the stack price) gives way to the other.
STACK_LOW, STACK_HIGH = 0.75, 1.0
# With "Modern item stacks" on these stack to 99, but HorizonXI sells them in stacks of 12 (read as 99, each piece would
# go for less than an NPC pays for it): Pickaxe, Sickle, Hatchet, Bundling Twine, Gysahl Greens. Their stack price is
# scaled to our stack. (The other 12 -> 99 items - bait, pebbles, shuriken - are stacks of 99 on HorizonXI as well.)
MARKET_STACK_OF_12 = frozenset({605, 1020, 1021, 1657, 4545})


def market_pair(itemid, single, stack, stack_size, thin_single=()):
    """One item's single and stack price from the market file, made to agree for a stack of stack_size."""
    if not stack or stack_size <= 1:
        return single, stack
    stack = int(stack)
    if itemid in MARKET_STACK_OF_12 and stack_size > 12:
        stack = stack * stack_size // 12
    if not single:
        return single, stack
    single = int(single)
    if itemid in thin_single:                            # the single price gives way: it follows the stack price
        if stack < STACK_LOW * single * stack_size:
            single = max(1, int(stack / (STACK_LOW * stack_size)))
        elif stack > STACK_HIGH * single * stack_size:
            single = -int(-stack // (STACK_HIGH * stack_size))
    # the stack price gives way (and whole gil: a few-gil single price cannot always land in the range by itself)
    return single, min(int(STACK_HIGH * single * stack_size), max(stack, -int(-(STACK_LOW * single * stack_size) // 1)))


def later_era_weapons(conn, era, market):
    """(2026-12-05, blitz: Voulge, Kheten, Hydro Axe and most other great axes missing) weapons whose item numbers sit
    above weapon_max_id but that the era has: sold on HorizonXI (a 75-era server), or made by a recipe of the era's
    expansions (synth_recipes.content_tag, as spell_tags). Only 18200-19999; the newer armor ranges stay out."""
    tags = set(era.get("spell_tags", ["", "ROTZ", "COP", "TOAU"]))
    lo, hi = era["weapon_max_id"] + 1, 19999
    out = {i for i in market if lo <= i <= hi}
    try:
        for result, hq1, hq2, hq3, tag in query(conn, "SELECT Result, ResultHQ1, ResultHQ2, ResultHQ3, content_tag "
                                                      "FROM synth_recipes WHERE Desynth = 0"):
            if (tag or "") in tags:
                out.update(int(i) for i in (result, hq1, hq2, hq3) if i and lo <= int(i) <= hi)
    except Exception:
        pass
    return frozenset(out)


def eligible_items(conn, settings, price_data=None):
    rows = query(conn, "SELECT b.itemid, b.name, b.stackSize, b.BaseSell, e.itemId, e.level, e.ilevel, e.su_level "
                       "FROM item_basic b LEFT JOIN item_equipment e ON e.itemId = b.itemid "
                       "WHERE b.aH > 0")
    market = (price_data or {}).get("items", {})
    scrolls = out_of_era_scrolls(conn, settings["era"])
    settings = dict(settings, era=dict(settings["era"], later_ok_ids=later_era_weapons(conn, settings["era"], market)))
    era_rows = []
    for itemid, name, stack_size, basesell, eq_id, level, ilevel, su_level in rows:
        if int(itemid) in scrolls:
            continue
        equipment = eq_id is not None
        level, ilevel, su_level = int(level or 0), int(ilevel or 0), int(su_level or 0)
        if in_era(int(itemid), equipment, level, ilevel, su_level, settings["era"]):
            era_rows.append((int(itemid), name, max(1, int(stack_size or 1)), int(basesell or 0), equipment, level))
    ratios = calibrate([(i, b, e, l) for i, _n, _s, b, e, l in era_rows], market, settings["prices"]) if market else {}
    rate = price_rate()
    npc, famous = load_id_prices(NPC_PRICE_FILE), load_id_prices(FAMOUS_PRICE_FILE)
    market_over_npc = frozenset(int(r[0]) for r in query(conn, "SELECT itemid FROM item_basic WHERE aH IN (%s)" %
                                                          ",".join(str(int(a)) for a in MARKET_OVER_NPC_AH)))
    # (2026-12-04) "instead": a hand price that stands in for the market's (Phenomffxi: Hagun at 4,900, its HorizonXI
    # price); craft: see CRAFT_PRICE_FILE (a hand price is never moved by it)
    instead, craft = load_id_prices(FAMOUS_PRICE_FILE + "#instead"), load_id_prices(CRAFT_PRICE_FILE)
    thin = (price_data or {}).get("thin")
    thin_single = frozenset(int(i) for i in (thin.get("single") or ())) if isinstance(thin, dict) else frozenset()
    items = {}
    for itemid, name, stack_size, basesell, equipment, level in era_rows:
        single, stack = (market.get(itemid) or [None, None])[:2]
        single, stack = market_pair(itemid, single, stack, stack_size, thin_single)
        stack_fair = None
        if stack_size > 1 and stack:
            stack_fair = max(int(stack), basesell * stack_size + 1)
        if itemid in instead:
            fair, source = max(instead[itemid], basesell + 1), "famous"
        elif single:
            fair, source = max(int(single), basesell + 1), "horizon"
        elif itemid in famous:
            fair, source = max(famous[itemid], basesell + 1), "famous"
        elif stack_fair:
            fair, source = max(stack_fair // stack_size, basesell + 1), "horizon"
        elif basesell > 0:
            fair, source = (estimate(basesell, equipment, level, ratios, settings["prices"]) if market
                            else fair_price(basesell, level, equipment, settings["prices"])), ("estimate" if market else "formula")
        else:
            # No market price and no vendor price (furniture, quest items, broken gear...): give it a listing anyway,
            # so every item that the auction house menus can show has something for sale.
            fair = int(settings["prices"]["no_price_fallback"])
            if equipment:
                fair = max(fair, level * 100)
            source = "fallback"
        if itemid in craft and source != "famous":
            fair, source = max(craft[itemid], basesell + 1), "craft"
        if rate != 1.0:
            fair = max(int(fair * rate), basesell + 1)
            if stack_fair:
                stack_fair = max(int(stack_fair * rate), basesell * stack_size + 1)
        # an item an NPC sells: never above the shop's price, whatever the market file or the price rate says (the
        # shop's price is only trusted when it is above what an NPC pays for the item)
        cap = npc.get(itemid)
        if itemid in market_over_npc and source == "horizon":
            cap = None                           # (2026-12-14) the market's price, not the shop's
        if cap is not None and cap > basesell:
            if fair > cap:
                fair, source = cap, "npc"
            if stack_fair and stack_fair > cap * stack_size:
                stack_fair = cap * stack_size
        else:
            cap = None
        if stack_fair:
            # (the vendor floor, the price rate and the shop's cap above each move one of the two: back in step)
            pieces = fair * stack_size
            stack_fair = max(basesell * stack_size + 1, min(int(STACK_HIGH * pieces), max(stack_fair, -int(-(STACK_LOW * pieces) // 1))))
        items[itemid] = Item(itemid, name, stack_size, basesell, level, equipment, fair, stack_fair, source, cap)
    hq_floor(items, settings.get("stock", {}).get("price_jitter", 0.15), recipe_hq_pairs(conn, items))
    return items


# (2026-11-30, Art-Machine: "NQ 2,000,000, HQ 12,000") an HQ item sells to NPCs for about what its NQ does, so one with no
# market price of its own was estimated from that and could list far below its NQ. Such a "+1" (or "+2") is now never
# below HQ_STEP x the version one step down. (Until 2026-12-04 a market, famous or NPC price of its own was left as it
# was; see hq_floor.)
HQ_STEP = 2.0
_HQ_NAME = re.compile(r"^(.*)_\+([1-3])$")
# (2026-12-03, ArrynRoyce: "bots selling cursed breastplate -1 for 900 gil"; Phenomffxi: "some of the NQ cursed gear is more
# expensive than HQ") The Dynamis and relic armour's "Cursed ... -1" is the HQ of its "Cursed ...", named with -1, so the
# rule above never saw it. Half of them have no HorizonXI sales and fell back to the vendor estimate (a few hundred gil).
# One with no price of its own is now at least CURSED_STEP x its plain version and never under CURSED_MIN (the -1s that
# do sell on HorizonXI go for about 1 to 60 million).
CURSED_STEP = 5.0
CURSED_MIN = 2000000
_CURSED_HQ = re.compile(r"^(cursed_.*)_-1$")


# (2026-12-04, Hurami: "hq should never be cheaper"; Phenomffxi) 46 HQs with a HorizonXI price of their own were under
# the piece below them (Dragon Mail +1 200,000, Dragon Mail 460,000): few +1s sell there, so one odd sale is the price.
# The rule that left such prices alone is gone. An HQ with a price of its own is now at least the piece below it times
# the listing spread, so that even its cheapest listing is never under the dearest listing of the piece below (and
# never above what an NPC shop asks for it). One with no price of its own: HQ_STEP and the cursed rule, as before.
# (2026-12-14, Torvo: "Shair Manteel 1mil, Sheikh Manteel which is the HQ is only 60k"; Igqira Huaraches 250k, Genie
# Huaraches 25k) many HQs have a name of their own, not "+1", so the rule above never saw them. A crafting recipe names
# both: Result is the NQ, ResultHQ1 its HQ (and HQ2, HQ3 the steps above). Each such pair of equipment is held to the
# same floor as a "+1" and the piece below it.
def recipe_hq_pairs(conn, items):
    pairs = set()
    try:
        rows = query(conn, "SELECT Result, ResultHQ1, ResultHQ2, ResultHQ3 FROM synth_recipes WHERE Desynth = 0")
    except Exception:
        return []
    for row in rows:
        chain = [int(i or 0) for i in row]
        for below, above in zip(chain, chain[1:]):
            lo, hi = items.get(below), items.get(above)
            if below and above and below != above and lo is not None and hi is not None and lo.equipment and hi.equipment:
                pairs.add((below, above))
    return sorted(pairs)


def hq_floor(items, jitter=0.15, hq_pairs=()):
    by_name = {it.name: it for it in items.values()}
    own = ("horizon", "famous", "npc", "craft")
    spread = (1.0 + jitter) / (1.0 - jitter) if 0.0 <= jitter < 0.9 else 1.0

    def lift(it, floor):
        cap = getattr(it, "cap", None)
        if cap:
            floor = min(floor, cap)
        if floor > it.fair:
            it.fair, it.source = floor, "hq"
            if it.stack_fair:                         # (its stack follows: still STACK_LOW of its pieces or more)
                it.stack_fair = max(it.stack_fair, -int(-(STACK_LOW * it.fair * it.stack_size) // 1))

    priced = {it.itemid for it in items.values() if it.source in own}   # (before any lift: a lifted one reads "hq")

    def step_over(it, below):
        lift(it, int(below.fair * spread) + 1 if it.itemid in priced else int(below.fair * HQ_STEP))

    # (twice: a recipe's HQ can itself have a "+1", and a "+1" can be a recipe's NQ)
    for _ in range(2):
        for below_id, above_id in hq_pairs:
            if below_id in items and above_id in items:
                step_over(items[above_id], items[below_id])
        for step in (1, 2, 3):
            for it in items.values():
                m = _HQ_NAME.match(it.name or "")
                if not m or int(m.group(2)) != step:
                    continue
                below = by_name.get(m.group(1) if step == 1 else "%s_+%d" % (m.group(1), step - 1))
                if below is not None:
                    step_over(it, below)
    for it in items.values():
        m = _CURSED_HQ.match(it.name or "")
        if not m:
            continue
        below = by_name.get(m.group(1))
        if it.source not in own:
            lift(it, max(CURSED_MIN, int(below.fair * CURSED_STEP) if below is not None else 0))
        elif below is not None:
            lift(it, int(below.fair * spread) + 1)


def target_depth(item, stock):
    # every item is always in stock: cheap things deeper, expensive things at least one
    if item.fair < stock["cheap_below"]:
        return stock["depth_cheap"]
    if item.fair < stock["mid_below"]:
        return stock["depth_mid"]
    if item.fair < stock["pricey_below"]:
        return stock["depth_pricey"]
    return max(1, stock["depth_luxury"])


def bot_counts(conn):
    singles, stacks = {}, {}
    for itemid, stack, count in query(conn, "SELECT itemid, stack, COUNT(*) FROM auction_house WHERE seller = 0 AND sale = 0 GROUP BY itemid, stack"):
        (stacks if int(stack) else singles)[int(itemid)] = int(count)
    return singles, stacks


def listing_price(item, stack, settings, rng):
    price = _listing_price(item, stack, settings, rng)
    cap = getattr(item, "cap", None)
    if cap:                                   # (the jitter never lifts an NPC item above the shop's price)
        price = min(price, cap * (item.stack_size if stack else 1))
    return price


def _listing_price(item, stack, settings, rng):
    st = settings["stock"]
    if not stack:
        return max(item.basesell + 1, int(item.fair * (1 + rng.uniform(-st["price_jitter"], st["price_jitter"]))))
    if item.stack_fair:
        return max(item.basesell * item.stack_size + 1, int(item.stack_fair * (1 + rng.uniform(-st["price_jitter"], st["price_jitter"]))))
    unit = int(item.fair * (1 + rng.uniform(-st["price_jitter"], st["price_jitter"])))
    return max(item.basesell * item.stack_size + 1, int(unit * item.stack_size * settings["prices"]["stack_discount"]))


def stocks_stacks(item, settings):
    return item.stack_size > 1 and (bool(item.stack_fair) or item.fair <= settings["stock"]["max_stack_unit_price"])


def stock(conn, settings, items, now, fraction=1.0, rng=None):
    """Add missing listings. fraction < 1 adds only some of what is missing each cycle, so the stock refills gradually."""
    rng = rng or random.Random()
    singles, stacks = bot_counts(conn)
    st, name = settings["stock"], settings["seller_name"]
    blank = unsold_buyer(conn)
    rows = []
    for item in items.values():
        want = target_depth(item, st)
        for _ in range(max(0, want - singles.get(item.itemid, 0))):
            if fraction >= 1.0 or rng.random() < fraction:
                rows.append((item.itemid, 0, 0, name, now, listing_price(item, 0, settings, rng), blank, 0, 0))
        if stocks_stacks(item, settings) and want > 0 and stacks.get(item.itemid, 0) == 0:
            if fraction >= 1.0 or rng.random() < fraction:
                rows.append((item.itemid, 1, 0, name, now, listing_price(item, 1, settings, rng), blank, 0, 0))
    if rows:
        cur = conn.cursor()
        cur.executemany("INSERT INTO auction_house (itemid, stack, seller, seller_name, date, price, buyer_name, sale, sell_date) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        conn.commit()
        cur.close()
    return len(rows)


def buy_player_listings(conn, settings, items, now, rng=None):
    """The market buys what the player lists, at prices close to fair value, after a short wait."""
    rng = rng or random.Random()
    b, name = settings["buying"], settings["seller_name"]
    bought = 0
    for row_id, itemid, stack, price, listed in query(conn, "SELECT id, itemid, stack, price, date FROM auction_house WHERE sale = 0 AND seller <> 0"):
        item = items.get(int(itemid))
        if item is None:
            continue  # not an era item, or no known value: leave it
        delay = b["min_delay_seconds"] + (int(row_id) * 7919) % max(1, b["max_delay_seconds"] - b["min_delay_seconds"])
        if now - int(listed) < delay:
            continue
        if int(stack):
            value = item.stack_fair or item.fair * item.stack_size
        else:
            value = item.fair
        cap = getattr(item, "cap", None)
        if cap and int(price) > cap * (item.stack_size if int(stack) else 1):
            continue  # (2026-11-27) more than an NPC shop asks for it: nobody buys that
        ratio = int(price) / max(1, value)
        if ratio <= 1.0:
            chance = 1.0
        elif ratio <= b["max_price_ratio"]:
            chance = (b["max_price_ratio"] - ratio) / (b["max_price_ratio"] - 1.0)
        else:
            continue
        if rng.random() <= chance:
            execute(conn, "UPDATE auction_house SET buyer_name = ?, sale = ?, sell_date = ? WHERE id = ? AND sale = 0",
                    (market_name(rng), int(price), now, int(row_id)))
            bought += 1
    return bought


BOT_PASSWORD = "!bot-account-no-login!"   # bots.cpp: a bot player's account is "bot_<id>" with this password (no one logs in)


def reprice_bot_listings(conn, settings, items, now, dry_run=False):
    """(2026-12-03, DelicateCode) A bot player's listing that never sells is priced lower, as a player would relist it:
    above what an NPC shop sells the item for -> the shop's price at once (no one pays more, buy_player_listings never
    does); unsold for reprice_after_days -> the fair price, then weekly_drop lower each further period, never at or below
    what a shop pays for it (the bot would rather sell it there). Only the price and the date (as a relist) of an UNSOLD
    listing of a BOT account change: nothing is sold, bought, moved or paid (the auction_house_buy trigger pays only when
    sale is set, and this never touches a row with a sale), and real players' listings are never touched.
    Returns the changes [(id, old price, new price)]; dry_run=True changes nothing."""
    cfg = settings.get("bot_listings", {})
    period = int(float(cfg.get("reprice_after_days", 2)) * 86400)
    drop = float(cfg.get("weekly_drop", 0.10))
    fix_above_shop = bool(cfg.get("fix_above_shop", True))
    if period <= 0 and not fix_above_shop:
        return []
    rows = query(conn, "SELECT h.id, h.itemid, h.stack, h.price, h.date FROM auction_house h "
                       "JOIN chars c ON c.charid = h.seller JOIN accounts a ON a.id = c.accid "
                       "WHERE h.sale = 0 AND h.seller <> 0 AND SUBSTR(a.login, 1, 4) = 'bot_' AND a.password = ?", (BOT_PASSWORD,))
    changes = []
    for row_id, itemid, stack, price, listed in rows:
        item = items.get(int(itemid))
        if item is None:
            continue  # not an era item, or no known value: left as it is
        n = item.stack_size if int(stack) else 1
        price, new = int(price), int(price)
        if fix_above_shop and item.cap and new > item.cap * n:
            new = item.cap * n
        if period > 0 and now - int(listed) >= period:
            value = (item.stack_fair or item.fair * item.stack_size) if int(stack) else item.fair
            # above the fair price: down to it; already at or under it (an earlier step): drop lower this time
            new = min(new, int(value) if price > value else int(price * (1.0 - drop)))
        new = max(new, item.basesell * n + 1)  # never at or below what a shop pays for it
        if new < price:
            changes.append((int(row_id), price, new))
    if not dry_run:
        for row_id, _old, new in changes:
            execute(conn, "UPDATE auction_house SET price = ?, date = ? WHERE id = ? AND sale = 0", (new, now, row_id))
    return changes


def housekeeping(conn, now):
    # bot listings stay "fresh" so the game never expires them (sold ones are kept as sale history, see trim_history)
    execute(conn, "UPDATE auction_house SET date = ? WHERE seller = 0 AND sale = 0 AND date < ?", (now, now - 86400))


def history_keys(conn):
    return {(int(i), 1 if int(st) else 0) for i, st in query(conn, "SELECT DISTINCT itemid, stack FROM auction_house WHERE seller = 0 AND sale > 0")}


def seed_history(conn, settings, items, now, rng=None):
    """Give every stocked item that has no sale history a few made-up past sales near its fair price."""
    rng = rng or random.Random()
    h, have = settings["history"], history_keys(conn)
    rows = []
    for item in items.values():
        if target_depth(item, settings["stock"]) <= 0:
            continue
        for stack in ((0, 1) if stocks_stacks(item, settings) else (0,)):
            if (item.itemid, stack) in have:
                continue
            for _ in range(rng.randint(h["seed_min"], max(h["seed_min"], h["seed_max"]))):
                sold = now - rng.randint(600, max(601, int(h["seed_days"] * 86400)))
                price = listing_price(item, stack, settings, rng)
                rows.append((item.itemid, stack, 0, market_name(rng), sold - rng.randint(1800, 172800), price, market_name(rng), price, sold))
    if rows:
        cur = conn.cursor()
        cur.executemany("INSERT INTO auction_house (itemid, stack, seller, seller_name, date, price, buyer_name, sale, sell_date) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        conn.commit()
        cur.close()
    return len(rows)


def market_buys(conn, settings, now, rng=None):
    """Other "players" buy some of the simulator's listings, so sale history keeps growing and prices drift. The stock refills."""
    rng = rng or random.Random()
    count = int(settings["history"]["market_sales_per_cycle"])
    if count <= 0:
        return 0
    rows = query(conn, "SELECT id, price FROM auction_house WHERE seller = 0 AND sale = 0 AND buyer_name IS NULL")
    bought = 0
    for row_id, price in rng.sample(rows, min(count, len(rows))):
        execute(conn, "UPDATE auction_house SET buyer_name = ?, sale = ?, sell_date = ? WHERE id = ? AND sale = 0 AND buyer_name IS NULL",
                (market_name(rng), int(price), now, int(row_id)))
        bought += 1
    return bought


def trim_history(conn, settings):
    """Keep only the newest sales per item (and stack/single) of the simulator's own listings and of the bot players'
    (character ids 16000000-16777215: their sales would otherwise pile up forever). Your own sales are never touched."""
    keep = max(1, int(settings["history"]["keep_per_item"]))
    seen, drop = {}, []
    for row_id, itemid, stack in query(conn, "SELECT id, itemid, stack FROM auction_house WHERE (seller = 0 OR seller BETWEEN 16000000 AND 16777215) "
                                             "AND sale > 0 ORDER BY sell_date DESC, id DESC"):
        key = (int(itemid), 1 if int(stack) else 0)
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > keep:
            drop.append((int(row_id),))
    if drop:
        cur = conn.cursor()
        cur.executemany("DELETE FROM auction_house WHERE id = ?", drop)
        conn.commit()
        cur.close()
    return len(drop)


# ---- hiding gear above the level cap from the auction house menus ----
# The menus list every item whose item_basic.aH (auction category) is above 0. Hidden items get aH = 0; the original category is kept
# in the table ah_sim_hidden so "unhide" can put it back. Server updates may reload item_basic, so this is re-applied at every start.

def ensure_hidden_table(conn):
    execute(conn, "CREATE TABLE IF NOT EXISTS ah_sim_hidden (itemid INT PRIMARY KEY, ah INT NOT NULL)")


def items_to_hide(conn, settings):
    era = settings["era"]
    rows = query(conn, "SELECT b.itemid, b.aH, e.level, e.ilevel, e.su_level FROM item_basic b "
                       "JOIN item_equipment e ON e.itemId = b.itemid WHERE b.aH > 0")
    out = []
    for itemid, ah, level, ilevel, su_level in rows:
        itemid = int(itemid)
        if itemid in era["allow_ids"]:
            continue
        if int(level or 0) > era["equipment_max_level"] or int(ilevel or 0) > 0 or int(su_level or 0) > 0:
            out.append((itemid, int(ah)))
    out += [(itemid, ah) for itemid, ah in out_of_era_scrolls(conn, era).items() if ah > 0]    # newer or above-75 spell scrolls
    if not era.get("stock_all_visible", True):                                                   # later automaton attachments
        listed = {i for i, _ in out}
        out += [(int(i), int(ah)) for i, ah in query(conn, "SELECT itemid, aH FROM item_basic WHERE aH > 0")
                if (int(i) in LATER_AUTOMATON_IDS or int(i) in LATER_GEAR_IDS) and int(i) not in listed]
    if era["deny_ids"]:                                                                          # items you named in era.deny_ids
        denied = set(int(i) for i in era["deny_ids"])
        listed = {i for i, _ in out}
        out += [(int(i), int(ah)) for i, ah in query(conn, "SELECT itemid, aH FROM item_basic WHERE aH > 0")
                if int(i) in denied and int(i) not in listed]
    return out


def clear_listings(conn):
    """(delukard, 2026-11-22: "I have turned off the AH stocking and buying and it still has items on it") Takes every
    unsold listing of the simulator off the auction house (seller 0). What you, another player or a bot player listed
    stays, and so does the sales history. Returns how many listings went. Switching the simulator off only stops new
    stock, so this is the way to an empty auction house."""
    count = int(query(conn, "SELECT COUNT(*) FROM auction_house WHERE seller = 0 AND sale = 0")[0][0])
    if count:
        execute(conn, "DELETE FROM auction_house WHERE seller = 0 AND sale = 0")
    return count


def remove_ineligible_listings(conn, items):
    """The simulator's unsold listings of items it no longer stocks (e.g. out-of-era scrolls) are taken down. Your own listings stay."""
    rows = query(conn, "SELECT DISTINCT itemid FROM auction_house WHERE seller = 0 AND sale = 0")
    gone = [int(r[0]) for r in rows if int(r[0]) not in items]
    if gone:
        cur = conn.cursor()
        for itemid in gone:
            cur.execute("DELETE FROM auction_house WHERE seller = 0 AND sale = 0 AND itemid = ?", (itemid,))
        conn.commit()
        cur.close()
    return len(gone)


def show_later_automaton(conn):
    """With "Out of era items" on, the later automaton attachments hidden while it was off go back into the menus."""
    rows = [(int(i), int(ah)) for i, ah in query(conn, "SELECT itemid, ah FROM ah_sim_hidden") if int(i) in LATER_AUTOMATON_IDS]
    if not rows:
        return 0
    cur = conn.cursor()
    for itemid, ah in rows:
        cur.execute("UPDATE item_basic SET aH = ? WHERE itemid = ? AND aH = 0", (ah, itemid))
        cur.execute("DELETE FROM ah_sim_hidden WHERE itemid = ?", (itemid,))
    conn.commit()
    cur.close()
    return len(rows)


def hide_above_level(conn, settings):
    if not settings["browse"]["hide_above_level"]:
        return 0
    ensure_hidden_table(conn)
    if settings["era"].get("stock_all_visible", True):
        show_later_automaton(conn)
    rows = items_to_hide(conn, settings)
    if not rows:
        return 0
    cur = conn.cursor()
    for itemid, ah in rows:
        cur.execute("DELETE FROM ah_sim_hidden WHERE itemid = ?", (itemid,))
        cur.execute("INSERT INTO ah_sim_hidden (itemid, ah) VALUES (?, ?)", (itemid, ah))
        cur.execute("UPDATE item_basic SET aH = 0 WHERE itemid = ?", (itemid,))
    conn.commit()
    cur.close()
    return len(rows)


def unhide(conn):
    ensure_hidden_table(conn)
    rows = query(conn, "SELECT itemid, ah FROM ah_sim_hidden")
    cur = conn.cursor()
    for itemid, ah in rows:
        cur.execute("UPDATE item_basic SET aH = ? WHERE itemid = ? AND aH = 0", (int(ah), int(itemid)))
    cur.execute("DELETE FROM ah_sim_hidden")
    conn.commit()
    cur.close()
    return len(rows)


def cycle(conn, settings, items, now=None, rng=None):
    now = int(now or time.time())
    bought = buy_player_listings(conn, settings, items, now, rng)
    housekeeping(conn, now)
    repriced = reprice_bot_listings(conn, settings, items, now)
    if repriced:
        print(time.strftime("%H:%M:%S") + f"  lowered the price of {len(repriced)} bot listings that were not selling", flush=True)
    market_buys(conn, settings, now, rng)
    trim_history(conn, settings)
    added = stock(conn, settings, items, now, rng=rng)  # anything bought is back in stock within a minute
    return bought, added


def report(items, settings):
    sources = {}
    for it in items.values():
        sources[it.source] = sources.get(it.source, 0) + 1
    names = {"horizon": "HorizonXI market price", "estimate": "estimated from similar items' Horizon prices",
             "npc": "an NPC shop's price (the market price was higher)", "famous": "famous item price (ah_famous_prices.json)",
             "formula": "vendor-price formula (no price file)", "hq": "twice the price of the item one quality step down", "fallback": "fallback price (no vendor or market price)"}
    lines = [f"Items that would be stocked: {len(items)}"]
    for key, count in sorted(sources.items()):
        lines.append(f"  priced by {names.get(key, key)}: {count}")
    groups = {"equipment (armor, jewelry)": [], "weapons and ammo": [], "everything else": []}
    for it in items.values():
        key = "everything else" if not it.equipment else ("weapons and ammo" if it.itemid >= 16000 else "equipment (armor, jewelry)")
        groups[key].append(it)
    for key, group in groups.items():
        group.sort(key=lambda i: i.itemid)
        lines.append(f"\n{key}: {len(group)}")
        for it in group[-12:]:
            lines.append(f"  newest: #{it.itemid} {it.name}  (Lv {it.level})  price {it.fair}" + (f", stack {it.stack_fair}" if it.stack_fair else "") + f"  [{it.source}]")
        for it in group[:3]:
            lines.append(f"  oldest: #{it.itemid} {it.name}  price {it.fair}  [{it.source}]")
    total = sum(1 for it in items.values() if target_depth(it, settings["stock"]) > 0)
    lines.append(f"\nItems that get listings at the current stock settings: {total}")
    return "\n".join(lines)


def price_stamp(price_data):
    # (the price rate is part of it: a new rate restocks everything at the new prices)
    rate = price_rate()
    base = "none" if not price_data else f"{price_data.get('source')}@{price_data.get('fetched')}"
    base = f"{base}+{PRICE_RULES}"
    return base if rate == 1.0 else f"{base}x{rate:g}"


def reprice_if_needed(conn, price_data, here=HERE):
    """When the prices change (first run of this version, or a new download), the simulator's old listings and history go,
    so everything is restocked at the new prices. Your own listings are never touched."""
    path = os.path.join(here, "ah_sim_state.json")
    state = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                state = json.load(f)
        except ValueError:
            state = {}
    stamp = price_stamp(price_data)
    if state.get("prices") == stamp:
        return False
    execute(conn, "DELETE FROM auction_house WHERE seller = 0")
    state["prices"] = stamp
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f)
    return True


def status(conn):
    total = query(conn, "SELECT COUNT(*) FROM auction_house WHERE seller = 0 AND sale = 0")[0][0]
    visible = query(conn, "SELECT COUNT(*) FROM auction_house WHERE seller = 0 AND sale = 0 AND buyer_name IS NULL")[0][0]
    items = query(conn, "SELECT COUNT(DISTINCT itemid) FROM auction_house WHERE seller = 0 AND sale = 0")[0][0]
    yours = query(conn, "SELECT COUNT(*) FROM auction_house WHERE seller <> 0 AND sale = 0")[0][0]
    lines = [f"Simulator listings for sale: {total} (over {items} different items)",
             f"  of those, visible to the game: {visible}",
             f"Your own listings waiting to sell: {yours}"]
    if total and visible < total:
        lines.append("Some listings are hidden from the game. Restart the simulator (STOP then PLAY) and they are repaired.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["report", "seed", "run", "tick", "clear", "status", "unhide", "prices"])
    args = parser.parse_args()
    settings = load_settings()
    if args.mode == "prices":
        data = fetch_prices(settings)
        print(f"Saved prices for {len(data['items'])} items from {data['source']}.")
        print("They are used the next time the simulator starts (STOP, then PLAY). Its old listings are replaced at the new prices.")
        return
    conn = connect()
    check_schema(conn)

    if args.mode == "status":
        print(status(conn))
        return

    if args.mode == "unhide":
        print(f"Put {unhide(conn)} items back in the auction house menus.")
        print("Set browse.hide_above_level to false in ah_sim.json, or they are hidden again the next time the simulator starts.")
        return

    if args.mode == "clear":
        execute(conn, "DELETE FROM auction_house WHERE seller = 0")
        print("Removed everything the simulator listed.")
        return

    price_data = load_price_file(settings)
    items = eligible_items(conn, settings, price_data)
    if args.mode == "report":
        text = report(items, settings)
        print(text)
        with open(os.path.join(HERE, "ah-report.txt"), "w", encoding="utf-8") as f:
            f.write(text)
        return
    if args.mode == "seed":
        print(f"Listed {stock(conn, settings, items, int(time.time()))} items. {len(items)} items are eligible.")
        return
    if args.mode == "tick":
        print("bought %d, added %d" % cycle(conn, settings, items))
        return

    print(f"Auction house simulator running: {len(items)} items. Press Ctrl+C to stop.", flush=True)
    if price_data:
        print(f"Prices: HorizonXI market data from {time.strftime('%Y-%m-%d', time.localtime(price_data.get('fetched', 0)))}"
              f" ({sum(1 for i in items.values() if i.source == 'horizon')} items priced directly).", flush=True)
    else:
        print("Prices: vendor-price formula (run 'python ah_sim.py prices' to use HorizonXI prices).", flush=True)
    if reprice_if_needed(conn, price_data):
        print("Prices changed: replaced the simulator's old listings and history.", flush=True)
    fixed = repair_listings(conn)
    if fixed:
        print(f"Repaired {fixed} older listings so the game can see them.", flush=True)
    hidden = hide_above_level(conn, settings)
    if hidden:
        print(f"Hid {hidden} items (gear above level {settings['era']['equipment_max_level']}, newer spell scrolls, later automaton attachments) from the auction house menus.", flush=True)
    removed = remove_ineligible_listings(conn, items)
    if removed:
        print(f"Took down the simulator's listings of {removed} items that are not from the era.", flush=True)
    now = int(time.time())
    added = stock(conn, settings, items, now)
    print(f"Stocked {added} new listings.", flush=True)
    seeded = seed_history(conn, settings, items, now)
    if seeded:
        print(f"Added {seeded} past sales so items have a price history.", flush=True)
    trim_history(conn, settings)
    print(status(conn), flush=True)
    while True:
        time.sleep(settings["cycle_seconds"])
        try:
            bought, added = cycle(conn, settings, items)
            if bought or added:
                print(time.strftime("%H:%M:%S") + f"  bought {bought} of your listings, added {added}", flush=True)
        except Exception as exc:  # reconnect if the database restarted
            print("cycle failed:", exc, flush=True)
            try:
                conn = connect()
            except Exception:
                pass


if __name__ == "__main__":
    main()
