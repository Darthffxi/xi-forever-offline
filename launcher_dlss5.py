"""DLSS 5 (FFXI-DLSS5-Clarity) for XI: Forever Offline.

Drives OpMoonRise2/FFXI-DLSS5-Clarity (MIT installer; bundled parts keep their own licences, see its
CREDITS.md). We never host its zip (dgVoodoo's readme forbids bundling inside launchers): it is
downloaded from its GitHub release at install time and its binaries are checked against the hashes the
project itself pins (tools/known-good.json).

NVIDIA's two runtimes are never shipped: the player picks them. Which nvngx_dlssnr.dll is right depends
on the card:
  * RTX 50: NVIDIA's original signed build (or the modified one).
  * RTX 20/30/40: the modified build from the RenoDX Discord. NVIDIA's original fails silently there
    (DLAA only).

The on/off switch only writes `enabled=` in <bootloader>/dlss5-feed.cfg. The feeder re-reads that file
every second, so it also works with the game open. Clarity's Restore refuses if any installed file
changed, so before removing we put back the exact bytes of every file we (or the player, through
the feeder's own menus) may have changed since the install.

No GUI here: launcher_gui.pyw calls these functions. Windows only (PowerShell, Win32_VideoController).
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import urllib.request
import zipfile

REPO = "OpMoonRise2/FFXI-DLSS5-Clarity"
VERSION = "1.3.3"
ZIP_NAME = "FFXI-DLSS5-Clarity-%s.zip" % VERSION
ZIP_URL = "https://github.com/%s/releases/download/v%s/%s" % (REPO, VERSION, ZIP_NAME)
HOME_PAGE = "https://github.com/%s" % REPO
RENODX_DISCORD = "https://discord.com/invite/renodx"

# Clarity's tools/known-good.json at v1.3.3 (commit 731283b).
KNOWN_GOOD = {
    "payload/d3d8.dll": "D03E2562178DB1FCF3493FC0A0B23A465E35C55D73ADB3EC095BE866CD662704",
    "payload/host64/winmm.dll": "2B5BE45C8BE3CA353F38E4EEFCD7EBD17C9A9ADF8AE612806FD0C6629A7CCDF7",
    "payload/host64/nvngx.dll_dlssnr.dll": "17CF51D25D142D0BE15FCAC945CC928C37849A1CB61011CB9C742D72DF86647C",
    "payload/dlss5-feed.addon32": "BFE24218BE719CF5B91D829283953432907922333280931B755D83AC793FD8B2",
    "payload/host64/dlss5-feed-host64.exe": "C835754277A0590780D846443F314A83A30E2D2815EE0B2F7C18F1A24F252936",
    "payload/ffxi-clarity-shaders/Shaders/DLSS5_Feed.fx": "C4BA1610DF8E1593FAA7C203D6D0517058D3A8ECF2DFDA18CA67849844391456",
}

# nvngx_dlssnr.dll builds Clarity knows by hash (Setup.ps1 DlssNrBuild). Both say 310.8.0.
DLSSNR_MODIFIED = {"8270B350CD82DE5CE89806872CDD6B6A9249B80836B91BBEB3573470744CC206"}
DLSSNR_ORIGINAL = {"E16BCF15E16E13F527491CDF7845B2FE6521A738D8F7C9C721866A8496E1FC8E"}

# The choices the setup page offers. "auto" is what Windows reports.
CARD_CHOICES = [
    ("rtx50", "GeForce RTX 50 series (5050 - 5090)"),
    ("rtx2040", "GeForce RTX 20 / 30 / 40 series"),
    ("other_rtx", "Other RTX card (workstation, TITAN RTX)"),
    ("none", "Not an RTX card (GTX, AMD, Intel)"),
]

STATE_FILE = "dlss5.json"          # in the kit folder, next to config.json
SNAP_DIR = "XIFO-DLSS5-snapshot"   # in the bootloader folder
# Files the feeder or OptiScaler rewrite at run time (our switch, Save INI, overlay changes). The
# rest of Clarity's receipt is binaries and shaders nobody edits.
SNAP_FILES = ["dlss5-feed.cfg", "host64/OptiScaler.ini", "ReShade.ini", "host64/ReShade.ini",
              "ReshadeEffectShaderToggler.ini", "FFXI-Clarity.ini"]
# (2026-12-14, Wizardmanguy: Remove stopped on FFXI-Clarity.ini) settings files: when no copy matches what was installed,
# Remove accepts them as they are (Clarity's Restore puts the originals back or deletes them anyway)
SETTINGS_EXT = (".ini", ".cfg")


# ---------------------------------------------------------------- helpers

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest().upper()


def is_x64_dll(path):
    """True for a PE file whose machine type is AMD64."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
        if head[:2] != b"MZ":
            return False
        pe = int.from_bytes(head[0x3C:0x40], "little")
        return head[pe:pe + 4] == b"PE\0\0" and int.from_bytes(head[pe + 4:pe + 6], "little") == 0x8664
    except (OSError, ValueError):
        return False


