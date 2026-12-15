import os, re, sys, json, tempfile, unittest, zipfile, struct
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
import launcher_dlss5 as d
if not d.IS_WINDOWS:      # a game running on the machine the tests run on is not part of any test (the ones that
    import launcher_dlss5_linux as _dl   # are about a running game set this themselves)
    _dl.running_game = lambda: []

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
        p, n = d.check_dlls("rtx2040", a, None); self.assertEqual(p, [])        # none picked: Install fetches it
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


class LinuxCards(unittest.TestCase):
    """(2026-12-13) Linux has no Win32_VideoController: NVIDIA's driver, nvidia-smi or lspci name the card."""
    def test_sources(self):
        class P:
            def __init__(self, out, code=0): self.stdout, self.returncode = out, code
        info = "Model: \t\t NVIDIA GeForce RTX 4070 SUPER\nIRQ:   140\n"
        real_listdir = os.listdir
        os.listdir = lambda p: ["0000:01:00.0"] if p == "/proc/driver/nvidia/gpus" else real_listdir(p)
        try:
            self.assertEqual(d.linux_cards(read=lambda p: info), ["NVIDIA GeForce RTX 4070 SUPER"])
        finally:
            os.listdir = real_listdir
        no_proc = lambda p: (_ for _ in ()).throw(OSError())
        smi = lambda a, **k: P("NVIDIA GeForce RTX 3060 Laptop GPU\n") if a[0] == "nvidia-smi" else P("")
        names = d.linux_cards(read=no_proc, run=smi)
        if names != ["NVIDIA GeForce RTX 3060 Laptop GPU"]:      # a real /proc/driver/nvidia on this machine
            self.assertTrue(names)
        lspci = ('00:02.0 "VGA compatible controller" "Intel Corporation" "Alder Lake-P GT2 [Iris Xe Graphics]" -r0c "" ""\n'
                 '01:00.0 "3D controller" "NVIDIA Corporation" "AD107M [GeForce RTX 4060 Max-Q / Mobile]" -ra1 "" ""\n'
                 '00:1f.3 "Audio device" "Intel Corporation" "Alder Lake PCH-P High Definition Audio" -r01 "" ""\n')
        run = lambda a, **k: P("", 6) if a[0] == "nvidia-smi" else P(lspci)
        if not os.path.isdir("/proc/driver/nvidia/gpus"):
            names = d.linux_cards(run=run)
            self.assertEqual(names, ["Intel Corporation Iris Xe Graphics", "NVIDIA Corporation GeForce RTX 4060 Max-Q / Mobile"])
            self.assertEqual(d.best_class(names), "rtx2040")


class Signature(unittest.TestCase):
    """(2026-12-13) Get-AuthenticodeSignature's Valid / HashMismatch, done in Python for Linux."""
    def signed_pe(self, path):
        import hashlib
        b = bytearray(1024); b[:2] = b"MZ"; b[0x3C:0x40] = struct.pack("<I", 0x80)
        b[0x80:0x84] = b"PE\0\0"; b[0x84:0x86] = struct.pack("<H", 0x8664)
        opt = 0x80 + 24; b[opt:opt + 2] = struct.pack("<H", 0x20B)
        sec = opt + 112 + 4 * 8
        body = bytes(b)
        blob = d.SPC_INDIRECT_DATA + b"\x30\x0d" + d.DIGEST_OIDS[0][0] + b"\x05\x00\x04\x20"
        cert_at, cert_size = len(body), 8 + len(blob) + 32
        b[sec:sec + 8] = struct.pack("<II", cert_at, cert_size)
        h = hashlib.sha256(bytes(b[:opt + 64]) + bytes(b[opt + 68:sec]) + bytes(b[sec + 8:]))
        open(path, "wb").write(bytes(b) + struct.pack("<IHH", cert_size, 0x200, 2) + blob + h.digest())

    def test_status(self):
        t = tempfile.mkdtemp(); p = os.path.join(t, "nvngx_dlssnr.dll")
        self.signed_pe(p)
        self.assertEqual(d.authenticode_status(p), "Valid")
        data = bytearray(open(p, "rb").read()); data[0x300] ^= 1; open(p, "wb").write(bytes(data))
        self.assertEqual(d.authenticode_status(p), "HashMismatch")
        fake_dll(p); self.assertEqual(d.authenticode_status(p), "NotSigned")
        if not d.IS_WINDOWS:
            self.signed_pe(p); self.assertEqual(d.dlssnr_build(p), "original")
            data = bytearray(open(p, "rb").read()); data[0x300] ^= 1; open(p, "wb").write(bytes(data))
            self.assertEqual(d.dlssnr_build(p), "modified")


