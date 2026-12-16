"""The Crystal Boy in the XIFO app: cross-save between the PC and the app (2026-12-14, Hurami: "can they play their
Crystal Boy games in the app, with their saves, and the rewards from completion time").

The games' battery saves (the in-game save, not emulator states) and the play time travel through the hub:

  the launcher (its key):  POST /armory/api/cb/pc       {"all": [Name, ...], "chars": {Name: {"boy": bool, "carts": [8110, ...],
                                                         "saves": {TITLE: {"data": b64, "at": unix}},
                                                         "played": {TITLE: seconds}, "finished": [TITLE, ...]}}}
                           GET  /armory/api/cb/pending  -> {"saves": [{"char", "title", "data", "at", "played"}, ...]}
                           POST /armory/api/cb/done     {"done": [{"char", "title", "at"}, ...]}
  the phone (paired):      GET  /armory/api/cb          -> {"chars": {Name: {"boy", "carts", "saves": {TITLE: {"at"}},
                                                         "played": {TITLE: seconds}, "finished": [...]}}, "games": GAMES}
                           GET  /armory/api/cb/save?char=&title=  -> {"data": b64, "at"} (the newest save the hub has)
                           POST /armory/api/cb          {"char", "title", "data": b64 | null, "at": unix, "played": seconds}

Newest wins: a phone save replaces the waiting one only when it is newer, and the phone is shown the newer of the PC's
save and the waiting phone save. Play time from the phone adds up until the launcher takes it in at PLAY (it then adds
it to the PC's own play time, so finishing on the phone pays the reward at the next log in, crystalboy_quests.lua).
"""
import base64
import hashlib
import json
import os
import re
import time

# the games the app may play: item -> (title, file under static/cb/, save size, hours to count as finished)
GAMES = {
    8110: {"title": "FOREVER XI DUEL", "file": "duel.gbc", "name": "Forever XI Duel", "ram": 8192, "hours": 2},
    8111: {"title": "FLAPPY MOOGLE", "file": "flappy.gbc", "name": "Flappy Moogle", "ram": 8192, "hours": 2},
    8112: {"title": "FOREVERFOLKN GB", "file": "folk.gbc", "name": "Forever Folk", "ram": 32768, "hours": 10},
    8113: {"title": "SHANTOTTO POP", "file": "hexpop.gbc", "name": "Hex Pop", "ram": 8192, "hours": 3},   # (2026-12-15) Part V
}
TITLES = {g["title"]: g for g in GAMES.values()}
CRYSTAL_BOY = 8100
MAX_SAVE = 32768
MAX_PLAYED = 7 * 86400          # play time a phone can add in one report, at most
NAME_RE = re.compile(r"^[A-Za-z]{3,15}$")


def _b64(value, size):
    """Base64 text of exactly `size` bytes (the game's save), else None."""
    if not isinstance(value, str) or len(value) > (MAX_SAVE * 4) // 3 + 8:
        return None
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, TypeError):
        return None
    return value if len(raw) == size else None


def _now():
    return int(time.time())


