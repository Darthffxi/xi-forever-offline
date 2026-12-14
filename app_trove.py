"""XITrove for the XIFO app (2026-12-08, Hurami): Craftzilla and Phone Fishing also see, and use, what a character
keeps in XITrove when XITrove is switched on in the launcher. With it off nothing here does anything, and the app
works from the character's own bags as before.

The trove belongs to XITrove (modules/custom/cpp/xitrove.cpp, wildcabbagepatch). This file follows its rules:
  - which trove: the account's shared one ('' owner), or a hardcore character's own ('<charid>:<created>', the same
    text as xitrove.cpp ownerOf), so a hardcore character never uses the shared trove;
  - only plain stacks (no signature, no extra data) are used, never an item that carries something of its own;
  - nothing is taken from a locked account (warehouse_account.lock_state not empty);
  - every stack changed bumps the account's revision and leaves a warehouse_log row, op 'app' (item_row = the stack,
    quantity = how many the app used), so XITrove's audit trail and the launcher's restore check see it.
It is only used while the servers are stopped (launcher_armory.apply_reports, before PLAY starts them), inside the
same database transaction as the rest of the phone's report.
"""
import hashlib
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OP = "app"
# (2026-12-13, Hasuko, Amikron: fish from the app showed as invalid data in XITrove) every stack XITrove keeps has exactly
# 24 extra bytes (xitrove.cpp blobToExtra); a row with NULL there is "corrupt" to it and can never be taken out. A plain
# stack's bytes are all zero, as a deposit of a plain item writes them.
PLAIN_EXTRA = bytes(24)


def switched_on(kit=HERE):
    """The launcher's XITrove switch (rates "xitrove"). Off, or unreadable: the app ignores the trove."""
    try:
        import launcher_core as core
        return bool(core.load_rates(kit).get("xitrove", False))
    except Exception:
        return False


def _sqlite(cur):
    return type(cur).__module__.startswith("sqlite3")


def _rows(cur, sql, params=()):
    cur.execute(sql, params)
    return cur.fetchall()


def present(cur):
    """warehouse_item and warehouse_account exist, and warehouse_item has its owner column."""
    try:
        if _sqlite(cur):
            names = {r[0] for r in _rows(cur, "SELECT name FROM sqlite_master WHERE type = 'table'")}
            if not {"warehouse_item", "warehouse_account", "warehouse_log"} <= names:
                return False
            return "owner" in {r[1] for r in _rows(cur, "PRAGMA table_info(warehouse_item)")}
        n = _rows(cur, "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() "
                       "AND TABLE_NAME IN ('warehouse_item', 'warehouse_account', 'warehouse_log')")[0][0]
        c = _rows(cur, "SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
                       "AND TABLE_NAME = 'warehouse_item' AND COLUMN_NAME = 'owner'")[0][0]
        return int(n) == 3 and int(c) == 1
    except Exception:
        return False


def account_and_owner(cur, charid):
    """(accid, owner text) of a character's trove, or None."""
    row = _rows(cur, "SELECT accid, timecreated FROM chars WHERE charid = ?", (charid,))
    if not row:
        return None
    accid = int(row[0][0])
    mode = _rows(cur, "SELECT value FROM char_vars WHERE charid = ? AND varname = '[HC]Mode'", (charid,))
    if mode and 1 <= int(mode[0][0] or 0) <= 4:
        created = _rows(cur, "SELECT UNIX_TIMESTAMP(timecreated) FROM chars WHERE charid = ?", (charid,))   # (as xitrove.cpp ownerOf)
        return accid, f"{charid}:{int(created[0][0] or 0)}"
    return accid, ""


def _plain(signature, extra):
    return not signature and (extra is None or not any(bytes(extra)))


def _usable(cur, charid):
    """(accid, owner) when this character's trove can be used now, else None (no trove, locked account)."""
    if not present(cur):
        return None
    who = account_and_owner(cur, charid)
    if who is None:
        return None
    lock = _rows(cur, "SELECT lock_state FROM warehouse_account WHERE accid = ?", (who[0],))
    if not lock or (lock[0][0] or ""):
        return None
    return who


def counts(cur, charid, wanted=None):
    """{item id: how many} of the plain stacks in this character's trove (wanted: only these ids). {} = nothing usable."""
    who = _usable(cur, charid)
    if who is None:
        return {}
    out = {}
    for item, qty, sig, extra in _rows(cur, "SELECT itemid, quantity, signature, extra FROM warehouse_item WHERE accid = ? AND owner = ?", who):
        item = int(item)
        if (wanted is None or item in wanted) and _plain(sig, extra):
            out[item] = out.get(item, 0) + int(qty)
    return out


