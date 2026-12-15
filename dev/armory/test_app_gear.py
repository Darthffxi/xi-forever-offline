"""python3 test_app_gear.py : gear changes from the XIFO app (2026-12-15), the hub's pages over real HTTP and the
launcher's relay (launcher_app_gear.py) with the game's two files, as app_gear.lua writes and reads them.
Run from dev/armory (the kit's launcher_app_gear.py is found two folders up)."""
import json, os, sys, tempfile, threading, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import armory_service as S          # noqa: E402
import launcher_app_gear as G       # noqa: E402

passed = failed = 0


def check(name, cond, detail=None):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL ", name, "" if detail is None else "  -- %r" % (detail,))


arm = S.Armory(tempfile.mkdtemp())
server = ThreadingHTTPServer(("127.0.0.1", 0), S.make_handler(arm, tempfile.mkdtemp()))
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d" % server.server_address[1]
KEY, KEY2, PHONE, PHONE2 = "a" * 48, "b" * 48, "c" * 32, "d" * 32
calls = []


def call(path, body=None, key=None, phone=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["X-Armory-Key"] = key
    if phone:
        headers["X-Armory-Phone"] = phone
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, headers=headers,
                                 method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def launcher_call(path, body=None):
    calls.append((path, body))
    code, out = call(path, body, key=KEY)
    return out if code == 200 else {"error": "the armory answered %d" % code}


def card(name):
    return {"name": name, "race": 5, "face": 3, "nation": 2, "mjob": 1, "mlvl": 10, "sjob": 0, "slvl": 0, "hp": 1, "mp": 1,
            "jobs": {"WAR": 10}, "gil": 1, "quests": 0, "titles": 0, "keyitems": 0, "playtime": 1, "rank": 1, "fame": {},
            "equip": [], "crafts": {}, "squad": [], "hardcore": None}


# ------------------------------------------------------------------ the game's sheet, as app_gear.lua writes it
server_dir = tempfile.mkdtemp()
lua = G.folder(server_dir)
os.makedirs(lua)
SHEET = [
    "V|1",
    "C|100|Hurami|1797300000|0",
    "P|100|0|Hurami|1|10",
    "W|100|0|0|16535",
    "O|100|0|5|12577,12576",
    "O|100|0|0|16535",
    "P|100|2|Ayame|1|20",
    "W|100|2|5|12576",
    "O|100|2|5|12577",
    "O|100|2|4|12448",
    "I|12448|1|bronze_cap",
    "I|12576|1|bronze_harness",
    "I|12577|11|brass_harness",
    "I|16535|1|bronze_sword",
    "D|1797200000001|100|0|5|12576|1|You now wear Bronze harness (Body).|1797300000",
]


def write_sheet(lines, end=True):
    with open(G.sheet_path(server_dir), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines + (["E|%d" % len(lines)] if end else [])) + "\n")


write_sheet(SHEET)
sheet = G.read_sheet(server_dir)
check("sheet: read whole", sheet["complete"] and 100 in sheet["chars"])
check("sheet: the mate", sheet["chars"][100]["who"][2]["name"] == "Ayame" and sheet["chars"][100]["who"][2]["worn"][5] == 12576)
check("sheet: the options in order", sheet["chars"][100]["who"][0]["opts"][5] == [12577, 12576])
check("sheet: a result", sheet["done"][0]["ok"] and sheet["done"][0]["text"] == "You now wear Bronze harness (Body).")
write_sheet(SHEET[:5], end=False)
check("sheet: half written is not complete", not G.read_sheet(server_dir, tries=1)["complete"])
write_sheet(SHEET + ["X|nonsense"], end=False)
check("sheet: a wrong count is not complete", not G.read_sheet(server_dir, tries=1)["complete"])
write_sheet(SHEET)
p = G.payload(G.read_sheet(server_dir))
check("payload: names made pretty", p["items"]["12577"] == [11, "Brass Harness"], p["items"])
check("payload: slots as text keys", p["chars"][0]["who"][0]["opts"]["5"] == [12577, 12576])
check("payload: results with the name", p["results"][0]["char"] == "Hurami")
check("pretty: small words", G.pretty("ring_of_the_gods") == "Ring of the Gods")