class LinuxSetup(unittest.TestCase):
    """(2026-12-13) Clarity's Setup.ps1 Check / Install / Restore, run by launcher_dlss5_linux on Linux."""
    def setUp(self):
        import launcher_dlss5_linux as dl
        self.dl = dl
        self.running, dl.running_game = dl.running_game, lambda: []      # not the game the tester has open
        self.addCleanup(setattr, dl, "running_game", self.running)
        self.t = tempfile.mkdtemp()
        self.boot = os.path.join(self.t, "bootloader"); os.makedirs(self.boot)
        open(os.path.join(self.boot, "xiloader.exe"), "wb").write(b"MZ")
        self.pkg = os.path.join(self.boot, "FFXI-DLSS5-Clarity-%s" % d.VERSION)
        payload = {"d3d8.dll": b"dgvoodoo", "dxgi.dll": b"reshade32", "host64/dxgi.dll": b"reshade64",
                   "host64/winmm.dll": b"optiscaler", "FFXI-Clarity.ini": b"[clarity]\r\n",
                   "ffxi-clarity-shaders/Shaders/DLSS5_Feed.fx": b"// feed"}
        files = {}
        for rel, data in payload.items():
            p = os.path.join(self.pkg, "payload", *rel.split("/")); os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(data); files["payload\\" + rel.replace("/", "\\")] = d.sha256(p)
        os.makedirs(os.path.join(self.pkg, "defaults")); os.makedirs(os.path.join(self.pkg, "Dependencies"))
        open(os.path.join(self.pkg, "defaults", "OptiScaler.ini"), "w").write("[DLSS]\nEnabled=auto\n")
        open(os.path.join(self.pkg, "defaults", "host64-ReShade.ini"), "w").write("[GENERAL]\n")
        open(os.path.join(self.pkg, "defaults", "dlss5-feed.cfg"), "w").write("enabled=1\nhost_window=1\ncast_key=120\n")
        json.dump({"Version": d.VERSION, "Files": files}, open(os.path.join(self.pkg, "manifest.json"), "w"))
        for n in ("nvngx_dlss.dll", "nvngx_dlssnr.dll"):
            fake_dll(os.path.join(self.pkg, "Dependencies", n))
        open(os.path.join(self.boot, "dgVoodoo.conf"), "w").write("[General]\nOutputAPI = d3d9\n[DirectX]\nVRAM = 256\n")

    def run_setup(self, action, **kw):
        return self.dl.run(self.pkg, action, self.boot, **dict({"cards": ["NVIDIA GeForce RTX 4070 SUPER"]}, **kw))

    def test_install_and_restore(self):
        code, out = self.run_setup("Check", depth=4096)
        self.assertEqual(code, 0, out); self.assertNotIn("NEEDED", out)
        before = {n: open(os.path.join(self.boot, n), "rb").read() for n in ("dgVoodoo.conf",)}
        code, out = self.run_setup("Install", depth=4096, depth_given=True)
        self.assertEqual(code, 0, out)
        backup = re.search(r"Installed\. Backup: (.+)", out).group(1).strip()
        b = lambda *p: os.path.join(self.boot, *p)
        self.assertEqual(open(b("d3d8.dll"), "rb").read(), b"dgvoodoo")
        self.assertEqual(open(b("host64", "winmm.dll"), "rb").read(), b"optiscaler")
        self.assertTrue(os.path.isfile(b("host64", "nvngx_dlssnr.dll")))
        dg = open(b("dgVoodoo.conf"), newline="").read()
        self.assertIn("OutputAPI = d3d11_fl11_0", dg); self.assertIn("VRAM=2048", dg)
        rs = open(b("ReShade.ini"), newline="").read()
        self.assertIn("FilterResolutionWidth=4096", rs); self.assertIn("RESHADE_DEPTH_INPUT_IS_REVERSED=0", rs)
        cfg = open(b("dlss5-feed.cfg"), newline="").read()
        self.assertTrue(cfg.endswith("\r\n")); self.assertIn("hold_strength=0.182", cfg); self.assertIn("host_window=1", cfg)
        self.assertIn("Enabled=true", open(b("host64", "OptiScaler.ini")).read())
        # the receipt reads the same as Clarity's own (launcher_dlss5.read_receipt / receipt_files)
        receipt = d.read_receipt(backup)
        rels = sorted(rel for _full, rel, _after in d.receipt_files(receipt, self.boot))
        self.assertIn("host64/winmm.dll", rels); self.assertIn("dgVoodoo.conf", rels)
        self.assertTrue(all(after == d.sha256(full) for full, _rel, after in d.receipt_files(receipt, self.boot)))
        # Restore: a changed file stops it without writes; as installed, everything goes back
        open(b("dlss5-feed.cfg"), "w").write("enabled=0\n")
        code, out = self.run_setup("Restore", backup=backup)
        self.assertEqual(code, 1); self.assertIn("Changed since installation", out)
        self.assertTrue(os.path.isfile(b("d3d8.dll")))
        open(b("dlss5-feed.cfg"), "w", newline="").write(cfg)
        code, out = self.run_setup("Restore", backup=backup)
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(b("d3d8.dll"))); self.assertFalse(os.path.exists(b("host64", "winmm.dll")))
        self.assertEqual(open(b("dgVoodoo.conf"), "rb").read(), before["dgVoodoo.conf"])

    def test_refusals(self):
        code, out = self.run_setup("Install", cards=["NVIDIA GeForce GTX 1080"])
        self.assertEqual(code, 1); self.assertIn("NEEDED: This needs an NVIDIA RTX", out)
        self.assertFalse(os.path.exists(os.path.join(self.boot, "d3d8.dll")))
        self.assertEqual(self.run_setup("Check", cards=["GTX 1080"], skip_gpu=True)[0], 0)
        open(os.path.join(self.boot, "d3d8.dll"), "wb").write(b"some other wrapper")
        code, out = self.run_setup("Check")
        self.assertIn("NEEDED: Existing d3d8.dll is not dgVoodoo", out)
        os.remove(os.path.join(self.boot, "d3d8.dll"))
        open(os.path.join(self.pkg, "payload", "d3d8.dll"), "wb").write(b"tampered")
        code, out = self.run_setup("Check")
        self.assertEqual(code, 1); self.assertIn("Package is damaged", out)

    def test_set_ini(self):
        self.assertEqual(self.dl.set_ini("[A]\nx=1\n[B]\ny=2", "A", "z", "3"), "[A]\r\nx=1\r\nz=3\r\n[B]\r\ny=2")
        self.assertEqual(self.dl.set_ini("[A]\nX = 1", "a", "x", "2"), "[A]\r\nx=2")
        self.assertEqual(self.dl.set_ini("", "A", "x", "1"), "\r\n[A]\r\nx=1")
        self.assertRaises(self.dl.Stop, self.dl.safe_path, self.boot, "..\\x")
        self.assertRaises(self.dl.Stop, self.dl.safe_path, self.boot, "C:\\x")


