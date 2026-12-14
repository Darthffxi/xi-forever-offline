import os, sys, json, tempfile, unittest, zipfile, struct
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
import launcher_dlss5 as d

def fake_dll(path, machine=0x8664):
    b = bytearray(512); b[:2] = b"MZ"; b[0x3C:0x40] = struct.pack("<I", 0x80)
    b[0x80:0x84] = b"PE\0\0"; b[0x84:0x86] = struct.pack("<H", machine)
    open(path, "wb").write(bytes(b))

class T(unittest.TestCase):
    def test_cards(self):
        self.assertEqual(d.card_class("NVIDIA GeForce RTX 5070 Ti"), "rtx50")
        self.assertEqual(d.card_class("NVIDIA GeForce RTX 4060 Laptop GPU"), "rtx2040")
        self.assertEqual(d.card_class("NVIDIA GeForce RTX 2080 SUPER"), "rtx2040")
        self.assertEqual(d.card_class("NVIDIA RTX A4000"), "other_rtx")
        self.assertEqual(d.card_class("NVIDIA GeForce GTX 1080"), "none")
        self.assertEqual(d.card_class("AMD Radeon RX 7900 XTX"), "none")
        self.assertEqual(d.best_class(["Intel(R) UHD Graphics", "NVIDIA GeForce RTX 3060 Laptop GPU"]), "rtx2040")
        self.assertEqual(d.best_class([]), "none")
        self.assertTrue(d.needs_modified("rtx2040")); self.assertFalse(d.needs_modified("rtx50"))
    def test_dlls(self):
        t = tempfile.mkdtemp()
        a, b = os.path.join(t, "nvngx_dlss.dll"), os.path.join(t, "nvngx_dlssnr.dll")
        fake_dll(a); fake_dll(b)
        self.assertTrue(d.is_x64_dll(a))
        p, n = d.check_dlls("none", a, b); self.assertTrue(p)
        p, n = d.check_dlls("rtx2040", a, None); self.assertIn("Pick your nvngx_dlssnr.dll.", p)
        p, n = d.check_dlls("rtx2040", b, a); self.assertTrue(any("not nvngx" in x for x in p))
        fake_dll(b, 0x14C); p, n = d.check_dlls("rtx50", a, b); self.assertTrue(any("64-bit" in x for x in p))
        fake_dll(b)
        d.DLSSNR_ORIGINAL.add(d.sha256(b)); p, n = d.check_dlls("rtx2040", a, b)
        self.assertTrue(any("NVIDIA's original" in x for x in p))
        p, n = d.check_dlls("rtx50", a, b); self.assertFalse(p)
        d.DLSSNR_ORIGINAL.discard(d.sha256(b)); d.DLSSNR_MODIFIED.add(d.sha256(b))
        p, n = d.check_dlls("rtx2040", a, b); self.assertFalse(p); self.assertIn("right for your card", n[0])
    def test_switch(self):
        kit, boot = tempfile.mkdtemp(), tempfile.mkdtemp()
        open(os.path.join(boot, "dlss5-feed.cfg"), "w").write("enabled=1\nmode=2\n")
        d.save_state(kit, {"bootloader": boot, "enabled": True})
        d.set_enabled(kit, False)
        self.assertEqual(open(os.path.join(boot, "dlss5-feed.cfg")).read(), "enabled=0\nmode=2\n")
        self.assertFalse(d.load_state(kit)["enabled"])
        d.set_enabled(kit, True)
        self.assertTrue(open(os.path.join(boot, "dlss5-feed.cfg")).read().startswith("enabled=1"))
        self.assertFalse(d.set_enabled(tempfile.mkdtemp(), True))
    def test_unpack(self):
        t = tempfile.mkdtemp(); z = os.path.join(t, "x.zip")
        with zipfile.ZipFile(z, "w") as f: f.writestr("evil/../x.txt", "x")
        self.assertRaises(ValueError, d.unpack, z, t)
        with zipfile.ZipFile(z, "w") as f:
            for rel in d.KNOWN_GOOD: f.writestr("FFXI-DLSS5-Clarity-%s/%s" % (d.VERSION, rel), "not it")
        self.assertRaises(ValueError, d.unpack, z, t)
class G(unittest.TestCase):
    def test_graphics(self):
        ok = {"bg_w": 4096, "bg_h": 4096, "screen_w": 2560, "screen_h": 1440}
        self.assertIsNone(d.graphics_problem(ok))
        self.assertIn("square", d.graphics_problem(dict(ok, bg_h=2304)))
        self.assertIn("same size", d.graphics_problem({"bg_w": 1920, "bg_h": 1920, "screen_w": 1920, "screen_h": 1920}))