# ------------------------------------------------------------------ the hub's pages: who may do what
check("the module is loaded in the service", arm.gear is not None)
check("phone: not paired", call("/armory/api/gear?char=Hurami", phone=PHONE)[0] == 403)
check("sheet: needs the launcher's key", call("/armory/api/gear/sheet", {"complete": True, "chars": []}, phone=PHONE)[0] == 403)
check("taken: needs the launcher's key", call("/armory/api/gear/taken", {"taken": []}, phone=PHONE)[0] == 403)
code, out = call("/armory/api/pair", {}, key=KEY)
code, out = call("/armory/api/claim", {"code": out.get("code")}, phone=PHONE)
check("pairing", code == 200 and not out.get("error"), out)
call("/armory/api/sync", {"cards": [card("Hurami"), card("Kurami")]}, key=KEY)
call("/armory/api/sync", {"cards": [card("Elsewho")]}, key=KEY2)
code, out = call("/armory/api/gear?char=Hurami", phone=PHONE)
check("phone: nothing yet", code == 200 and out.get("char") is None, out)
check("phone: not someone else's", call("/armory/api/gear?char=Elsewho", phone=PHONE)[1].get("error") == "not one of your characters")
code, out = call("/armory/api/gear/wish", {"char": "Hurami", "who": 0, "slot": 5, "item": 12577}, phone=PHONE)
check("wish: before any sheet says why", "Play Hurami once" in out.get("error", ""), out)

# ------------------------------------------------------------------ the launcher sends the sheet
relay = G.Relay(now=lambda: 1000)
out = relay.once(server_dir, launcher_call)
check("relay: sent", out == (0, 1), out)
check("relay: the whole sheet went up", calls[-1][1].get("complete") is True and calls[-1][1].get("hash"))
out = relay.once(server_dir, launcher_call)
check("relay: unchanged, only the hash goes up", out == (0, 1) and calls[-1][1] == {"same": relay.sent_hash}, calls[-1])
code, out = call("/armory/api/gear?char=hurami", phone=PHONE)
check("phone: sees the character", code == 200 and out["char"]["name"] == "Hurami" and len(out["char"]["who"]) == 2, out)
check("phone: the item names it needs", out["items"].get("12448") == [1, "Bronze Cap"] and "99999" not in out["items"])
check("phone: the last results", out["results"][0]["text"] == "You now wear Bronze harness (Body).")
check("phone: another phone sees nothing", call("/armory/api/gear?char=Hurami", phone=PHONE2)[0] == 403)

# ------------------------------------------------------------------ wishes from the phone
code, out = call("/armory/api/gear/wish", {"char": "Hurami", "who": 0, "slot": 5, "item": 12577}, phone=PHONE)
check("wish: the player's body", code == 200 and out.get("ok") and out["waiting"][0]["item"] == 12577, out)
code, out = call("/armory/api/gear/wish", {"char": "Hurami", "who": 0, "slot": 5, "item": 12576}, phone=PHONE)
check("wish: a newer one for the same slot takes its place", len(out["waiting"]) == 1 and out["waiting"][0]["item"] == 12576, out)
code, out = call("/armory/api/gear/wish", {"char": "Hurami", "who": 2, "slot": 4, "item": 12448}, phone=PHONE)
check("wish: the mate's head", len(out["waiting"]) == 2, out)
check("wish: a piece not on the list", "not on the list" in call("/armory/api/gear/wish", {"char": "Hurami", "who": 2, "slot": 4, "item": 13000}, phone=PHONE)[1].get("error", ""))
check("wish: a mate that is not there", "squad mate" in call("/armory/api/gear/wish", {"char": "Hurami", "who": 7, "slot": 4, "item": 12448}, phone=PHONE)[1].get("error", ""))
check("wish: take off what is not worn", "Nothing is worn" in call("/armory/api/gear/wish", {"char": "Hurami", "who": 2, "slot": 9, "item": 0}, phone=PHONE)[1].get("error", ""))
code, out = call("/armory/api/gear/wish", {"char": "Hurami", "who": 0, "slot": 0, "item": 0}, phone=PHONE)
check("wish: take off the sword", len(out["waiting"]) == 3 and out["waiting"][-1]["item"] == 0, out)
code, out = call("/armory/api/gear/wish", {"char": "Hurami", "who": 0, "slot": 0, "item": 16535}, phone=PHONE)
check("wish: back to what it wears drops the change", len(out["waiting"]) == 2, out)
check("wish: not for another phone", call("/armory/api/gear/wish", {"char": "Hurami", "who": 0, "slot": 5, "item": 12576}, phone=PHONE2)[0] == 403)
check("wish: not someone else's character", call("/armory/api/gear/wish", {"char": "Elsewho", "who": 0, "slot": 5, "item": 1}, phone=PHONE)[1].get("error") == "not one of your characters")

