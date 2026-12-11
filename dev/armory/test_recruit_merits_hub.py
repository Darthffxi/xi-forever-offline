"""python3 test_recruit_merits_hub.py : the hub's recruits' merits store (recruit_merits_hub.py)."""
import copy, os, sys, tempfile, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recruit_merits_hub as H

passed = failed = 0
def check(name, cond, detail=None):
    global passed, failed
    if cond: passed += 1
    else:
        failed += 1
        print("FAIL ", name, "" if detail is None else "  -- %r" % (detail,))

def merit(i, label, count, mx, nxt, queued=0):
    return {"id": i, "name": label.upper().replace(" ", "_"), "label": label, "count": count, "max": mx, "next": nxt, "queued": queued}
def recruit(i=16000001, name="Humef", points=7, owner=5, char="Hurami"):
    return {"id": i, "owner": owner, "char": char, "name": name, "job": "WAR", "level": 75, "points": points, "most": 30, "limit": 4200,
            "mode": 1, "at": 1765000000, "status": "Merit points: %d of 30" % points, "results": ["Max hp: done (now 2)"], "waiting": 0,
            "groups": [{"key": "hp", "name": "HP and MP", "merits": [merit(64, "Max hp", 2, 8, 3), merit(66, "Max mp", 8, 8, 9)]},
                       {"key": "attributes", "name": "Attributes", "merits": [merit(128, "Str", 0, 5, 1, queued=1)]},
                       {"key": "bogus", "name": "x", "merits": [merit(1, "x", 0, 1, 1)]}]}

clock = [1000]
folder = tempfile.mkdtemp()
hub = H.RecruitMerits(folder, threading.RLock(), now=lambda: clock[0])
check("phone: nothing before the launcher has sent anything", hub.phone("A") == {"recruits": [], "at": 0, "now": 1000, "notes": []})
out = hub.sheet("A", {"complete": True, "recruits": [recruit(), recruit(16000002, "Mira", points=0), "junk", {"id": 0}]})
check("sheet: stored, no wishes yet", out == {"ok": True, "wishes": []})
v = hub.phone("A")
check("phone: the launcher's recruits", [r["name"] for r in v["recruits"]] == ["Humef", "Mira"] and v["at"] == 1000)
h = v["recruits"][0]
check("phone: a recruit as sent", (h["char"], h["job"], h["level"], h["points"], h["most"], h["limit"], h["mode"]) == ("Hurami", "WAR", 75, 7, 30, 4200, 1))
check("phone: only the known groups", [g["key"] for g in h["groups"]] == ["hp", "attributes"])
check("phone: a merit", h["groups"][0]["merits"][0] == {"id": 64, "label": "Max hp", "count": 2, "max": 8, "next": 3, "queued": 0})
check("phone: another launcher sees nothing of it", hub.phone("B")["recruits"] == [])
zero = recruit(); zero["groups"][0]["merits"].append(merit(0, "No id", 0, 1, 1))
check("clean: a merit without an id is left out", [m["id"] for m in H.clean_recruit(zero)["groups"][0]["merits"]] == [64, 66])

clock[0] = 1010
w = hub.wish("A", {"bot": 16000001, "merit": 64, "delta": 1})
check("wish: taken, and the answer is the new view", w.get("ok") is True and w["recruits"][0]["groups"][0]["merits"][0]["queued"] == 1 and w["recruits"][0]["waiting"] == 1, w)
check("wish: past the maximum", "maximum (8)" in hub.wish("A", {"bot": 16000001, "merit": 66, "delta": 1}).get("error", ""))
check("wish: what waits counts (the launcher's and the hub's)", hub.wish("A", {"bot": 16000001, "merit": 128, "delta": 4}).get("ok") is True and
      "counting what is waiting" in hub.wish("A", {"bot": 16000001, "merit": 128, "delta": 1}).get("error", ""))
check("wish: below zero", "no upgrade left" in hub.wish("A", {"bot": 16000001, "merit": 64, "delta": -4}).get("error", ""))
check("wish: lowering what is there", hub.wish("A", {"bot": 16000001, "merit": 64, "delta": -3}).get("ok") is True)
check("wish: no merit points", "no merit points" in hub.wish("A", {"bot": 16000002, "merit": 64, "delta": 1}).get("error", ""))
check("wish: no such recruit", "not in your launcher" in hub.wish("A", {"bot": 99, "merit": 64, "delta": 1}).get("error", ""))
check("wish: another launcher's recruit", "not in your launcher" in hub.wish("B", {"bot": 16000001, "merit": 64, "delta": 1}).get("error", ""))
check("wish: no such merit", "does not have that merit" in hub.wish("A", {"bot": 16000001, "merit": 9999, "delta": 1}).get("error", ""))
check("wish: a merit of a group that is not shown", "does not have that merit" in hub.wish("A", {"bot": 16000001, "merit": 1, "delta": 1}).get("error", ""))
check("wish: zero, too many, junk", all("At most 15" in hub.wish("A", {"bot": 16000001, "merit": 64, "delta": d}).get("error", "") for d in (0, 16, -16, "x", None)))
check("wish: a body that is no body", "error" in hub.wish("A", None))