def fake_cab(files):
    """A one-folder MSZIP cabinet of {name: data}, in 32 KB blocks as Microsoft's are."""
    import zlib
    plain = b"".join(files.values())
    blocks, last = [], b""
    for i in range(0, len(plain), 32768):
        part = plain[i:i + 32768]
        z = zlib.compressobj(9, zlib.DEFLATED, -15, zdict=last) if last else zlib.compressobj(9, zlib.DEFLATED, -15)
        packed = b"CK" + z.compress(part) + z.flush()
        blocks.append(struct.pack("<IHH", 0, len(packed), len(part)) + packed)
        last = part
    entries, at = b"", 0
    for name, data in files.items():
        entries += struct.pack("<IIHHHH", len(data), at, 0, 0, 0, 0x20) + name.encode() + b"\0"
        at += len(data)
    files_at = 36 + 8
    body = b"".join(blocks)
    head = struct.pack("<4sIIIIIBBHHHHH", b"MSCF", 0, files_at + len(entries) + len(body), 0, files_at, 0, 3, 1, 1,
                       len(files), 0, 0, 0)
    return head + struct.pack("<IHH", files_at + len(entries), len(blocks), 1) + entries + body


class FewerFiles(unittest.TestCase):
    """(2026-12-13) One file from the player, not two: nvngx_dlss.dll comes from NVIDIA's own repository when none is
    picked, and a fitting nvngx_dlssnr.dll in the Downloads folder is found."""
    def test_dlss_is_optional(self):
        t = tempfile.mkdtemp(); nr = os.path.join(t, "nvngx_dlssnr.dll"); fake_dll(nr)
        p, n = d.check_dlls("rtx50", "", nr); self.assertFalse(p)
        p, n = d.check_dlls("rtx50", "", ""); self.assertEqual((p, n), ([], []))
        p, n = d.check_dlls("rtx50", os.path.join(t, "missing", "nvngx_dlss.dll"), nr); self.assertTrue(p)     # a picked one is still checked

    def test_fetch_dlss(self):
        import hashlib
        kit = tempfile.mkdtemp(); data = b"MZ NVIDIA's DLSS"; asked = []
        saved, d.DLSS_SHA256 = d.DLSS_SHA256, hashlib.sha256(data).hexdigest().upper()
        self.addCleanup(setattr, d, "DLSS_SHA256", saved)
        fetch = lambda url, timeout=0: asked.append(url) or data
        path = d.fetch_dlss(kit, log=lambda m: None, fetch=fetch)
        self.assertEqual(open(path, "rb").read(), data); self.assertEqual(os.path.basename(path), "nvngx_dlss.dll")
        self.assertTrue(asked[0].startswith("https://github.com/NVIDIA/DLSS/")); self.assertIn(d.DLSS_VERSION, asked[0])
        d.fetch_dlss(kit, log=lambda m: None, fetch=fetch); self.assertEqual(len(asked), 1)                 # kept
        self.assertRaises(RuntimeError, d.fetch_dlss, tempfile.mkdtemp(), log=lambda m: None, fetch=lambda url, timeout=0: b"other")

    def test_fetch_dlssnr(self):
        import hashlib, io
        def packed(data, name="x/nvngx_dlssnr.dll"):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr(name, data)
            return buf.getvalue()
        sha = lambda b: hashlib.sha256(b).hexdigest().upper()
        dll = b"MZ the relighting model"; z = packed(dll); asked = []
        saved = dict(d.DLSSNR_PUBLIC); self.addCleanup(d.DLSSNR_PUBLIC.update, saved)
        d.DLSSNR_PUBLIC["modified"] = (saved["modified"][0], sha(z), sha(dll), 1)
        fetch = lambda url, timeout=0: asked.append(url) or z
        kit = tempfile.mkdtemp()
        path = d.fetch_dlssnr(kit, "rtx2040", log=lambda m: None, fetch=fetch)
        self.assertEqual(open(path, "rb").read(), dll); self.assertEqual(asked, [saved["modified"][0]])
        self.assertEqual(os.listdir(os.path.dirname(path)), ["nvngx_dlssnr.dll"])                    # the zip is not kept
        d.fetch_dlssnr(kit, "rtx2040", log=lambda m: None, fetch=fetch); self.assertEqual(len(asked), 1)   # kept
        # a zip with the right checksum but another DLL inside is refused, and nothing is left behind
        other = packed(b"MZ something else"); d.DLSSNR_PUBLIC["modified"] = (saved["modified"][0], sha(other), sha(dll), 1)
        kit2 = tempfile.mkdtemp()
        self.assertRaises(RuntimeError, d.fetch_dlssnr, kit2, "rtx2040", log=lambda m: None, fetch=lambda url, timeout=0: other)
        self.assertEqual(os.listdir(os.path.join(kit2, "downloads", "dlss5", "dlssnr-modified")), [])
        # a wrong zip never gets unpacked
        self.assertRaises(RuntimeError, d.fetch_dlssnr, tempfile.mkdtemp(), "rtx2040", log=lambda m: None, fetch=lambda url, timeout=0: b"x")

    def test_which_file_for_which_card(self):
        self.assertEqual([d.dlssnr_kind(c) for c in ("rtx50", "rtx2040", "other_rtx")], ["original", "modified", "modified"])
        self.assertIn("not from NVIDIA", d.dlssnr_question("rtx2040")); self.assertNotIn("modified", d.dlssnr_question("rtx50"))
        for kind, (url, zip_sha, dll_sha, mb) in d.DLSSNR_PUBLIC.items():
            self.assertTrue(url.startswith("https://" + d.DLSSNR_HOST + "/releases/download/")); self.assertEqual((len(zip_sha), len(dll_sha)), (64, 64))
        self.assertIn(d.DLSSNR_PUBLIC["modified"][2], d.DLSSNR_MODIFIED); self.assertIn(d.DLSSNR_PUBLIC["original"][2], d.DLSSNR_ORIGINAL)



