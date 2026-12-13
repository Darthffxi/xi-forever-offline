"""(0.6.0) J's NOX Has Concerns, Crystal Resonance, Battle Synchronization and VSR handoffs: the host's side.
The battle signal from add-on 0.6.0, the "a fight now gets VanaSync's music" reply the add-on uses to quiet the game's
battle intro, the icon's look in the HUD report, loudness.js being served, and the VSR album seeded from the launcher's
own file (one file, two places, never a second copy in the kit)."""
import hashlib
import http.client
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402

SNAP = {"v": 1, "engaged": True, "cutscene": False, "members": 1, "alliance": False, "zone": 100}
MP3 = b"\xff\xfb\x90\x64" + bytes(412)


class BattleSignalTest(unittest.TestCase):
    def test_battle_and_threat_pass_through_and_older_addons_send_neither(self):
        state = server.GameBridge.parse(json.dumps({**SNAP, "battle": False, "threat": True, "addon": "0.6.0"}).encode())
        self.assertEqual((state["engaged"], state["battle"], state["threat"]), (True, False, True))
        old = server.GameBridge.parse(json.dumps(SNAP).encode())
        self.assertNotIn("battle", old)
        self.assertNotIn("threat", old)
        odd = server.GameBridge.parse(json.dumps({**SNAP, "battle": "yes"}).encode())
        self.assertNotIn("battle", odd)                 # only a real true / false counts


