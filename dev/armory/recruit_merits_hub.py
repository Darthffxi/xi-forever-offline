"""Recruits' merits for the XIFO app (2026-12-10).

A recruit is a bot player that belongs to one of a player's characters. In the game and in the launcher its owner
spends its merit points for it; this lets the paired phone do the same. The hub decides nothing about merits: it holds
what the launcher last sent (the recruits' sheets, as launcher_recruit_merits.view() makes them) and the phone's
wishes until the launcher has taken them, and the GAME carries a wish out with its own checks.

  the launcher (its key):   POST /armory/api/recruits/sheet   {"recruits": [...]}      -> {"ok", "wishes": [...]}
                            POST /armory/api/recruits/taken   {"taken": [{"id", "ok", "why"}]}
  the phone (paired):       GET  /armory/api/recruits                                   -> {"recruits", "at", "notes"}
                            POST /armory/api/recruits/wish    {"bot", "merit", "delta"} -> the same, or {"error"}

A wish is only refused here when the game would surely refuse it (no such recruit or merit, past the maximum, below
zero, no merit points at all, more than 15 at once).
"""
import json
import os
import time

MAX_RECRUITS = 60              # per launcher
MAX_MERITS = 120               # per group
MAX_WAITING = 60               # wishes waiting for one launcher
MAX_STEP = 15
KEEP_NOTES = 12
GROUP_KEYS = ("hp", "attributes", "combat", "magic", "others", "job1", "job2")


def _int(v, lo, hi, default=0):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def _text(v, limit):
    return "".join(ch for ch in str(v if v is not None else "") if ch.isprintable())[:limit]


def clean_recruit(r):
    """What the launcher sent for one recruit, cut down to what the app shows. None when it is not a recruit."""
    if not isinstance(r, dict) or _int(r.get("id"), 0, 2 ** 31, 0) <= 0:
        return None
    groups = []
    for g in r.get("groups") if isinstance(r.get("groups"), list) else []:
        if not isinstance(g, dict) or g.get("key") not in GROUP_KEYS:
            continue
        merits = []
        for m in (g.get("merits") if isinstance(g.get("merits"), list) else [])[:MAX_MERITS]:
            if isinstance(m, dict) and _int(m.get("id"), 0, 65535, 0) > 0:
                merits.append({"id": _int(m.get("id"), 1, 65535), "label": _text(m.get("label"), 40),
                               "count": _int(m.get("count"), 0, 255), "max": _int(m.get("max"), 0, 255),
                               "next": _int(m.get("next"), 0, 255), "queued": _int(m.get("queued"), -255, 255)})
        groups.append({"key": g["key"], "name": _text(g.get("name"), 30), "merits": merits})
    return {"id": _int(r.get("id"), 1, 2 ** 31), "owner": _int(r.get("owner"), 0, 2 ** 31), "char": _text(r.get("char"), 20),
            "name": _text(r.get("name"), 20), "job": _text(r.get("job"), 4), "level": _int(r.get("level"), 0, 99),
            "points": _int(r.get("points"), 0, 255), "most": _int(r.get("most"), 0, 255),
            "limit": _int(r.get("limit"), -1, 10000, -1), "mode": _int(r.get("mode"), -1, 1, -1),
            "at": _int(r.get("at"), 0, 2 ** 40), "status": _text(r.get("status"), 160),
            "results": [_text(x, 160) for x in (r.get("results") if isinstance(r.get("results"), list) else [])[:5]],
            "waiting": _int(r.get("waiting"), 0, 999), "groups": groups}


