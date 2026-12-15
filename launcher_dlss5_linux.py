"""DLSS 5 on Linux / Steam Deck: Clarity's own installer steps (installer/Setup.ps1 of FFXI-DLSS5-Clarity v1.3.3) in Python.

Setup.ps1 needs Windows PowerShell, which Linux doesn't have, and it can't run inside the game's Proton prefix either.
On Linux the launcher runs the same Check / Install / Restore here instead, for the one layout this kit has: Ashita's
bootloader folder (xiloader.exe), no Windower, no retail PlayOnline folder. Everything else follows Setup.ps1 line for
line: the same checks and NEEDED: lines, the same files written byte for byte (CRLF), the same backup folder and
receipt.json. So Remove, launcher_dlss5.repair_for_restore and Clarity's own Restore.cmd (on Windows) all read it.

What a Windows-only step can't do here:
  * Authenticode (which nvngx_dlssnr.dll build): the file's own signature digest is checked
    (launcher_dlss5.authenticode_status), not the certificate chain. Enough to tell NVIDIA's original from the modified build.
  * Get-Process: the running game is found among Linux processes (launcher_linux.pids_named).
No GUI here: launcher_dlss5._run_setup calls run().

Three things Clarity's files need under Proton that Windows doesn't (2026-12-13, Zadagast, found on GE-Proton11-15); the
last part of this file does them, launcher_linux.prepare_dlss5 calls it at every PLAY and launcher_dlss5 at install/remove:
  * dgVoodoo 2.82 and later look through ntdll's exports for Wine's own names (wine_get_version, ...) and then crash
    (Wine bug 58731). The 32-bit half of the kit's own Proton gets those names spelled wine_gex_... in every file, the
    programs that ask for them included, so Wine still finds them and dgVoodoo doesn't. Put back when DLSS 5 is removed.
  * Wine's own shader compiler can't build DLSS5_Feed.fx ("E5032: unable to unroll loop"), and ReShade takes the one in
    the Windows folder: Microsoft's d3dcompiler_47.dll goes there, from Microsoft's own download (what winetricks does).
  * Wine can't open a D3D12 fence another program made (DLSS5-Feeder issue 121): the game closed with the feeder Clarity
    1.3.3 pins (1.17.0). Feeder pull request 162 waits on the CPU instead; FEEDER_REPO is 1.17.0 with it, built by GitHub.
"""

import hashlib
import json
import os
import re
import shutil
import struct
import uuid
import zlib

GAME_LOADERS = ("pol.exe", "xiloader.exe", "horizon-loader.exe", "phoenix-loader.exe")
RUNNING = ("pol", "xiloader", "phoenix-loader", "dlss5-feed-host64", "Windower")
TESTED_DLSSNR = "8270B350CD82DE5CE89806872CDD6B6A9249B80836B91BBEB3573470744CC206"
ORIGINAL_DLSSNR = {"E16BCF15E16E13F527491CDF7845B2FE6521A738D8F7C9C721866A8496E1FC8E"}
CRASHING_D3D8 = {"85284D3024D6AD7D4B4154CD96B97E0D64F28F6A0F7AD490E5BE70D626F62604"}   # dgVoodoo 2.87.2
WRAPPERS = (("d3d8.dll", "dgVoodoo"), ("dxgi.dll", "ReShade"), ("host64\\dxgi.dll", "ReShade"))
FEED_FORCED = ("enabled=1", "mode=2", "reset_every=0", "async_home=1", "hold_strength=0.182", "mv_scale_x=1.000",
               "mv_scale_y=1.000", "work_resolution=100", "work_upscale=1")
MIN_VRAM, SET_VRAM = 1024, 2048
DEPTH_DEFS = "RESHADE_DEPTH_INPUT_IS_REVERSED=0,RESHADE_DEPTH_INPUT_IS_UPSIDE_DOWN=0,RESHADE_DEPTH_INPUT_IS_LOGARITHMIC=0"
NEW_RESHADE_INI = ("[GENERAL]\r\nEffectSearchPaths=.\\ffxi-clarity-shaders\\Shaders\\**\r\n"
                   "TextureSearchPaths=.\\ffxi-clarity-shaders\\Textures\\**\r\nPresetPath=.\\FFXI-Clarity.ini\r\n"
                   "PreprocessorDefinitions=" + DEPTH_DEFS + ",RESHADE_DEPTH_LINEARIZATION_FAR_PLANE=1000.0\r\n"
                   "[INPUT]\r\nKeyOverlay=116,0,0,0\r\nKeyNextPreset=121,1,0,0\r\nKeyPreviousPreset=122,1,0,0\r\n"
                   "[OVERLAY]\r\nAutoSavePreset=0\r\n[DEPTH]\r\nDepthCopyBeforeClears=0\r\n")
NEW_DGVOODOO_CONF = ("[General]\r\nOutputAPI=d3d11_fl11_0\r\nFullScreenMode=false\r\n[DirectX]\r\nVRAM=%d\r\n"
                     "Resolution=unforced\r\ndgVoodooWatermark=false\r\n" % SET_VRAM)


class Stop(Exception):
    """Setup.ps1's `throw`: a non-zero exit with this message."""