class CrystalBoy:
    def __init__(self, folder, lock):
        self.folder = os.path.join(folder, "crystalboy")
        self.lock = lock
        os.makedirs(self.folder, exist_ok=True)
        self.cache = {}

    def _path(self, owner):
        return os.path.join(self.folder, hashlib.sha256(str(owner).encode()).hexdigest()[:32] + ".json")

    def _get(self, owner):
        if owner not in self.cache:
            try:
                with open(self._path(owner), encoding="utf-8") as handle:
                    data = json.load(handle)
            except (OSError, ValueError):
                data = {}
            data.setdefault("pc", {})
            data.setdefault("phone", {})
            self.cache[owner] = data
        return self.cache[owner]

    def _save(self, owner):
        path = self._path(owner)
        with open(path + ".part", "w", encoding="utf-8") as handle:
            json.dump(self.cache[owner], handle)
        os.replace(path + ".part", path)

    # ------------------------------------------------------------ launcher
    def pc(self, owner, body, names):
        """The launcher's view of its characters' Crystal Boys (only characters this launcher owns are kept)."""
        chars = body.get("chars") if isinstance(body.get("chars"), dict) else {}
        own = {n.lower(): n for n in names}
        with self.lock:
            data = self._get(owner)
            out = {}
            for name, c in list(chars.items())[:40]:
                real = own.get(str(name).lower())
                if not real or not isinstance(c, dict):
                    continue
                saves = {}
                for title, s in (c.get("saves") or {}).items() if isinstance(c.get("saves"), dict) else []:
                    g = TITLES.get(title)
                    if g and isinstance(s, dict):
                        b = _b64(s.get("data"), g["ram"])
                        if b:
                            saves[title] = {"data": b, "at": int(s.get("at") or 0)}
                played = {t: max(0, min(10 ** 8, int(v or 0))) for t, v in (c.get("played") or {}).items()
                          if t in TITLES and isinstance(v, (int, float))} if isinstance(c.get("played"), dict) else {}
                out[real] = {"boy": bool(c.get("boy")),
                             "carts": sorted({int(i) for i in (c.get("carts") or []) if isinstance(i, int) and i in GAMES}),
                             "saves": saves, "played": played,
                             "finished": sorted({t for t in (c.get("finished") or []) if t in TITLES}),
                             "synced": _now()}
            # (sent in parts: "all" names every character the launcher has, so the ones gone from its world go)
            keep = {own.get(str(n).lower()) for n in (body.get("all") or [])} if isinstance(body.get("all"), list) else None
            if keep is not None:
                data["pc"] = {k: v for k, v in data["pc"].items() if k in keep}
            data["pc"].update(out)
            self._save(owner)
            return {"ok": True, "chars": sorted(out)}

    def pending(self, owner):
        with self.lock:
            data = self._get(owner)
            out = []
            for char, games in data["phone"].items():
                for title, s in games.items():
                    out.append({"char": char, "title": title, "data": s.get("data"), "at": s.get("at", 0),
                                "played": s.get("played", 0)})
            return {"saves": out}

    def done(self, owner, body):
        """What the launcher took in: removed unless a newer save (or more play) came meanwhile."""
        with self.lock:
            data = self._get(owner)
            for d in (body.get("done") or [])[:200]:
                if not isinstance(d, dict):
                    continue
                games = data["phone"].get(str(d.get("char", "")))
                s = games and games.get(str(d.get("title", "")))
                if not s:
                    continue
                if int(s.get("at") or 0) <= int(d.get("at") or 0):
                    s["data"] = None                   # (that save went to the PC; a newer one stays)
                s["played"] = max(0, int(s.get("played") or 0) - int(d.get("played") or 0))
                if not s.get("data") and not s["played"]:
                    del games[str(d.get("title", ""))]
                if not games:
                    data["phone"].pop(str(d.get("char", "")), None)
            self._save(owner)
            return {"ok": True}

    # ------------------------------------------------------------ phone
    def phone(self, owner, names):
        with self.lock:
            data = self._get(owner)
            chars = {}
            for name in names:
                c = data["pc"].get(name)
                if not c:
                    continue
                waiting = data["phone"].get(name, {})
                saves, played = {}, dict(c.get("played") or {})
                for title in TITLES:
                    pc_s, ph_s = (c.get("saves") or {}).get(title), waiting.get(title)
                    best = max([s for s in (pc_s, ph_s) if s and s.get("data")], key=lambda s: s.get("at", 0), default=None)
                    if best:
                        saves[title] = {"at": best.get("at", 0)}
                    if ph_s and ph_s.get("played"):
                        played[title] = played.get(title, 0) + int(ph_s["played"])
                finished = set(c.get("finished") or [])
                for title, secs in played.items():
                    if secs >= TITLES[title]["hours"] * 3600:
                        finished.add(title)
                chars[name] = {"boy": c.get("boy", False), "carts": c.get("carts", []), "saves": saves, "played": played,
                               "finished": sorted(finished), "synced": c.get("synced", 0)}
            return {"chars": chars, "games": {str(k): v for k, v in GAMES.items()}}

    def get_save(self, owner, char, title):
        with self.lock:
            data = self._get(owner)
            pc_s = ((data["pc"].get(char) or {}).get("saves") or {}).get(title)
            ph_s = (data["phone"].get(char) or {}).get(title)
            best = max([s for s in (pc_s, ph_s) if s and s.get("data")], key=lambda s: s.get("at", 0), default=None)
            return {"data": best["data"], "at": best["at"]} if best else {"data": None, "at": 0}

    def phone_save(self, owner, char, body):
        title = str(body.get("title", ""))
        g = TITLES.get(title)
        if not g:
            return {"error": "not a Crystal Boy game the app plays"}
        with self.lock:
            data = self._get(owner)
            pc = data["pc"].get(char)
            if not pc or g and not any(GAMES[i]["title"] == title for i in pc.get("carts", [])):
                return {"error": "This character doesn't own that Recollection (press PLAY on your PC once to update)."}
            s = data["phone"].setdefault(char, {}).setdefault(title, {"data": None, "at": 0, "played": 0})
            at = min(int(body.get("at") or 0), _now() + 60)
            raw = body.get("data")
            if raw is not None:
                b = _b64(raw, g["ram"])
                if not b:
                    return {"error": "That save is not the right size for this game."}
                if at > int(s.get("at") or 0):
                    s["data"], s["at"] = b, at
            add = int(body.get("played") or 0)
            if 0 < add <= MAX_PLAYED:
                s["played"] = int(s.get("played") or 0) + add
            self._save(owner)
            return {"ok": True, "at": s.get("at", 0)}
