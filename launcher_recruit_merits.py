"""Recruits' merits for the launcher and the XIFO app (2026-12-10).

A recruit is a bot player that belongs to one of your characters (the game's Squads menu, Bots tab). It earns limit
points and merit points like a player, and its owner spends them for it. In the game that is the Squads menu's Merits
button; here it works while the game is closed too.

The map server (modules/custom/lua/squad_recruit_merits.lua) and this file share two small text files in the server's
modules/custom/lua folder:

  squad_recruit_merits_sheet.txt     written by the SERVER whenever something changed. What we show.
      R|<bot id>|<owner id>|<name>|<JOB>|<level>|<merit points>|<the most>|<limit points or -1>|<mode 0/1/-1>|<last wish>|<time>
      M|<bot id>|<merit id>|<group number>|<NAME>|<upgrades>|<maximum>|<cost of the next>
      D|<wish id>|<bot id>|<merit id>|<result>|<upgrades after>|<time>
      E|<how many lines before this one>
  squad_recruit_merits_wishes.txt    written by US only: lines are added, never changed.
      <wish id>|<bot id>|<owner id>|<merit id>|<+n or -n>

A wish is carried out by the server the next time the recruit is in the world (a few seconds when it is with you
now), with the game's own checks: merit points, the merit's maximum, its group's limit. Nothing here changes a merit
itself, so the rules cannot be got around from here. Wish ids are the time in milliseconds and only grow.

No Tk in this file (launcher_recruit_merits_gui.py is the window). For the paired XIFO app, relay_once() sends the
recruits' sheets to the hub and writes the phone's wishes into the wishes file (launcher_ventures.py calls it at each
look while the game runs).
"""
import os
import time

SHEET_NAME = "squad_recruit_merits_sheet.txt"
WISHES_NAME = "squad_recruit_merits_wishes.txt"
MAX_STEP = 15                    # upgrades one wish may ask for (the server's limit too)

GROUPS = [("hp", "HP and MP"), ("attributes", "Attributes"), ("combat", "Combat skills"), ("magic", "Magic skills"),
          ("others", "Others"), ("job1", "Job, group 1"), ("job2", "Job, group 2")]
GROUP_NAMES = dict(GROUPS)
JOBS = ["WAR", "MNK", "WHM", "BLM", "RDM", "THF", "PLD", "DRK", "BST", "BRD", "RNG", "SAM", "NIN", "DRG", "SMN", "BLU", "COR",
        "PUP", "DNC", "SCH", "GEO", "RUN"]
RESULTS = {
    "ok": "done",
    "part": "done in part: its merit points ran out, or the merit or its group is full",
    "refused": "not done: not enough merit points, the merit is at its maximum, or its group is full",
    "floor": "not done: it had no upgrade left to lower",
    "nomerit": "not done: this world has no such merit",
    "notyours": "not done: the recruit belongs to another character",
    "nobuild": "not done: this map server cannot raise merits (it needs an update)",
}


def folder(server_dir):
    return os.path.join(server_dir or "", "modules", "custom", "lua")


def sheet_path(server_dir):
    return os.path.join(folder(server_dir), SHEET_NAME)


def wishes_path(server_dir):
    return os.path.join(folder(server_dir), WISHES_NAME)


def group_of(cat, job):
    """The group a merit belongs to for a recruit on this job ("hp" ... "job2"), or None: another job's merit.
    cat: the merit's group number (its id // 64). job: "WAR" ... or 1-22. The same table as the server's groupOf."""
    if 1 <= cat <= 5:
        return GROUPS[cat - 1][0]
    if isinstance(job, str):
        job = JOBS.index(job) + 1 if job in JOBS else 0
    if job >= 1:
        if cat == (5 + job if job <= 20 else 6 + job):
            return "job1"
        if cat == (31 + job if job <= 20 else 32 + job):
            return "job2"
    return None


def pretty(name):
    """MAX_HP -> Max hp"""
    text = str(name).lower().replace("_", " ")
    return text[:1].upper() + text[1:]


def _int(text, default=None):
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return default


