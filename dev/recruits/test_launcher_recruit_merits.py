"""Tests for launcher_recruit_merits.py (the files it shares with the server) and the window, without the game.
   python test_launcher_recruit_merits.py [path to squad_recruit_merits.lua]
With the Lua file and lupa: the server's own module writes the sheet and carries out the wishes (end to end)."""
import os, sys, tempfile, types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
for extra in (os.path.join(HERE, "..", ".."), os.path.join(HERE, "..")):   # the kit's own folder when run from dev/...
    if os.path.isfile(os.path.join(extra, "launcher_recruit_merits.py")):
        sys.path.insert(0, os.path.abspath(extra))
import launcher_recruit_merits as rm

passed = failed = 0
def check(name, cond, detail=None):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL ", name, "" if detail is None else "  -- %r" % (detail,))

def server():
    d = tempfile.mkdtemp()
    os.makedirs(rm.folder(d))
    return d

def put(d, text):
    with open(rm.sheet_path(d), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)

SHEET = """R|16000001|5|Humef|WAR|75|7|30|4200|1|1000002|1765000000
M|16000001|64|1|MAX_HP|2|8|3
M|16000001|66|1|MAX_MP|8|8|9
M|16000001|128|2|STR|0|5|1
M|16000001|384|6|BERSERK_RECAST|1|5|2
M|16000001|512|8|DIVINE_SEAL_RECAST|1|5|2
M|16000001|2048|32|WARRIORS_CHARGE|0|1|3
R|16000002|5|Mira|WHM|60|0|30|-1|-1|0|1765000001
M|16000002|64|1|MAX_HP|0|8|1
M|16000002|512|8|DIVINE_SEAL_RECAST|0|5|1
R|16000003|6|Other|SCH|75|3|30|10|0|0|1765000002
M|16000003|3264|51|ALTRUISM|0|1|3
D|1000001|16000001|64|ok|2|1765000000
D|1000002|16000001|128|refused|0|1765000000
D|999|16000002|64|part|1|1765000000
E|15
"""

# ---------------------------------------------------------------- groups and names
check("groups: common", [rm.group_of(c, "WAR") for c in range(1, 6)] == ["hp", "attributes", "combat", "magic", "others"])
check("groups: a Warrior's", rm.group_of(6, "WAR") == "job1" and rm.group_of(32, "WAR") == "job2" and rm.group_of(8, "WAR") is None)
check("groups: a White Mage's", rm.group_of(8, "WHM") == "job1" and rm.group_of(34, 3) == "job2")
check("groups: a Scholar's", rm.group_of(25, "SCH") == "job1" and rm.group_of(51, "SCH") == "job2")
check("groups: past Scholar the numbers skip one", rm.group_of(27, "GEO") == "job1" and rm.group_of(53, "GEO") == "job2" and rm.group_of(26, "GEO") is None)
check("groups: an unknown job has only the common ones", rm.group_of(6, "-") is None and rm.group_of(1, "-") == "hp")
check("pretty", rm.pretty("MAX_HP") == "Max hp" and rm.pretty("DIVINE_SEAL_RECAST") == "Divine seal recast")

# ---------------------------------------------------------------- the sheet
sheet = rm.parse_sheet(SHEET)
check("sheet: complete", sheet["complete"] is True)
check("sheet: three recruits", sorted(sheet["recruits"]) == [16000001, 16000002, 16000003])
r = sheet["recruits"][16000001]
check("sheet: a recruit's line", (r["owner"], r["name"], r["job"], r["level"], r["points"], r["most"], r["limit"], r["mode"], r["last"], r["at"]) ==
      (5, "Humef", "WAR", 75, 7, 30, 4200, 1, 1000002, 1765000000), r)
check("sheet: its merits with their group", [(m["id"], m["group"]) for m in r["merits"]] ==
      [(64, "hp"), (66, "hp"), (128, "attributes"), (384, "job1"), (512, None), (2048, "job2")])
check("sheet: results", len(sheet["done"]) == 3 and sheet["done"][0] == {"wish": 1000001, "bot": 16000001, "merit": 64, "result": "ok", "count": 2, "at": 1765000000})
check("sheet: only this character's recruits, by name", [x["name"] for x in rm.recruits_of(sheet, 5)] == ["Humef", "Mira"] and
      [x["name"] for x in rm.recruits_of(sheet, 6)] == ["Other"] and rm.recruits_of(sheet, 7) == [])