class Remove(unittest.TestCase):
    """(2026-12-10, lilibun: "Changed since installation, restore stopped without writes") files rewritten at run time
    are put back as installed before Clarity's Restore; files already deleted by hand let the launcher forget DLSS 5."""
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.boot, self.game, self.pkg, self.bak = (os.path.join(self.t, n) for n in ("boot", "game", "pkg", "bak"))
        for p in (self.boot, os.path.join(self.boot, "host64"), self.game, os.path.join(self.pkg, "payload"), self.bak):
            os.makedirs(p, exist_ok=True)
        files = {"FFXI-Clarity.ini": b"[clarity]\nmode=1\n", "host64/OptiScaler.ini": b"[os]\nx=1\n", "dlss5-feed.cfg": b"enabled=1\n"}
        recs = []
        for rel, data in files.items():
            open(os.path.join(self.boot, *rel.split("/")), "wb").write(data)
            recs.append({"Path": rel.replace("/", "\\"), "Before": None, "After": d.sha256(os.path.join(self.boot, *rel.split("/")))})
        open(os.path.join(self.game, "d3d8.dll"), "wb").write(b"wrapper")
        game_rec = {"Dir": self.game, "Files": [{"Path": "d3d8.dll", "Before": None, "After": d.sha256(os.path.join(self.game, "d3d8.dll"))}]}
        with open(os.path.join(self.bak, "receipt.json"), "w", encoding="utf-8-sig") as f:
            json.dump({"Target": self.boot, "Files": recs, "Game": game_rec}, f)
        # the package keeps the shipped originals (payload\...); the config file is made at install, not shipped
        open(os.path.join(self.pkg, "payload", "FFXI-Clarity.ini"), "wb").write(files["FFXI-Clarity.ini"])
        open(os.path.join(self.pkg, "payload", "d3d8.dll"), "wb").write(b"wrapper")
        self.state = {"bootloader": self.boot, "package": self.pkg, "backup": self.bak}

    def test_snapshot_and_payload(self):
        snap = os.path.join(self.boot, d.SNAP_DIR)
        os.makedirs(os.path.join(snap, "host64"), exist_ok=True)
        open(os.path.join(snap, "host64", "OptiScaler.ini"), "wb").write(b"[os]\nx=1\n")    # as installed
        open(os.path.join(self.boot, "FFXI-Clarity.ini"), "wb").write(b"[clarity]\nmode=7\n")  # rewritten in play
        open(os.path.join(self.boot, "host64", "OptiScaler.ini"), "wb").write(b"[os]\nx=9\n")
        open(os.path.join(self.game, "d3d8.dll"), "wb").write(b"changed")
        fixed, bad, missing = d.repair_for_restore(self.state, log=lambda *_: None)
        self.assertEqual((fixed, bad, missing), (3, [], []))
        self.assertEqual(open(os.path.join(self.boot, "FFXI-Clarity.ini"), "rb").read(), b"[clarity]\nmode=1\n")
        self.assertEqual(open(os.path.join(self.game, "d3d8.dll"), "rb").read(), b"wrapper")
        self.assertEqual(d.repair_for_restore(self.state, log=lambda *_: None), (0, [], []))   # all as installed now

    def test_no_copy_and_deleted(self):
        open(os.path.join(self.boot, "dlss5-feed.cfg"), "wb").write(b"enabled=0\n")             # no copy matches
        os.remove(os.path.join(self.boot, "host64", "OptiScaler.ini"))                           # deleted by hand
        fixed, bad, missing = d.repair_for_restore(self.state, log=lambda *_: None)
        self.assertEqual((bad, missing), (["dlss5-feed.cfg"], ["host64/OptiScaler.ini"]))

    def test_forget_when_deleted_by_hand(self):
        kit = os.path.join(self.t, "kit"); os.makedirs(kit)
        d.save_state(kit, dict(self.state, version=1, card="rtx50", depth=4096, enabled=True))
        for rel in ("FFXI-Clarity.ini", "host64/OptiScaler.ini", "dlss5-feed.cfg"):
            os.remove(os.path.join(self.boot, *rel.split("/")))
        d._run_setup = lambda *a, **k: (_ for _ in ()).throw(AssertionError("Restore must not run"))
        self.assertTrue(d.remove(kit, log=lambda *_: None))
        self.assertIsNone(d.load_state(kit))

    def test_changed_settings_file_is_accepted(self):
        # (2026-12-14, Wizardmanguy) the preset was saved from ReShade's overlay and no copy matches: Remove goes ahead
        open(os.path.join(self.boot, "FFXI-Clarity.ini"), "wb").write(b"[clarity]\nmode=9\n")
        open(os.path.join(self.pkg, "payload", "FFXI-Clarity.ini"), "wb").write(b"other")
        kit = os.path.join(self.t, "kit"); os.makedirs(kit)
        d.save_state(kit, dict(self.state, version=1, card="rtx50", depth=4096, enabled=True))
        ran = []
        d._run_setup = lambda *a, **k: (ran.append(a), (0, ""))[1]
        self.assertTrue(d.remove(kit, log=lambda *_: None))
        self.assertEqual(len(ran), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.bak, "receipt.json.before-xifo")))
        self.assertEqual(d.repair_for_restore(self.state, log=lambda *_: None), (0, [], []))

    def test_changed_binary_still_stops(self):
        open(os.path.join(self.game, "d3d8.dll"), "wb").write(b"changed")
        os.remove(os.path.join(self.pkg, "payload", "d3d8.dll"))
        kit = os.path.join(self.t, "kit"); os.makedirs(kit)
        d.save_state(kit, dict(self.state, version=1, card="rtx50", depth=4096, enabled=True))
        d._run_setup = lambda *a, **k: (_ for _ in ()).throw(AssertionError("Restore must not run"))
        with self.assertRaises(RuntimeError):
            d.remove(kit, log=lambda *_: None)


unittest.main()