out = hub.sheet("A", {"complete": True, "recruits": [recruit(), recruit(16000002, "Mira", points=0)]})
ids = [x["id"] for x in out["wishes"]]
check("sheet: the launcher gets the waiting wishes with the owner's character id", len(out["wishes"]) == 3 and
      out["wishes"][0] == {"id": ids[0], "bot": 16000001, "owner": 5, "merit": 64, "delta": 1, "name": "Humef's Max hp", "at": 1010}, out["wishes"])
check("sheet: asked again, the same wishes (nothing is lost before it is taken)", [x["id"] for x in hub.sheet("A", {"recruits": [recruit(), recruit(16000002, "Mira", points=0)]})["wishes"]] == ids)
hub.taken("A", {"taken": [{"id": ids[0], "ok": True, "why": ""}, {"id": ids[1], "ok": False, "why": "Str is at its maximum (5)."}]})
v = hub.phone("A")
check("taken: those wishes no longer wait", [x["id"] for x in hub.sheet("A", {"recruits": [recruit()]})["wishes"]] == ids[2:])
check("taken: one the launcher refused is told to the phone", v["notes"] == ["Humef's Str: Str is at its maximum (5)."], v["notes"])
check("taken: junk is no problem", hub.taken("A", None) == {"ok": True} and hub.taken("A", {"taken": ["x", {"id": "y"}]}) == {"ok": True})

# a half written sheet from the launcher changes nothing
before = hub.phone("A")["recruits"]
hub.sheet("A", {"complete": False, "recruits": []})
check("sheet: one the launcher caught half written is not stored", hub.phone("A")["recruits"] == before)
# a recruit that is gone: its wishes go with it
hub.wish("A", {"bot": 16000001, "merit": 64, "delta": 1})
out = hub.sheet("A", {"complete": True, "recruits": [recruit(16000002, "Mira", points=0)]})
check("sheet: wishes of a recruit that is gone are dropped", out["wishes"] == [] and "not this world's any more" in hub.phone("A")["notes"][-1])

# it survives a restart
hub.sheet("A", {"complete": True, "recruits": [recruit()]})
hub.wish("A", {"bot": 16000001, "merit": 64, "delta": 2})
again = H.RecruitMerits(folder, threading.RLock(), now=lambda: clock[0])
check("restart: sheets and wishes are kept", again.phone("A")["recruits"][0]["groups"][0]["merits"][0]["queued"] == 2 and len(again.sheet("A", {})["wishes"]) == 1)
check("restart: wish ids go on", again.wish("A", {"bot": 16000001, "merit": 64, "delta": 1})["ok"] and again.sheet("A", {})["wishes"][-1]["id"] > ids[-1])

# limits
big = H.RecruitMerits(tempfile.mkdtemp(), threading.RLock())
big.sheet("A", {"recruits": [recruit(16000000 + i, "R%d" % i) for i in range(1, 100)]})
check("limits: at most 60 recruits a launcher", len(big.phone("A")["recruits"]) == 60)
r = recruit(); r["groups"][0]["merits"] = [merit(64, "Max hp", 0, 200, 1)]
big.sheet("A", {"recruits": [r]})
n = sum(1 for _ in range(70) if big.wish("A", {"bot": 16000001, "merit": 64, "delta": 1}).get("ok"))
check("limits: at most 60 wishes waiting", n == 60 and "Too many changes" in big.wish("A", {"bot": 16000001, "merit": 64, "delta": 1}).get("error", ""), n)
odd = copy.deepcopy(recruit()); odd["name"] = "A" * 99 + "\n<b>"; odd["points"] = "many"; odd["groups"][0]["merits"][0]["count"] = -5
big.sheet("B", {"recruits": [odd]})
o = big.phone("B")["recruits"][0]
check("limits: odd values are cut down", len(o["name"]) == 20 and o["points"] == 0 and o["groups"][0]["merits"][0]["count"] == 0, o["name"])

print("%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