check("sheet: half written (no end line)", rm.parse_sheet(SHEET.replace("E|15\n", ""))["complete"] is False)
check("sheet: half written (lines missing)", rm.parse_sheet(SHEET.replace("M|16000003|3264|51|ALTRUISM|0|1|3\n", ""))["complete"] is False)
check("sheet: empty text", rm.parse_sheet("")["recruits"] == {} and rm.parse_sheet("")["complete"] is False)
check("sheet: Windows line ends", rm.parse_sheet(SHEET.replace("\n", "\r\n"))["complete"] is True)
check("sheet: a broken line does not stop the rest", len(rm.parse_sheet("R|x\n" + SHEET)["recruits"]) == 3)
d = server()
check("read: no file is no recruits", rm.read_sheet(d) == {"recruits": {}, "done": [], "complete": True})
put(d, SHEET)
check("read: the file", len(rm.read_sheet(d)["recruits"]) == 3)
put(d, SHEET.replace("E|15\n", ""))
check("read: a half written file is given back as not complete", rm.read_sheet(d, tries=2, wait=0)["complete"] is False)
put(d, SHEET)

# ---------------------------------------------------------------- wishes
check("wishes: no file", rm.read_wishes(d) == [])
r = rm.read_sheet(d)["recruits"][16000001]
check("can: a raise within the maximum", rm.can_wish(r, [], 64, 1) == (True, ""))
check("can: not past the maximum", rm.can_wish(r, [], 66, 1)[0] is False and "maximum (8)" in rm.can_wish(r, [], 66, 1)[1])
check("can: not below zero", rm.can_wish(r, [], 128, -1)[0] is False and "no upgrade left" in rm.can_wish(r, [], 128, -1)[1])
check("can: lowering what it has", rm.can_wish(r, [], 64, -2) == (True, ""))
check("can: not more than it has", rm.can_wish(r, [], 64, -3)[0] is False)
check("can: a merit it does not have", rm.can_wish(r, [], 9999, 1)[0] is False)
check("can: at most 15 in one go", rm.can_wish(r, [], 64, 16)[0] is False and rm.can_wish(r, [], 64, 0)[0] is False)
big = dict(r, merits=[{"id": 196, "cat": 3, "name": "SWORD_SKILL", "count": 0, "max": 40, "next": 1, "group": "combat"}])
check("can: 15 yes, 16 no, also where the maximum would allow it", rm.can_wish(big, [], 196, 15) == (True, "") and rm.can_wish(big, [], 196, 16)[0] is False)
broke = dict(r, points=0)
check("can: no merit points, no raise", rm.can_wish(broke, [], 64, 1)[0] is False and "no merit points" in rm.can_wish(broke, [], 64, 1)[1])
check("can: but lowering needs none", rm.can_wish(broke, [], 64, -1) == (True, ""))

first = rm.add_wish(d, r, 64, 2, now_ms=2000000)
check("add: its id is the time", first == 2000000)
second = rm.add_wish(d, r, 128, 1, now_ms=1500000)      # (a clock that went back)
check("add: ids only grow", second == 2000001, second)
with open(rm.wishes_path(d), encoding="utf-8") as f:
    text = f.read()
check("add: the lines the server reads", text == "2000000|16000001|5|64|+2\n2000001|16000001|5|128|+1\n", text)
wishes = rm.read_wishes(d)
check("pending: both wait", [w["id"] for w in rm.pending(r, wishes)] == [2000000, 2000001])
check("queued: per merit", rm.queued(r, wishes, 64) == 2 and rm.queued(r, wishes, 128) == 1 and rm.queued(r, wishes, 66) == 0)
check("can: what is waiting counts toward the maximum", rm.can_wish(r, wishes, 64, 4) == (True, "") and rm.can_wish(r, wishes, 64, 5)[0] is False and
      "counting what is waiting" in rm.can_wish(r, wishes, 64, 5)[1])
try:
    rm.add_wish(d, r, 66, 1)
    check("add: a wish that makes no sense is not written", False)
except ValueError:
    check("add: a wish that makes no sense is not written", len(rm.read_wishes(d)) == 2)