def take(cur, charid, item, count, report_id, seq):
    """Takes up to `count` of a plain item out of this character's trove. Returns how many were taken.
    report_id + seq make the warehouse_log request ids (unique per account: the same report is never taken twice)."""
    if count <= 0:
        return 0
    who = _usable(cur, charid)
    if who is None:
        return 0
    accid, owner = who
    lock_sql = "SELECT lock_state, rev FROM warehouse_account WHERE accid = ?" + ("" if _sqlite(cur) else " FOR UPDATE")
    lock = _rows(cur, lock_sql, (accid,))
    if not lock or (lock[0][0] or ""):
        return 0
    base = "app" + hashlib.sha1(str(report_id).encode("utf-8")).hexdigest()[:16]
    taken = 0
    rows = _rows(cur, "SELECT id, quantity, signature, extra FROM warehouse_item WHERE accid = ? AND owner = ? AND itemid = ? "
                      "ORDER BY quantity, id", (accid, owner, int(item)))
    for n, (row_id, qty, sig, extra) in enumerate(rows):
        if taken >= count:
            break
        if not _plain(sig, extra):
            continue
        reqid = f"{base}-{seq}-{n}"[:32]
        if _rows(cur, "SELECT 1 FROM warehouse_log WHERE accid = ? AND reqid = ?", (accid, reqid)):
            continue                                            # (this report already used it)
        qty = int(qty)
        part = min(count - taken, qty)
        if part >= qty:
            cur.execute("DELETE FROM warehouse_item WHERE id = ? AND accid = ? AND owner = ? AND quantity = ?", (row_id, accid, owner, qty))
        else:
            cur.execute("UPDATE warehouse_item SET quantity = ? WHERE id = ? AND accid = ? AND owner = ? AND quantity = ?",
                        (qty - part, row_id, accid, owner, qty))
        if cur.rowcount != 1:
            continue
        cur.execute("UPDATE warehouse_account SET rev = rev + 1 WHERE accid = ?", (accid,))
        rev = int(_rows(cur, "SELECT rev FROM warehouse_account WHERE accid = ?", (accid,))[0][0])
        params = f"char={charid}|item={int(item)}|qty={part}|src=xifo-app"
        result = f"row={row_id}|qty={part}|left={qty - part}|rev={rev}"
        cur.execute("INSERT INTO warehouse_log (accid, actor_charid, reqid, op, params, result, item_row, inv_slot, itemid, quantity, "
                    "signature, extra, gen, rev) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, '', NULL, 0, ?)",
                    (accid, charid, reqid, OP, params, result, row_id, int(item), part, rev))
        taken += part
    return taken


def put(cur, charid, item, count, stack, report_id, seq, capacity=None):
    """(2026-12-12, FalconX51; Hurami: "straight to the trove for those that have it") Puts up to `count` plain pieces
    of an item into this character's trove: the plain stacks of it that are not full are filled first (lowest row first),
    the rest starts new stacks of `stack` while the trove has room (warehouse_account.capacity, 0 = `capacity`, the
    server default). Returns how many went in; the caller sends the rest home the old way.
    As take(): only while the servers are stopped, in the caller's transaction, never into a locked account; every stack
    changed or made bumps the account's revision and leaves a warehouse_log row, op 'app', params dir=in.
    report_id + seq make the request ids, so the same report is never stored twice."""
    count, stack = int(count), max(1, int(stack))
    if count <= 0:
        return 0
    who = _usable(cur, charid)
    if who is None:
        return 0
    accid, owner = who
    lock_sql = "SELECT lock_state, rev, capacity FROM warehouse_account WHERE accid = ?" + ("" if _sqlite(cur) else " FOR UPDATE")
    lock = _rows(cur, lock_sql, (accid,))
    if not lock or (lock[0][0] or ""):
        return 0
    room = int(lock[0][2] or 0) or int(capacity or 1000)
    base = "app" + hashlib.sha1(str(report_id).encode("utf-8")).hexdigest()[:16]
    if _rows(cur, "SELECT 1 FROM warehouse_log WHERE accid = ? AND reqid LIKE ?", (accid, f"{base}-{seq}-%"[:32])):
        return 0                                                # (this report's items are in the trove already)
    stored, n = 0, 0

    def witness(row_id, part, now):
        cur.execute("UPDATE warehouse_account SET rev = rev + 1 WHERE accid = ?", (accid,))
        rev = int(_rows(cur, "SELECT rev FROM warehouse_account WHERE accid = ?", (accid,))[0][0])
        params = f"char={charid}|item={int(item)}|qty={part}|src=xifo-app|dir=in"
        result = f"row={row_id}|qty={part}|now={now}|rev={rev}"
        cur.execute("INSERT INTO warehouse_log (accid, actor_charid, reqid, op, params, result, item_row, inv_slot, itemid, quantity, "
                    "signature, extra, gen, rev) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, '', NULL, 0, ?)",
                    (accid, charid, f"{base}-{seq}-{n}"[:32], OP, params, result, row_id, int(item), part, rev))

    if stack > 1:
        rows = _rows(cur, "SELECT id, quantity, signature, extra FROM warehouse_item WHERE accid = ? AND owner = ? AND itemid = ? "
                          "ORDER BY id", (accid, owner, int(item)))
        for row_id, qty, sig, extra in rows:
            if stored >= count:
                break
            qty = int(qty)
            if not _plain(sig, extra) or qty < 1 or qty >= stack:
                continue
            part = min(count - stored, stack - qty)
            cur.execute("UPDATE warehouse_item SET quantity = ?, extra = ? WHERE id = ? AND accid = ? AND owner = ? AND quantity = ?",
                        (qty + part, PLAIN_EXTRA, row_id, accid, owner, qty))
            if cur.rowcount != 1:
                continue
            witness(row_id, part, qty + part)
            n += 1
            stored += part
    used = int(_rows(cur, "SELECT COUNT(*) FROM warehouse_item WHERE accid = ? AND owner = ?", (accid, owner))[0][0])
    while stored < count and used < room:
        part = min(count - stored, stack)
        cur.execute("INSERT INTO warehouse_item (accid, owner, itemid, quantity, signature, extra, from_charid) VALUES (?, ?, ?, ?, '', ?, ?)",
                    (accid, owner, int(item), part, PLAIN_EXTRA, charid))
        witness(int(cur.lastrowid), part, part)
        n += 1
        used += 1
        stored += part
    return stored