class ReplyTest(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.TemporaryDirectory()
        self.addCleanup(self.data.cleanup)
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.bind(("127.0.0.1", 0))
        self.game_port = probe.getsockname()[1]
        probe.close()
        self.srv = server.Server(0, Path(self.data.name), bundled=False, game_port=self.game_port)
        self.port = self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.settimeout(2)

    def tearDown(self):
        self.udp.close()
        self.srv.shutdown()
        self.srv.server_close()

    def post(self, path, body):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("POST", path, body=json.dumps(body).encode(), headers={
            "Host": f"127.0.0.1:{self.port}", "Origin": f"http://127.0.0.1:{self.port}", "X-VanaSync": "1",
            "Content-Type": "application/json"})
        response = conn.getresponse()
        data = json.loads(response.read() or b"null")
        conn.close()
        return response.status, data

    def get(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", path, headers={"Host": f"127.0.0.1:{self.port}"})
        response = conn.getresponse()
        body = response.read()
        conn.close()
        return response.status, response.getheader("Content-Type"), body

    def send(self):
        self.udp.sendto(json.dumps(SNAP).encode(), ("127.0.0.1", self.game_port))
        return json.loads(self.udp.recvfrom(4096)[0])

    def test_the_replace_battle_flag_reaches_the_addon_and_expires(self):
        self.assertEqual(self.send(), {"own": False})
        self.assertEqual(self.post("/api/owner", {"own": False, "battle": True})[0], 200)
        self.assertEqual(self.send(), {"own": False, "battle": True})
        with self.srv.game.lock:              # the page stops reporting: the flag goes with the ownership
            self.srv.game.owner_at -= server.GameBridge.OWNER_FRESH + 0.1
        self.assertEqual(self.send(), {"own": False})

    def test_the_icon_gets_its_look_profile_and_remarks_bounded(self):
        status, _ = self.post("/api/hud", {"mode": "sync", "skin": "nox", "profile": "Hybrid", "jokes": True})
        self.assertEqual(status, 200)
        hud = self.send()["hud"]
        self.assertEqual((hud["skin"], hud["profile"], hud["jokes"]), ("nox", "Hybrid", True))
        self.post("/api/hud", {"mode": "sync", "skin": "../../evil", "jokes": "yes"})
        hud = self.send()["hud"]
        self.assertEqual((hud["skin"], hud["jokes"]), ("musicbox", False))

    def test_loudness_module_is_served_as_a_script(self):
        status, kind, body = self.get("/loudness.js")
        self.assertEqual(status, 200)
        self.assertTrue(kind.startswith("text/javascript"))
        self.assertIn(b"integratedLoudness", body)


class LauncherSourcedTrackTest(unittest.TestCase):
    """battle-pack.json "from": "launcher": the VSR album's track is read from the launcher's folder."""

    def test_seeded_from_the_launcher_once_and_listed_twice(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            press, pack, data = root / "press", root / "pack", root / "data"
            for p in (press, pack, data):
                p.mkdir()
            song = MP3 + b"vsr-01"
            (press / "vsr_straight_outta_vanadiel.mp3").write_bytes(song)
            (press / "music.json").write_text(json.dumps({"songs": {"vsr_straight_outta_vanadiel.mp3": {
                "title": "Straight Outta Vana'diel", "by": "J-NULL × NOX"}}}, ensure_ascii=False), encoding="utf-8")
            (press / "vsr_original.json").write_text(json.dumps({"name": "VSR Original", "colours": {},
                                                                  "sound": "vsr_straight_outta_vanadiel.mp3"}), encoding="utf-8")
            digest = hashlib.sha256(song).hexdigest()
            manifest = {"solo": {"file": "x.mp3", "sha256": "0" * 64}, "party": {"file": "x.mp3", "sha256": "0" * 64},
                        "alliance": {"file": "x.mp3", "sha256": "0" * 64},
                        "extras": [{"file": "vsr_straight_outta_vanadiel.mp3", "sha256": digest, "from": "launcher"}]}
            (root / "pack.json").write_text(json.dumps(manifest), encoding="utf-8")
            shared = {digest[:32]: {"set": "A002", "group": "album", "no": 1, "title": "Straight Outta Vana'diel",
                                    "artist": "J-NULL × NOX", "album": "Straight Outta Vana'diel", "role": "listening"}}
            with mock.patch.object(server, "PACK", pack), mock.patch.object(server, "LAUNCHER_DIR", press):
                catalog = server.Catalog(data)
                catalog.seed_battle_pack()
                self.assertIsNotNone(catalog.find(digest[:32]))          # the album's track, from the launcher's file
                self.assertFalse((pack / "vsr_straight_outta_vanadiel.mp3").exists())
                collection = server.LauncherCollection(catalog, press)
                collection.sync(force=True)
                again = server.LauncherCollection(catalog, press)       # reapplied: nothing new
                again.sync(force=True)
                library = catalog.library(shared)
            album = [t for t in library.values() if t.get("set") == "A002"]
            launcher = [t for t in library.values() if t.get("origin") == "launcher"]
            self.assertEqual([(t["title"], t["artist"]) for t in album], [("Straight Outta Vana'diel", "J-NULL × NOX")])
            self.assertEqual([(t["title"], t["artist"]) for t in launcher],
                             [("Straight Outta Vana'diel (Launcher Version)", "J-NULL × NOX")])
            self.assertEqual(launcher[0]["launcher"]["themes"], ["VSR Original"])
            self.assertNotIn("Jeuno", json.dumps(library))
            self.assertEqual(len(library), 2)


class CatalogTest(unittest.TestCase):
    def test_vsr_is_its_own_album_never_with_melodies_of_forever(self):
        tracks, sets = server.load_shared()
        vsr = [s for s in sets if s["id"] == "A002"]
        # (0.9.0) since 0.8.0 an album set also carries project/planned/size: compare the identity fields
        self.assertEqual([{k: s[k] for k in ("id", "group", "name", "section", "artist")} for s in vsr],
                         [{"id": "A002", "group": "album", "name": "Straight Outta Vana'diel", "section": "",
                           "artist": "J-NULL × NOX"}])
        mine = {k: v for k, v in tracks.items() if v["set"] == "A002"}
        self.assertEqual(sorted((v["no"], v["title"], v["album"], v["artist"]) for v in mine.values()),
                         # (0.8.0) J's locked title for 01; (0.12.0, J's Complete Album handoff) all ten are released
                         [(no, title, "Straight Outta Vana'diel", "J-NULL × NOX") for no, title in enumerate(
                             ["Straight Outta Vana’diel", "Chocobo Drift", "No Gil, No Problem", "Moogle Frequency",
                              "Aggro Magnet", "Home Point Hijack", "Too Cool to Warp", "Linkshell After Dark",
                              "Ballista Bounce", "Don’t Touch That Dial"], 1)])
        self.assertTrue(all(v["album"] != "Melodies of Forever" for v in mine.values()))
        manifest = json.loads((Path(server.__file__).with_name("battle-pack.json")).read_text(encoding="utf-8"))
        bundled = {e["sha256"][:32]: e for e in manifest["extras"]}
        self.assertTrue(set(mine) <= set(bundled))                 # every album track has its file
        # track 01 is the launcher's own file; track 02 is in the battle pack; Valoredge's screwed version is not here
        self.assertEqual(bundled[[k for k, v in mine.items() if v["no"] == 1][0]].get("from"), "launcher")
        self.assertNotIn("from", bundled[[k for k, v in mine.items() if v["no"] == 2][0]])
        self.assertFalse(any("screw" in e["file"].lower() for e in manifest["extras"]))


class AddonBattleTest(unittest.TestCase):
    """The add-on's battle rules, run on the real vanasync.lua in a stand-in game (needs the lupa package)."""

    def test_battle_rules(self):
        try:
            from lupa import LuaRuntime
        except ImportError:
            self.skipTest("lupa is not installed (python -m pip install lupa)")
        here = Path(__file__).resolve().parent
        source = here.parents[1] / "addons-src" / "vanasync" / "vanasync.lua"
        if not source.exists():
            self.skipTest("the add-on source is not beside this kit")
        lua = LuaRuntime()
        G = lua.globals()
        G.SRC = str(source)
        lua.execute((here / "addon_harness.lua").read_text(encoding="utf-8"))
        step, battle = G.step, G.battle
        R = '{"own":false,"battle":true}'
        mob = lambda claim: lua.table_from({5: lua.table_from({"status": 1, "hp": 100, "claim": claim})})
        step(0.3, R)
        G.PSTATUS = 1
        step(0.3, R)
        self.assertFalse(battle(), "engaged with nothing fighting: no battle music")
        G.mobs = mob(1000)
        step(0.12, R)
        self.assertTrue(battle(), "engaged and a monster fights the character")
        self.assertEqual(G.lastvol(), 0, "the game's battle intro is quieted at once")
        G.mobs = lua.table_from({6: lua.table_from({"status": 1, "hp": 50, "claim": 1000})})
        step(0.12, R)
        self.assertTrue(battle(), "a target swap changes nothing")
        G.PSTATUS = 0
        step(0.3, R)
        self.assertTrue(battle(), "disengaged while the monster still fights")
        G.mobs = lua.table_from({})
        step(0.5, R)
        self.assertTrue(battle(), "the short exit delay")
        step(1.05, R)
        self.assertFalse(battle(), "over after the exit delay")
        G.NMEM, G.PSTATUS = 3, 1
        step(0.3, R)
        G.mobs = mob(1002)
        step(0.12, R)
        self.assertTrue(battle(), "a party member's pull while engaged")
        G.mobs = mob(5555)
        step(0.3, R)
        step(1.2, R)
        self.assertFalse(battle(), "a monster someone else claimed is not a threat")
        G.mobs = mob(1000)
        step(0.12, R)
        self.assertTrue(battle())
        G.PSTATUS = 2
        step(0.02, R)
        self.assertFalse(battle(), "death ends it at once")
        G.PSTATUS = 1
        step(0.3, R)
        G.handlers.packet_in(lua.table_from({"id": 0x0A, "data": ""}))
        G.mobs, G.PSTATUS = lua.table_from({}), 0
        step(0.02, R)
        self.assertFalse(battle(), "zoning: no fight carries over")
        G.PSTATUS, G.mobs = 1, mob(1000)
        step(0.12, R)
        for _ in range(30):
            step(0.1, R)                                   # VanaSync never says it plays
        self.assertEqual(G.lastvol(), 127, "the game's music comes back when VanaSync does not take over")


if __name__ == "__main__":
    unittest.main()
