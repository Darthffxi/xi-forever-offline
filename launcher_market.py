"""launcher_market: the XIFO app's Auction House (app 2.0, 2026-12-09, Hurami: "auction house ... enable you to sell stuff on the auction
house and buy too").

The launcher sends the armory a snapshot of this world's auction house (snapshot()): what is for sale (each item and
single/stack: the lowest price and how many), recent prices, the player's own listings and their sales, and the
auction house's fees. The app shows it under Market > Auction House and sends orders back inside a phone report
("market": {"buys": [...], "sells": [...]}); the launcher takes them in with the rest of the report at PLAY, while the
characters are logged out (apply()), with the game's own rules:
  * buying takes the cheapest listing of that item (single or stack) that is no dearer than the price the phone saw,
    pays from the character's gil, and sends the item home (Mog House storage, else the delivery box); the seller is
    paid the way the game pays any auction house sale;
  * selling takes the item out of the bag the phone named (never what is worn; a stack is a full stack in one slot,
    as in the game), and lists it at the phone's price
    with the game's listing fee (AH_BASE_FEE + AH_TAX_RATE %, at most AH_MAX_FEE), within the listing limit
    (AH_LIST_LIMIT, 0 = none);
  * never: items that can't go on the auction house (NoAuction), gil, a hardcore character (Iron, Steel, Silver have no
    auction house), more than the gil the character has.
Every order gets a line back ("Bought Distilled Water x12 for 1,200 gil.") that the phone shows.
"""
import os
import re
import time

GIL = 65535
NO_AUCTION = 0x40
BAG_NAMES = {0: "Inventory", 1: "Mog Safe", 9: "Mog Safe 2", 2: "Storage", 4: "Mog Locker", 5: "Mog Satchel", 6: "Mog Sack",
             7: "Mog Case", 8: "Mog Wardrobe", 10: "Mog Wardrobe 2", 11: "Mog Wardrobe 3", 12: "Mog Wardrobe 4",
             13: "Mog Wardrobe 5", 14: "Mog Wardrobe 6", 15: "Mog Wardrobe 7", 16: "Mog Wardrobe 8"}
BAG_IDS = {v: k for k, v in BAG_NAMES.items()}
FEES = {"AH_BASE_FEE_SINGLE": 1, "AH_BASE_FEE_STACKS": 4, "AH_TAX_RATE_SINGLE": 1.0, "AH_TAX_RATE_STACKS": 0.5,
        "AH_MAX_FEE": 10000, "AH_LIST_LIMIT": 7}
MAX_ORDERS = 24            # per report, buys and sells together
LISTINGS = 4000            # most item lines in a snapshot
HISTORY = 6000             # sales looked at for recent prices


def fees_from_settings(text):
    """The auction house fees from the server's map settings (settings/default/map.lua and settings/map.lua)."""
    out = dict(FEES)
    for key in FEES:
        m = re.search(r"^\s*%s\s*=\s*([0-9.]+)" % key, text or "", re.M)
        if m:
            out[key] = float(m.group(1)) if "." in m.group(1) else int(m.group(1))
    return out


def listing_fee(price, stack, fees):
    base = fees["AH_BASE_FEE_STACKS" if stack else "AH_BASE_FEE_SINGLE"]
    rate = fees["AH_TAX_RATE_STACKS" if stack else "AH_TAX_RATE_SINGLE"]
    return int(min(fees["AH_MAX_FEE"], base + int(price * rate / 100)))


def _all(cur, sql, params=()):
    cur.execute(sql, params)
    return cur.fetchall()


def _one(cur, sql, params=()):
    rows = _all(cur, sql, params)
    return rows[0] if rows else None