def repair(cur):
    """(2026-12-13, Hasuko, Amikron) The stacks that put() made before v0.4.25 have NULL extra bytes, which XITrove calls
    invalid ("corrupt") and will not hand out. Only those rows are mended: a trove row with NULL extra and no signature
    that a warehouse_log row says the app or a venture put there (op 'app', dir=in). It gets the 24 zero bytes of a plain
    stack, the account's revision goes up and a warehouse_log row (op 'app', params repair) says so. Rows XITrove wrote
    itself are never touched. Locked accounts are left as they are. As put(): only while the servers are stopped.
    Returns how many rows were mended."""
    if not present(cur):
        return 0
    rows = _rows(cur, "SELECT i.id, i.accid, i.itemid, i.quantity, MIN(l.actor_charid) FROM warehouse_item i "
                      "JOIN warehouse_log l ON l.accid = i.accid AND l.item_row = i.id AND l.op = ? AND l.params LIKE ? "
                      "WHERE i.extra IS NULL AND (i.signature IS NULL OR i.signature = '') GROUP BY i.id, i.accid, i.itemid, i.quantity ORDER BY i.id",
                 (OP, "%dir=in%"))
    mended = 0
    for row_id, accid, item, qty, actor in rows:
        lock = _rows(cur, "SELECT lock_state FROM warehouse_account WHERE accid = ?" + ("" if _sqlite(cur) else " FOR UPDATE"), (accid,))
        if not lock or (lock[0][0] or ""):
            continue
        cur.execute("UPDATE warehouse_item SET extra = ? WHERE id = ? AND accid = ? AND extra IS NULL", (PLAIN_EXTRA, row_id, accid))
        if cur.rowcount != 1:
            continue
        cur.execute("UPDATE warehouse_account SET rev = rev + 1 WHERE accid = ?", (accid,))
        rev = int(_rows(cur, "SELECT rev FROM warehouse_account WHERE accid = ?", (accid,))[0][0])
        cur.execute("INSERT INTO warehouse_log (accid, actor_charid, reqid, op, params, result, item_row, inv_slot, itemid, quantity, "
                    "signature, extra, gen, rev) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, '', NULL, 0, ?)",
                    (accid, int(actor or 0), f"appfix-{int(row_id)}"[:32], OP, f"item={int(item)}|qty={int(qty)}|src=xifo-app|repair=extra",
                     f"row={int(row_id)}|rev={rev}", int(row_id), int(item), int(qty), rev))
        mended += 1
    return mended


def repair_world(conn, log=print):
    """repair() in its own transaction, for PLAY (launcher_armory.py fish, before the servers start). Never stops PLAY."""
    cur = conn.cursor()
    try:
        n = repair(cur)
        conn.commit()
        if n:
            log(f"XITrove: {n} stack{'s' if n != 1 else ''} from the XIFO app or ventures mended (they showed as invalid data).")
        return n
    except Exception as e:
        conn.rollback()
        log(f"XITrove: the app's stacks were not mended ({e}) - tried again at the next PLAY.")
        return 0
    finally:
        cur.close()
