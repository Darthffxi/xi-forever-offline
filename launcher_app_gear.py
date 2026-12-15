"""Gear changes from the XIFO app (2026-12-15, Hurami: change the gear of your character and your squad mates from the
app's Me tab).

The map server (modules/custom/lua/app_gear.lua) and this file share two small text files in the server's
modules/custom/lua folder:

  app_gear_sheet.txt    written by the SERVER whenever something changed. What the app shows.
      V|1
      C|<char id>|<name>|<time>|<last wish id done>
      P|<char id>|<who>|<name>|<job id>|<level>              who 0 = the character, else the squad mate's slot
      W|<char id>|<who>|<equip slot>|<item id>               what it wears now
      O|<char id>|<who>|<equip slot>|<id>,<id>,...           what it could wear there, best first
      I|<item id>|<level>|<name>
      D|<wish id>|<char id>|<who>|<equip slot>|<item id>|<1/0>|<what happened>|<time>
      E|<how many lines before this one>
  app_gear_wishes.txt   written by US only:
      <wish id>|<char id>|<who>|<equip slot>|<item id, 0 = take it off>

The game carries a wish out the next time that character is in the game (a few seconds when you are logged in), with
its own checks: for you, the pieces you carry and what your job and level may wear; for a squad mate, the same rules as
!squad equip. Nothing here changes any gear itself. Wish ids are the time in milliseconds and only grow.

relay_once() is called by launcher_ventures.py at each look while the game runs: the sheet goes up to the hub
(dev/armory/app_gear_hub.py) when it changed, the phone's wishes come down into the wishes file, and the hub is told
which ones were taken.
"""
import hashlib
import json
import os
import time

SHEET_NAME = "app_gear_sheet.txt"
WISHES_NAME = "app_gear_wishes.txt"
RESEND_EVERY = 600              # the whole sheet goes up at least this often, changed or not
KEEP_WISH_LINES = 200           # the wishes file is cut back to the waiting ones when it is longer than this
RESULTS_SENT = 20
MAX_SEND = 420 * 1024        # what the hub takes in one go is 512 KB


def folder(server_dir):
    return os.path.join(server_dir, "modules", "custom", "lua")


def sheet_path(server_dir):
    return os.path.join(folder(server_dir), SHEET_NAME)


def wishes_path(server_dir):
    return os.path.join(folder(server_dir), WISHES_NAME)


def pretty(name):
    """bronze_harness -> Bronze Harness (the game's item names)."""
    words = str(name or "").replace("_", " ").split()
    small = {"of", "the", "a", "an", "and", "in", "on", "to", "for"}
    return " ".join(w if (i and w in small) else (w[:1].upper() + w[1:]) for i, w in enumerate(words))


def _int(text, default=None):
    try:
        return int(text)
    except (TypeError, ValueError):
        return default


def parse_sheet(text):
    """The sheet as the server wrote it. complete is False when it was caught half written (no E line, or the count
    is wrong)."""
    out = {"complete": False, "chars": {}, "items": {}, "done": []}
    count = 0
    for raw in text.splitlines():
        line = raw.rstrip("\r")
        if not line:
            continue
        p = line.split("|")
        kind = p[0]
        if kind == "E":
            out["complete"] = _int(p[1] if len(p) > 1 else None) == count
            break
        count += 1
        cid = _int(p[1] if len(p) > 1 else None)
        if kind == "C" and cid is not None and len(p) >= 5:
            out["chars"][cid] = {"id": cid, "name": p[2], "at": _int(p[3], 0), "last": _int(p[4], 0), "who": {}}
        elif kind == "P" and cid in out["chars"] and len(p) >= 6:
            out["chars"][cid]["who"][_int(p[2], 0)] = {"name": p[3], "job": _int(p[4], 0), "level": _int(p[5], 0),
                                                       "worn": {}, "opts": {}}
        elif kind in ("W", "O") and cid in out["chars"] and len(p) >= 5:
            w = out["chars"][cid]["who"].get(_int(p[2], -1))
            slot = _int(p[3])
            if w is not None and slot is not None and 0 <= slot <= 15:
                if kind == "W":
                    w["worn"][slot] = _int(p[4], 0)
                else:
                    w["opts"][slot] = [i for i in (_int(x) for x in p[4].split(",")) if i]
        elif kind == "I" and cid is not None and len(p) >= 4:
            out["items"][cid] = (_int(p[2], 0), "|".join(p[3:]))
        elif kind == "D" and cid is not None and len(p) >= 9:
            out["done"].append({"id": cid, "char": _int(p[2], 0), "who": _int(p[3], 0), "slot": _int(p[4], 0),
                                "item": _int(p[5], 0), "ok": p[6] == "1", "text": "|".join(p[7:-1]), "at": _int(p[-1], 0)})
    return out


def read_sheet(server_dir, tries=3, wait=0.05):
    """-> the sheet, or None when the server has not written one yet (this world never ran app_gear.lua)."""
    for i in range(tries):
        try:
            with open(sheet_path(server_dir), "r", encoding="utf-8", errors="replace") as f:
                sheet = parse_sheet(f.read())
        except OSError:
            return None
        if sheet["complete"] or i == tries - 1:
            return sheet
        time.sleep(wait)
    return None