later = rm.add_wish(d, r, 64, -1, now_ms=2000005)
check("add: lowering", rm.read_wishes(d)[-1] == {"id": later, "bot": 16000001, "owner": 5, "merit": 64, "delta": -1})
with open(rm.wishes_path(d), "a", encoding="utf-8") as f:
    f.write("garbage\n2000009|16000001|5|64|+0\n2000010|x|5|64|+1\n")
check("wishes: broken lines are skipped", len(rm.read_wishes(d)) == 3)
done = dict(r, last=2000001)
check("pending: carried out ones no longer wait", [w["id"] for w in rm.pending(done, rm.read_wishes(d))] == [2000005])
fresh = dict(r, last=5000000)       # (the server has seen wishes newer than our clock)
check("add: never under the recruit's last wish", rm.add_wish(d, fresh, 64, 1, now_ms=10) == 5000001)

# by ids (the app's way in)
check("wish: another character's recruit", rm.wish(d, 16000003, 5, 3264, 1) == (None, "That recruit is not this character's."))
check("wish: no such recruit", rm.wish(d, 1, 5, 64, 1)[0] is None)
ok_id, why = rm.wish(d, 16000002, 5, 64, 1, now_ms=10)
check("wish: no points says why", ok_id is None and "no merit points" in why, why)
ok_id, why = rm.wish(d, 16000003, 6, 3264, 1, now_ms=6000000)
check("wish: written", ok_id == 6000000 and why == "")

# ---------------------------------------------------------------- what a screen gets
check("status: points, limit points, mode", rm.status_line(r) == "Merit points: 7 of 30 · limit points 4,200 / 10,000 · earning limit points", rm.status_line(r))
mira = rm.read_sheet(d)["recruits"][16000002]
check("status: under 75", rm.status_line(mira) == "Merit points: 0 of 30 · it earns limit points from level 75 (it is 60)", rm.status_line(mira))
check("status: exp mode", "earning exp" in rm.status_line(dict(r, mode=0)))
res = rm.results_for(rm.read_sheet(d), r)
check("results: newest first, in words", res == ["Str: not done: not enough merit points, the merit is at its maximum, or its group is full", "Max hp: done (now 2)"], res)
v = rm.view(d, 5)
check("view: this character's recruits", [x["name"] for x in v["recruits"]] == ["Humef", "Mira"] and v["complete"] is True)
h = v["recruits"][0]
check("view: seven groups in order", [g["key"] for g in h["groups"]] == ["hp", "attributes", "combat", "magic", "others", "job1", "job2"])
check("view: a merit with what waits", h["groups"][0]["merits"][0] == {"id": 64, "name": "MAX_HP", "label": "Max hp", "count": 2, "max": 8, "next": 3, "queued": 2}, h["groups"][0]["merits"][0])
check("view: another job's merit is in no group", all(m["id"] != 512 for g in h["groups"] for m in g["merits"]))
check("view: how many wait", h["waiting"] == 4, h["waiting"])
check("view: everyone", len(rm.view(d)["recruits"]) == 3)

# ---------------------------------------------------------------- end to end with the server's own module
lua_file = sys.argv[1] if len(sys.argv) > 1 else None
try:
    from lupa import luajit21 as lupa
except Exception:
    lupa = None