class RecruitMerits:
    def __init__(self, folder, lock, now=time.time):
        self.folder = os.path.join(folder, "recruits")
        os.makedirs(self.folder, exist_ok=True)
        self.lock, self.now = lock, now
        self.state = {}                  # owner -> {"at", "recruits", "wishes", "notes", "seq"}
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
        return self.state.setdefault(owner, {"at": 0, "recruits": [], "wishes": [], "notes": [], "seq": 0})

    # ---------------------------------------------------------------- the launcher
    def sheet(self, owner, body):
        """The launcher's recruits as they stand. Answers with the wishes that wait for it."""
        with self.lock:
            st = self._of(owner)
            if isinstance(body, dict) and body.get("complete", True) and isinstance(body.get("recruits"), list):
                recruits = [c for c in (clean_recruit(r) for r in body["recruits"][:MAX_RECRUITS]) if c]
                st["recruits"], st["at"] = recruits, int(self.now())
                have = {r["id"] for r in recruits}
                # (a wish for a recruit that is gone will never be carried out)
                gone = [w for w in st["wishes"] if w["bot"] not in have]
                if gone:
                    st["wishes"] = [w for w in st["wishes"] if w["bot"] in have]
                    self._note(st, "A change was dropped: that recruit is not this world's any more.")
                self.save()
            return {"ok": True, "wishes": [dict(w) for w in st["wishes"]]}

    def _note(self, st, text):
        st["notes"] = (st["notes"] + [{"text": text, "at": int(self.now())}])[-KEEP_NOTES:]

    def taken(self, owner, body):
        """The launcher has written these wishes into the game's file (or could not: ok False with why)."""
        with self.lock:
            st = self._of(owner)
            done = {}
            for t in (body.get("taken") if isinstance(body, dict) and isinstance(body.get("taken"), list) else []):
                if isinstance(t, dict):
                    done[_int(t.get("id"), 0, 2 ** 40, -1)] = t
            for w in st["wishes"]:
                t = done.get(w["id"])
                if t is not None and not t.get("ok"):
                    self._note(st, "%s: %s" % (w.get("name") or "A change", _text(t.get("why"), 140) or "the launcher could not pass it on."))
            st["wishes"] = [w for w in st["wishes"] if w["id"] not in done]
            self.save()
            return {"ok": True}

    # ---------------------------------------------------------------- the phone
    def _view(self, st):
        recruits = json.loads(json.dumps(st["recruits"]))
        for r in recruits:
            mine = [w for w in st["wishes"] if w["bot"] == r["id"]]
            r["waiting"] += len(mine)
            for g in r["groups"]:
                for m in g["merits"]:
                    m["queued"] += sum(w["delta"] for w in mine if w["merit"] == m["id"])
        return {"recruits": recruits, "at": st["at"], "now": int(self.now()), "notes": [n["text"] for n in st["notes"][-3:]]}

    def phone(self, owner):
        with self.lock:
            return self._view(self._of(owner))

    def wish(self, owner, body):
        with self.lock:
            st = self._of(owner)
            body = body if isinstance(body, dict) else {}
            bot, merit = _int(body.get("bot"), 0, 2 ** 31), _int(body.get("merit"), 0, 65535)
            delta = _int(body.get("delta"), -MAX_STEP - 1, MAX_STEP + 1)
            view = self._view(st)
            r = next((x for x in view["recruits"] if x["id"] == bot), None)
            if r is None:
                return {"error": "That recruit is not in your launcher's last sync."}
            m = next((x for g in r["groups"] for x in g["merits"] if x["id"] == merit), None)
            if m is None:
                return {"error": "%s does not have that merit." % r["name"]}
            if delta == 0 or abs(delta) > MAX_STEP:
                return {"error": "At most %d upgrades in one go." % MAX_STEP}
            after = m["count"] + m["queued"] + delta
            if delta > 0 and after > m["max"]:
                return {"error": "%s is at its maximum (%d)%s." % (m["label"], m["max"], ", counting what is waiting" if m["queued"] else "")}
            if delta > 0 and r["points"] <= 0:
                return {"error": "%s has no merit points." % r["name"]}
            if delta < 0 and after < 0:
                return {"error": "%s has no upgrade left to lower." % m["label"]}
            if len(st["wishes"]) >= MAX_WAITING:
                return {"error": "Too many changes are waiting for your launcher. Start the game on your PC, then try again."}
            st["seq"] = int(st.get("seq", 0)) + 1
            st["wishes"].append({"id": st["seq"], "bot": bot, "owner": r["owner"], "merit": merit, "delta": delta,
                                 "name": "%s's %s" % (r["name"], m["label"]), "at": int(self.now())})
            self.save()
            out = self._view(st)
            out["ok"] = True
            return out