# ---------------------------------------------------------------- Setup.ps1's helpers

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest().upper()


def read_text(path):
    """ReadText: the file's text as it is ('' when missing). .NET drops a UTF-8 BOM, so do we."""
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        return f.read()


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def is_x64(path):
    try:
        with open(path, "rb") as f:
            data = f.read(4096)
            size = os.fstat(f.fileno()).st_size
        if size < 64 or data[:2] != b"MZ":
            return False
        off = int.from_bytes(data[60:64], "little", signed=True)
        if off < 0 or off + 6 > size:
            return False
        if off + 6 > len(data):
            with open(path, "rb") as f:
                f.seek(off)
                data = b"\0" * off + f.read(6)
        return data[off:off + 4] == b"PE\0\0" and int.from_bytes(data[off + 4:off + 6], "little") == 0x8664
    except OSError:
        return False


def set_ini(text, section, key, value):
    """SetIni: key=value in [section] (added when missing), lines joined with CRLF like Setup.ps1."""
    lines = re.split(r"\r?\n", text)
    head = re.compile(r"^\s*\[" + re.escape(section) + r"\]\s*$", re.I)
    start = next((i for i, l in enumerate(lines) if head.match(l)), -1)
    if start < 0:
        return "\r\n".join(lines + ["[" + section + "]", key + "=" + value])
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^\s*\[", lines[i])), len(lines))
    item = re.compile(r"^\s*" + re.escape(key) + r"\s*=", re.I)
    for i in range(start + 1, end):
        if item.match(lines[i]):
            lines[i] = key + "=" + value
            return "\r\n".join(lines)
    lines.insert(end, key + "=" + value)
    return "\r\n".join(lines)


def safe_path(base, relative):
    """SafePath: base\\relative, refusing absolute paths, ..-escapes and symlinks (Setup.ps1's reparse points)."""
    rel = relative.replace("\\", "/")
    if os.path.isabs(rel) or re.match(r"^[A-Za-z]:", rel):
        raise Stop("Absolute path in package or receipt.")
    root = os.path.abspath(base)
    full = os.path.abspath(os.path.join(root, *[p for p in rel.split("/") if p]))
    if full != root and not full.startswith(root.rstrip(os.sep) + os.sep):
        raise Stop("Path escapes installation.")
    part = full
    while part and len(part) >= len(root):
        if os.path.islink(part):
            raise Stop("Linked path is not supported: %s" % part)
        parent = os.path.dirname(part)
        if parent == part:
            break
        part = parent
    return full


def product_name(path):
    """The ProductName of a PE file's version resource (Get-Item's VersionInfo.ProductName), or ''."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return ""
    key = "ProductName".encode("utf-16-le") + b"\0\0"
    at = data.rfind(key)
    if at < 0:
        return ""
    at += len(key)
    at += (4 - at % 4) % 4                     # the value is DWORD-aligned
    end = at
    while end + 1 < len(data) and data[end:end + 2] != b"\0\0":
        end += 2
    return data[at:end].decode("utf-16-le", "replace").strip()


def signature_build(path):
    """DlssNrBuild's signature step: NVIDIA's signature intact = original, broken by an edit = modified."""
    from launcher_dlss5 import authenticode_status
    try:
        status = authenticode_status(path)
    except (OSError, ValueError):
        return "unknown"
    return {"Valid": "original", "HashMismatch": "modified"}.get(status, "unknown")


def running_game():
    try:
        import launcher_linux
    except ImportError:
        return []
    found = []
    for name in RUNNING:
        if launcher_linux.pids_named(name):
            found.append(name)
    return found


# ---------------------------------------------------------------- Restore

def restore(root, backup, out):
    receipt_path = os.path.join(backup, "receipt.json")
    with open(receipt_path, encoding="utf-8-sig") as f:
        receipt = json.load(f)
    if os.path.abspath(str(receipt.get("Target", ""))) != root:
        raise Stop("Backup belongs to another folder.")
    files = receipt.get("Files") or []
    for e in files:
        p = safe_path(root, e["Path"])
        if not os.path.isfile(p) or sha256(p) != e.get("After"):
            raise Stop("Changed since installation; restore stopped without writes: %s" % e["Path"])
        if e.get("Before") and sha256(safe_path(backup, e["Path"])) != e["Before"]:
            raise Stop("Backup hash mismatch.")
    game = receipt.get("Game") or {}
    game_files = game.get("Files") or []
    for e in game_files:
        if re.search(r"[\\/:]", e["Path"]):
            raise Stop("Unexpected game-folder path in receipt.")
        p = os.path.join(game["Dir"], e["Path"])
        if not os.path.isfile(p) or sha256(p) != e.get("After"):
            raise Stop("Changed since installation; restore stopped without writes: %s" % p)
        if e.get("Before") and sha256(safe_path(backup, "game\\" + e["Path"])) != e["Before"]:
            raise Stop("Backup hash mismatch.")
    retired = os.path.join(root, "FFXI-Clarity-removed-" + uuid.uuid4().hex)
    for e in files:
        p = safe_path(root, e["Path"])
        if e.get("Before"):
            shutil.copy2(safe_path(backup, e["Path"]), p)
        else:
            dest = safe_path(retired, e["Path"])
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(p, dest)
    for e in game_files:
        p = os.path.join(game["Dir"], e["Path"])
        if e.get("Before"):
            shutil.copy2(safe_path(backup, "game\\" + e["Path"]), p)
        else:
            dest = safe_path(retired, "game\\" + e["Path"])
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(p, dest)
    out("Restored original files. Newly added files were retained in %s" % retired)


# ---------------------------------------------------------------- Check / Install

def check_and_install(package, action, root, depth, depth_given, skip_gpu, cards, out):
    with open(os.path.join(package, "manifest.json"), encoding="utf-8-sig") as f:
        manifest = json.load(f)
    mfiles = manifest.get("Files") or {}
    for name, want in mfiles.items():
        if sha256(safe_path(package, name)) != want:
            raise Stop("Package is damaged: %s" % name)
    if action != "Check" and running_game():
        raise Stop("Close all FFXI / PlayOnline sessions, the Windower launcher and feeder hosts first.")
    if not any(n.lower().endswith(".exe") and os.path.isfile(os.path.join(root, n)) for n in os.listdir(root)):
        raise Stop("Choose the folder containing the FFXI loader/game executable, not the launcher download directory.")
    problems, notes = [], []
    nested = os.path.join(root, "bootloader")
    if not any(os.path.isfile(os.path.join(root, n)) for n in GAME_LOADERS) and os.path.isdir(nested):
        inner = [n for n in GAME_LOADERS if os.path.isfile(os.path.join(nested, n))]
        if inner:
            problems.append("This is the Ashita / launcher root folder, not the game's bootloader folder: %s. The game starts "
                            "from %s (it holds %s), so nothing installed here would reach the game." % (root, nested, ", ".join(inner)))

    # The card. On Linux the NVIDIA driver names it (launcher_dlss5.detect_cards); the same rules as Setup.ps1.
    gpu_note = None
    gpus = [] if skip_gpu else list(cards or [])
    if not skip_gpu:
        if not gpus:
            gpu_note = ("The graphics card could not be read, so it was not checked. This only works on an NVIDIA RTX card "
                        "with NVIDIA's own driver (GTX, AMD and Intel cards cannot run DLSS).")
        elif not any(re.search(r"\bRTX\b", g) for g in gpus):
            problems.append("This needs an NVIDIA RTX graphics card. DLSS runs on RTX cards only; GTX, AMD and Intel cards "
                            "cannot run it. Found: %s. This PC cannot use FFXI-DLSS5-Clarity." % ", ".join(dict.fromkeys(gpus)))

    reuse_shaders = stale_feed = old_vort = False
    existing_feed = safe_path(root, "reshade-shaders\\Shaders\\DLSS5_Feed.fx")
    feed_entry = "payload\\ffxi-clarity-shaders\\Shaders\\DLSS5_Feed.fx"
    if os.path.isfile(existing_feed):
        reuse_shaders = True
        stale_feed = sha256(existing_feed) != mfiles.get(feed_entry)
        old_vort = os.path.isfile(safe_path(root, "reshade-shaders\\Shaders\\vort_Motion.fx"))

    runtime = {}
    for name in ("nvngx_dlss.dll", "nvngx_dlssnr.dll"):
        installed = safe_path(root, "host64\\" + name)
        supplied = os.path.join(package, "Dependencies", name)
        if os.path.isfile(supplied):
            runtime[name] = supplied
            if os.path.isfile(installed) and sha256(installed) != sha256(supplied):
                notes.append("Dependencies\\%s differs from host64\\%s: Install replaces it with the one in Dependencies\\ "
                             "(backed up; Restore puts it back)." % (name, name))
        elif os.path.isfile(installed):
            runtime[name] = installed
        else:
            problems.append("Supply Dependencies\\%s (see README.md, Requirements)" % name)
        if name in runtime and not is_x64(runtime[name]):
            problems.append("%s must be a valid x64 DLL." % name)
    rtx50 = any(re.search(r"GeForce RTX 50\d0|Blackwell", g, re.I) for g in gpus)
    older = list(dict.fromkeys(g for g in gpus if re.search(r"GeForce RTX [234]0\d0", g, re.I)))
    if "nvngx_dlssnr.dll" in runtime and not rtx50:
        h = sha256(runtime["nvngx_dlssnr.dll"])
        build = "tested" if h == TESTED_DLSSNR else "original" if h in ORIGINAL_DLSSNR else signature_build(runtime["nvngx_dlssnr.dll"])
        where = "Dependencies\\nvngx_dlssnr.dll" if runtime["nvngx_dlssnr.dll"].startswith(package) else "host64\\nvngx_dlssnr.dll"
        fix = "Get the modified nvngx_dlssnr.dll for RTX 20/30/40 (see README.md, Requirements) and install again."
        if build == "original" and older:
            problems.append("%s is NVIDIA's original build, which runs the neural pass on RTX 50 cards only. On your %s DLSS 5 "
                            "would silently do nothing (DLAA only). %s" % (where, ", ".join(older), fix))
        elif build == "original":
            notes.append("WARNING: %s is NVIDIA's original build, which runs the neural pass on RTX 50 cards only. On an RTX "
                         "20/30/40 card you get DLAA only. %s" % (where, fix))
        elif build != "tested" and older:
            notes.append("%s is not the tested build. If the neural pass does not run (no 'DLSS-NR cost' lines in "
                         "host64\\OptiScaler.log), see README.md, Troubleshooting." % where)

    preserve = set()
    for rel, product in WRAPPERS:
        p = safe_path(root, rel)
        if not os.path.isfile(p):
            continue
        h = sha256(p)
        if h == mfiles.get("payload\\" + rel):
            preserve.add(rel)
        elif rel == "d3d8.dll" and h in CRASHING_D3D8:
            notes.append("Existing d3d8.dll is dgVoodoo 2.87.2 (shipped by Clarity 1.2.x), which crashes on start-up on some "
                         "RTX 50 PCs: Install replaces it with dgVoodoo 2.87.5 (backed up; Restore puts it back).")
        elif product_name(p) == product:
            notes.append("Existing %s is %s, not the tested build: Install replaces it with the tested one (backed up; "
                         "Restore puts it back)." % (rel, product))
        else:
            problems.append("Existing %s is not %s, so it belongs to another graphics wrapper or mod and is never overwritten. "
                            "Move it out of %s (keep a copy to switch back), then install again." % (rel, product, root))

    dg = read_text(safe_path(root, "dgVoodoo.conf"))
    dg_fixed, dg_api_fixed, dg_vram, dg_vram_raised = None, False, None, False
    api_ok = re.compile(r"(?im)^\s*OutputAPI\s*=\s*d3d11_fl11_0\s*$")
    if dg and not api_ok.search(dg):
        if re.search(r"(?im)^\s*OutputAPI\s*=", dg):
            dg_fixed = re.sub(r"(?im)^(\s*OutputAPI\s*=)[^\r\n]*", r"\1 d3d11_fl11_0", dg)
            dg_api_fixed = True
        elif re.search(r"(?im)^\s*\[General\]\s*$", dg):
            dg_fixed = set_ini(dg, "General", "OutputAPI", "d3d11_fl11_0")
            dg_api_fixed = True
        else:
            problems.append("dgVoodoo.conf is not a text config this installer can edit. Move it out of %s, then install "
                            "again (a new one is written)." % root)
    if dg and (dg_api_fixed or api_ok.search(dg)):
        m = re.search(r"(?im)^\s*VRAM\s*=\s*(\d+)\s*(GB|MB)?\s*$", dg)
        if m:
            dg_vram = int(m.group(1)) * (1024 if (m.group(2) or "").upper() == "GB" else 1)
        if dg_vram is None or dg_vram < MIN_VRAM:
            dg_fixed = set_ini(dg_fixed or dg, "DirectX", "VRAM", str(SET_VRAM))
            dg_vram_raised = True

    host64 = os.path.join(root, "host64")
    if os.path.isdir(host64):
        for n in sorted(os.listdir(host64)):
            if re.match(r"^(renodx-dlss.*|deep-fried-chicken.*)\.addon64$", n, re.I) and os.path.isfile(os.path.join(host64, n)):
                problems.append("host64\\%s is another neural consumer (RenoDX / Deep Fried Chicken) and would fight OptiScaler "
                                "for the neural pass. Move it out of host64 (put it back to switch back), then install again." % n)

    out("FFXI Clarity portable preflight: %s" % root)
    if gpu_note:
        out("WARNING: " + gpu_note)
    if problems:
        for p in problems:
            out("NEEDED: " + p)
        out("Nothing was changed. Fix the NEEDED lines above and install again.")
        if action == "Install":
            raise Stop("No installation files changed.")
        return
    for n in notes:
        out(n)
    if dg_api_fixed:
        out("dgVoodoo.conf is not set to Direct3D 11 feature level 11: Install sets OutputAPI = d3d11_fl11_0 (backed up).")
    if dg_vram_raised:
        out("dgVoodoo.conf gives FFXI too little video memory next to the 4096x4096 3D buffer: Install sets VRAM = %d (backed up)." % SET_VRAM)
    if not dg:
        out("No dgVoodoo.conf yet: Install writes one (Direct3D 11 feature level 11, VRAM = %d MB)." % SET_VRAM)
    out("File prerequisites passed. GPU, driver and live rendering still require the gameplay check.")
    if action == "Check":
        return

    changes = {}       # relative path (Windows form) -> ("source", path) or ("text", text)
    for name, want in mfiles.items():
        if not name.startswith("payload\\"):
            continue
        rel = name[len("payload\\"):]
        if rel in preserve:
            continue
        dest = safe_path(root, rel)
        if not os.path.isfile(dest) or sha256(dest) != want:
            changes[rel] = ("source", safe_path(package, name))
    if stale_feed:
        changes["reshade-shaders\\Shaders\\DLSS5_Feed.fx"] = ("source", safe_path(package, feed_entry))
    for n, src in runtime.items():
        rel = "host64\\" + n
        dest = safe_path(root, rel)
        if not os.path.isfile(dest) or sha256(dest) != sha256(src):
            changes[rel] = ("source", src)
    defaults = os.path.join(package, "defaults")
    opti = read_text(safe_path(root, "host64\\OptiScaler.ini")) or read_text(os.path.join(defaults, "OptiScaler.ini"))
    opti = set_ini(set_ini(opti, "DLSS", "ResetDlaaHistory", "true"), "DlssNr", "Enabled", "true")
    changes["host64\\OptiScaler.ini"] = ("text", opti)
    if not os.path.isfile(safe_path(root, "host64\\ReShade.ini")):
        changes["host64\\ReShade.ini"] = ("text", read_text(os.path.join(defaults, "host64-ReShade.ini")))

    cfg = [l.strip() for l in re.split(r"\r?\n", read_text(safe_path(root, "dlss5-feed.cfg"))) if l.strip()]

    def cfg_set(item, force):
        key = item.split("=")[0]
        for i, line in enumerate(cfg):
            if re.match("^" + re.escape(key) + "=", line):
                if force:
                    cfg[i] = item
                return
        cfg.append(item)
    for item in FEED_FORCED:
        cfg_set(item, True)
    for line in re.split(r"\r?\n", read_text(os.path.join(defaults, "dlss5-feed.cfg"))):
        if line.strip():
            cfg_set(line.strip(), False)
    for i, line in enumerate(list(cfg)):
        if re.match(r"^cast_key=0*\s*$", line):
            cfg[i] = "cast_key=120"
            cfg_set("cast_mods=2", True)
    changes["dlss5-feed.cfg"] = ("text", "\r\n".join(cfg) + "\r\n")

    rs = read_text(safe_path(root, "ReShade.ini"))
    if rs:
        fx = None if old_vort else ".\\ffxi-clarity-shaders\\Shaders\\vort_Shaders\\**" if reuse_shaders \
            else ".\\ffxi-clarity-shaders\\Shaders\\**"
        m = re.search(r"(?im)^EffectSearchPaths=(.*)$", rs)
        paths = m.group(1).strip() if m else ""
        if fx and "ffxi-clarity-shaders" not in paths.lower():
            rs = set_ini(rs, "GENERAL", "EffectSearchPaths", (paths + "," + fx).strip(","))
        m = re.search(r"(?im)^TextureSearchPaths=(.*)$", rs)
        paths = m.group(1).strip() if m else ""
        if "ffxi-clarity-shaders" not in paths.lower():
            rs = set_ini(rs, "GENERAL", "TextureSearchPaths", (paths + ",.\\ffxi-clarity-shaders\\Textures\\**").strip(","))
        if "RESHADE_DEPTH_INPUT_IS_REVERSED=" not in rs:
            m = re.search(r"(?im)^PreprocessorDefinitions=(.*)$", rs)
            defs = m.group(1).strip() if m else ""
            rs = set_ini(rs, "GENERAL", "PreprocessorDefinitions", (defs + "," + DEPTH_DEFS).strip(","))
    else:
        rs = NEW_RESHADE_INI
    fresh = not re.search(r"(?im)^FilterResolutionWidth=", rs)
    if depth > 0 and (fresh or depth_given):
        rs = set_ini(rs, "DEPTH", "FilterResolutionWidth", str(depth))
        rs = set_ini(rs, "DEPTH", "FilterResolutionHeight", str(depth))
        rs = set_ini(rs, "DEPTH", "UseAspectRatioHeuristics", "4")
    changes["ReShade.ini"] = ("text", rs)
    if dg_fixed:
        changes["dgVoodoo.conf"] = ("text", dg_fixed)
    if not dg:
        changes["dgVoodoo.conf"] = ("text", NEW_DGVOODOO_CONF)

    backup = os.path.join(root, "FFXI-Clarity-backup-" + uuid.uuid4().hex)
    os.makedirs(backup)
    records = []
    for rel in sorted(changes, key=str.lower):
        p = safe_path(root, rel)
        before = None
        if os.path.isfile(p):
            before = sha256(p)
            saved = safe_path(backup, rel)
            os.makedirs(os.path.dirname(saved), exist_ok=True)
            shutil.copy2(p, saved)
        records.append({"Path": rel, "Before": before, "After": None})
    try:
        for r in records:
            p = safe_path(root, r["Path"])
            kind, what = changes[r["Path"]]
            os.makedirs(os.path.dirname(p), exist_ok=True)
            if kind == "source":
                shutil.copyfile(what, p)
                if sha256(p) != sha256(what):
                    raise Stop("Copy verification failed.")
            else:
                write_text(p, what)
            r["After"] = sha256(p)
    except Exception:
        failed = os.path.join(backup, "failed-install-files")
        for r in records:
            p = safe_path(root, r["Path"])
            if r["Before"]:
                shutil.copy2(safe_path(backup, r["Path"]), p)
            elif os.path.isfile(p):
                dest = safe_path(failed, r["Path"])
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.move(p, dest)
        raise
    finally:
        receipt = {"Target": root, "Files": records, "Game": None, "Windower": None, "Version": manifest.get("Version")}
        with open(os.path.join(backup, "receipt.json"), "w", encoding="utf-8-sig") as f:
            json.dump(receipt, f, indent=2)
    out("Installed. Backup: %s" % backup)
    out("Select FFXI-Clarity.ini in ReShade for the first check. Existing presets remain available.")


def run(package, action, target, depth=4096, depth_given=False, skip_gpu=False, backup=None, cards=None):
    """Setup.ps1 -Action <action> -Target <target> ...: returns (exit code, output) as launcher_dlss5._run_setup does."""
    lines = []
    out = lines.append
    try:
        root = os.path.abspath(target)
        if not os.path.isdir(root):
            raise Stop("Cannot find path '%s' because it does not exist." % target)
        if action == "Restore":
            if not backup:
                raise Stop("Specify -Backup with the backup directory printed after installation.")
            restore(root, os.path.abspath(backup), out)
        elif action in ("Check", "Install"):
            check_and_install(package, action, root, int(depth), depth_given, skip_gpu, cards, out)
        else:
            raise Stop("Unknown action %s" % action)
        code = 0
    except (Stop, OSError, ValueError, KeyError) as e:
        out(str(e))
        code = 1
    return code, "\n".join(lines) + ("\n" if lines else "")


# ---------------------------------------------------------------- what Proton needs (see the top of this file)

WINE_NAME, HIDDEN_NAME = b"wine_get_", b"wine_gex_"      # the same length: nothing in the files moves
PROTON_STAMP = "xiforever-dlss5.json"                    # in the Proton folder: the files whose names are hidden
WINE_PROGRAMS = os.path.join("files", "lib", "wine", "i386-windows")      # the game, Ashita and dgVoodoo are 32-bit


def _swap_names(path, old, new):
    """Every `old` in the file becomes `new`, through a new file (a program that has the old one open keeps it)."""
    with open(path, "rb") as f:
        data = f.read()
    if old not in data:
        return False
    mode = os.stat(path).st_mode
    with open(path + ".xifo", "wb") as f:
        f.write(data.replace(old, new))
    os.chmod(path + ".xifo", mode)
    os.replace(path + ".xifo", path)
    return True


def _stamp(proton):
    """The stamp's content: None when there is none, {} when it can't be read (a run was cut off while writing it)."""
    try:
        with open(os.path.join(proton, PROTON_STAMP), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}


def _write_stamp(proton, done):
    path = os.path.join(proton, PROTON_STAMP)
    with open(path + ".xifo", "w", encoding="utf-8") as f:
        json.dump({"done": bool(done)}, f)
    os.replace(path + ".xifo", path)


def _wine_files(proton):
    folder = os.path.join(proton, WINE_PROGRAMS)
    if not os.path.isdir(folder):
        return []
    return [os.path.join(folder, n) for n in sorted(os.listdir(folder))
            if not n.endswith(".xifo") and os.path.isfile(os.path.join(folder, n))]


def hide_wine_names(proton):
    """Hides Wine's own export names from dgVoodoo in this Proton's 32-bit files. Returns how many files changed.
    The stamp says "done" only once every file is through: a run that was cut off (the launcher closed, a full disk) is
    finished by the next one, and the files are never left half and half for good. (Nothing else writes HIDDEN_NAME,
    so a file that has it is one of ours, stamp or no stamp.)"""
    files = _wine_files(proton)
    if not files or (_stamp(proton) or {}).get("done") is True:
        return 0
    _write_stamp(proton, False)            # first: show_wine_names undoes a half-done run too
    done = 0
    for path in files:
        if _swap_names(path, WINE_NAME, HIDDEN_NAME):
            done += 1
    _write_stamp(proton, True)
    return done


def show_wine_names(proton):
    """Puts Wine's export names back in every file hide_wine_names changed. Returns how many."""
    if _stamp(proton) is None:
        return 0
    done = 0
    for path in _wine_files(proton):
        if _swap_names(path, HIDDEN_NAME, WINE_NAME):
            done += 1
    os.remove(os.path.join(proton, PROTON_STAMP))
    return done


# Microsoft's 32-bit d3dcompiler_47.dll: a member of a Windows SDK cabinet on Microsoft's own server (winetricks'
# d3dcompiler_47 takes the same one). Both pinned.
COMPILER_URL = ("https://download.microsoft.com/download/B/0/C/B0C80BA3-8AD6-4958-810B-6882485230B5/standalonesdk/"
                "Installers/2630bae9681db6a9f6722366f47d055c.cab")
COMPILER_CAB_SHA256 = "d0440eb81c532dc23639c0c63f2fcde9deddb23bb4cce01c19ac6b96cc3e269d"
COMPILER_MEMBER = "fila319f706acfa16d6707473ebf29bdc7f"
COMPILER_SHA256 = "EFBDBBCD0D954F8FDC53467DE5D89AD525E4E4A9CFFF8A15D07C6FDB350C407F"
COMPILER_DLL = "d3dcompiler_47.dll"


def cab_member(data, wanted):
    """One file out of a Microsoft cabinet with a single MSZIP folder (no cabextract on a Steam Deck)."""
    sig, _r1, _size, _r2, files_at, _r3, _minor, _major, folders, files, flags = struct.unpack_from("<4sIIIIIBBHHH", data, 0)
    if sig != b"MSCF" or folders != 1 or flags & 3:
        raise ValueError("not a one-folder cabinet")
    at, block_extra = 36, 0
    if flags & 4:
        header_extra, _folder_extra, block_extra = struct.unpack_from("<HBB", data, at)
        at += 4 + header_extra
    start, blocks, kind = struct.unpack_from("<IHH", data, at)
    if kind & 15 != 1:
        raise ValueError("the cabinet is not MSZIP")
    where, at = None, files_at
    for _ in range(files):
        size, offset = struct.unpack_from("<II", data, at)
        end = data.index(b"\0", at + 16)
        if data[at + 16:end].decode("latin-1") == wanted:
            where = (offset, size)
        at = end + 1
    if not where:
        raise ValueError("no %s in the cabinet" % wanted)
    out, last, at = bytearray(), b"", start
    for _ in range(blocks):
        _sum, packed, _plain = struct.unpack_from("<IHH", data, at)
        at += 8 + block_extra
        if data[at:at + 2] != b"CK":
            raise ValueError("a damaged cabinet")
        unzip = zlib.decompressobj(-15, zdict=last) if last else zlib.decompressobj(-15)    # each block leans on the last
        last = unzip.decompress(data[at + 2:at + packed])
        out += last
        at += packed
        if len(out) >= where[0] + where[1]:
            break
    return bytes(out[where[0]:where[0] + where[1]])


def _system_dll(prefix):
    return os.path.join(prefix, "drive_c", "windows", "syswow64", COMPILER_DLL)       # where 32-bit programs look


def ensure_compiler(kit, prefix, log=print, fetch=None):
    """Microsoft's shader compiler in the prefix's Windows folder (Proton puts Wine's back when it updates the prefix,
    so this is looked at on every PLAY). Returns True when it was put there now."""
    dll = _system_dll(prefix)
    if not os.path.isdir(os.path.dirname(dll)) or (os.path.isfile(dll) and sha256(dll) == COMPILER_SHA256):
        return False
    kept = os.path.join(kit, "downloads", "dlss5", COMPILER_DLL)
    if not (os.path.isfile(kept) and sha256(kept) == COMPILER_SHA256):
        import launcher_thirdparty as tp
        cab = kept + ".cab"
        log("DLSS 5: getting Microsoft's shader compiler (once, 1.5 MB)...")
        try:
            tp.download_file(COMPILER_URL, cab, log=log, sha256=COMPILER_CAB_SHA256, fetch=fetch)
            with open(cab, "rb") as f:
                data = cab_member(f.read(), COMPILER_MEMBER)
        finally:
            if os.path.isfile(cab):
                os.remove(cab)
        if hashlib.sha256(data).hexdigest().upper() != COMPILER_SHA256:
            raise RuntimeError("Microsoft's shader compiler is not the file expected; not installed.")
        with open(kept, "wb") as f:
            f.write(data)
    shutil.copyfile(kept, dll + ".xifo")
    os.replace(dll + ".xifo", dll)
    return True


def restore_compiler(prefix, proton):
    """Wine's own shader compiler back in the prefix, where ours is there. Returns True when it was put back."""
    dll = _system_dll(prefix)
    own = os.path.join(proton or "", WINE_PROGRAMS, COMPILER_DLL)
    if not (os.path.isfile(dll) and sha256(dll) == COMPILER_SHA256 and os.path.isfile(own)):
        return False
    shutil.copyfile(own, dll + ".xifo")
    os.replace(dll + ".xifo", dll)
    return True


# DLSS5-Feeder 1.17.0 + pull request 162, built by the fork's GitHub workflow from tag FEEDER_TAG (its release).
# (2026-12-14, Hurami) the project's own fork and its build of the tag; feeder changes go there as pull requests, and a
# new xifo-* tag builds and publishes the release.
FEEDER_REPO = "Hurami89/DLSS5-Feeder"
FEEDER_TAG = "xifo-1.17.0-wine3"       # wine2: + a host restart from outside (dlss5-feed.restart; the /dlss5 window's "Apply now");
                                        # wine3: the CPU sync survives that restart (the old host's done block was kept)
FEEDER_FILES = {      # release file: (where it goes in the bootloader folder, SHA-256)
    "dlss5-feed.addon32": ("dlss5-feed.addon32", "D35BB78A7F5646B443C97BB8FAE9C9523B5915381CBD8455816239AE768C582E"),
    "dlss5-feed-host64.exe": ("host64/dlss5-feed-host64.exe", "E34EB4CF7741E61BD8C4BAA7570B23CC8DADD4DBBBF54C0EC0D56D06A45B719A"),
}
CPU_SYNC = "wine_cpu_sync=1"       # the feeder finds Wine by wine_get_version, which hide_wine_names hides: say it outright


def fetch_feeder(kit, log=print, fetch=None):
    """Downloads the two feeder files (checked against their pinned hashes) into downloads/dlss5/<tag>/; returns the folder.
    Before Clarity's Install, so a failed download leaves nothing half installed."""
    import launcher_thirdparty as tp
    folder = os.path.join(kit, "downloads", "dlss5", FEEDER_TAG)
    for name, (_where, want) in FEEDER_FILES.items():
        path = os.path.join(folder, name)
        if os.path.isfile(path) and sha256(path) == want:
            continue
        if os.path.isfile(path):
            os.remove(path)
        log("DLSS 5: getting %s (the feeder for Linux)..." % name)
        tp.download_file("https://github.com/%s/releases/download/%s/%s" % (FEEDER_REPO, FEEDER_TAG, name), path,
                         log=log, sha256=want, fetch=fetch)
    return folder


def set_cpu_sync(bootloader):
    """wine_cpu_sync=1 in dlss5-feed.cfg (the feeder keeps lines it doesn't write itself). Returns True when added."""
    cfg = os.path.join(bootloader, "dlss5-feed.cfg")
    if not os.path.isfile(cfg):
        return False
    text = read_text(cfg)
    if re.search(r"(?m)^wine_cpu_sync=1\s*$", text):
        return False
    text = re.sub(r"(?m)^wine_cpu_sync=.*\r?\n?", "", text)
    write_text(cfg, text + ("" if text.endswith("\n") or not text else "\r\n") + CPU_SYNC + "\r\n")
    return True


def park_window(bootloader):
    """(2026-12-13, Zadagast: "why do we need to see it?") host_window=0 in dlss5-feed.cfg: the DLSS 5 Feed host window
    stays behind the game and off the taskbar; Ctrl+F9 in game still shows its panel. Clarity installs it as 1 (its own
    window beside the game). Done once, at Install: what the player sets later in the feeder's overlay stays."""
    cfg = os.path.join(bootloader, "dlss5-feed.cfg")
    if not os.path.isfile(cfg):
        return False
    text = read_text(cfg)
    new = re.sub(r"(?m)^host_window=1(\r?)$", r"host_window=0\1", text)
    if new == text:
        return False
    write_text(cfg, new)
    return True


def apply_feeder(bootloader, folder):
    """The Linux feeder over Clarity's two files, and CPU sync on. Clarity's Restore wants its own files back first:
    launcher_dlss5.repair_for_restore does that from the unpacked package."""
    for name, (where, _want) in FEEDER_FILES.items():
        shutil.copyfile(os.path.join(folder, name), os.path.join(bootloader, *where.split("/")))
    set_cpu_sync(bootloader)
    park_window(bootloader)


def update_feeder(kit, bootloader, log=print, fetch=None):
    """Every PLAY while DLSS 5 is installed: a launcher update that pins a newer feeder build brings it to an install
    made with the older one. Nothing is asked for when the two files are the pinned ones. A failed download leaves
    the feeder that is there (it works; only what the newer build adds is missing). Returns True when it replaced it."""
    def pinned(where, want):
        path = os.path.join(bootloader, *where.split("/"))
        return os.path.isfile(path) and sha256(path) == want        # a file that is gone is fetched again too
    try:
        if all(pinned(where, want) for where, want in FEEDER_FILES.values()):
            return False
        folder = fetch_feeder(kit, log=log, fetch=fetch)
        for name, (where, _want) in FEEDER_FILES.items():           # the two files only: the helper's window stays
            shutil.copyfile(os.path.join(folder, name), os.path.join(bootloader, *where.split("/")))    # as the player has it
        set_cpu_sync(bootloader)
        log("DLSS 5: the feeder is now %s." % FEEDER_TAG)
        return True
    except Exception as problem:
        log("DLSS 5: the newer feeder could not be fetched (%s); the one that is there stays." % problem)
        return False


def prepare_proton(kit, proton, prefix, installed, log=print, fetch=None):
    """Every PLAY (launcher_linux.prepare_dlss5) and after Remove: with DLSS 5 installed, Proton as dgVoodoo and
    ReShade need it; without, as it came. Only a missing shader compiler is survivable: it is logged and PLAY goes on."""
    if installed:
        if proton:
            try:
                n = hide_wine_names(proton)
                if n:
                    log("DLSS 5: Wine's own names hidden from dgVoodoo in %d of Proton's 32-bit files." % n)
            except OSError as problem:
                # half-way is no state to play in: back to Proton as it came (the game then runs without DLSS 5)
                log("DLSS 5: Proton's files could not be prepared (%s); DLSS 5 won't work this time." % problem)
                try:
                    show_wine_names(proton)
                except OSError as second:
                    log("DLSS 5: ...and could not be put back either (%s). PLAY tries again next time." % second)
        try:
            ensure_compiler(kit, prefix, log=log, fetch=fetch)
        except Exception as problem:
            log("DLSS 5: Microsoft's shader compiler could not be fetched (%s); its effect won't load. PLAY tries "
                "again next time." % problem)
        return
    root = os.path.dirname(proton) if proton else ""
    for name in (os.listdir(root) if os.path.isdir(root) else []):          # an older Proton that was patched, too
        try:
            if show_wine_names(os.path.join(root, name)):
                log("DLSS 5: %s is as it came again." % name)
        except OSError as problem:
            log("DLSS 5: %s could not be put back as it came (%s); the next PLAY tries again." % (name, problem))
    restore_compiler(prefix, proton)