def _median(values):
    v = sorted(values)
    return v[len(v) // 2] if v else 0


# (2026-12-11, Dragus: "menus like the in game ah ... click on something, and maybe it shows the history and stats")
STAT_MODS = 8              # most bonuses named in one stats line
_MOD_NAMES = {}


def mod_names(server_dir):
    """{mod id: 'STR'} from the server's data/enums/mod.yaml ({} when it cannot be read: stats then show no bonuses)."""
    path = os.path.join(server_dir or "", "data", "enums", "mod.yaml")
    if path not in _MOD_NAMES:
        found = {}
        try:
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    m = re.match(r"\s+([a-z0-9_]+):\s+(\d+)\b", line)
                    if m and int(m.group(2)) not in found:
                        found[int(m.group(2))] = m.group(1).upper().replace("_", " ")
        except OSError:
            pass
        _MOD_NAMES[path] = found
    return _MOD_NAMES[path]


def gear_details(cur, ids, mods=None):
    """(info, stats) for the app's auction house menus: info[id] = [the game's AH category, level, jobs as bits] for
    every item; stats[id] = one line for a weapon or a piece of armor ("DMG 29 Delay 366 · MP+50 · CURE POTENCY+10")."""
    ids = sorted({int(i) for i in ids})
    info, stats = {}, {}
    if not ids:
        return info, stats
    marks = ",".join("?" * len(ids))
    for itemid, cat in _all(cur, f"SELECT itemid, aH FROM item_basic WHERE itemid IN ({marks})", ids):
        info[int(itemid)] = [int(cat or 0), 0, 0]
    for itemid, level, jobs in _all(cur, f"SELECT itemId, level, jobs FROM item_equipment WHERE itemId IN ({marks})", ids):
        if int(itemid) in info:
            info[int(itemid)][1:] = [int(level or 0), int(jobs or 0)]
    parts = {}
    for itemid, dmg, delay in _all(cur, f"SELECT itemId, dmg, delay FROM item_weapon WHERE itemId IN ({marks})", ids):
        if int(dmg or 0) > 0:
            parts.setdefault(int(itemid), []).append(f"DMG {int(dmg)} Delay {int(delay or 0)}")
    names = mods or {}
    for itemid, mod, value in _all(cur, f"SELECT itemId, modId, value FROM item_mods WHERE itemId IN ({marks}) ORDER BY itemId, modId", ids):
        name = names.get(int(mod))
        line = parts.setdefault(int(itemid), [])
        if name and int(value or 0) and len(line) < STAT_MODS and int(itemid) in info and info[int(itemid)][1]:
            line.append(f"{name} {int(value)}" if name == "DEF" else f"{name}{int(value):+d}")
    for itemid, line in parts.items():
        if line:
            stats[str(itemid)] = " · ".join(line)[:160]
    return {str(k): v for k, v in info.items()}, stats


def snapshot(cur, chars, names_of, fees, extra_ids=(), now=None, mods=None):
    """The world's auction house for the app. chars: [(charid, name)] of this world's own players. mods: mod_names()."""
    now = int(now or time.time())
    on = _all(cur, "SELECT itemid, stack, MIN(price), COUNT(*) FROM auction_house WHERE sale = 0 AND buyer_name IS NULL "
                   "GROUP BY itemid, stack ORDER BY COUNT(*) DESC LIMIT %d" % LISTINGS)
    sold = {}
    for itemid, stack, price, when in _all(cur, "SELECT itemid, stack, sale, sell_date FROM auction_house WHERE sale > 0 "
                                                "ORDER BY sell_date DESC LIMIT %d" % HISTORY):
        key = (int(itemid), int(stack))
        if len(sold.setdefault(key, [])) < 5:
            sold[key].append((int(price), int(when or 0)))
    ids = {int(c) for c, _n in chars}
    mine, sales = [], []
    if ids:
        marks = ",".join("?" * len(ids))
        who = {int(c): n for c, n in chars}
        for seller, itemid, stack, price, date in _all(cur, f"SELECT seller, itemid, stack, price, date FROM auction_house "
                                                           f"WHERE sale = 0 AND buyer_name IS NULL AND seller IN ({marks}) ORDER BY date DESC", list(ids)):
            mine.append([who.get(int(seller), "?"), int(itemid), int(stack), int(price), int(date or 0)])
        for seller, itemid, stack, price, date in _all(cur, f"SELECT seller, itemid, stack, sale, sell_date FROM auction_house "
                                                           f"WHERE sale > 0 AND seller IN ({marks}) ORDER BY sell_date DESC LIMIT 30", list(ids)):
            sales.append([who.get(int(seller), "?"), int(itemid), int(stack), int(price), int(date or 0)])
    all_ids = {int(r[0]) for r in on} | {k[0] for k in sold} | {r[1] for r in mine + sales} | {int(i) for i in extra_ids}
    all_ids.discard(GIL)
    items = {}
    if all_ids:
        marks = ",".join("?" * len(all_ids))
        for itemid, size, flags in _all(cur, f"SELECT itemid, stackSize, flags FROM item_basic WHERE itemid IN ({marks})", sorted(all_ids)):
            items[str(int(itemid))] = [max(1, int(size or 1)), 0 if int(flags or 0) & NO_AUCTION else 1]
    names = names_of(sorted(all_ids))
    return {
        "at": now, "fees": fees,
        "on": [[int(i), int(s), int(p), int(n)] for i, s, p, n in on],
        "sold": [[k[0], k[1], _median([p for p, _w in v]), v[0][1]] for k, v in sold.items()],
        "items": items, "names": {str(k): v for k, v in names.items()},
        "mine": mine, "sales": sales,
        # (2026-12-11, Dragus) for the app's menus: the category, level and jobs of what is for sale, the last sales of
        # each line (5 at most) and a stats line for gear. An older hub drops these three; the app then lists as before.
        **_details(cur, [int(r[0]) for r in on], sold, mods),
    }


# (2026-12-14, Dragus: "it still shows the list" with a well-stocked auction house) the armory takes a request of 512 KB at
# most and answers a bigger one as if it were empty. Since the menus (info, hist, stats per item) a stocked auction house
# no longer fitted, so the phone kept an older snapshot without categories. fit() trims a snapshot to the size given:
# first the stats lines of the least offered items, then the least offered lines themselves (with their details), never
# your own listings and sales, the names, the bags' items or the fees.
MAX_SEND = 480 * 1024


def _size(market):
    import json
    return len(json.dumps({"cards": [], "market": market}).encode())


def fit(market, limit=MAX_SEND):
    """The snapshot itself when it fits, else a trimmed copy that does (as far as trimming listings can)."""
    if not market or _size(market) <= limit:
        return market
    m = dict(market)
    on = list(m.get("on") or [])                 # most offered first (snapshot() orders them so)
    stats = dict(m.get("stats") or {})
    kept = {str(r[0]) for r in on}
    # 1. stats lines, from the least offered item up, while it is too big (counted, not measured each time)
    import json
    over = _size(m) - limit
    for r in reversed(on):
        if over <= 0:
            break
        k = str(r[0])
        if k in stats:
            over -= len(json.dumps({k: stats.pop(k)}).encode()) - 1
    m["stats"] = stats
    # 2. the least offered lines, halving what is left of the cut each time
    while _size(m) > limit and len(on) > 50:
        on = on[:max(50, len(on) * 3 // 4)]
        kept = {str(r[0]) for r in on}
        m["on"] = on
        m["info"] = {k: v for k, v in (m.get("info") or {}).items() if k in kept}
        m["stats"] = {k: v for k, v in m["stats"].items() if k in kept}
        m["hist"] = [h for h in (m.get("hist") or []) if str(h[0]) in kept]
        m["sold"] = [r for r in (m.get("sold") or []) if str(r[0]) in kept]
    return m


def rest_parts(market, sent, limit=MAX_SEND):
    """(2026-12-15, Dragus and Leith: only part of the auction house in the app, no stacks) the item lines fit() left out,
    as more parts of the same snapshot ("at"), each under the limit, with their own details, sizes and names. The
    armory adds them to the first part (market_more); an older armory lets them go by."""
    import json
    got = {(x[0], x[1]) for x in (sent.get("on") or [])}
    left = [r for r in (market.get("on") or []) if (r[0], r[1]) not in got]
    parts, chunk = [], []

    def build(rows):
        ids = {str(r[0]) for r in rows}
        pairs = {(r[0], r[1]) for r in rows}
        return {"at": market.get("at", 0), "on": rows,
                "sold": [r for r in (market.get("sold") or []) if (r[0], r[1]) in pairs],
                "hist": [h for h in (market.get("hist") or []) if (h[0], h[1]) in pairs],
                "info": {k: v for k, v in (market.get("info") or {}).items() if k in ids},
                "stats": {k: v for k, v in (market.get("stats") or {}).items() if k in ids},
                "items": {k: v for k, v in (market.get("items") or {}).items() if k in ids},
                "names": {k: v for k, v in (market.get("names") or {}).items() if k in ids}}

    def size(part):
        return len(json.dumps({"cards": [], "market_more": part}).encode())

    step = 200
    i = 0
    while i < len(left):
        rows = left[i:i + step]
        part = build(rows)
        while size(part) > limit and len(rows) > 1:
            rows = rows[:max(1, len(rows) // 2)]
            part = build(rows)
        parts.append(part)
        i += len(rows)
    return parts


def _details(cur, on_ids, sold, mods):
    try:
        info, stats = gear_details(cur, on_ids, mods)
    except Exception:
        info, stats = {}, {}
    wanted = set(on_ids)
    hist = [[k[0], k[1], p, w] for k, v in sold.items() if k[0] in wanted for p, w in v]
    return {"info": info, "hist": hist[:HISTORY], "stats": stats}


def clean_orders(raw):
    """A phone report's "market" part as the launcher takes it: lists of buys and sells with plain numbers."""
    out = {"buys": [], "sells": []}
    if not isinstance(raw, dict):
        return out
    for kind in ("buys", "sells"):
        for o in (raw.get(kind) or [])[:MAX_ORDERS]:
            if not isinstance(o, dict):
                continue
            try:
                item, price = int(o.get("item")), int(o.get("price"))
                stack, count = 1 if o.get("stack") in (1, True) else 0, max(1, min(12, int(o.get("count", 1) or 1)))
            except (TypeError, ValueError):
                continue
            if not 0 < item < 65535 or not 0 < price <= 999999999:
                continue
            order = {"item": item, "stack": stack, "price": price, "count": count}
            if kind == "sells":
                order["bag"] = str(o.get("bag") or "Inventory")[:24]
            out[kind].append(order)
    return out


def _gil(cur, charid):
    row = _one(cur, "SELECT quantity FROM char_inventory WHERE charid = ? AND location = 0 AND slot = 0 AND itemId = ?", (charid, GIL))
    return int(row[0]) if row else 0


def _set_gil(cur, charid, value):
    cur.execute("UPDATE char_inventory SET quantity = ? WHERE charid = ? AND location = 0 AND slot = 0 AND itemId = ?",
                (max(0, min(999999999, int(value))), charid, GIL))


TROVE_BAG = "XITrove"       # (the name the card gives the trove in Market > My bags, launcher_armory.build_card)


def apply(cur, charid, name, orders, deliver, item_name, fees, hardcore=0, unsold=None, now=None, trove=None):
    """Takes one report's orders into the database. deliver(cur, charid, name, {item: count}) sends bought items home;
    item_name(id) -> its name. Returns the lines for the phone. unsold: the empty buyer_name of this database (None or
    "", ah_sim.unsold_buyer).
    trove (2026-12-13, Hasuko: "App is also eating AH items"): XITrove switched on, {"count": f(item) -> how many plain
    pieces the trove holds, "take": f(item, n, seq) -> how many it took, "put": f(item, n, seq) -> how many went back}.
    A sell from the phone's XITrove bag is taken from the trove with it. Before, that bag's name was not one of
    BAG_NAMES and the listing was taken from the Inventory instead: a copy carried in the Inventory vanished while the
    trove kept its own. A bag name the launcher doesn't know now lists nothing."""
    now = int(now or time.time())
    orders = clean_orders(orders)
    lines = []
    if not orders["buys"] and not orders["sells"]:
        return lines
    if hardcore in (1, 2, 3):
        return [f"{name} is a hardcore character: there is no auction house for them. Nothing was bought or sold."]
    nm = item_name
    for oi, o in enumerate(orders["sells"]):
        item, stack, price = o["item"], o["stack"], o["price"]
        what = f"{nm(item)}{' (stack)' if stack else ''}"
        info = _one(cur, "SELECT stackSize, flags FROM item_basic WHERE itemid = ?", (item,))
        if not info:
            lines.append(f"Not listed: {what} is not an item of this world.")
            continue
        size, flags = max(1, int(info[0] or 1)), int(info[1] or 0)
        if flags & NO_AUCTION:
            lines.append(f"Not listed: {what} can't go on the auction house.")
            continue
        if stack and size <= 1:
            lines.append(f"Not listed: {nm(item)} doesn't come in stacks.")
            continue
        from_trove = o["bag"] == TROVE_BAG
        if from_trove and trove is None:
            lines.append(f"Not listed: {what} - XITrove is switched off in the launcher.")
            continue
        if not from_trove and o["bag"] not in BAG_IDS:
            lines.append(f"Not listed: {what} - the launcher doesn't know the bag \"{o['bag']}\".")
            continue
        for k in range(o["count"]):
            limit = int(fees.get("AH_LIST_LIMIT", 7) or 0)
            if limit:
                n = _one(cur, "SELECT COUNT(*) FROM auction_house WHERE seller = ? AND sale = 0", (charid,))
                if n and int(n[0]) >= limit:
                    lines.append(f"Not listed: {what} - you already have {limit} things on the auction house (the game's limit).")
                    break
            need = size if stack else 1
            if from_trove:
                if int(trove["count"](item) or 0) < need:
                    lines.append(f"Not listed: {what} - not enough left in your XITrove.")
                    break
                fee = listing_fee(price, stack, fees)
                gil = _gil(cur, charid)
                if gil < fee:
                    lines.append(f"Not listed: {what} - the fee is {fee:,} gil and you have {gil:,}.")
                    break
                seq = f"s{oi}.{k}"
                took = int(trove["take"](item, need, seq) or 0)
                if took < need:                   # (the trove changed under us: what was taken goes back, nothing is listed)
                    if took:
                        trove["put"](item, took, f"r{oi * 12 + k}.")
                    lines.append(f"Not listed: {what} - not enough left in your XITrove.")
                    break
                _set_gil(cur, charid, gil - fee)
                cur.execute("INSERT INTO auction_house (itemid, stack, seller, seller_name, date, price, buyer_name, sale, sell_date) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0)", (item, stack, charid, name, now, price, unsold))
                lines.append(f"Listed {what} for {price:,} gil (fee {fee:,}).")
                continue
            loc = BAG_IDS[o["bag"]]
            worn = {(int(c), int(s)) for c, s in _all(cur, "SELECT containerid, slotid FROM char_equip WHERE charid = ?", (charid,))}
            rows = [r for r in _all(cur, "SELECT location, slot, quantity FROM char_inventory WHERE charid = ? AND itemId = ? AND location = ? "
                                         "ORDER BY quantity DESC", (charid, item, loc)) if (int(r[0]), int(r[1])) not in worn]
            if stack:                             # (as in the game: a full stack from one slot)
                rows = [r for r in rows if int(r[2]) >= size][:1]
            if sum(int(r[2]) for r in rows) < need:
                lines.append(f"Not listed: {what} - not enough left in your {o['bag']}.")
                break
            fee = listing_fee(price, stack, fees)
            gil = _gil(cur, charid)
            if gil < fee:
                lines.append(f"Not listed: {what} - the fee is {fee:,} gil and you have {gil:,}.")
                break
            left = need
            for l, s, q in rows:
                take = min(left, int(q))
                if take >= int(q):
                    cur.execute("DELETE FROM char_inventory WHERE charid = ? AND location = ? AND slot = ?", (charid, l, s))
                else:
                    cur.execute("UPDATE char_inventory SET quantity = quantity - ? WHERE charid = ? AND location = ? AND slot = ?",
                                (take, charid, l, s))
                left -= take
                if left <= 0:
                    break
            _set_gil(cur, charid, gil - fee)
            cur.execute("INSERT INTO auction_house (itemid, stack, seller, seller_name, date, price, buyer_name, sale, sell_date) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0)", (item, stack, charid, name, now, price, unsold))
            lines.append(f"Listed {what} for {price:,} gil (fee {fee:,}).")
    for o in orders["buys"]:
        item, stack, price = o["item"], o["stack"], o["price"]
        what = f"{nm(item)}{' (stack)' if stack else ''}"
        got = 0
        for _ in range(o["count"]):
            row = _one(cur, "SELECT id, price FROM auction_house WHERE itemid = ? AND stack = ? AND sale = 0 AND buyer_name IS NULL "
                            "AND seller <> ? AND price <= ? ORDER BY price, date LIMIT 1", (item, stack, charid, price))
            if not row:
                lines.append(f"Not bought: {what} - none left at {price:,} gil or less." if not got else
                             f"Only {got} {what} were left at {price:,} gil or less.")
                break
            gil = _gil(cur, charid)
            if gil < int(row[1]):
                lines.append(f"Not bought: {what} for {int(row[1]):,} gil - you have {gil:,}.")
                break
            # (the server's auction_house_buy trigger pays the seller into their delivery box when sale is set, as in the game)
            cur.execute("UPDATE auction_house SET buyer = ?, buyer_name = ?, sale = ?, sell_date = ? WHERE id = ? AND sale = 0",
                        (charid, name, int(row[1]), now, int(row[0])))
            _set_gil(cur, charid, gil - int(row[1]))
            size = 1
            if stack:
                info = _one(cur, "SELECT stackSize FROM item_basic WHERE itemid = ?", (item,))
                size = max(1, int(info[0] or 1)) if info else 1
            deliver(cur, charid, name, {item: size})
            got += 1
            lines.append(f"Bought {what} for {int(row[1]):,} gil.")
    return lines