if lua_file and lupa:
    e2e = server()
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)
    lua.execute("""
        SHEET, WISHES, MODULE = ...
        xi = { settings = { map = { MAX_MERIT_POINTS = 30 } }, job = { WAR = 1 },
               merit = { MAX_HP = 64, MAX_MP = 66, MAX_MERIT = 68, STR = 128, BERSERK_RECAST = 384, DIVINE_SEAL_RECAST = 512, WARRIORS_CHARGE = 2048 } }
        Module = { new = function() return {} end }
        package.preload['modules/module_utils'] = function() return true end
        bot = { points = 6, ups = { [512] = 1 } }
        function bot:getMainJob() return 1 end
        function bot:getMainLvl() return 75 end
        function bot:isEngaged() return false end
        function bot:getMeritCount() return self.points end
        function bot:getMerit(id) return self.ups[id] or 0 end
        function bot:getMeritUpgrade(id)
            for _, v in pairs(xi.merit) do
                if v == id then return { count = self.ups[id] or 0, max = 3, next = (self.ups[id] or 0) + 1, group = 0 } end
            end
        end
        bot.raiseMerit = function(self, id, lower)
            local c = self.ups[id] or 0
            if lower then if c > 0 then self.ups[id] = c - 1 end
            elseif c < 3 and self.points >= c + 1 then self.ups[id] = c + 1; self.points = self.points - (c + 1) end
            return self.ups[id] or 0
        end
        owner = { getID = function() return 5 end, getMainLvl = function() return 75 end }
        GetPlayerByID = function() return bot end
        xi.recruits = { merits = { SHEET_PATH = SHEET, WISHES_PATH = WISHES }, jobName = function() return 'WAR' end }
        dofile(MODULE)
        function pass(t) xi.recruits.merits.pass(16000001, bot, owner, { owner = 5, name = 'Humef' }, t, true) end
    """, rm.sheet_path(e2e), rm.wishes_path(e2e), lua_file)
    now = 1765000000
    lua.eval("pass")(now)
    v = rm.view(e2e, 5)
    check("end to end: the server's sheet is read", v["complete"] and len(v["recruits"]) == 1 and v["recruits"][0]["name"] == "Humef" and v["recruits"][0]["points"] == 6, v)
    h = v["recruits"][0]
    check("end to end: its groups", [m["name"] for m in h["groups"][0]["merits"]] == ["MAX_HP", "MAX_MP", "MAX_MERIT"] and
          [m["name"] for m in h["groups"][5]["merits"]] == ["BERSERK_RECAST"] and [m["name"] for m in h["groups"][6]["merits"]] == ["WARRIORS_CHARGE"])
    w1, why = rm.wish(e2e, 16000001, 5, 64, 2)                 # (the real clock: after the server's "first seen")
    w2, _ = rm.wish(e2e, 16000001, 5, 128, 3)
    check("end to end: wishes written", w1 and w2 and w2 > w1, why)
    check("end to end: they wait", rm.view(e2e, 5)["recruits"][0]["waiting"] == 2 and rm.view(e2e, 5)["recruits"][0]["groups"][0]["merits"][0]["queued"] == 2)
    lua.eval("pass")(now + 5)
    v = rm.view(e2e, 5)["recruits"][0]
    check("end to end: the server carried them out", v["groups"][0]["merits"][0]["count"] == 2 and v["groups"][1]["merits"][0]["count"] == 2 and v["points"] == 0, v["points"])
    check("end to end: nothing waits any more", v["waiting"] == 0 and v["groups"][0]["merits"][0]["queued"] == 0)
    check("end to end: the results in words", v["results"][0].startswith("Str: done in part") and v["results"][1] == "Max hp: done (now 2)", v["results"])
    lua.eval("pass")(now + 10)
    check("end to end: not carried out twice", rm.view(e2e, 5)["recruits"][0]["groups"][0]["merits"][0]["count"] == 2)
else:
    print("(end to end with the server's Lua module skipped: give its path, and lupa is needed)")

# ---------------------------------------------------------------- the paired app: the relay, with the hub's own module
HUBDIR = None
for cand in (os.path.join(HERE, "..", "armory"), os.path.join(HERE, "..", "hub"), os.path.join(HERE, "..", "..", "dev", "armory")):
    if os.path.isfile(os.path.join(cand, "recruit_merits_hub.py")):
        HUBDIR = os.path.abspath(cand)
        break