# ------------------------------------------------------------------ the launcher passes them to the game
out = relay.once(server_dir, launcher_call, now_ms=1797300000000)
check("relay: two wishes taken", out == (2, 1), out)
wishes = G.read_wishes(server_dir)
check("wishes file: both, in order", [(w["char"], w["who"], w["slot"], w["item"]) for w in wishes] == [(100, 0, 5, 12576), (100, 2, 4, 12448)], wishes)
check("wishes file: ids grow", wishes[0]["id"] == 1797300000000 and wishes[1]["id"] == 1797300000001)
with open(G.wishes_path(server_dir), encoding="utf-8") as f:
    raw = f.read()
check("wishes file: whole lines, the format app_gear.lua reads", raw == "1797300000000|100|0|5|12576\n1797300000001|100|2|4|12448\n", raw)
code, out = call("/armory/api/gear?char=Hurami", phone=PHONE)
check("phone: nothing waits on the hub any more", out["waiting"] == [], out)
out = relay.once(server_dir, launcher_call, now_ms=1797300000000)
check("relay: a wish is never passed twice", out == (0, 1) and len(G.read_wishes(server_dir)) == 2, out)

# a wish for a piece the launcher's sheet no longer lists (the game has moved on): refused, the phone is told
call("/armory/api/gear/wish", {"char": "Hurami", "who": 0, "slot": 5, "item": 12577}, phone=PHONE)
SHEET2 = [line for line in SHEET if not line.startswith("O|100|0|5|")] + ["O|100|0|5|12576"]
SHEET2[1] = "C|100|Hurami|1797300100|1797300000001"
write_sheet(SHEET2)
out = relay.once(server_dir, launcher_call, now_ms=1797300200000)
check("relay: the changed sheet goes up whole", calls[-2][1].get("complete") is True, calls[-2])
check("relay: a stale wish is refused", out == (0, 1), out)
code, out = call("/armory/api/gear?char=Hurami", phone=PHONE)
check("phone: told why", out["waiting"] == [] and any("not on the list" in n for n in out["notes"]), out)

# the hub restarted (its hash is gone): the launcher sends everything again, in the same look
arm.gear.state = {}
n = len(calls)
out = relay.once(server_dir, launcher_call)
check("relay: after the hub lost it, sent whole at once", out == (0, 1) and calls[n][1] == {"same": relay.sent_hash or calls[n][1].get("same")}
      and calls[n + 1][1].get("complete") is True, calls[n:])

# the wishes file is cut back to the waiting ones when it grows long
G.KEEP_WISH_LINES = 3
ids = G.write_wishes(server_dir, [(100, 0, 9, 1), (100, 0, 10, 2)], G.read_sheet(server_dir), now_ms=1797300300000)
left = G.read_wishes(server_dir)
check("wishes file: done ones cut away", [w["id"] for w in left] == ids, left)

# a big world gets shorter lists, under what the hub takes
big = ["V|1"]
for cid in range(1, 9):
    big.append("C|%d|Char%d|1|0" % (cid, cid))
    for who in range(0, 19):
        big.append("P|%d|%d|Mate%d|1|75" % (cid, who, who))
        for s in range(16):
            big.append("O|%d|%d|%d|%s" % (cid, who, s, ",".join(str(10000 + cid * 1000 + who * 40 + k) for k in range(30))))
for i in range(10000, 20000):
    big.append("I|%d|75|some_long_item_name_%d" % (i, i))
write_sheet(big)
pb = G.payload(G.read_sheet(server_dir))
size = len(json.dumps(pb, separators=(",", ":")))
check("payload: a big world fits", size <= G.MAX_SEND and len(pb["chars"][0]["who"][0]["opts"]["0"]) < 30, size)

print("app gear: %d passed, %d failed" % (passed, failed))
server.shutdown()
sys.exit(1 if failed else 0)