class LinuxDriver(unittest.TestCase):
    """(2026-12-13) DLSS 5's relighting needs NVIDIA's 615 driver or newer on Linux; an older one is said, not refused."""
    def test_version(self):
        proc = "NVRM version: NVIDIA UNIX Open Kernel Module for x86_64  620.73.04  Release Build  (dvs-builder)  Sat Nov 14\nGCC version:  gcc 15.2.0\n"
        self.assertEqual(d.linux_driver(read=lambda p: proc), "620.73.04")
        self.assertEqual(d.linux_driver(read=lambda p: "NVRM version: NVIDIA UNIX x86_64 Kernel Module  595.112.07  Thu\n"), "595.112.07")
        def missing(path):
            raise OSError(path)
        class P:
            returncode, stdout = 0, "615.78.08\n"
        self.assertEqual(d.linux_driver(read=missing, run=lambda *a, **k: P()), "615.78.08")
        def no_tool(*a, **k):
            raise FileNotFoundError("nvidia-smi")
        self.assertEqual(d.linux_driver(read=missing, run=no_tool), "")

    def test_note(self):
        self.assertIn("595.112.07", d.driver_note("595.112.07")); self.assertIn("615", d.driver_note("595.112.07"))
        for fine in ("615.71.09", "620.73.04", "", "unknown"):
            self.assertEqual(d.driver_note(fine), "")