if HUBDIR:
    import threading
    sys.path.insert(0, HUBDIR)
    import recruit_merits_hub as H
    hub = H.RecruitMerits(tempfile.mkdtemp(), threading.RLock())
    calls = []
    def call(path, body=None):
        calls.append(path)
        if path == "/armory/api/recruits/sheet":
            return hub.sheet("A", body)
        if path == "/armory/api/recruits/taken":
            return hub.taken("A", body)
        return {"error": "unknown"}
    world = server()
    check("relay: a world without recruits does not talk to the hub", rm.relay_once(world, call) == (0, 0) and calls == [])
    put(world, SHEET)
    asked = []
    def names():
        asked.append(1)
        return {5: "Hurami", 6: "Dan"}
    check("relay: the sheets go up", rm.relay_once(world, call, names) == (0, 3) and calls == ["/armory/api/recruits/sheet"] and len(asked) == 1)
    seen = hub.phone("A")["recruits"]
    check("relay: the app sees every recruit with its character's name", [(r["name"], r["char"]) for r in seen] ==
          [("Humef", "Hurami"), ("Mira", "Hurami"), ("Other", "Dan")], [(r["name"], r["char"]) for r in seen])
    check("relay: with groups and merits", seen[0]["groups"][0]["merits"][0] == {"id": 64, "label": "Max hp", "count": 2, "max": 8, "next": 3, "queued": 0})
    check("relay: the phone's wish is taken by the hub", hub.wish("A", {"bot": 16000001, "merit": 64, "delta": 2}).get("ok") is True and
          hub.wish("A", {"bot": 16000003, "merit": 3264, "delta": 1}).get("ok") is True)
    del calls[:]
    out = rm.relay_once(world, call, names, now_ms=7000000)
    check("relay: wishes come down and are acknowledged", out == (2, 3) and calls == ["/armory/api/recruits/sheet", "/armory/api/recruits/taken"], (out, calls))
    got = rm.read_wishes(world)
    check("relay: written into the game's wishes file, for the right owner", [(w["bot"], w["owner"], w["merit"], w["delta"]) for w in got] ==
          [(16000001, 5, 64, 2), (16000003, 6, 3264, 1)] and got[0]["id"] == 7000000 and got[1]["id"] == 7000001, got)
    check("relay: the hub holds them no longer", hub.sheet("A", {})["wishes"] == [])
    rm.relay_once(world, call, names)
    check("relay: the app now sees them waiting, through the launcher", hub.phone("A")["recruits"][0]["groups"][0]["merits"][0]["queued"] == 2 and
          hub.phone("A")["recruits"][0]["waiting"] == 1)
    check("relay: not written twice", len(rm.read_wishes(world)) == 2)
    # a wish the launcher's own check refuses goes back as a note
    hub.wish("A", {"bot": 16000001, "merit": 64, "delta": 4})
    put(world, SHEET.replace("M|16000001|64|1|MAX_HP|2|8|3", "M|16000001|64|1|MAX_HP|7|8|8"))   # (raised in the game meanwhile)
    rm.relay_once(world, call, names)
    check("relay: a wish that no longer fits is not written, and the phone is told", len(rm.read_wishes(world)) == 2 and
          "maximum (8)" in hub.phone("A")["notes"][-1], hub.phone("A")["notes"])
    # the sheet half written: nothing is sent this time
    put(world, "\n".join(SHEET.splitlines()[:3]) + "\n")
    del calls[:]
    check("relay: a half written sheet is not sent", rm.relay_once(world, call, names) == (0, 0) and calls == [])
    # hubs that cannot help
    check("relay: an older hub", rm.relay_once(d, lambda path, body=None: {"error": "unknown"}) is None)
    check("relay: no hub", rm.relay_once(d, lambda path, body=None: None) is None)
    # no recruits any more: told once
    os.remove(rm.sheet_path(world))
    del calls[:]
    check("relay: the last recruit gone is told to the hub", rm.relay_once(world, call, names, send_empty=True) == (0, 0) and calls == ["/armory/api/recruits/sheet"] and
          hub.phone("A")["recruits"] == [])

    # the Ventures relay's hook
    try:
        import launcher_armory as A
        import launcher_ventures as LV
    except Exception as problem:
        A = LV = None
        print("(the Ventures relay's hook skipped: %s)" % problem)
    if LV:
        kit = tempfile.mkdtemp()
        data = A.load(kit); data["paired"] = True; A.save(data, kit)
        world2 = server(); put(world2, SHEET)
        hub2 = H.RecruitMerits(tempfile.mkdtemp(), threading.RLock())
        log, paths, clock = [], [], [1000.0]
        def caller(path, body=None):
            paths.append(path)
            if path == "/armory/api/recruits/sheet": return hub2.sheet("A", body)
            if path == "/armory/api/recruits/taken": return hub2.taken("A", body)
            return {"ok": True}
        class Cur:
            def execute(self, sql): self.sql = sql
            def fetchall(self): return [(5, "Hurami"), (6, "Dan")]
        class Conn:
            def cursor(self): return Cur()
            def close(self): pass
        relay = LV.Relay({"server_dir": world2}, kit, log=log.append, caller=caller, connector=Conn, clock=lambda: clock[0], engine=None, ui=None)
        check("hook: the sheets go up with the characters' names", relay.recruit_merits() == (0, 3) and hub2.phone("A")["recruits"][0]["char"] == "Hurami")
        hub2.wish("A", {"bot": 16000001, "merit": 64, "delta": 1})
        clock[0] += 30
        check("hook: a change from the app is passed on and logged", relay.recruit_merits() == (1, 3) and len(rm.read_wishes(world2)) == 1 and
              any("1 change(s) from the XIFO app" in line for line in log), log)
        data = A.load(kit); data["paired"] = False; A.save(data, kit)
        del paths[:]
        check("hook: nothing without a paired app", relay.recruit_merits() is None and paths == [])
        data = A.load(kit); data["paired"] = True; A.save(data, kit)
        old = LV.Relay({"server_dir": world2}, kit, log=log.append, caller=lambda path, body=None: {"error": "unknown"}, connector=Conn,
                       clock=lambda: clock[0], engine=None, ui=None)
        n = []
        old.call = lambda path, body=None: n.append(path) or {"error": "unknown"}
        old.recruit_merits(); old.recruit_merits()
        check("hook: an older hub is asked once, then left alone for a while", len(n) == 1, n)
        clock[0] += LV.MERITS_RETRY + 1
        old.recruit_merits()
        check("hook: and asked again later", len(n) == 2)
        def broken(path, body=None): raise RuntimeError("boom")
        bad = LV.Relay({"server_dir": world2}, kit, log=log.append, caller=broken, connector=Conn, clock=lambda: clock[0], engine=None, ui=None)
        check("hook: trouble with the hub is no trouble for Ventures", bad.recruit_merits() is None)
