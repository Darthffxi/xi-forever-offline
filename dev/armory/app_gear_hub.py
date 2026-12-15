"""Gear changes from the XIFO app (2026-12-15): the hub's part.

The hub decides nothing about gear. It holds what the launcher last sent (what each character and its squad mates wear
and could wear, as the GAME wrote it: modules/custom/lua/app_gear.lua, launcher_app_gear.py) and the phone's wishes
until the launcher has taken them. The game carries a wish out with its own checks.

  the launcher (its key):   POST /armory/api/gear/sheet   {"complete", "hash", "chars", "items", "results"} or {"same": hash}
                                                          -> {"ok", "hash", "wishes": [...]} ({"ok": False, "again": True}
                                                             when it does not have that hash: send it all)
                            POST /armory/api/gear/taken   {"taken": [{"id", "ok", "why"}]}
  the phone (paired):       GET  /armory/api/gear?char=<name>               -> {"char", "items", "waiting", "results", "notes"}
                            POST /armory/api/gear/wish    {"char", "who", "slot", "item"} -> the same, or {"error"}

A wish is refused here only when it cannot be right: a character, mate, slot or piece that was not on the last list.
A newer wish for the same slot of the same character or mate takes the place of one still waiting.
"""
import json
import os
import time

MAX_CHARS = 40
MAX_WHO = 30                # the character and its squad mates
MAX_OPTIONS = 60            # per slot
MAX_ITEMS = 8000
MAX_WAITING = 40            # wishes waiting for one launcher
KEEP_RESULTS = 30
KEEP_NOTES = 12


def _int(v, lo, hi, default=0):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def _text(v, limit):
    return "".join(ch for ch in str(v if v is not None else "") if ch.isprintable())[:limit]


def _slots(d, many):
    out = {}
    for k, v in (d.items() if isinstance(d, dict) else []):
        s = _int(k, -1, 15, -1)
        if s < 0:
            continue
        if many:
            ids = [_int(x, 1, 65535) for x in (v if isinstance(v, list) else [])[:MAX_OPTIONS] if _int(x, 0, 65535) > 0]
            if ids:
                out[str(s)] = ids
        elif _int(v, 0, 65535) > 0:
            out[str(s)] = _int(v, 1, 65535)
    return out


def clean_char(c):
    if not isinstance(c, dict) or not _text(c.get("name"), 20):
        return None
    who = []
    for w in (c.get("who") if isinstance(c.get("who"), list) else [])[:MAX_WHO]:
        if isinstance(w, dict):
            who.append({"who": _int(w.get("who"), 0, 255), "name": _text(w.get("name"), 24), "job": _int(w.get("job"), 0, 22),
                        "level": _int(w.get("level"), 0, 99), "worn": _slots(w.get("worn"), False),
                        "opts": _slots(w.get("opts"), True)})
    return {"name": _text(c.get("name"), 20), "at": _int(c.get("at"), 0, 2 ** 40), "who": who}