class LinuxProton(unittest.TestCase):
    """(2026-12-13) What DLSS 5 needs from Proton on Linux: Wine's names hidden from dgVoodoo, Microsoft's shader
    compiler in the prefix, the feeder with pull request 162; all of it undone by Remove."""
    def setUp(self):
        import hashlib
        import launcher_dlss5_linux as dl
        self.dl, self.sha = dl, lambda b: hashlib.sha256(b).hexdigest().upper()
        self.kit = tempfile.mkdtemp()
        self.proton = os.path.join(self.kit, "proton", "GE-Proton11-15")
        self.wine = os.path.join(self.proton, dl.WINE_PROGRAMS); os.makedirs(self.wine)
        self.files = {"ntdll.dll": b"MZ..wine_get_build_id\0wine_get_host_version\0wine_get_version\0..",
                      "kernel32.dll": b"MZ wine_get_unix_file_name\0 imports wine_get_version", "d3d8.dll": b"MZ nothing here",
                      "d3dcompiler_47.dll": b"MZ wine's own compiler"}
        for n, b in self.files.items():
            open(os.path.join(self.wine, n), "wb").write(b)
        os.chmod(os.path.join(self.wine, "ntdll.dll"), 0o444)           # Proton's files are read-only
        self.prefix = os.path.join(self.kit, "prefix")
        self.sys = os.path.join(self.prefix, "drive_c", "windows", "syswow64"); os.makedirs(self.sys)
        open(os.path.join(self.sys, "d3dcompiler_47.dll"), "wb").write(self.files["d3dcompiler_47.dll"])
        self.saved = {k: getattr(dl, k) for k in ("COMPILER_SHA256", "COMPILER_CAB_SHA256", "FEEDER_FILES")}

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(self.dl, k, v)

    def read(self, name):
        return open(os.path.join(self.wine, name), "rb").read()

    def test_names_hidden_and_shown(self):
        dl = self.dl
        self.assertEqual(dl.hide_wine_names(self.proton), 2)
        self.assertNotIn(b"wine_get_", self.read("ntdll.dll")); self.assertIn(b"wine_gex_version", self.read("ntdll.dll"))
        self.assertEqual(len(self.read("ntdll.dll")), len(self.files["ntdll.dll"]))
        self.assertIn(b"imports wine_gex_version", self.read("kernel32.dll"))      # who asks for a name asks for the new one
        self.assertEqual(self.read("d3d8.dll"), self.files["d3d8.dll"])
        self.assertEqual(os.stat(os.path.join(self.wine, "ntdll.dll")).st_mode & 0o777, 0o444)
        self.assertEqual(dl.hide_wine_names(self.proton), 0)                       # once
        self.assertEqual(dl.show_wine_names(self.proton), 2)
        for n, b in self.files.items():
            self.assertEqual(self.read(n), b)
        self.assertFalse(os.path.exists(os.path.join(self.proton, dl.PROTON_STAMP)))
        self.assertEqual(dl.show_wine_names(self.proton), 0)

    def test_cut_off_run_is_finished(self):
        dl = self.dl; real = dl._swap_names; calls = []
        def fails_on_second(path, old, new):
            calls.append(path)
            if len(calls) == 2:
                raise OSError("disk full")
            return real(path, old, new)
        dl._swap_names = fails_on_second; self.addCleanup(setattr, dl, "_swap_names", real)
        self.assertRaises(OSError, dl.hide_wine_names, self.proton)                # half and half now, stamp says not done
        dl._swap_names = real
        self.assertGreaterEqual(dl.hide_wine_names(self.proton), 1)                # the next PLAY finishes it
        for n in ("ntdll.dll", "kernel32.dll"):
            self.assertNotIn(b"wine_get_", self.read(n))
        self.assertEqual(dl.hide_wine_names(self.proton), 0)
        self.assertEqual(dl.show_wine_names(self.proton), 2)
        for n, b in self.files.items():
            self.assertEqual(self.read(n), b)

    def test_damaged_or_old_stamp(self):
        dl = self.dl; stamp = os.path.join(self.proton, dl.PROTON_STAMP)
        self.assertEqual(dl.hide_wine_names(self.proton), 2)
        open(stamp, "w").write("{\"fil")                                           # cut off while being written
        self.assertEqual(dl.hide_wine_names(self.proton), 0)                       # nothing left to hide; stamp is whole again
        self.assertTrue(json.load(open(stamp))["done"])
        open(stamp, "w").write("")
        self.assertEqual(dl.show_wine_names(self.proton), 2)                       # ...and a damaged one still undoes all
        for n, b in self.files.items():
            self.assertEqual(self.read(n), b)
        dl.hide_wine_names(self.proton); json.dump({"files": ["ntdll.dll"]}, open(stamp, "w"))   # a stamp from the first build
        self.assertEqual(dl.hide_wine_names(self.proton), 0); self.assertEqual(dl.show_wine_names(self.proton), 2)

    def test_lost_stamp(self):
        dl = self.dl
        dl.hide_wine_names(self.proton); os.remove(os.path.join(self.proton, dl.PROTON_STAMP))
        self.assertEqual(dl.hide_wine_names(self.proton), 0)                       # ours: taken up again, no error
        self.assertEqual(dl.show_wine_names(self.proton), 2)

    def test_play_survives_a_failed_preparation(self):
        dl = self.dl; real = dl._swap_names; said = []
        dl._swap_names = lambda path, old, new: (_ for _ in ()).throw(OSError("read-only")) if old == dl.WINE_NAME else real(path, old, new)
        self.addCleanup(setattr, dl, "_swap_names", real)
        dl.prepare_proton(self.kit, self.proton, self.prefix, True, log=said.append, fetch=lambda url, timeout=0: b"")
        self.assertTrue(any("won't work this time" in s for s in said))
        self.assertFalse(os.path.exists(os.path.join(self.proton, dl.PROTON_STAMP)))
        for n, b in self.files.items():
            self.assertEqual(self.read(n), b)

    def test_cab_member(self):
        big = os.urandom(50000) + b"A" * 40000           # three blocks, the later ones leaning on the earlier
        cab = fake_cab({"first": b"x" * 7000, "wanted": big, "last": b"tail"})
        self.assertEqual(self.dl.cab_member(cab, "wanted"), big)
        self.assertEqual(self.dl.cab_member(cab, "last"), b"tail")
        self.assertRaises(ValueError, self.dl.cab_member, cab, "missing")
        self.assertRaises(ValueError, self.dl.cab_member, b"PK" + cab[2:], "wanted")

    def compiler(self):
        dll = b"MZ Microsoft's compiler" * 3000
        cab = fake_cab({"cat": b"c" * 100, self.dl.COMPILER_MEMBER: dll})
        self.dl.COMPILER_SHA256, self.dl.COMPILER_CAB_SHA256 = self.sha(dll), self.sha(cab).lower()
        return dll, cab

    def test_compiler(self):
        dl = self.dl
        dll, cab = self.compiler()
        asked = []
        fetch = lambda url, timeout=0: asked.append(url) or cab
        target = os.path.join(self.sys, "d3dcompiler_47.dll")
        self.assertTrue(dl.ensure_compiler(self.kit, self.prefix, log=lambda m: None, fetch=fetch))
        self.assertEqual(open(target, "rb").read(), dll); self.assertEqual(asked, [dl.COMPILER_URL])
        self.assertFalse(dl.ensure_compiler(self.kit, self.prefix, log=lambda m: None, fetch=fetch))
        open(target, "wb").write(b"Proton put its own back")
        self.assertTrue(dl.ensure_compiler(self.kit, self.prefix, log=lambda m: None, fetch=fetch))
        self.assertEqual(len(asked), 1)                                            # from the kept copy
        self.assertTrue(dl.restore_compiler(self.prefix, self.proton))
        self.assertEqual(open(target, "rb").read(), self.files["d3dcompiler_47.dll"])
        self.assertFalse(dl.restore_compiler(self.prefix, self.proton))            # not ours: left alone

    def test_compiler_wrong_download(self):
        dl = self.dl
        _dll, cab = self.compiler()
        self.assertRaises(RuntimeError, dl.ensure_compiler, self.kit, self.prefix, log=lambda m: None,
                          fetch=lambda url, timeout=0: cab + b"!")
        self.assertEqual(open(os.path.join(self.sys, "d3dcompiler_47.dll"), "rb").read(), self.files["d3dcompiler_47.dll"])

    def test_helper_window_parked(self):
        boot = tempfile.mkdtemp(); cfg = os.path.join(boot, "dlss5-feed.cfg")
        self.assertFalse(self.dl.park_window(boot))                                     # no file yet
        open(cfg, "w", newline="").write("enabled=1\r\nhost_window=1\r\nhost_gpu_priority=0\r\n")
        self.assertTrue(self.dl.park_window(boot))
        self.assertEqual(open(cfg, newline="").read(), "enabled=1\r\nhost_window=0\r\nhost_gpu_priority=0\r\n")
        self.assertFalse(self.dl.park_window(boot))
        open(cfg, "w", newline="").write("host_window=2\r\n"); self.assertFalse(self.dl.park_window(boot))   # another choice stays

    def test_feeder(self):
        dl = self.dl
        data = {"dlss5-feed.addon32": b"addon with CPU sync", "dlss5-feed-host64.exe": b"host with CPU sync"}
        dl.FEEDER_FILES = {n: (dl.FEEDER_FILES[n][0], self.sha(b)) for n, b in data.items()}
        asked = []
        fetch = lambda url, timeout=0: asked.append(url) or data[url.rsplit("/", 1)[1]]
        folder = dl.fetch_feeder(self.kit, log=lambda m: None, fetch=fetch)
        self.assertEqual(len(asked), 2); self.assertTrue(all(dl.FEEDER_REPO in u and dl.FEEDER_TAG in u for u in asked))
        dl.fetch_feeder(self.kit, log=lambda m: None, fetch=fetch)
        self.assertEqual(len(asked), 2)                                            # kept
        self.assertRaises(RuntimeError, dl.fetch_feeder, tempfile.mkdtemp(), log=lambda m: None,
                          fetch=lambda url, timeout=0: b"something else")
        boot = os.path.join(self.kit, "bootloader"); os.makedirs(os.path.join(boot, "host64"))
        open(os.path.join(boot, "dlss5-feed.addon32"), "wb").write(b"Clarity's")
        open(os.path.join(boot, "dlss5-feed.cfg"), "wb").write(b"enabled=1\r\nwine_cpu_sync=0\r\nmode=2")
        dl.apply_feeder(boot, folder)
        self.assertEqual(open(os.path.join(boot, "dlss5-feed.addon32"), "rb").read(), data["dlss5-feed.addon32"])
        self.assertEqual(open(os.path.join(boot, "host64", "dlss5-feed-host64.exe"), "rb").read(), data["dlss5-feed-host64.exe"])
        self.assertEqual(open(os.path.join(boot, "dlss5-feed.cfg"), "rb").read(), b"enabled=1\r\nmode=2\r\nwine_cpu_sync=1\r\n")
        self.assertFalse(dl.set_cpu_sync(boot))

    def test_prepare_proton(self):
        dl = self.dl
        dll, cab = self.compiler()
        said = []
        dl.prepare_proton(self.kit, self.proton, self.prefix, True, log=said.append, fetch=lambda url, timeout=0: cab)
        self.assertIn(b"wine_gex_version", self.read("ntdll.dll"))
        self.assertEqual(open(os.path.join(self.sys, "d3dcompiler_47.dll"), "rb").read(), dll)
        def offline(url, timeout=0):
            raise OSError("no network")
        os.remove(os.path.join(self.kit, "downloads", "dlss5", "d3dcompiler_47.dll"))
        open(os.path.join(self.sys, "d3dcompiler_47.dll"), "wb").write(b"Proton's again")
        dl.prepare_proton(self.kit, self.proton, self.prefix, True, log=said.append, fetch=offline)    # PLAY goes on
        self.assertIn("could not be fetched", said[-1])
        open(os.path.join(self.sys, "d3dcompiler_47.dll"), "wb").write(dll)
        dl.prepare_proton(self.kit, self.proton, self.prefix, False, log=said.append)                 # removed
        for n, b in self.files.items():
            self.assertEqual(self.read(n), b)
        self.assertEqual(open(os.path.join(self.sys, "d3dcompiler_47.dll"), "rb").read(), self.files["d3dcompiler_47.dll"])