def parse_sheet(text):
    """-> {"recruits": {bot id: recruit}, "done": [result, newest last], "complete": bool}
    recruit: id, owner, name, job, level, points, most, limit, mode, last, at, merits: [merit]
    merit: id, cat, name, count, max, next, group (for the recruit's job; None = another job's)
    complete is False when the file was caught half written (no end line, or the count is off): read it again."""
    recruits, done, lines, end = {}, [], 0, None
    for raw in (text or "").splitlines():
        p = raw.strip().split("|")
        if p[0] == "E" and len(p) >= 2:
            end = _int(p[1])
            continue
        if not raw.strip():
            continue
        lines += 1
        if p[0] == "R" and len(p) >= 12 and _int(p[1]) is not None:
            bot = _int(p[1])
            recruits[bot] = {"id": bot, "owner": _int(p[2], 0), "name": p[3], "job": p[4], "level": _int(p[5], 0),
                             "points": _int(p[6], 0), "most": _int(p[7], 0), "limit": _int(p[8], -1), "mode": _int(p[9], -1),
                             "last": _int(p[10], 0), "at": _int(p[11], 0), "merits": []}
        elif p[0] == "M" and len(p) >= 8 and _int(p[1]) in recruits:
            r = recruits[_int(p[1])]
            cat = _int(p[3], 0)
            r["merits"].append({"id": _int(p[2], 0), "cat": cat, "name": p[4], "count": _int(p[5], 0), "max": _int(p[6], 0),
                                "next": _int(p[7], 0), "group": group_of(cat, r["job"])})
        elif p[0] == "D" and len(p) >= 7:
            done.append({"wish": _int(p[1], 0), "bot": _int(p[2], 0), "merit": _int(p[3], 0), "result": p[4],
                         "count": _int(p[5], 0), "at": _int(p[6], 0)})
    return {"recruits": recruits, "done": done, "complete": end is not None and end == lines}


def read_sheet(server_dir, tries=3, wait=0.05):
    """The server's sheet. A file caught half written is read again; after `tries` it is given back as it is
    (complete False). No file: no recruits."""
    path = sheet_path(server_dir)
    sheet = {"recruits": {}, "done": [], "complete": True}
    for attempt in range(max(1, tries)):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                sheet = parse_sheet(f.read())
        except OSError:
            return {"recruits": {}, "done": [], "complete": True}
        if sheet["complete"]:
            break
        if attempt + 1 < tries:
            time.sleep(wait)
    return sheet


def recruits_of(sheet, owner_id):
    """This character's recruits, by name."""
    return sorted((r for r in sheet["recruits"].values() if r["owner"] == owner_id), key=lambda r: r["name"].lower())


def read_wishes(server_dir):
    """Every wish in the file, oldest first: {"id", "bot", "owner", "merit", "delta"}. Broken lines are skipped."""
    out = []
    try:
        with open(wishes_path(server_dir), "r", encoding="utf-8", errors="replace") as f:
            for raw in f.read().splitlines():
                p = raw.strip().split("|")
                if len(p) < 5:
                    continue
                try:
                    w = {"id": int(p[0]), "bot": int(p[1]), "owner": int(p[2]), "merit": int(p[3]), "delta": int(p[4])}
                except ValueError:
                    continue
                if w["delta"] != 0:
                    out.append(w)
    except OSError:
        return []
    return sorted(out, key=lambda w: w["id"])


def pending(recruit, wishes):
    """The wishes for this recruit the server has not carried out yet."""
    return [w for w in wishes if w["bot"] == recruit["id"] and w["id"] > recruit["last"]]


def queued(recruit, wishes, merit_id):
    """Upgrades waiting for this merit: +2, -1, 0."""
    return sum(w["delta"] for w in pending(recruit, wishes) if w["merit"] == merit_id)


def merit_of(recruit, merit_id):
    for it in recruit["merits"]:
        if it["id"] == merit_id:
            return it
    return None


def can_wish(recruit, wishes, merit_id, delta):
    """(True, "") when this wish makes sense to send, else (False, why). The server still decides: this only stops
    what it would surely refuse (past the maximum, below zero, no merit points at all)."""
    it = merit_of(recruit, merit_id)
    if it is None:
        return False, "It does not have that merit."
    if delta == 0 or abs(delta) > MAX_STEP:
        return False, "At most %d upgrades in one go." % MAX_STEP
    after = it["count"] + queued(recruit, wishes, merit_id) + delta
    if delta > 0:
        if after > it["max"]:
            waiting = queued(recruit, wishes, merit_id)
            return False, "%s is at its maximum (%d)%s." % (pretty(it["name"]), it["max"], ", counting what is waiting" if waiting else "")
        if recruit["points"] <= 0:
            return False, "%s has no merit points." % recruit["name"]
    elif after < 0:
        return False, "%s has no upgrade left to lower." % pretty(it["name"])
    return True, ""


def add_wish(server_dir, recruit, merit_id, delta, now_ms=None):
    """Adds one wish to the file and returns its id. Raises ValueError when it makes no sense (can_wish), OSError
    when the file cannot be written."""
    wishes = read_wishes(server_dir)
    ok, why = can_wish(recruit, wishes, merit_id, delta)
    if not ok:
        raise ValueError(why)
    newest = max([w["id"] for w in wishes] + [recruit["last"]])
    wish_id = max(int(now_ms if now_ms is not None else time.time() * 1000), newest + 1)
    os.makedirs(folder(server_dir), exist_ok=True)
    with open(wishes_path(server_dir), "a", encoding="utf-8", newline="\n") as f:
        f.write("%d|%d|%d|%d|%+d\n" % (wish_id, recruit["id"], recruit["owner"], merit_id, delta))
    return wish_id