def payload(sheet):
    """What the hub gets: every character with the gear of it and its mates, the item names, the last results."""
    chars = []
    for cid in sorted(sheet["chars"]):
        c = sheet["chars"][cid]
        who = []
        for w in sorted(c["who"]):
            x = c["who"][w]
            who.append({"who": w, "name": x["name"], "job": x["job"], "level": x["level"],
                        "worn": {str(s): i for s, i in sorted(x["worn"].items()) if i},
                        "opts": {str(s): list(ids) for s, ids in sorted(x["opts"].items()) if ids}})
        chars.append({"id": cid, "name": c["name"], "at": c["at"], "who": who})
    names = {cid: c["name"] for cid, c in sheet["chars"].items()}
    results = [{"id": d["id"], "char": names.get(d["char"], ""), "who": d["who"], "slot": d["slot"], "item": d["item"],
                "ok": d["ok"], "text": d["text"], "at": d["at"]} for d in sheet["done"][-RESULTS_SENT:]]
    out = {"chars": chars, "items": {}, "results": results}
    # (the hub takes at most 512 KB: a world with many characters and full squads gets shorter lists)
    for keep in (None, 15, 8, 4):
        if keep is not None:
            for c in chars:
                for w in c["who"]:
                    w["opts"] = {s: ids[:keep] for s, ids in w["opts"].items()}
        used = {i for c in chars for w in c["who"] for i in list(w["worn"].values()) + [x for ids in w["opts"].values() for x in ids]}
        used.update(r["item"] for r in results if r["item"])
        out["items"] = {str(i): [lv, pretty(n)] for i, (lv, n) in sorted(sheet["items"].items()) if i in used}
        if len(json.dumps(out, separators=(",", ":"))) <= MAX_SEND:
            break
    return out


def read_wishes(server_dir):
    try:
        with open(wishes_path(server_dir), "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        p = line.strip().split("|")
        if len(p) >= 5 and all(_int(x) is not None for x in p[:5]):
            out.append({"id": int(p[0]), "char": int(p[1]), "who": int(p[2]), "slot": int(p[3]), "item": int(p[4])})
    return out


def write_wishes(server_dir, new, sheet, now_ms=None):
    """Adds the wishes [(char id, who, slot, item)] to the wishes file. -> their ids.
    The file is cut back to the wishes the game has not done yet when it grew long."""
    old = read_wishes(server_dir)
    last = {cid: c["last"] for cid, c in (sheet or {}).get("chars", {}).items()}
    newest = max([w["id"] for w in old] + list(last.values()) + [0])
    stamp = int(now_ms if now_ms is not None else time.time() * 1000)
    ids, lines = [], []
    for cid, who, slot, item in new:
        stamp = max(stamp, newest + 1)
        newest = stamp
        ids.append(stamp)
        lines.append(f"{stamp}|{cid}|{who}|{slot}|{item}\n")
    path = wishes_path(server_dir)
    if len(old) + len(lines) > KEEP_WISH_LINES:
        waiting = [w for w in old if w["id"] > last.get(w["char"], 0)]
        text = "".join(f"{w['id']}|{w['char']}|{w['who']}|{w['slot']}|{w['item']}\n" for w in waiting) + "".join(lines)
        with open(path + ".part", "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(path + ".part", path)
    elif lines:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write("".join(lines))             # (one write: the game reads only whole lines)
    return ids


def check_wish(sheet, w):
    """A wish from the hub against the sheet: -> (char id, who, slot, item) or (None, why). The game checks again."""
    try:
        name, who, slot, item = str(w["char"]), int(w["who"]), int(w["slot"]), int(w["item"])
    except (KeyError, TypeError, ValueError):
        return None, "The change could not be read."
    c = next((c for c in sheet["chars"].values() if c["name"].lower() == name.lower()), None)
    if c is None:
        return None, f"{name} has not been in the game since this world got app gear changes."
    x = c["who"].get(who)
    if x is None:
        return None, "That squad mate is not in the game's last list."
    if not 0 <= slot <= 15 or item < 0:
        return None, "That slot does not exist."
    if item and item not in x["opts"].get(slot, []) and x["worn"].get(slot) != item:
        return None, "That piece was not on the list for this slot at the last look: play once and look again."
    return (c["id"], who, slot, item), None


class Relay:
    """Remembers what was sent last, so an unchanged sheet does not go up every 30 seconds."""

    def __init__(self, now=time.time):
        self.now = now
        self.sent_hash, self.sent_at = None, 0

    def once(self, server_dir, call, now_ms=None):
        """One talk with the hub. call(path, body) -> its answer as a dict, or None when it cannot be reached.
        -> (wishes taken, characters sent), or None when the hub did not answer or does not know these pages."""
        sheet = read_sheet(server_dir)
        if sheet is None or not sheet["complete"] or not sheet["chars"]:
            return 0, 0
        body = payload(sheet)
        digest = hashlib.sha1(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
        out = None
        if digest == self.sent_hash and self.now() - self.sent_at < RESEND_EVERY:
            out = call("/armory/api/gear/sheet", {"same": digest})
            if isinstance(out, dict) and out.get("again"):
                out = None                         # (the hub lost what it had: the whole sheet goes up now)
                self.sent_hash = None
        if out is None or self.sent_hash != digest:
            out = call("/armory/api/gear/sheet", dict(body, complete=True, hash=digest))
            if isinstance(out, dict) and out.get("ok") and out.get("hash") == digest:
                self.sent_hash, self.sent_at = digest, self.now()
        if not isinstance(out, dict) or out.get("error") or not out.get("ok"):
            return None
        taken, good, refs = [], [], []
        for w in out.get("wishes") or []:
            wish, why = check_wish(sheet, w)
            if wish is None:
                taken.append({"id": w.get("id"), "ok": False, "why": why})
            else:
                good.append(wish)
                refs.append(w.get("id"))
        if good:
            try:
                write_wishes(server_dir, good, sheet, now_ms)
                taken += [{"id": r, "ok": True} for r in refs]
            except OSError as e:
                taken += [{"id": r, "ok": False, "why": f"The launcher could not write the game's file ({e})."} for r in refs]
        if taken:
            call("/armory/api/gear/taken", {"taken": taken})
        return sum(1 for t in taken if t.get("ok")), len(body["chars"])