class ChatAi(unittest.TestCase):
    """While DLSS 5 is on the chat AI stays off the card (session_rates)."""

    def kit(self, state):
        kit = tempfile.mkdtemp()
        if state is not None:
            d.save_state(kit, state)
        return kit

    def test_on_small_card(self):
        rates, kept = d.session_rates(self.kit({"enabled": True}), {"crowds_chat_ai": True, "bots": True}, memory=12282)
        self.assertEqual((rates["crowds_chat_ai"], rates["squad_chat_written"]), (False, True))
        self.assertEqual(kept, {"crowds_chat_ai": True, "squad_chat_written": False})
        import launcher_core as core
        self.assertFalse(core.needs_ai(rates))

    def test_left_alone(self):
        mine = {"crowds_chat_ai": True}
        for kit, memory in ((self.kit(None), 12282), (self.kit({"enabled": False}), 12282), (self.kit({"enabled": True}), 24564)):
            self.assertEqual(d.session_rates(kit, mine, memory=memory), (mine, {}))

    def test_unknown_card_counts_as_small(self):
        self.assertTrue(d.session_rates(self.kit({"enabled": True}), {}, memory=0)[1])

    def test_own_choice_wins(self):
        mine = {"crowds_chat_ai": True}
        self.assertEqual(d.session_rates(self.kit({"enabled": True, "keep_ai": True}), mine, memory=12282), (mine, {}))
        self.assertTrue(d.session_rates(self.kit({"enabled": True, "keep_ai": False}), mine, memory=24564)[1])
        kit = self.kit({"enabled": True})
        self.assertTrue(d.set_keep_ai(kit, True))
        self.assertTrue(d.keeps_ai(d.load_state(kit), 12282))

    def test_card_memory(self):
        self.assertEqual(d.card_memory_mb(lambda: "12282\n24564\n"), 24564)
        self.assertEqual(d.card_memory_mb(lambda: "no card"), 0)


class QuietReshade(unittest.TestCase):
    def run_on(self, text):
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, "ReShade.ini"), "w", newline="") as f:
            f.write(text)
        changed = d.quiet_reshade(folder)
        return changed, open(os.path.join(folder, "ReShade.ini"), newline="").read()

    def test_banner_and_counter_off(self):
        self.assertEqual(self.run_on("[GENERAL]\r\nA=1\r\n\r\n[OVERLAY]\r\nClockFormat=0\r\n"),
                         (True, "[GENERAL]\r\nA=1\r\n\r\n[OVERLAY]\r\nTutorialProgress=4\r\nShowFPS=0\r\nClockFormat=0\r\n"))
        self.assertEqual(self.run_on("[GENERAL]\r\nA=1\r\n"),
                         (True, "[GENERAL]\r\nA=1\r\n\r\n[OVERLAY]\r\nTutorialProgress=4\r\nShowFPS=0\r\n"))

    def test_helper_window_too(self):
        folder = tempfile.mkdtemp(); os.makedirs(os.path.join(folder, "host64"))
        shipped = "[OVERLAY]\r\nShowFPS=2\r\nTutorialProgress=0\r\n"                      # as Clarity ships host64\\ReShade.ini
        for rel in ("ReShade.ini", "host64/ReShade.ini"):
            open(os.path.join(folder, rel), "w", newline="").write(shipped)
        self.assertTrue(d.quiet_reshade(folder))
        self.assertEqual(open(os.path.join(folder, "host64", "ReShade.ini"), newline="").read(), "[OVERLAY]\r\nShowFPS=0\r\nTutorialProgress=4\r\n")
        self.assertEqual(open(os.path.join(folder, "ReShade.ini"), newline="").read(), "[OVERLAY]\r\nShowFPS=2\r\nTutorialProgress=4\r\n")
        self.assertFalse(d.quiet_reshade(folder))

    def test_own_values_kept(self):
        text = "[OVERLAY]\nTutorialProgress=2\nShowFPS=2\n"
        self.assertEqual(self.run_on(text), (False, text))
        self.assertEqual(self.run_on("[OVERLAY]\nShowFPS=2\n"), (True, "[OVERLAY]\nTutorialProgress=4\nShowFPS=2\n"))