class AppGear:
    def __init__(self, folder, lock, now=time.time):
        self.folder = os.path.join(folder, "gear")
        os.makedirs(self.folder, exist_ok=True)
        self.lock, self.now = lock, now
        self.state = {}                  # owner -> {"at", "hash", "chars", "items", "results", "wishes", "notes", "seq"}
        path = os.path.join(self.folder, "state.json")
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    self.state = json.load(f)
            except (OSError, ValueError):
                self.state = {}

    def save(self):
        path = os.path.join(self.folder, "state.json")
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(self.state, f, separators=(",", ":"))
        os.replace(path + ".part", path)

    def _of(self, owner):
        return self.state.setdefault(owner, {"at": 0, "hash": "", "chars": {}, "items": {}, "results": [], "wishes": [],
                                             "notes": [], "seq": 0})

    def _note(self, st, char, text):
        st["notes"] = (st["notes"] + [{"char": char, "text": text, "at": int(self.now())}])[-KEEP_NOTES:]

    # ---------------------------------------------------------------- the launcher
    def sheet(self, owner, body):
        with self.lock:
            st = self._of(owner)
            body = body if isinstance(body, dict) else {}
            if body.get("same") is not None:
                if not st["hash"] or str(body.get("same")) != st["hash"]:
                    return {"ok": False, "again": True}
                return {"ok": True, "hash": st["hash"], "wishes": [dict(w) for w in st["wishes"]]}
            if not body.get("complete") or not isinstance(body.get("chars"), list):
                return {"error": "an incomplete gear sheet"}
            chars = {}
            for c in body["chars"][:MAX_CHARS]:
                cc = clean_char(c)
                if cc:
                    chars[cc["name"].lower()] = cc
            items = {}
            for k, v in list((body.get("items") if isinstance(body.get("items"), dict) else {}).items())[:MAX_ITEMS]:
                i = _int(k, 0, 65535)
                if i > 0 and isinstance(v, list) and len(v) >= 2:
                    items[str(i)] = [_int(v[0], 0, 99), _text(v[1], 40)]
            results = []
            for r in (body.get("results") if isinstance(body.get("results"), list) else [])[-KEEP_RESULTS:]:
                if isinstance(r, dict):
                    results.append({"id": _int(r.get("id"), 0, 2 ** 53), "char": _text(r.get("char"), 20),
                                    "who": _int(r.get("who"), 0, 255), "slot": _int(r.get("slot"), 0, 15),
                                    "item": _int(r.get("item"), 0, 65535), "ok": bool(r.get("ok")),
                                    "text": _text(r.get("text"), 300), "at": _int(r.get("at"), 0, 2 ** 40)})
            st["chars"], st["items"], st["results"] = chars, items, results
            st["hash"], st["at"] = _text(body.get("hash"), 64), int(self.now())
            gone = [w for w in st["wishes"] if w["char"].lower() not in chars]
            if gone:
                st["wishes"] = [w for w in st["wishes"] if w["char"].lower() in chars]
                for w in gone:
                    self._note(st, w["char"], "A change was dropped: that character is not in this world's list any more.")
            self.save()
            return {"ok": True, "hash": st["hash"], "wishes": [dict(w) for w in st["wishes"]]}

    def taken(self, owner, body):
        """The launcher has written these wishes into the game's file (or could not: ok False with why)."""
        with self.lock:
            st = self._of(owner)
            done = {}
            for t in (body.get("taken") if isinstance(body, dict) and isinstance(body.get("taken"), list) else []):
                if isinstance(t, dict):
                    done[_int(t.get("id"), 0, 2 ** 53, -1)] = t
            for w in st["wishes"]:
                t = done.get(w["id"])
                if t is not None and not t.get("ok"):
                    self._note(st, w["char"], _text(t.get("why"), 200) or "The launcher could not pass a change on.")
            st["wishes"] = [w for w in st["wishes"] if w["id"] not in done]
            self.save()
            return {"ok": True}

    # ---------------------------------------------------------------- the phone
    def _view(self, st, char):
        c = st["chars"].get(char.lower())
        if c is None:
            return {"char": None, "items": {}, "waiting": [], "results": [], "notes": [], "at": st["at"], "now": int(self.now())}
        used = set()
        for w in c["who"]:
            used.update(str(i) for i in w["worn"].values())
            for ids in w["opts"].values():
                used.update(str(i) for i in ids)
        waiting = [dict(w) for w in st["wishes"] if w["char"].lower() == char.lower()]
        results = [r for r in st["results"] if r["char"].lower() == char.lower()][-8:]
        used.update(str(w["item"]) for w in waiting + results if w["item"])
        items = {k: v for k, v in st["items"].items() if k in used}
        notes = [n["text"] for n in st["notes"] if n.get("char", "").lower() == char.lower()][-3:]
        return {"char": json.loads(json.dumps(c)), "items": items, "waiting": waiting, "results": results, "notes": notes,
                "at": st["at"], "now": int(self.now())}

    def phone(self, owner, char):
        with self.lock:
            return self._view(self._of(owner), char)

    def wish(self, owner, char, body):
        with self.lock:
            st = self._of(owner)
            body = body if isinstance(body, dict) else {}
            c = st["chars"].get(char.lower())
            if c is None:
                return {"error": f"{char} is not in your launcher's last gear list. Play {char} once with the new update, "
                                 "with the launcher open."}
            who, slot, item = _int(body.get("who"), -1, 255, -1), _int(body.get("slot"), -1, 15, -1), _int(body.get("item"), -1, 65535, -1)
            w = next((x for x in c["who"] if x["who"] == who), None)
            if w is None:
                return {"error": "That squad mate is not in the last list."}
            if slot < 0 or item < 0:
                return {"error": "That slot does not exist."}
            worn = w["worn"].get(str(slot), 0)
            if item and item not in w["opts"].get(str(slot), []) and item != worn:
                return {"error": "That piece is not on the list for this slot."}
            if item == 0 and not worn and not any(x["who"] == who and x["slot"] == slot for x in st["wishes"] if x["char"].lower() == char.lower()):
                return {"error": "Nothing is worn there."}
            st["wishes"] = [x for x in st["wishes"] if not (x["char"].lower() == char.lower() and x["who"] == who and x["slot"] == slot)]
            if item == worn and item:
                self.save()
                return self._view(st, char)      # (back to what it wears: the waiting change is simply dropped)
            if len(st["wishes"]) >= MAX_WAITING:
                return {"error": "Too many changes are waiting for the game. Start the game with the launcher open, then try again."}
            st["seq"] += 1
            st["wishes"].append({"id": int(self.now() * 1000) * 100 + st["seq"] % 100, "char": c["name"], "who": who,
                                 "slot": slot, "item": item, "at": int(self.now())})
            self.save()
            out = self._view(st, char)
            out["ok"] = True
            return out