def status_line(recruit):
    """Merit points: 7 of 30 · limit points 4,200 / 10,000 · earning limit points"""
    parts = ["Merit points: %d of %d" % (recruit["points"], recruit["most"])]
    if recruit["limit"] >= 0:
        parts.append("limit points {:,} / 10,000".format(recruit["limit"]))
    if recruit["level"] < 75:
        parts.append("it earns limit points from level 75 (it is %d)" % recruit["level"])
    elif recruit["mode"] == 1:
        parts.append("earning limit points")
    elif recruit["mode"] == 0:
        parts.append("earning exp (limit points once its exp is full)")
    return " · ".join(parts)


def results_for(sheet, recruit, limit=5):
    """The last results for this recruit as lines of text, newest first."""
    out = []
    for d in reversed(sheet["done"]):
        if d["bot"] != recruit["id"]:
            continue
        it = merit_of(recruit, d["merit"])
        name = pretty(it["name"]) if it else "merit %d" % d["merit"]
        text = RESULTS.get(d["result"], d["result"])
        out.append("%s: %s%s" % (name, text, " (now %d)" % d["count"] if d["result"] in ("ok", "part") else ""))
        if len(out) >= limit:
            break
    return out


def view(server_dir, owner_id=None):
    """Everything a screen needs in one plain structure (also what the app is sent):
    {"complete", "recruits": [{id, owner, name, job, level, points, most, limit, mode, at, status, results,
      "groups": [{"key", "name", "merits": [{id, name, label, count, max, next, queued}]}]}]}
    owner_id None: every character's recruits."""
    sheet = read_sheet(server_dir)
    wishes = read_wishes(server_dir)
    out = []
    for r in sorted(sheet["recruits"].values(), key=lambda r: (r["owner"], r["name"].lower())):
        if owner_id is not None and r["owner"] != owner_id:
            continue
        groups = []
        for key, name in GROUPS:
            merits = [{"id": it["id"], "name": it["name"], "label": pretty(it["name"]), "count": it["count"], "max": it["max"],
                       "next": it["next"], "queued": queued(r, wishes, it["id"])}
                      for it in r["merits"] if it["group"] == key]
            groups.append({"key": key, "name": name, "merits": merits})
        out.append({"id": r["id"], "owner": r["owner"], "name": r["name"], "job": r["job"], "level": r["level"],
                    "points": r["points"], "most": r["most"], "limit": r["limit"], "mode": r["mode"], "at": r["at"],
                    "status": status_line(r), "results": results_for(sheet, r), "groups": groups,
                    "waiting": len(pending(r, wishes))})
    return {"complete": sheet["complete"], "recruits": out}


def wish(server_dir, bot_id, owner_id, merit_id, delta, now_ms=None):
    """One wish by ids (the app's way in). -> (wish id, "") or (None, why)."""
    sheet = read_sheet(server_dir)
    r = sheet["recruits"].get(bot_id)
    if r is None or r["owner"] != owner_id:
        return None, "That recruit is not this character's."
    try:
        return add_wish(server_dir, r, merit_id, delta, now_ms), ""
    except ValueError as why:
        return None, str(why)
    except OSError as problem:
        return None, "The wish could not be written (%s)." % problem


# ---------------------------------------------------------------- the paired app, through the hub
def relay_once(server_dir, call, names=None, send_empty=False, now_ms=None):
    """One talk with the hub (dev/armory/recruit_merits_hub.py): what the game wrote down for every recruit goes up,
    the phone's wishes come down and are written into the wishes file, and the hub is told which ones were taken.

    call(path, body) -> the hub's answer as a dict, or None when it cannot be reached.
    names: a function that gives {character id: name} (asked only when there are recruits), or such a dict.
    send_empty: also talk to the hub when this world has no recruits (it had some at the last talk).
    -> (how many wishes were taken, how many recruits were sent), or None when the hub did not answer or does not
       know these pages (an older hub)."""
    v = view(server_dir)
    if not v["complete"]:
        return 0, 0                    # (the sheet was caught half written: the next look sends it)
    recruits = v["recruits"]
    if not recruits and not send_empty:
        return 0, 0
    if recruits:
        table = names() if callable(names) else (names or {})
        for r in recruits:
            r["char"] = str(table.get(r["owner"], ""))
            for g in r["groups"]:
                for m in g["merits"]:
                    m.pop("name", None)    # (the app shows the label)
    out = call("/armory/api/recruits/sheet", {"complete": True, "recruits": recruits})
    if not isinstance(out, dict) or out.get("error") or not out.get("ok"):
        return None
    taken = []
    for w in out.get("wishes") or []:
        try:
            wish_id, why = wish(server_dir, int(w["bot"]), int(w["owner"]), int(w["merit"]), int(w["delta"]), now_ms)
        except (KeyError, TypeError, ValueError):
            wish_id, why = None, "The change could not be read."
        taken.append({"id": w.get("id"), "ok": wish_id is not None, "why": why})
    if taken:
        call("/armory/api/recruits/taken", {"taken": taken})
    return len(taken), len(recruits)