class ReviewFixes(unittest.TestCase):
    def test_remove_waits_for_the_game(self):
        if d.IS_WINDOWS:
            self.skipTest("Linux only")
        import launcher_dlss5_linux as dl
        kit = tempfile.mkdtemp(); d.save_state(kit, {"enabled": True, "bootloader": kit, "backup": kit})
        real = dl.running_game; dl.running_game = lambda: ["xiloader.exe"]; self.addCleanup(setattr, dl, "running_game", real)
        self.assertRaises(RuntimeError, d.remove, kit, log=lambda m: None)
        self.assertTrue(d.load_state(kit))                                         # nothing was touched

    def test_switch_keeps_line_endings(self):
        kit = tempfile.mkdtemp(); d.save_state(kit, {"enabled": True, "bootloader": kit})
        cfg = os.path.join(kit, "dlss5-feed.cfg")
        open(cfg, "w", newline="").write("enabled=1\r\nmode=2\r\n")
        self.assertTrue(d.set_enabled(kit, False))
        self.assertEqual(open(cfg, newline="").read(), "enabled=0\r\nmode=2\r\n")

    def test_question_only_for_a_missing_or_wrong_file(self):
        kit = tempfile.mkdtemp(); self.assertFalse(d.have_dlssnr(kit, "rtx2040"))
        path = d.dlssnr_cache(kit, "rtx2040"); os.makedirs(os.path.dirname(path)); open(path, "wb").write(b"damaged")
        self.assertFalse(d.have_dlssnr(kit, "rtx2040"))

    def test_banner_off_without_a_last_line_end(self):
        folder = tempfile.mkdtemp(); open(os.path.join(folder, "ReShade.ini"), "w", newline="").write("[GENERAL]\nA=1\n[OVERLAY]")
        self.assertTrue(d.quiet_reshade(folder))
        self.assertEqual(open(os.path.join(folder, "ReShade.ini"), newline="").read(), "[GENERAL]\nA=1\n[OVERLAY]\nTutorialProgress=4\nShowFPS=0\n")


class Look(unittest.TestCase):
    INI = ("[Upscalers]\r\nEnabled=auto\r\nIntensity = 9\r\n\r\n[DlssNr]\r\n; DLSS 5 Neural Rendering\r\nEnabled=true\r\n"
           "Preset = 1\r\nStyle = 2\r\n\r\n; Default (auto) is 1.0\r\nIntensity = 1.300000\r\n\r\n[Log]\r\nEnabled=false\r\n")
    CFG = "enabled=1\r\nwork_sharpness=0.49\r\nwine_cpu_sync=1\r\n"

    def boot(self, ini=None, cfg=None):
        t = tempfile.mkdtemp(); os.makedirs(os.path.join(t, "host64"))
        open(os.path.join(t, "host64", "OptiScaler.ini"), "w", newline="").write(self.INI if ini is None else ini)
        open(os.path.join(t, "dlss5-feed.cfg"), "w", newline="").write(self.CFG if cfg is None else cfg)
        return t

    def test_read(self):
        self.assertEqual(d.read_look(self.boot()), {"relight": True, "style": 2, "strength": 1.3, "sharpness": 0.49})
        self.assertEqual(d.read_look(self.boot("[DlssNr]\nEnabled=auto\nStyle = auto\n", "enabled=1\n")),
                         dict(d.LOOK_DEFAULTS, relight=False))                              # "auto" is off, the ini says
        self.assertEqual(d.read_look(tempfile.mkdtemp()), d.LOOK_DEFAULTS)                # no files: nothing to show, no error

    def test_write_touches_only_its_own_lines(self):
        t = self.boot()
        self.assertEqual(d.write_look(t, {"relight": False, "style": 1, "strength": 0.8, "sharpness": 0.75}),
                         {"relight": False, "style": 1, "strength": 0.8, "sharpness": 0.75})
        want = self.INI.replace("; DLSS 5 Neural Rendering\r\nEnabled=true", "; DLSS 5 Neural Rendering\r\nEnabled=false") \
                       .replace("Style = 2", "Style = 1").replace("Intensity = 1.300000", "Intensity = 0.800000")
        self.assertEqual(open(os.path.join(t, "host64", "OptiScaler.ini"), newline="").read(), want)   # other sections' same keys untouched
        self.assertEqual(open(os.path.join(t, "dlss5-feed.cfg"), newline="").read(), self.CFG.replace("0.49", "0.75"))
        d.write_look(t, {"style": 2}); self.assertEqual(d.read_look(t)["strength"], 0.8)                # one at a time

    def test_missing_key_and_limits(self):
        t = self.boot("[DlssNr]\nEnabled=true\n[Log]\nX=1\n", "enabled=1\n")
        self.assertEqual(d.write_look(t, {"strength": 7, "style": 9, "sharpness": -1}), {"relight": True, "style": 2, "strength": 2.0, "sharpness": 0.0})
        text = open(os.path.join(t, "host64", "OptiScaler.ini")).read()
        self.assertLess(text.index("Intensity=2.000000"), text.index("[Log]"))                       # added inside its section
        empty = tempfile.mkdtemp(); d.write_look(empty, {"style": 1}); self.assertEqual(os.listdir(empty), [])   # no files made

    def test_labels_and_clarity(self):
        self.assertEqual([d.look_label(d.LOOK_STRENGTHS, v) for v in (1.3, 1.0, 1.12)], ["Strong", "Normal", "Custom (1.12)"])
        self.assertEqual(d.look_label(d.LOOK_SHARPNESS, 0.49), "Normal")
        t = self.boot(); snap = os.path.join(t, d.SNAP_DIR, "host64"); os.makedirs(snap)
        open(os.path.join(snap, "OptiScaler.ini"), "w", newline="").write(self.INI)
        open(os.path.join(t, d.SNAP_DIR, "dlss5-feed.cfg"), "w", newline="").write(self.CFG)
        d.write_look(t, {"style": 0, "strength": 0.6})
        self.assertEqual(d.clarity_look({"bootloader": t}), {"relight": True, "style": 2, "strength": 1.3, "sharpness": 0.49})


