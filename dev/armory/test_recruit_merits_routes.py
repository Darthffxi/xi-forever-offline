"""python3 test_recruit_merits_routes.py : the armory service's recruits' merits pages, over real HTTP."""
import json, os, sys, tempfile, threading, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import armory_service as S

passed = failed = 0
def check(name, cond, detail=None):
    global passed, failed
    if cond: passed += 1
    else:
        failed += 1
        print("FAIL ", name, "" if detail is None else "  -- %r" % (detail,))

arm = S.Armory(tempfile.mkdtemp())
server = ThreadingHTTPServer(("127.0.0.1", 0), S.make_handler(arm, tempfile.mkdtemp()))
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d" % server.server_address[1]
KEY, KEY2, PHONE, PHONE2 = "a" * 48, "b" * 48, "c" * 32, "d" * 32

def call(path, body=None, key=None, phone=None):
    headers = {"Content-Type": "application/json"}
    if key: headers["X-Armory-Key"] = key
    if phone: headers["X-Armory-Phone"] = phone
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, headers=headers,
                                 method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")

RECRUIT = {"id": 16000001, "owner": 5, "char": "Hurami", "name": "Humef", "job": "WAR", "level": 75, "points": 7, "most": 30, "limit": 10,
           "mode": 1, "at": 1, "status": "Merit points: 7 of 30", "results": [], "waiting": 0,
           "groups": [{"key": "hp", "name": "HP and MP", "merits": [{"id": 64, "label": "Max hp", "count": 2, "max": 8, "next": 3, "queued": 0}]}]}

check("the module is loaded in the service", arm.recruits is not None)
check("phone: not paired", call("/armory/api/recruits", phone=PHONE)[0] == 403)
check("phone: no key at all", call("/armory/api/recruits")[0] == 403)
check("wish: not paired", call("/armory/api/recruits/wish", {"bot": 1, "merit": 64, "delta": 1}, phone=PHONE)[0] == 403)
check("sheet: needs the launcher's key", call("/armory/api/recruits/sheet", {"recruits": []})[0] == 403 and
      call("/armory/api/recruits/sheet", {"recruits": []}, phone=PHONE)[0] == 403)
check("taken: needs the launcher's key", call("/armory/api/recruits/taken", {"taken": []}, phone=PHONE)[0] == 403)
code, out = call("/armory/api/pair", {}, key=KEY)
pair_code = out.get("code")
check("pairing: a code from the launcher", code == 200 and pair_code, out)
code, out = call("/armory/api/claim", {"code": pair_code}, phone=PHONE)
check("pairing: the phone claims it", code == 200 and not out.get("error"), out)
check("phone: paired, nothing yet", call("/armory/api/recruits", phone=PHONE)[1].get("recruits") == [])
code, out = call("/armory/api/recruits/sheet", {"complete": True, "recruits": [RECRUIT]}, key=KEY)
check("sheet: the launcher sends its recruits", code == 200 and out == {"ok": True, "wishes": []}, out)
code, out = call("/armory/api/recruits", phone=PHONE)
check("phone: sees them", code == 200 and out["recruits"][0]["name"] == "Humef" and out["recruits"][0]["groups"][0]["merits"][0]["count"] == 2, out)
code, out = call("/armory/api/recruits/wish", {"bot": 16000001, "merit": 64, "delta": 1}, phone=PHONE)
check("wish: from the paired phone", code == 200 and out.get("ok") is True and out["recruits"][0]["groups"][0]["merits"][0]["queued"] == 1, out)
check("wish: a senseless one says why", "maximum" in call("/armory/api/recruits/wish", {"bot": 16000001, "merit": 64, "delta": 9}, phone=PHONE)[1].get("error", ""))
check("wish: another phone cannot", call("/armory/api/recruits/wish", {"bot": 16000001, "merit": 64, "delta": 1}, phone=PHONE2)[0] == 403)
check("sheet: another launcher gets none of the wishes", call("/armory/api/recruits/sheet", {"recruits": []}, key=KEY2)[1] == {"ok": True, "wishes": []})
code, out = call("/armory/api/recruits/sheet", {"complete": True, "recruits": [RECRUIT]}, key=KEY)
check("sheet: the launcher gets the wish", len(out["wishes"]) == 1 and out["wishes"][0]["merit"] == 64 and out["wishes"][0]["owner"] == 5, out)
code, _ = call("/armory/api/recruits/taken", {"taken": [{"id": out["wishes"][0]["id"], "ok": True, "why": ""}]}, key=KEY)
check("taken: acknowledged", code == 200 and call("/armory/api/recruits/sheet", {"recruits": [RECRUIT]}, key=KEY)[1]["wishes"] == [])
check("an unknown page under it", call("/armory/api/recruits/nothing", {}, key=KEY)[0] == 404)
check("the rest of the service still answers", call("/armory/api/me", phone=PHONE)[0] == 200)
server.shutdown()
print("%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