def _ps(script, timeout=60):
    """Run Windows PowerShell; returns (exit code, output)."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, timeout=timeout, creationflags=flags)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


# ---------------------------------------------------------------- the card

def card_class(name):
    """One adapter name -> rtx50 / rtx2040 / other_rtx / none (same rules as Clarity's Setup.ps1)."""
    n = name or ""
    if re.search(r"GeForce RTX 50\d0|Blackwell", n, re.I):
        return "rtx50"
    if re.search(r"GeForce RTX [234]0\d0", n, re.I):
        return "rtx2040"
    if re.search(r"\bRTX\b", n, re.I):
        return "other_rtx"
    return "none"


def best_class(names):
    """Laptops list two adapters: the best RTX one decides."""
    order = ["rtx50", "rtx2040", "other_rtx", "none"]
    found = [card_class(n) for n in names] or ["none"]
    return min(found, key=order.index)


def detect_cards():
    """Adapter names Windows reports (empty list when it can't say)."""
    try:
        code, out = _ps("Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }", 30)
    except (OSError, subprocess.SubprocessError):
        return []
    return [l.strip() for l in out.splitlines() if l.strip()] if code == 0 else []


def needs_modified(card):
    """True when the card needs the modified nvngx_dlssnr.dll."""
    return card in ("rtx2040", "other_rtx")


# ---------------------------------------------------------------- the two NVIDIA files

def dlssnr_build(path):
    """modified / original / unknown, by hash first, then by NVIDIA's signature (Windows only)."""
    h = sha256(path)
    if h in DLSSNR_MODIFIED:
        return "modified"
    if h in DLSSNR_ORIGINAL:
        return "original"
    try:
        code, out = _ps("(Get-AuthenticodeSignature -LiteralPath '%s').Status" % path.replace("'", "''"), 30)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    status = out.strip().splitlines()[-1] if out.strip() else ""
    if status == "Valid":
        return "original"
    if status == "HashMismatch":   # editing it broke NVIDIA's signature: that is the modified build
        return "modified"
    return "unknown"


def check_dlls(card, dlss_path, dlssnr_path):
    """What the setup page shows under the two file boxes: (problems, notes). Problems block Install."""
    problems, notes = [], []
    if card == "none":
        problems.append("DLSS needs an NVIDIA RTX card. GTX, AMD and Intel cards can't run it.")
    for label, path, want in (("nvngx_dlss.dll", dlss_path, "nvngx_dlss.dll"),
                              ("nvngx_dlssnr.dll", dlssnr_path, "nvngx_dlssnr.dll")):
        if not path:
            problems.append("Pick your %s." % label)
        elif not os.path.isfile(path):
            problems.append("%s: file not found." % label)
        elif os.path.basename(path).lower() != want:
            problems.append("That file is %s, not %s." % (os.path.basename(path), want))
        elif not is_x64_dll(path):
            problems.append("%s is not a 64-bit DLL." % label)
    if problems or card == "none":
        return problems, notes
    build = dlssnr_build(dlssnr_path)
    if needs_modified(card):
        if build == "original":
            problems.append("This nvngx_dlssnr.dll is NVIDIA's original. On RTX 20/30/40 cards it does nothing "
                            "(you'd only get anti-aliasing). Get the modified build from the RenoDX Discord.")
        elif build == "unknown":
            notes.append("Couldn't tell which nvngx_dlssnr.dll build this is. If the picture doesn't change "
                         "in game, it's NVIDIA's original: get the modified one from the RenoDX Discord.")
        else:
            notes.append("Modified nvngx_dlssnr.dll: right for your card.")
    else:
        notes.append({"original": "NVIDIA's original nvngx_dlssnr.dll: right for RTX 50.",
                      "modified": "Modified nvngx_dlssnr.dll: works on RTX 50 too.",
                      "unknown": "Unknown nvngx_dlssnr.dll build; RTX 50 runs either one."}[build])
    return problems, notes


# ---------------------------------------------------------------- download and unpack

def download(dest_dir, progress=None):
    """Fetch the pinned release zip into dest_dir; returns its path."""
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, ZIP_NAME)
    req = urllib.request.Request(ZIP_URL, headers={"User-Agent": "XI-Forever-Offline-launcher"})
    with urllib.request.urlopen(req, timeout=60) as r, open(path + ".part", "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            block = r.read(1 << 16)
            if not block:
                break
            f.write(block)
            done += len(block)
            if progress:
                progress(done, total)
    os.replace(path + ".part", path)
    return path


def unpack(zip_path, bootloader):
    """Extract into <bootloader>/FFXI-DLSS5-Clarity-<ver>/ and check the pinned binaries."""
    top = "FFXI-DLSS5-Clarity-%s/" % VERSION
    target = os.path.join(bootloader, top.rstrip("/"))
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            if not name.startswith(top) or ".." in name.split("/"):
                raise ValueError("Unexpected file in the Clarity zip: %s" % info.filename)
        z.extractall(bootloader)
    for rel, want in KNOWN_GOOD.items():
        got = sha256(os.path.join(target, *rel.split("/")))
        if got != want:
            raise ValueError("%s doesn't match Clarity's tested build. Not installing." % rel)
    return target


# ---------------------------------------------------------------- install / switch / remove

def _run_setup(package, action, bootloader, extra=()):
    script = os.path.join(package, "Setup.ps1")
    args = " ".join(["-Action", action, "-Target", "'%s'" % bootloader.replace("'", "''")] + list(extra))
    return _ps("& '%s' %s" % (script.replace("'", "''"), args), 300)


def graphics_problem(g):
    """Clarity needs FFXI's 3D background square and different from the window (README: background resolution)."""
    if g.get("bg_w") != g.get("bg_h"):
        return ("Set the 3D background to a square size on the Graphics page (4096 x 4096 is best). "
                "Now it's %s x %s." % (g.get("bg_w"), g.get("bg_h")))
    if (g.get("bg_w"), g.get("bg_h")) == (g.get("screen_w"), g.get("screen_h")):
        return "The 3D background can't be the same size as the window. Use 4096 x 4096 on the Graphics page."
    return None


def install(kit, bootloader, zip_path, dlss_path, dlssnr_path, card, depth=4096, log=print):
    """Unpack, put the two DLLs in Dependencies\\, run Clarity's Check then Install. Returns the state."""
    package = unpack(zip_path, bootloader)
    deps = os.path.join(package, "Dependencies")
    os.makedirs(deps, exist_ok=True)
    shutil.copy2(dlss_path, os.path.join(deps, "nvngx_dlss.dll"))
    shutil.copy2(dlssnr_path, os.path.join(deps, "nvngx_dlssnr.dll"))
    extra = ["-DepthFilter", str(int(depth))]
    if card == "other_rtx":
        extra.append("-SkipGpuCheck")   # the player says RTX; Windows' name for it didn't match
    for action in ("Check", "Install"):
        code, out = _run_setup(package, action, bootloader, extra)
        for line in out.splitlines():
            log(line)
        needed = [l[len("NEEDED: "):] for l in out.splitlines() if l.startswith("NEEDED: ")]
        if code != 0 or needed:
            raise RuntimeError("\n".join(needed) or "Clarity's %s step failed (see the log)." % action)
    m = re.search(r"Installed\. Backup: (.+)", out)
    if not m:
        raise RuntimeError("Clarity installed but didn't name its backup folder (see the log).")
    snap = os.path.join(bootloader, SNAP_DIR)
    os.makedirs(snap, exist_ok=True)
    for rel in SNAP_FILES:
        src = os.path.join(bootloader, *rel.split("/"))
        if os.path.isfile(src):
            dst = os.path.join(snap, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
    # (2026-12-10, lilibun: Remove said "Changed since installation") every file Clarity's receipt lists, as installed:
    # its tools also rewrite FFXI-Clarity.ini and more at run time, and Restore wants each one back as it was
    try:
        receipt = read_receipt(m.group(1).strip())
        for full, rel, _after in receipt_files(receipt, bootloader):
            if os.path.isfile(full):
                dst = os.path.join(snap, *rel.split("/"))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(full, dst)
    except (OSError, ValueError) as problem:
        log("DLSS 5: the installed files could not all be kept aside (%s); Remove may need Clarity's own files." % problem)
    state = {"version": VERSION, "bootloader": bootloader, "package": package,
             "backup": m.group(1).strip(), "card": card, "depth": int(depth), "enabled": True}
    save_state(kit, state)
    return state


def load_state(kit):
    try:
        with open(os.path.join(kit, STATE_FILE), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save_state(kit, state):
    with open(os.path.join(kit, STATE_FILE), "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def set_enabled(kit, on):
    """The switch: enabled=1/0 in dlss5-feed.cfg (picked up within a second, even in game)."""
    state = load_state(kit)
    if not state:
        return False
    cfg = os.path.join(state["bootloader"], "dlss5-feed.cfg")
    with open(cfg, encoding="utf-8", errors="replace") as f:
        text = f.read()
    line = "enabled=%d" % (1 if on else 0)
    text, n = re.subn(r"(?m)^enabled=\d+", line, text)
    if not n:
        text = line + "\n" + text
    with open(cfg, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    state["enabled"] = bool(on)
    save_state(kit, state)
    return True


def read_receipt(backup):
    """Clarity's receipt.json in its backup folder (PowerShell writes it with a BOM)."""
    with open(os.path.join(backup, "receipt.json"), encoding="utf-8-sig") as f:
        return json.load(f)


def receipt_files(receipt, bootloader):
    """[(full path, path as kept in the snapshot, hash right after install)] of every file Clarity installed or changed:
    the bootloader folder's ("Files") and the game folder's ("Game": kept under game/ in the snapshot)."""
    out = []
    for e in receipt.get("Files") or []:
        rel = str(e.get("Path", "")).replace("\\", "/")
        if rel and not os.path.isabs(rel) and ".." not in rel.split("/"):
            out.append((os.path.join(bootloader, *rel.split("/")), rel, str(e.get("After") or "").upper()))
    game = receipt.get("Game") or {}
    for e in game.get("Files") or []:
        name = str(e.get("Path", ""))
        if name and not any(c in name for c in "\\/:"):
            out.append((os.path.join(str(game.get("Dir", "")), name), "game/" + name, str(e.get("After") or "").upper()))
    return out


def repair_for_restore(state, log=print):
    """(2026-12-10, lilibun) Clarity's Restore stops ("Changed since installation") when any file it installed is not
    byte for byte as it left it. Each such file is put back from a copy with the right hash: our snapshot first, then the
    unpacked package's payload (lilibun's own fix by hand). Returns (put back, [files no copy matches], [files missing])."""
    boot = state["bootloader"]
    snap = os.path.join(boot, SNAP_DIR)
    payload = os.path.join(state.get("package") or "", "payload")
    fixed, bad, missing = 0, [], []
    for full, rel, after in receipt_files(read_receipt(state["backup"]), boot):
        if os.path.isfile(full) and sha256(full) == after:
            continue
        name = rel[len("game/"):] if rel.startswith("game/") else rel
        for cand in (os.path.join(snap, *rel.split("/")), os.path.join(payload, *name.split("/"))):
            if os.path.isfile(cand) and sha256(cand) == after:
                os.makedirs(os.path.dirname(full), exist_ok=True)
                shutil.copy2(cand, full)
                fixed += 1
                break
        else:
            (bad if os.path.isfile(full) else missing).append(rel)
    if fixed:
        log("DLSS 5: put back %d file(s) that had changed since installation." % fixed)
    return fixed, bad, missing


def accept_settings(state, rels, log=print):
    """Settings files nobody can put back byte for byte (rewritten by ReShade's overlay or by hand, and no matching copy
    kept): their hash in Clarity's receipt is set to what is there now, so Restore goes ahead. Restore then puts the
    player's own originals back from its backup (or deletes the file it added), so nothing of theirs is lost. The receipt
    is kept first as receipt.json.before-xifo. Returns the files accepted."""
    path = os.path.join(state["backup"], "receipt.json")
    receipt = read_receipt(state["backup"])
    boot = state["bootloader"]
    wanted = {r for r in rels if r.lower().endswith(SETTINGS_EXT)}
    done = []
    for full, rel, _after in receipt_files(receipt, boot):
        if rel not in wanted or not os.path.isfile(full):
            continue
        now = sha256(full)
        if rel.startswith("game/"):
            entries, name = (receipt.get("Game") or {}).get("Files") or [], rel[len("game/"):]
        else:
            entries, name = receipt.get("Files") or [], rel
        for e in entries:
            if str(e.get("Path", "")).replace("\\", "/") == name:
                e["After"] = now
                done.append(rel)
    if done:
        keep = path + ".before-xifo"
        if not os.path.isfile(keep):
            shutil.copy2(path, keep)
        with open(path, "w", encoding="utf-8-sig") as f:
            json.dump(receipt, f, indent=2)
        log("DLSS 5: %s changed since installation; removing it as it is now." % ", ".join(done))
    return done


def remove(kit, log=print):
    """Put the changed files back as installed, then run Clarity's Restore with its backup."""
    state = load_state(kit)
    if not state:
        return False
    boot = state["bootloader"]
    snap = os.path.join(boot, SNAP_DIR)
    for rel in SNAP_FILES:
        src = os.path.join(snap, *rel.split("/"))
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(boot, *rel.split("/")))
    try:
        _fixed, bad, missing = repair_for_restore(state, log)
    except (OSError, ValueError) as problem:
        bad, missing = [], []
        log("DLSS 5: Clarity's receipt could not be read (%s)." % problem)
    if missing and not bad:
        # (lilibun deleted the files by hand: the launcher still counted DLSS 5 as installed) nothing left to restore
        # with Clarity; the launcher lets go of it, and the originals stay in Clarity's backup folder
        os.remove(os.path.join(kit, STATE_FILE))
        log("DLSS 5: some of its files were already deleted, so the launcher no longer counts it as installed. Your "
            "original files are in %s if you need any of them back." % state["backup"])
        return True
    if bad:
        try:
            ok = set(accept_settings(state, bad, log))
        except (OSError, ValueError) as problem:
            ok = set()
            log("DLSS 5: Clarity's receipt could not be updated (%s)." % problem)
        bad = [r for r in bad if r not in ok]
    if bad:
        raise RuntimeError("These DLSS 5 files were changed and can't be put back as installed, so Clarity won't remove "
                           "it: " + ", ".join(bad[:8]))
    code, out = _run_setup(state["package"], "Restore", boot,
                           ["-Backup", "'%s'" % state["backup"].replace("'", "''")])
    for line in out.splitlines():
        log(line)
    if code != 0:
        raise RuntimeError("Clarity's Restore stopped (see the log). Nothing was put back.")
    os.remove(os.path.join(kit, STATE_FILE))
    return True


# ---------------------------------------------------------------- the DLSS 5 page (CONFIG / OPTIONS)

def build_tab(parent, kit, bootloader_fn, graphics_fn, colours, fonts):
    """The page. bootloader_fn() -> Ashita's bootloader folder; graphics_fn() -> the Graphics page's values."""
    import threading
    import tkinter as tk
    import webbrowser
    from tkinter import filedialog, messagebox, ttk

    BG, PANEL, PANEL2, FG, DIM, ACCENT = (colours[k] for k in ("bg", "panel", "panel2", "fg", "dim", "accent"))
    BAD = colours.get("bad", "#e06c6c")
    UI, MONO = fonts
    page = tk.Frame(parent, bg=BG)
    labels = [label for _key, label in CARD_CHOICES]
    card = tk.StringVar()
    dlss = tk.StringVar()
    dlssnr = tk.StringVar()
    seen = tk.StringVar(value="Looking at your graphics card...")
    status = tk.StringVar()
    on = tk.BooleanVar(value=bool((load_state(kit) or {}).get("enabled", True)))
    busy = [False]

    def key():
        return next((k for k, label in CARD_CHOICES if label == card.get()), "none")

    tk.Label(page, text="DLSS 5 (experimental)", bg=BG, fg=FG, font=(UI, 11, "bold")).pack(anchor="w", padx=14, pady=(14, 2))
    # (2026-12-10, Torvo, from helping players: RTX 30+, Ollama, TrueFPS at 30)
    tk.Label(page, text="NVIDIA's DLSS anti-aliasing plus DLSS 5's AI relighting, through FFXI-DLSS5-Clarity by OpMoonRise2. "
                        "NVIDIA RTX cards only. It is heavy (about 27-29 fps on an RTX 4060 at 1440p) and it opens a second "
                        "\"DLSS 5 Feed host\" window beside the game. It brings its own dgVoodoo and ReShade, so while it is "
                        "installed the Shaders page stays hands-off. An RTX 30 series card or newer is "
                        "recommended; close the squad chat AI (Ollama) while you use it, and if you use TrueFPS, cap it at 30 "
                        "fps (uncapped causes hitching).",
             bg=BG, fg=DIM, wraplength=860, justify="left", font=(UI, 9)).pack(anchor="w", padx=14)
    tk.Label(page, textvariable=status, bg=BG, fg=ACCENT, font=(UI, 11, "bold")).pack(anchor="w", padx=14, pady=(8, 2))

    grid = tk.Frame(page, bg=BG)
    grid.pack(fill="x", padx=14, pady=4)
    tk.Label(grid, text="1. Your graphics card", bg=BG, fg=FG, anchor="w", width=24).grid(row=0, column=0, sticky="w")
    box = ttk.Combobox(grid, values=labels, textvariable=card, state="readonly", width=48)
    box.grid(row=0, column=1, sticky="w", padx=6)
    tk.Label(grid, textvariable=seen, bg=BG, fg=DIM, font=(UI, 8)).grid(row=1, column=1, sticky="w", padx=6)
    hint = tk.StringVar()
    for row, (text, var, name) in enumerate((("2. nvngx_dlss.dll", dlss, "nvngx_dlss.dll"),
                                             ("3. nvngx_dlssnr.dll", dlssnr, "nvngx_dlssnr.dll")), start=1):
        r = row * 2
        tk.Label(grid, text=text, bg=BG, fg=FG, anchor="w", width=24).grid(row=r, column=0, sticky="w", pady=(6, 0))
        tk.Entry(grid, textvariable=var, bg=PANEL2, fg=FG, insertbackground=FG, relief="flat", width=60).grid(row=r, column=1, padx=6, pady=(6, 0))
        tk.Button(grid, text="Browse...", bg=PANEL2, fg=FG, relief="flat", padx=8,
                  command=lambda v=var, n=name: pick(v, n)).grid(row=r, column=2, pady=(6, 0))
    tk.Label(grid, textvariable=hint, bg=BG, fg=DIM, font=(UI, 8), wraplength=620, justify="left").grid(
        row=5, column=1, columnspan=2, sticky="w", padx=6)
    verdict = tk.Label(page, text="", bg=BG, fg=DIM, wraplength=860, justify="left", font=(UI, 9))
    verdict.pack(anchor="w", padx=14, pady=(6, 2))

    bar = tk.Frame(page, bg=BG)
    bar.pack(anchor="w", padx=14, pady=4)

    def button(text, command):
        b = tk.Button(bar, text=text, command=command, bg=PANEL2, fg=FG, relief="flat", padx=12, pady=4)
        b.pack(side="left", padx=(0, 6))
        return b
    install_btn = button("Install DLSS 5", lambda: do_install())
    switch = tk.Checkbutton(bar, text="DLSS 5 on", variable=on, command=lambda: do_switch(), bg=BG, fg=FG,
                            selectcolor=PANEL, activebackground=BG, activeforeground=FG)
    switch.pack(side="left", padx=(6, 12))
    remove_btn = button("Remove", lambda: do_remove())
    button("Clarity's page", lambda: webbrowser.open(HOME_PAGE))
    button("RenoDX Discord", lambda: webbrowser.open(RENODX_DISCORD))

    log = tk.Text(page, height=9, bg=PANEL, fg=DIM, relief="flat", font=(MONO, 9), state="disabled", bd=0, highlightthickness=0)
    log.pack(fill="both", expand=True, padx=14, pady=(8, 6))
    tk.Label(page, text="Close the game before installing or removing. The on/off switch works any time, even in game. "
                        "Keys in game: Ctrl+Shift+F3 neural pass off (anti-aliasing stays), Ctrl+Shift+F4/F5/F6 back on with the "
                        "Default / Natural / Cinematic style, Ctrl+F9 shows the DLSS 5 window.",
             bg=BG, fg=DIM, wraplength=860, justify="left", font=(UI, 8)).pack(anchor="w", padx=14, pady=(0, 10))

    def write(line):
        def go():
            log.configure(state="normal")
            log.insert("end", line + "\n")
            log.see("end")
            log.configure(state="disabled")
        page.after(0, go)

    def pick(var, name):
        chosen = filedialog.askopenfilename(title="Choose " + name, filetypes=[(name, name), ("DLL files", "*.dll")])
        if chosen:
            var.set(os.path.normpath(chosen))

    def refresh(*_):
        state = load_state(kit)
        k = key()
        if k == "rtx50":
            hint.set("RTX 50: NVIDIA's own nvngx_dlssnr.dll works (from a DLSS 5 game such as NBA 2K27, or DLSS Swapper). "
                     "nvngx_dlss.dll comes with any DLSS game, or DLSS Swapper.")
        elif k in ("rtx2040", "other_rtx"):
            hint.set("RTX 20/30/40: you need the MODIFIED nvngx_dlssnr.dll from the RenoDX Discord (button below). "
                     "NVIDIA's own one does nothing on these cards. nvngx_dlss.dll comes with any DLSS game, or DLSS Swapper.")
        else:
            hint.set("DLSS only runs on NVIDIA RTX cards.")
        if state:
            status.set("Status: installed (Clarity %s), %s" % (state.get("version", "?"), "ON" if state.get("enabled") else "OFF"))
            verdict.configure(text="", fg=DIM)
            install_btn.configure(state="disabled")
            switch.configure(state="normal")
            remove_btn.configure(state="normal")
            return
        status.set("Status: not installed")
        switch.configure(state="disabled")
        remove_btn.configure(state="disabled")
        problems, notes = check_dlls(k, dlss.get().strip(), dlssnr.get().strip()) if (dlss.get() or dlssnr.get() or k == "none") \
            else (["Pick your two NVIDIA files."], [])
        gp = graphics_problem(graphics_fn())
        if gp:
            problems.append(gp)
        verdict.configure(text="\n".join(problems + notes), fg=BAD if problems else ACCENT)
        install_btn.configure(state="disabled" if problems or busy[0] else "normal")

    def work(job, done):
        busy[0] = True
        for b in (install_btn, remove_btn):
            b.configure(state="disabled")

        def run():
            try:
                job()
                err = None
            except Exception as e:      # shown to the player as it is
                err = str(e)
            def finish():
                busy[0] = False
                if err:
                    write("Stopped: " + err)
                    messagebox.showerror("DLSS 5", err)
                else:
                    done()
                refresh()
            page.after(0, finish)
        threading.Thread(target=run, daemon=True).start()

    def do_install():
        boot = bootloader_fn()
        if not boot or not os.path.isfile(os.path.join(boot, "xiloader.exe")):
            messagebox.showerror("DLSS 5", "Couldn't find Ashita's bootloader folder (the one with xiloader.exe).")
            return
        g = graphics_fn()

        def job():
            write("Downloading %s ..." % ZIP_NAME)
            z = download(os.path.join(kit, "downloads"))
            write("Checking and installing (Clarity's own Check, then Install) ...")
            install(kit, boot, z, dlss.get().strip(), dlssnr.get().strip(), key(), depth=g["bg_w"], log=write)
        work(job, lambda: (on.set(True), write("Done. Press PLAY: the \"DLSS 5 Feed host\" window opens beside the game.")))

    def do_switch():
        try:
            set_enabled(kit, on.get())
        except OSError as e:
            messagebox.showerror("DLSS 5", str(e))
        write("DLSS 5 %s." % ("on" if on.get() else "off (dgVoodoo and ReShade stay; the DLSS 5 feed stops)"))
        refresh()

    def do_remove():
        if not messagebox.askyesno("DLSS 5", "Remove DLSS 5 and put back the files it replaced? Close the game first."):
            return
        work(lambda: remove(kit, log=write), lambda: write("Removed. Your earlier dgVoodoo / ReShade files are back."))

    for var in (card, dlss, dlssnr):
        var.trace_add("write", refresh)

    # (2026-12-10, Kenny Wong's report and fix) the lookup runs on a thread that only stores its answer: a thread may not call
    # page.after before the launcher's main loop runs (Tk raises "main thread is not in main loop" and the page stayed on
    # "Looking at your graphics card..."). The window checks for the answer itself.
    found = []

    def show_cards():
        if not found:
            page.after(100, show_cards)
            return
        names = found[0]
        if not card.get():
            card.set(dict(CARD_CHOICES)[best_class(names)])
        seen.set("Windows reports: " + (", ".join(names) if names else "nothing (pick yours)"))

    def detect():
        try:
            found.append(detect_cards())
        except Exception:       # never leave the page waiting
            found.append([])
    threading.Thread(target=detect, daemon=True).start()
    page.after(100, show_cards)
    page.bind("<Visibility>", lambda _e: refresh())   # the Graphics page may have changed meanwhile
    refresh()
    return page