class Addon(unittest.TestCase):
    """The /dlss5 window is in Ashita's start script while DLSS 5 is on, and not otherwise."""
    def setUp(self):
        import launcher_core as core
        self.kit, self.ashita = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.boot = os.path.join(self.ashita, "bootloader"); os.makedirs(self.boot)
        os.makedirs(os.path.join(self.kit, "addons-src", "dlss5"))
        open(os.path.join(self.kit, "addons-src", "dlss5", "dlss5.lua"), "w").write("-- the add-on")
        self.said, test = [], self
        class Manager:
            on = set()
            def __init__(self, ashita, boot): test.assertEqual((ashita, boot), (test.ashita, "boot.ini"))
            def prepare(self): pass
            def enabled(self, kind): return sorted(Manager.on)
            def set(self, kind, name, on): (Manager.on.add if on else Manager.on.discard)(name)
        self.manager, self.real, core.ScriptManager = Manager, core.ScriptManager, Manager
        self.addCleanup(lambda: setattr(core, "ScriptManager", self.real))

    def sync(self):
        return d.sync_addon(self.kit, self.ashita, "boot.ini", log=self.said.append)

    def test_follows_the_switch(self):
        self.assertFalse(self.sync()); self.assertEqual(self.manager.on, set())                      # not installed
        self.assertFalse(os.path.exists(os.path.join(self.ashita, "addons", "dlss5")))
        d.save_state(self.kit, {"version": "1.3.3", "enabled": True, "bootloader": self.boot})
        self.assertTrue(self.sync()); self.assertEqual(self.manager.on, {"dlss5"})
        self.assertTrue(os.path.isfile(os.path.join(self.ashita, "addons", "dlss5", "dlss5.lua")))
        self.assertEqual(len(self.said), 1); self.sync(); self.assertEqual(len(self.said), 1)        # said once
        self.assertEqual(open(os.path.join(self.ashita, "config", "addons", "dlss5", "defaults.txt")).read(),
                         "relight=1\nstyle=2\nstrength=1.30\nsharpness=0.49\n")                         # for the window's Defaults
        self.manager.on.discard("dlss5"); self.assertTrue(self.sync())
        self.assertEqual(self.manager.on, set())                                                 # unticked by the player: stays off
        d.save_state(self.kit, {"version": "1.3.3", "enabled": False, "bootloader": self.boot})
        self.assertFalse(self.sync()); self.assertEqual(self.manager.on, set())
        d.save_state(self.kit, {"version": "1.3.3", "enabled": True, "bootloader": self.boot})
        self.assertTrue(self.sync()); self.assertEqual(self.manager.on, {"dlss5"})              # on again with DLSS 5

    def test_installed_into_another_folder(self):
        d.save_state(self.kit, {"version": "1.3.3", "enabled": True, "bootloader": tempfile.mkdtemp()})
        self.assertFalse(self.sync()); self.assertEqual(self.manager.on, set())

    def test_no_addon_in_the_kit(self):
        os.remove(os.path.join(self.kit, "addons-src", "dlss5", "dlss5.lua")); os.rmdir(os.path.join(self.kit, "addons-src", "dlss5"))
        d.save_state(self.kit, {"version": "1.3.3", "enabled": True, "bootloader": self.boot})
        self.assertFalse(self.sync()); self.assertEqual(self.manager.on, set())


@unittest.skipIf(d.IS_WINDOWS, "the Linux feeder")
class FeederUpdate(unittest.TestCase):
    def setUp(self):
        import hashlib, launcher_dlss5_linux as dl
        self.dl, self.kit, self.boot = dl, tempfile.mkdtemp(), tempfile.mkdtemp()
        os.makedirs(os.path.join(self.boot, "host64"))
        self.new = {"dlss5-feed.addon32": b"new add-on", "dlss5-feed-host64.exe": b"new host"}
        saved = dl.FEEDER_FILES; self.addCleanup(lambda: setattr(dl, "FEEDER_FILES", saved))
        dl.FEEDER_FILES = {n: (saved[n][0], hashlib.sha256(b).hexdigest().upper()) for n, b in self.new.items()}
        for n in self.new: open(os.path.join(self.boot, *saved[n][0].split("/")), "wb").write(b"old")
        open(os.path.join(self.boot, "dlss5-feed.cfg"), "w", newline="").write("enabled=1\r\nhost_window=1\r\n")
        self.asked = []

    def fetch(self, url, *a, **k):
        self.asked.append(url)
        return self.new[url.rsplit("/", 1)[1]]

    def test_old_install_gets_the_pinned_build_once(self):
        folder = os.path.join(self.kit, "downloads", "dlss5", self.dl.FEEDER_TAG); os.makedirs(folder)
        for n, b in self.new.items(): open(os.path.join(folder, n), "wb").write(b)       # as fetch_feeder leaves them
        said = []
        self.assertTrue(self.dl.update_feeder(self.kit, self.boot, log=said.append))
        self.assertEqual(open(os.path.join(self.boot, "host64", "dlss5-feed-host64.exe"), "rb").read(), b"new host")
        self.assertFalse(self.dl.update_feeder(self.kit, self.boot, log=said.append))      # nothing to do the second time
        self.assertEqual(sum("is now" in line for line in said), 1)

    def test_a_file_that_is_gone_comes_back_and_the_window_setting_stays(self):
        folder = os.path.join(self.kit, "downloads", "dlss5", self.dl.FEEDER_TAG); os.makedirs(folder)
        for n, b in self.new.items(): open(os.path.join(folder, n), "wb").write(b)
        os.remove(os.path.join(self.boot, "host64", "dlss5-feed-host64.exe"))
        self.assertTrue(self.dl.update_feeder(self.kit, self.boot, log=lambda line: None))
        self.assertEqual(open(os.path.join(self.boot, "host64", "dlss5-feed-host64.exe"), "rb").read(), b"new host")
        self.assertIn("host_window=1", open(os.path.join(self.boot, "dlss5-feed.cfg")).read())      # the player's own

    def test_offline_keeps_the_old_one(self):
        def fetch(*a, **k): raise OSError("no network")
        said = []
        self.assertFalse(self.dl.update_feeder(self.kit, self.boot, log=said.append, fetch=fetch))
        self.assertEqual(open(os.path.join(self.boot, "dlss5-feed.addon32"), "rb").read(), b"old")
        self.assertTrue(any("stays" in line for line in said))



unittest.main()
