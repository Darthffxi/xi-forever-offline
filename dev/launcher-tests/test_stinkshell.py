"""Stinkshell (2026-11-23): the relay, the launcher bridge against a real relay on this machine, and the add-on's file
format read by Lua. Run: python3 dev/launcher-tests/test_stinkshell.py"""
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from http.server import ThreadingHTTPServer

KIT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, KIT)
sys.path.insert(0, os.path.join(KIT, "dev", "stinkshell"))
import stinkshell_relay as relay   # noqa: E402
import launcher_stinkshell as stink  # noqa: E402

relay.POLL_WAIT = 1


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.room = relay.Room(self.tmp)

    def kh(self, n):
        return relay.keyhash("%032x" % n)

    def test_first_come_keeps_the_name(self):
        self.assertEqual(self.room.screen_for(self.kh(1), "Hurami"), "Hurami")
        self.assertEqual(self.room.screen_for(self.kh(2), "Hurami"), "Hurami2")
        self.assertEqual(self.room.screen_for(self.kh(3), "hurami"), "hurami3")
        self.assertEqual(self.room.screen_for(self.kh(1), "Hurami"), "Hurami")      # still his after a restart
        again = relay.Room(self.tmp)
        self.assertEqual(again.screen_for(self.kh(2), "Hurami"), "Hurami2")
        self.assertEqual(self.room.screen_for(self.kh(4), "<b>x"), "Adventurer")

    def test_text_is_cleaned(self):
        self.room.say(self.kh(1), "Hurami", "hi\x1e\x01 there   \n you" + "a" * 500)
        line = [l for l in self.room.lines if l["kind"] == "say"][0]
        self.assertTrue(line["text"].startswith("hi there you"))
        self.assertEqual(len(line["text"]), relay.MAX_TEXT)

    def test_rate_limit(self):
        answers = [self.room.say(self.kh(1), "Hurami", "x%d" % i) for i in range(7)]
        self.assertEqual(sum(1 for a in answers if a.get("ok")), 5)
        self.assertEqual(answers[-1]["error"], "Slow down a little.")

    def test_website_visitors(self):
        """xiforever.com/chat.html (2026-11-23): "website: Nick", never a character name; mods name them in full;
        a ban also covers the visitor's network address."""
        web, game = self.kh(20), self.kh(21)
        self.assertEqual(self.room.screen_for(game, "Hurami"), "Hurami")
        self.assertEqual(self.room.screen_for(web, "Hurami", web=True), "website: Hurami")
        self.assertEqual(self.room.screen_for(self.kh(22), "Hurami", web=True), "website: Hurami2")
        self.assertEqual(self.room.screen_for(self.kh(23), "<i>", web=True), "website: Guest")
        self.assertEqual(relay.web_target(["website:", "Hurami", "5"]), ["website: Hurami", "5"])
        self.assertEqual(relay.web_target(["website:Hurami"]), ["website: Hurami"])
        owner = self.kh(24)
        self.room.say(owner, "Owner", "/login " + self.room.owner_code)
        self.room.note_ip(web, relay.iphash("10.0.0.9"))
        self.room.say(owner, "Owner", "/ban website: Hurami")
        self.assertTrue(self.room.banned(web))
        fresh = self.kh(25)                      # the same visitor after clearing the browser
        self.room.note_ip(fresh, relay.iphash("10.0.0.9"))
        self.assertTrue(self.room.banned(fresh))
        self.assertFalse(self.room.banned(game))  # the player called Hurami is untouched
        self.room.say(owner, "Owner", "/unban website:Hurami")
        self.assertFalse(self.room.banned(fresh))

    def test_owner_mod_codes_mute_ban(self):
        owner, mod, troll = self.kh(1), self.kh(2), self.kh(3)
        self.room.say(troll, "Troll", "hello")
        self.room.say(mod, "Modder", "hey")
        self.room.say(mod, "Modder", "/mute Troll")                       # not a moderator yet
        self.assertFalse(self.room.muted(troll))
        self.room.say(owner, "Hurami", "/login wrong")
        self.assertEqual(self.room.role(owner), "player")
        self.room.say(owner, "Hurami", "/login " + self.room.owner_code)
        self.assertEqual(self.room.role(owner), "owner")
        self.room.say(owner, "Hurami", "/modcode")
        code = list(self.room.state["codes"])[0]
        private = [l for l in self.room.lines if l["to"] == owner and code in l["text"]]
        self.assertTrue(private)
        self.assertFalse(self.room.visible(mod, 0) and any(code in l["text"] for l in self.room.visible(mod, 0)))
        self.room.say(mod, "Modder", "/login " + code)
        self.assertEqual(self.room.role(mod), "mod")
        self.assertNotIn(code, self.room.state["codes"])                   # one use only
        self.room.say(mod, "Modder", "/mute Troll 10")
        self.assertEqual(self.room.say(troll, "Troll", "spam")["error"], "You are muted for now.")
        self.room.say(mod, "Modder", "/ban Hurami")                         # a mod cannot touch the owner
        self.assertFalse(self.room.banned(owner))
        self.room.say(mod, "Modder", "/ban Troll")
        self.assertTrue(self.room.banned(troll))
        # the ban sticks to the launcher, not the name: a new character on the same launcher is still banned
        self.assertEqual(self.room.say(troll, "Newname", "hi")["error"], "You are banned from this room.")
        self.room.say(owner, "Hurami", "/unban Troll")
        self.assertFalse(self.room.banned(troll))
        state = relay.Room(self.tmp).state
        self.assertIn(mod, state["mods"])