else:
    print("(the relay's tests skipped: recruit_merits_hub.py not found beside the kit's dev/armory)")

# ---------------------------------------------------------------- the window, on a stand-in Tk
class Widget:
    made = []
    def __init__(self, master=None, **kw):
        self.master, self.kw, self.children, self.alive = master, dict(kw), [], True
        if isinstance(master, Widget):
            master.children.append(self)
        Widget.made.append(self)
    def pack(self, **kw): pass
    def grid(self, **kw): self.kw["_grid"] = kw
    def bind(self, *a): pass
    def config(self, **kw): self.kw.update(kw)
    configure = config
    def __setitem__(self, k, v): self.kw[k] = v
    def __getitem__(self, k): return self.kw[k]
    def pack_forget(self): pass
    def winfo_children(self): return [c for c in self.children if c.alive]
    def destroy(self):
        self.alive = False
        for c in self.children:
            c.destroy()
    def after(self, ms, fn): Widget.timers.append(fn); return len(Widget.timers)
    def after_cancel(self, ident): Widget.cancelled.append(ident)
    def title(self, text): self.kw["title"] = text
    def geometry(self, text): pass
    def invoke(self): return self.kw["command"]()
    def current(self): return self.kw.get("_current", -1)
Widget.timers, Widget.cancelled = [], []
class StringVar:
    def __init__(self): self.v = ""
    def set(self, v): self.v = v
    def get(self): return self.v
tk = types.ModuleType("tkinter")
tk.Toplevel = tk.Frame = tk.Label = tk.Button = Widget
tk.StringVar, tk.TclError = StringVar, Exception
ttk = types.ModuleType("tkinter.ttk"); ttk.Combobox = Widget
box = types.ModuleType("tkinter.messagebox"); box.answers = []
box.askyesno = lambda *a, **k: box.asked.append(a) or box.answers.pop(0)
box.asked = []
tk.ttk, tk.messagebox = ttk, box
sys.modules.update({"tkinter": tk, "tkinter.ttk": ttk, "tkinter.messagebox": box})
import launcher_recruit_merits_gui as gui

THEME = dict(BG="#000", PANEL="#111", PANEL2="#222", FG="#fff", DIM="#888", GOLD="#fc0", ACCENT="#08f", UI_FONT="Arial")
def texts(win):
    out = []
    def walk(w):
        if w.alive and "text" in w.kw: out.append(w.kw["text"])
        for c in w.children:
            if c.alive: walk(c)
    walk(win)
    return out
def button(win, text, nth=0):
    found = []
    def walk(w):
        if w.alive and w.kw.get("text") == text and "command" in w.kw: found.append(w)
        for c in w.children:
            if c.alive: walk(c)
    walk(win)
    return found[nth] if len(found) > nth else None