class BridgeTests(unittest.TestCase):
    """The launcher's bridge against a real relay on 127.0.0.1 (no HTTPS here; Caddy adds it on the hub)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.room = relay.Room(os.path.join(self.tmp, "relay"))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), relay.make_handler(self.room))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()

    def make(self, who):
        kit, ashita = os.path.join(self.tmp, who, "kit"), os.path.join(self.tmp, who, "ashita")
        os.makedirs(kit)
        os.makedirs(ashita)
        bridge = stink.Bridge(kit, ashita, url=self.url)
        bridge.start()
        return bridge

    @staticmethod
    def read(path):
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def wait_for(self, path, needle, seconds=8):
        end = time.time() + seconds
        while time.time() < end:
            if os.path.exists(path) and needle in self.read(path):
                return True
            time.sleep(0.1)
        return False

    def test_two_players_talk(self):
        a, b = self.make("a"), self.make("b")
        try:
            self.assertEqual(len(stink.key_for(a.kit)), 32)
            self.assertEqual(stink.key_for(a.kit), a.key)                  # kept, not made again
            with open(a.path("out.txt"), "a") as f:
                f.write("hello|Hurami|\n")
            with open(b.path("out.txt"), "a") as f:
                f.write("hello|Hurami|\n")
            self.assertTrue(self.wait_for(b.path("people.txt"), "#me|Hurami2"))
            self.assertTrue(self.wait_for(a.path("people.txt"), "#me|Hurami\n"))
            with open(a.path("out.txt"), "a") as f:
                f.write("say|Hurami|ASL? |pipe| test\n")
            self.assertTrue(self.wait_for(b.path("in.txt"), "|say|Hurami|ASL? pipe test|"))
            self.assertTrue(self.wait_for(a.path("in.txt"), "|enter|Hurami2|Hurami2 has entered the room.|"))
            self.assertTrue(self.wait_for(b.path("people.txt"), "Hurami2\n"))
            for line in self.read(b.path("in.txt")).splitlines():
                self.assertEqual(line.count("|"), 4, line)
        finally:
            a.stop()
            b.stop()

    def test_no_relay_says_so(self):
        kit, ashita = os.path.join(self.tmp, "c", "kit"), os.path.join(self.tmp, "c", "ashita")
        os.makedirs(kit)
        os.makedirs(ashita)
        bridge = stink.Bridge(kit, ashita, url="http://127.0.0.1:1")
        bridge.start()
        try:
            with open(bridge.path("out.txt"), "a") as f:
                f.write("hello|Hurami|\n")
            self.assertTrue(self.wait_for(bridge.path("in.txt"), "|system||"))
        finally:
            bridge.stop()


class AddonTests(unittest.TestCase):
    """The add-on in LuaJIT with a stand-in Ashita and imgui: it reads in.txt and people.txt, writes out.txt."""

    def test_addon(self):
        try:
            from lupa import luajit21 as lupa
        except ImportError:
            from lupa import lua54 as lupa
        tmp = tempfile.mkdtemp() + "/"
        folder = tmp + "config/addons/stinkshell/"
        os.makedirs(folder)
        with open(folder + "in.txt", "w") as f:
            f.write("1|enter|Hurami2|Hurami2 has entered the room.|0\n2|say|Hurami2|hi|0\n3|say|Hurami|yo|0\n4|sa")
        with open(folder + "people.txt", "w") as f:
            f.write("#me|Hurami\nHurami\nHurami2\n")
        lua = lupa.LuaRuntime()
        lua.execute("""
            events = {}; drawn = {}; printed = {}; INSTALL = @@PATH@@
            addon = {}
            AshitaCore = { GetInstallPath = function() return INSTALL end,
              GetMemoryManager = function() return { GetParty = function() return {
                  GetMemberName = function(self, i) return 'Hurami' end } end } end }
            ashita = { events = { register = function(ev, name, fn) events[ev] = fn end }, fs = {} }
            package.preload['common'] = function() string.args = function(s) local t = {} for w in s:gmatch('%S+') do t[#t+1] = w end return t end end
            local function nop() return false end
            local im = setmetatable({}, { __index = function() return nop end })
            im.Begin = function() return true end
            im.Text = function(t) drawn[#drawn+1] = t end
            im.TextWrapped = im.Text
            im.InputText = function(label, buf) return false end
            package.preload['imgui'] = function() return im end
            print = function(s) printed[#printed+1] = (s:gsub('\\30.', '')) end
        """.replace("@@PATH@@", repr(tmp)))
        with open(os.path.join(KIT, "addons-src", "stinkshell", "stinkshell.lua"), encoding="utf-8") as f:
            lua.execute(f.read())
        # (2.0) the lines go to the chat log like a linkshell; the panel is closed until /stink
        lua.execute("events.load(); events.d3d_present()")
        printed = list(lua.eval("printed").values())
        self.assertEqual(printed, [], "lines already in in.txt at load are not shown again")
        with open(folder + "in.txt", "a") as f:
            f.write("y|0\n5|enter|Kaza|Kaza has entered the room.|0\n6|say|Kaza|hello shell|0\n7|say|Hurami|yo|0\n")
        lua.execute("LAST = -1000")
        lua.execute("events.d3d_present()")
        # (the read happens every 0.5 s; force it)
        lua.execute("for i = 1, 3 do events.d3d_present() end")
        printed = list(lua.eval("printed").values())
        self.assertEqual(list(lua.eval("drawn").values()), [], "the panel is closed by default")
        lua.execute("events.command({ command = '/stink', blocked = false }); events.d3d_present()")
        drawn = list(lua.eval("drawn").values())
        self.assertIn("<Hurami2>", drawn)
        self.assertIn("hi", drawn)
        self.assertIn("Hurami2 has entered the room.", drawn)
        self.assertIn("Members", drawn)
        self.assertIn("2 online", drawn)
        self.assertNotIn("sa", drawn)                                     # a half-written line waits
        with open(folder + "out.txt") as f:
            self.assertEqual(f.read(), "hello|Hurami|\n")
        lua.execute("""
            events.command({ command = '/sl hey |all| \\1x', blocked = false })
        """)
        with open(folder + "out.txt") as f:
            self.assertEqual(f.read().splitlines()[-1], "say|Hurami|hey all x")


class AddonLogTests(unittest.TestCase):
    """(2.0) Shell lines in the chat log: linkshell style, own colour, settings kept, history bursts trimmed."""

    def run_addon(self, in_lines, commands=(), settings=None):
        try:
            from lupa import luajit21 as lupa
        except ImportError:
            from lupa import lua54 as lupa
        tmp = tempfile.mkdtemp() + "/"
        folder = tmp + "config/addons/stinkshell/"
        os.makedirs(folder)
        open(folder + "in.txt", "w").close()
        with open(folder + "people.txt", "w") as f:
            f.write("#me|Hurami\nHurami\nKaza\n")
        if settings:
            with open(folder + "settings.txt", "w") as f:
                f.write(settings)
        lua = lupa.LuaRuntime()
        lua.execute("""
            events = {}; printed = {}; INSTALL = @@PATH@@; CLOCK = 0
            os.clock = function() CLOCK = CLOCK + 1; return CLOCK end
            addon = {}
            AshitaCore = { GetInstallPath = function() return INSTALL end,
              GetMemoryManager = function() return { GetParty = function() return {
                  GetMemberName = function(self, i) return 'Hurami' end } end } end }
            ashita = { events = { register = function(ev, name, fn) events[ev] = fn end }, fs = {} }
            package.preload['common'] = function() string.args = function(s) local t = {} for w in s:gmatch('%S+') do t[#t+1] = w end return t end end
            package.preload['imgui'] = function() error('no imgui') end
            print = function(s) printed[#printed+1] = s end
        """.replace("@@PATH@@", repr(tmp)))
        with open(os.path.join(KIT, "addons-src", "stinkshell", "stinkshell.lua"), encoding="utf-8") as f:
            lua.execute(f.read())
        lua.execute("events.load()")
        for c in commands:
            lua.execute("events.command({ command = %r, blocked = false })" % c)
        with open(folder + "in.txt", "a") as f:
            f.write("".join(l + "\n" for l in in_lines))
        lua.execute("events.d3d_present(); events.d3d_present()")
        out = list(lua.eval("printed").values())
        plain = [__import__("re").sub("\x1e.", "", s) for s in out]
        return out, plain, folder

    def test_linkshell_lines(self):
        out, plain, _ = self.run_addon(["1|say|Kaza|hello|0", "2|say|Hurami|yo|0", "3|enter|Tasou|Tasou has entered the room.|0",
                                        "4|hardcore||Hurami reached 75 (Iron)|0"])
        self.assertEqual(plain, ["[Stinkshell] <Kaza> hello", "[Stinkshell] <Hurami> yo",
                                 "[Stinkshell] Hurami reached 75 (Iron)"])
        self.assertIn("\x1e\x50", out[0])                                # pale green pearl by default
        self.assertIn("\x1e\x01<Hurami>", out[1])                         # your own name in white

    def test_history_burst_trimmed(self):
        lines = ["%d|say|Kaza|line %d|0" % (i, i) for i in range(1, 21)]
        _, plain, _ = self.run_addon(lines)
        self.assertEqual(plain[0], "[Stinkshell] 14 earlier line(s) on the shell: /stink to read them.")
        self.assertEqual(plain[1:], ["[Stinkshell] <Kaza> line %d" % i for i in range(15, 21)])

    def test_settings(self):
        _, plain, folder = self.run_addon(["1|enter|Tasou|Tasou has entered the room.|0", "2|say|Kaza|hi|0"],
                                          commands=["/stink joins on", "/stink color gold"])
        self.assertIn("[Stinkshell] Tasou has entered the room.", plain)
        with open(folder + "settings.txt") as f:
            self.assertIn("color=gold", f.read())
        out, plain, _ = self.run_addon(["1|say|Kaza|hi|0"], settings="log=0\n")
        self.assertEqual(plain, [])


class QuickTalkTests(unittest.TestCase):
    """(2.2) Alt+L quick talk like the game's Ctrl+L: bound at load, changeable, the game's chat line gets "/sl "."""

    def test_bind_and_talk(self):
        try:
            from lupa import luajit21 as lupa
        except ImportError:
            from lupa import lua54 as lupa
        tmp = tempfile.mkdtemp() + "/"
        os.makedirs(tmp + "config/addons/stinkshell/")
        lua = lupa.LuaRuntime()
        lua.execute("""
            events = {}; queued = {}; printed = {}; INSTALL = @@PATH@@; OPEN = 0; INPUT = nil; DRAWN = 0
            addon = {}
            local cm = { QueueCommand = function(self, mode, c) queued[#queued+1] = c end,
                         IsInputOpen = function() return OPEN end, SetInputText = function(self, t) INPUT = t end }
            AshitaCore = { GetInstallPath = function() return INSTALL end,
              GetChatManager = function() return cm end,
              GetMemoryManager = function() return { GetParty = function() return {
                  GetMemberName = function(self, i) return 'Hurami' end } end } end }
            ashita = { events = { register = function(ev, name, fn) events[ev] = fn end }, fs = {} }
            package.preload['common'] = function() string.args = function(s) local t = {} for w in s:gmatch('%S+') do t[#t+1] = w end return t end end
            local function nop() return false end
            local im = setmetatable({}, { __index = function() return nop end })
            im.Begin = function() DRAWN = DRAWN + 1; return true end
            package.preload['imgui'] = function() return im end
            print = function(s) printed[#printed+1] = s end
        """.replace("@@PATH@@", repr(tmp)))
        with open(os.path.join(KIT, "addons-src", "stinkshell", "stinkshell.lua"), encoding="utf-8") as f:
            lua.execute(f.read())
        lua.execute("events.load()")
        self.assertEqual(list(lua.eval("queued").values()), ["/bind !l /stink talk"])
        # chat line already open: "/sl " goes straight in, and the panel stays shut
        lua.execute("OPEN = 1; events.command({ command = '/stink talk', blocked = false }); events.d3d_present()")
        self.assertEqual(lua.eval("INPUT"), "/sl ")
        self.assertEqual(lua.eval("DRAWN"), 0, "quick talk never opens the Stinkshell panel")
        # chat line shut: the add-on opens it (here: the game opens it), then fills it in
        lua.execute("OPEN = 0; INPUT = nil; events.command({ command = '/stink talk', blocked = false }); OPEN = 1; events.d3d_present()")
        self.assertEqual(lua.eval("INPUT"), "/sl ")
        lua.execute("events.command({ command = '/stink key ^k', blocked = false })")
        self.assertEqual(list(lua.eval("queued").values())[-2:], ["/unbind !l", "/bind ^k /stink talk"])
        with open(tmp + "config/addons/stinkshell/settings.txt") as f:
            self.assertIn("key=^k", f.read())
        lua.execute("events.command({ command = '/stink key off', blocked = false })")
        self.assertEqual(list(lua.eval("queued").values())[-1], "/unbind ^k")
        lua.execute("events.command({ command = '/stink key x;y', blocked = false })")
        self.assertEqual(list(lua.eval("queued").values())[-1], "/unbind ^k", "a bad key binds nothing")
        self.assertEqual(lua.eval("DRAWN"), 0)


class DiscordTests(unittest.TestCase):
    """(2026-12-07) The #stinkshell channel on Discord: the relay's /discord and the bridge's two directions."""

    def setUp(self):
        sys.path.insert(0, os.path.join(KIT, "dev", "stinkshell"))
        import stinkshell_discord
        self.d = stinkshell_discord
        self.tmp = tempfile.mkdtemp()
        self.room = relay.Room(self.tmp)

    def test_relay_discord_lines(self):
        self.assertEqual(self.room.discord_say("123", "Bob Smith!", "hello from discord"), {"ok": True})
        line = self.room.lines[-1]
        self.assertEqual((line["kind"], line["screen"], line["text"]), ("say", "discord: BobSmith", "hello from discord"))
        self.assertNotIn("discord: BobSmith", self.room.people(), "Discord people are not listed as in the room")
        self.assertEqual(self.room.discord_say("123", "Bob", "/login x"), {"error": "No commands from Discord."})
        # a moderator mutes them by the shown name; the mute sticks to the account even under another name
        self.room.state["owner"] = relay.keyhash("%032x" % 9)
        self.room.say(relay.keyhash("%032x" % 9), "Hurami", "/mute discord: BobSmith 10")
        self.assertEqual(self.room.discord_say("123", "Bobby", "still here?"), {"error": "muted"})
        self.assertEqual(self.room.discord_say("456", "Bob Smith!", "hi")["ok"], True)
        self.assertEqual(self.room.lines[-1]["screen"], "discord: BobSmith2")

    def test_relay_discord_needs_the_bridge(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), relay.make_handler(self.room))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.server_address[1]
        import json, urllib.request

        def post(headers):
            body = json.dumps({"user": "77", "name": "Kaza", "text": "hey"}).encode()
            h = {"Content-Type": "application/json", "X-Stink-Key": "%032x" % 5}
            h.update(headers)
            req = urllib.request.Request(f"http://127.0.0.1:{port}/discord", data=body, method="POST", headers=h)
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    return r.status
            except urllib.error.HTTPError as e:
                return e.code
        try:
            self.assertEqual(post({}), 403)
            self.assertEqual(post({"X-Stink-Bridge": "wrong"}), 403)
            self.assertEqual(post({"X-Stink-Bridge": self.room.bridge_code, "X-Forwarded-For": "1.2.3.4"}), 403)
            self.assertEqual(post({"X-Stink-Bridge": self.room.bridge_code}), 200)
            self.assertEqual(self.room.lines[-1]["screen"], "discord: Kaza")
        finally:
            server.shutdown()

    def test_shell_to_discord(self):
        d = self.d
        self.assertEqual(d.to_discord({"kind": "say", "screen": "Hurami", "text": "yo @everyone"}),
                         {"content": "yo @everyone", "username": "Hurami (in game)", "allowed_mentions": {"parse": []}})
        self.assertEqual(d.to_discord({"kind": "say", "screen": "mobile: Bob", "text": "hi"})["username"], "mobile: Bob")
        self.assertEqual(d.to_discord({"kind": "say", "screen": "website: Bob", "text": "hi"})["username"], "website: Bob")
        self.assertIsNone(d.to_discord({"kind": "say", "screen": "discord: Bob", "text": "hi"}), "no echo")
        self.assertIsNone(d.to_discord({"kind": "enter", "screen": "Bob", "text": "Bob has entered the room."}))
        posted = []
        lines = [{"seq": 5, "kind": "say", "screen": "Hurami", "text": "a"},
                 {"seq": 6, "kind": "say", "screen": "discord: Kaza", "text": "b"},
                 {"seq": 7, "kind": "leave", "screen": "X", "text": "X has left the room."}]
        since = d.shell_step("r", "k", 4, "https://discord.com/api/webhooks/x",
                             poll=lambda r, k, s: {"seq": 7, "lines": lines}, post=lambda u, b: posted.append(b))
        self.assertEqual(since, 7)
        self.assertEqual([b["content"] for b in posted], ["a"])

    def test_discord_to_shell(self):
        d = self.d
        msg = {"id": "10", "type": 0, "content": "hi <@42> <:chocobo:99> \u00e9t\u00e9", "author": {"id": "7", "username": "kaza"},
               "mentions": [{"id": "42", "global_name": "Hurami"}], "attachments": [{"id": "1"}]}
        self.assertEqual(d.from_discord(msg), ("7", "kaza", "hi @Hurami :chocobo: t [picture]"))
        self.assertIsNone(d.from_discord(dict(msg, webhook_id="1")), "our own webhook posts are skipped")
        self.assertIsNone(d.from_discord(dict(msg, author={"id": "8", "bot": True})))
        self.assertEqual(d.from_discord(dict(msg, content="x" * 300, attachments=[]))[2], "x" * 197 + "...")
        sent = []
        pages = {"/channels/5/messages?limit=1": [{"id": "100"}],
                 "/channels/5/messages?after=100&limit=50": [
                     {"id": "102", "content": "second", "author": {"id": "1", "global_name": "B"}},
                     {"id": "101", "content": "first", "author": {"id": "1", "global_name": "B"}}]}
        get = lambda path, token: pages.get(path, [])
        last = d.discord_step("5", "t", "", lambda *a: sent.append(a), get=get)
        self.assertEqual((last, sent), ("100", []), "the first start does not replay old messages")
        last = d.discord_step("5", "t", last, lambda *a: sent.append(a), get=get)
        self.assertEqual(last, "102")
        self.assertEqual([a[2] for a in sent], ["first", "second"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