# (2026-12-14, Discord tealeah) yours replace theirs (Rules > Squad > Squad perks): the window says that these do not count
used = [False]
notice = gui.open_dialog(Widget(), THEME, server(), 5, "Hurami", lambda: used[0])
check("window: not used now is shown", notice.unused_shown is True)
used[0] = True
notice.refresh()
check("window: and not when a mate's own count", notice.unused_shown is False)
used[0] = False
packs = []
notice.unused.pack = lambda **k: packs.append(True)
notice.unused.pack_forget = lambda: packs.append(False)
notice.refresh(); notice.refresh()
check("window: not used now is shown, once", packs == [True] and "Not used now" in notice.unused.kw["text"], packs)
used[0] = True
notice.refresh()
check("window: and goes when the perk is turned off", packs[-1] is False, packs)
notice.destroy()

g = server()
win = gui.open_dialog(Widget(), THEME, g, 5, "Hurami")
check("window: its title names the character", win.kw["title"] == "Recruits' merits - Hurami")
check("window: no recruits yet says how to get one", any("No recruits are written down" in t for t in texts(win)) and any("!recruit add" in t for t in texts(win)))
put(g, SHEET)
Widget.timers[-1]()                                           # (the window's own look, every few seconds)
check("window: the list of this character's recruits", win.pick.kw["values"] == ["Humef  (WAR 75)", "Mira  (WHM 60)"], win.pick.kw.get("values"))
check("window: the first recruit's status", win.status.kw["text"].startswith("Merit points: 7 of 30"), win.status.kw["text"])
check("window: the HP and MP group first", "Max hp" in texts(win) and "2 / 8" in texts(win) and "Max mp" in texts(win) and "Str" not in texts(win))
check("window: the next cost", "next: 3 points" in texts(win))
check("window: its last results", any(t.startswith("Last changes:\nStr: not done") for t in texts(win)))
button(win, "+", 0).invoke()
check("window: + writes a wish", rm.read_wishes(g)[-1]["merit"] == 64 and rm.read_wishes(g)[-1]["delta"] == 1 and rm.read_wishes(g)[-1]["owner"] == 5)
check("window: and shows it waiting", "+1 waiting" in texts(win) and "1 change waiting for the game" in win.status.kw["text"], win.status.kw["text"])
check("window: says what will happen", "Humef: Max hp one up." in win.msg.kw["text"])
n = len(rm.read_wishes(g))
button(win, "+", 1).invoke()                                   # (Max mp is at its maximum)
check("window: + at the maximum writes nothing and says why", len(rm.read_wishes(g)) == n and "maximum (8)" in win.msg.kw["text"], win.msg.kw["text"])
box.answers = [False]
button(win, "-", 0).invoke()
check("window: - asks first, and No writes nothing", len(box.asked) == 1 and "NOT given back" in box.asked[0][1] and len(rm.read_wishes(g)) == n)
box.answers = [True]
button(win, "-", 0).invoke()
check("window: Yes writes the lowering", len(rm.read_wishes(g)) == n + 1 and rm.read_wishes(g)[-1]["delta"] == -1)
button(win, "Attributes").invoke()
check("window: a group button shows that group", "Str" in texts(win) and "Max hp" not in texts(win))
asked = len(box.asked)
button(win, "-", 0).invoke()
check("window: - with nothing to lower does not even ask", len(box.asked) == asked and "no upgrade left" in win.msg.kw["text"])
button(win, "Magic skills").invoke()
check("window: an empty group says so", "None in this group for its job in this world." in texts(win))
win.pick.kw["_current"] = 1
win.on_pick()
check("window: picking the other recruit", win.status.kw["text"].startswith("Merit points: 0 of 30") and win.recruit_id == 16000002)
button(win, "HP and MP").invoke()
n = len(rm.read_wishes(g))
button(win, "+", 0).invoke()
check("window: no merit points, no wish", len(rm.read_wishes(g)) == n and "no merit points" in win.msg.kw["text"])
put(g, "\n".join(SHEET.splitlines()[:3]) + "\n")               # (caught while the server was writing it)
before = texts(win)
Widget.timers[-1]()
check("window: a half written sheet leaves what is shown", texts(win) == before)
put(g, SHEET.replace("R|16000002|5|Mira|WHM|60|0|", "R|16000002|5|Mira|WHM|60|4|"))
Widget.timers[-1]()
check("window: the next look shows the new numbers", win.status.kw["text"].startswith("Merit points: 4 of 30"), win.status.kw["text"])
timers = len(Widget.timers)
win.destroy()
check("window: closing stops its timer", Widget.cancelled and Widget.cancelled[-1] == timers)

print("%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
