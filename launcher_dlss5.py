"""DLSS 5 (FFXI-DLSS5-Clarity) for XI: Forever Offline.

Drives OpMoonRise2/FFXI-DLSS5-Clarity (MIT installer; bundled parts keep their own licences, see its
CREDITS.md). We never host its zip (dgVoodoo's readme forbids bundling inside launchers): it is
downloaded from its GitHub release at install time and its binaries are checked against the hashes the
project itself pins (tools/known-good.json).

NVIDIA's two runtimes are not in the kit. Left unpicked, Install fetches them, pinned by hash (2026-12-14, Hurami:
"we want the launcher to fetch them (on Windows too)"): nvngx_dlss.dll from NVIDIA's own GitHub repository (DLSS_URL)
and, after the player says yes, nvngx_dlssnr.dll from a public collection (DLSSNR_HOST). The player can still pick
their own files instead. Which nvngx_dlssnr.dll is right depends on the card:
  * RTX 50: NVIDIA's original signed build (or the modified one).
  * RTX 20/30/40: the modified build from the RenoDX Discord. NVIDIA's original fails silently there
    (DLAA only).

The on/off switch only writes `enabled=` in <bootloader>/dlss5-feed.cfg. The feeder re-reads that file
every second, so it also works with the game open. Clarity's Restore refuses if any installed file
changed, so before removing we put back the exact bytes of every file we (or the player, through
the feeder's own menus) may have changed since the install.

No GUI here: launcher_gui.pyw calls these functions. On Windows, Clarity's own Setup.ps1 installs and removes it
(PowerShell, Win32_VideoController). On Linux / Steam Deck there is no PowerShell: launcher_dlss5_linux.py runs the same
steps, the NVIDIA driver names the card, and launcher_linux.game_env has Proton load what Clarity installed.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import urllib.request
import zipfile

IS_WINDOWS = os.name == "nt"

REPO = "OpMoonRise2/FFXI-DLSS5-Clarity"
VERSION = "1.3.3"
ZIP_NAME = "FFXI-DLSS5-Clarity-%s.zip" % VERSION
ZIP_URL = "https://github.com/%s/releases/download/v%s/%s" % (REPO, VERSION, ZIP_NAME)
HOME_PAGE = "https://github.com/%s" % REPO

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

# (2026-12-13, Zadagast) nvngx_dlss.dll is public: NVIDIA's own DLSS repository on GitHub. Left unpicked, the launcher
# fetches it from there (pinned).
DLSS_VERSION = "310.9.16"
DLSS_URL = "https://github.com/NVIDIA/DLSS/raw/v%s/lib/Windows_x86_64/rel/nvngx_dlss.dll" % DLSS_VERSION
DLSS_SHA256 = "D00B5B0AB29C3CA101B70C3A5ECB3A01B7EF33766A3383A28A18623083E6123E"

# (2026-12-13, Zadagast: "the users won't have these files, right?") nvngx_dlssnr.dll, the relighting model. NVIDIA has no
# download for it and the launcher never ships it: left unpicked, Install fetches it from a public collection other
# DLSS 5 tools already install from (RankFTW/rhi-repo's releases on GitHub; DLSS5-Feeder's own installer uses it), after
# the player says yes (dlssnr_question). Pinned twice: the zip's SHA-256 and the DLL's.
#   modified: the build for RTX 20/30/40 cards. Tested here: RTX 4070 SUPER, driver 620.73.04, 58 fps with relighting.
#   original: NVIDIA's own signed 310.9.16 (signature valid), which only relights on RTX 50.
DLSSNR_HOST = "github.com/RankFTW/rhi-repo"
DLSSNR_PUBLIC = {
    "modified": ("https://github.com/RankFTW/rhi-repo/releases/download/dlssnr-310.8.0-RTX40/nvngx_dlssnr_310.8.0-RTX40.zip",
                 "46124CFAEF532AD5F6DA07494772EA8C1B3E719F934E254385697F38D1289E3F",
                 "4B8D19BC3EFF58A084F5ECA7489C921501C203450169FB82FF4F649A4482BA05", 106),
    "original": ("https://github.com/RankFTW/rhi-repo/releases/download/dlssnr-310.9.16-nvidia/nvngx_dlssnr_310.9.16-nvidia.zip",
                 "5277355F0578D36F2A25413D8C7FF4C6F9966CEA5BAD714305F23B20173E09F6",
                 "2BC19BC09A7B89DD44F73E2AC0108FCC586E2154BDD0830F242F4F040E28789F", 177),
}
DLSSNR_MODIFIED.add(DLSSNR_PUBLIC["modified"][2])
DLSSNR_ORIGINAL.add(DLSSNR_PUBLIC["original"][2])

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


def linux_cards(read=None, run=subprocess.run):
    """Adapter names on Linux: NVIDIA's driver first (/proc/driver/nvidia/gpus/*/information, "Model: ..."), then
    nvidia-smi, then lspci (its "[GeForce RTX 4070 SUPER]" part). Empty when none of them can say."""
    def _read(path):
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    read = read or _read
    names = []
    root = "/proc/driver/nvidia/gpus"
    try:
        for bus in sorted(os.listdir(root)):
            try:
                m = re.search(r"(?m)^Model:\s*(.+)$", read(os.path.join(root, bus, "information")))
            except OSError:
                continue
            if m:
                names.append(m.group(1).strip())
    except OSError:
        pass
    if names:
        return names
    try:
        p = run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, timeout=15)
        names = [l.strip() for l in (p.stdout or "").splitlines() if l.strip()] if p.returncode == 0 else []
    except (OSError, subprocess.SubprocessError):
        names = []
    if names:
        return names
    try:
        p = run(["lspci", "-mm"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return []
    for line in (p.stdout or "").splitlines():
        if not re.search(r'"(VGA compatible controller|3D controller|Display controller)"', line):
            continue
        fields = re.findall(r'"([^"]*)"', line)
        device = fields[3] if len(fields) > 3 else ""
        m = re.search(r"\[([^\]]+)\]", device)
        names.append(" ".join(x for x in (fields[2] if len(fields) > 2 else "", m.group(1) if m else device) if x))
    return names


LINUX_DRIVER = (615,)       # the first NVIDIA Linux branch whose DLSS 5 relighting ("feature 18") answers (616.56 on Windows)


def linux_driver(read=None, run=subprocess.run):
    """NVIDIA's Linux driver version ("620.73.04"): /proc/driver/nvidia/version, then nvidia-smi. '' when neither says."""
    def _read(path):
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    try:
        m = re.search(r"(?m)^NVRM version:.*?\s(\d+\.\d+(?:\.\d+)?)\s", (read or _read)("/proc/driver/nvidia/version"))
        if m:
            return m.group(1)
    except OSError:
        pass
    try:
        p = run(["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return ""
    m = re.search(r"\d+\.\d+(?:\.\d+)?", p.stdout or "") if p.returncode == 0 else None
    return m.group(0) if m else ""


def driver_note(version):
    """(2026-12-13, Zadagast: driver 595 gave anti-aliasing only, 620 the relighting) What the page says about an NVIDIA
    Linux driver older than LINUX_DRIVER; '' when it is new enough or unknown."""
    numbers = tuple(int(x) for x in re.findall(r"\d+", version or ""))
    if not numbers or numbers >= LINUX_DRIVER:
        return ""
    return ("Your NVIDIA driver is %s. DLSS 5's relighting needs %d or newer on Linux: with this one you only get "
            "anti-aliasing. Update the driver through your system's driver tool." % (version, LINUX_DRIVER[0]))


def detect_cards():
    """Adapter names the system reports (empty list when it can't say)."""
    if not IS_WINDOWS:
        return linux_cards()
    try:
        code, out = _ps("Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }", 30)
    except (OSError, subprocess.SubprocessError):
        return []
    return [l.strip() for l in out.splitlines() if l.strip()] if code == 0 else []


def needs_modified(card):
    """True when the card needs the modified nvngx_dlssnr.dll."""
    return card in ("rtx2040", "other_rtx")


# ---------------------------------------------------------------- the two NVIDIA files

SPC_INDIRECT_DATA = bytes.fromhex("060a2b0601040182370201 04".replace(" ", ""))    # OID 1.3.6.1.4.1.311.2.1.4
DIGEST_OIDS = ((bytes.fromhex("0609608648016503040201"), "sha256", 32),          # 2.16.840.1.101.3.4.2.1
               (bytes.fromhex("06052b0e03021a"), "sha1", 20))                     # 1.3.14.3.2.26


def authenticode_status(path):
    """(2026-12-13, Zadagast) Linux has no Get-AuthenticodeSignature. This answers its one question that dlssnr_build
    asks: does the file still match the digest in its own signature? "Valid" when it does, "HashMismatch" when the
    file was edited after signing (the modified nvngx_dlssnr.dll), "NotSigned" without a signature. The certificate
    chain is not checked, only the file's own digest: enough to tell the two builds apart, not to trust a file."""
    with open(path, "rb") as f:
        data = f.read()
    pe = int.from_bytes(data[0x3C:0x40], "little")
    if data[:2] != b"MZ" or data[pe:pe + 4] != b"PE\0\0":
        return "NotSigned"
    opt = pe + 24
    magic = int.from_bytes(data[opt:opt + 2], "little")
    dirs = opt + (112 if magic == 0x20B else 96)        # PE32+ / PE32 data directories
    sec_entry = dirs + 4 * 8                            # IMAGE_DIRECTORY_ENTRY_SECURITY
    cert_at = int.from_bytes(data[sec_entry:sec_entry + 4], "little")
    cert_size = int.from_bytes(data[sec_entry + 4:sec_entry + 8], "little")
    if not cert_at or not cert_size or cert_at + cert_size > len(data):
        return "NotSigned"
    blob = data[cert_at + 8:cert_at + cert_size]        # WIN_CERTIFICATE header, then the PKCS#7 SignedData
    at = blob.find(SPC_INDIRECT_DATA)
    if at < 0:
        return "NotSigned"
    for oid, algo, size in DIGEST_OIDS:
        o = blob.find(oid, at)
        if o < 0:
            continue
        d = blob.find(bytes((0x04, size)), o + len(oid))
        if d < 0 or d > o + len(oid) + 8:
            continue
        signed = blob[d + 2:d + 2 + size]
        h = hashlib.new(algo)
        checksum = opt + 64
        h.update(data[:checksum])
        h.update(data[checksum + 4:sec_entry])
        h.update(data[sec_entry + 8:cert_at])
        h.update(data[cert_at + cert_size:])
        return "Valid" if h.digest() == signed else "HashMismatch"
    return "NotSigned"


def dlssnr_build(path):
    """modified / original / unknown, by hash first, then by NVIDIA's signature."""
    h = sha256(path)
    if h in DLSSNR_MODIFIED:
        return "modified"
    if h in DLSSNR_ORIGINAL:
        return "original"
    if not IS_WINDOWS:          # no Get-AuthenticodeSignature: the file's own signature digest (authenticode_status)
        try:
            status = authenticode_status(path)
        except (OSError, ValueError):
            return "unknown"
        return {"Valid": "original", "HashMismatch": "modified"}.get(status, "unknown")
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


def fetch_dlss(kit, log=print, fetch=None):
    """NVIDIA's nvngx_dlss.dll from NVIDIA's own repository into downloads/dlss5/ (kept, checked against DLSS_SHA256)."""
    import launcher_thirdparty as tp
    path = os.path.join(kit, "downloads", "dlss5", "nvngx_dlss.dll")
    if os.path.isfile(path) and sha256(path) == DLSS_SHA256:
        return path
    if os.path.isfile(path):
        os.remove(path)
    log("Getting nvngx_dlss.dll %s from NVIDIA (56 MB)..." % DLSS_VERSION)
    return tp.download_file(DLSS_URL, path, log=log, sha256=DLSS_SHA256, fetch=fetch)


def dlssnr_kind(card):
    return "modified" if needs_modified(card) else "original"


def dlssnr_question(card):
    """What the player is asked before the launcher fetches nvngx_dlssnr.dll for them."""
    mb = DLSSNR_PUBLIC[dlssnr_kind(card)][3]
    if dlssnr_kind(card) == "modified":
        what = ("DLSS 5's relighting needs a file NVIDIA only makes for RTX 50 cards. For RTX 20 / 30 / 40 cards there is a "
                "version modified by the community. It is not from NVIDIA and not from XI: Forever Offline.")
    else:
        what = "DLSS 5's relighting needs NVIDIA's nvngx_dlssnr.dll, which NVIDIA does not offer as a download."
    return ("%s\n\nThe launcher can download it from a public collection other DLSS 5 tools use (%s, %d MB) and checks "
            "that it is exactly the file that was tested.\n\nDownload it?" % (what, DLSSNR_HOST, mb))


def dlssnr_cache(kit, card):
    return os.path.join(kit, "downloads", "dlss5", "dlssnr-" + dlssnr_kind(card), "nvngx_dlssnr.dll")


def have_dlssnr(kit, card):
    """True when the exact pinned file is already downloaded (then Install has nothing to ask)."""
    path = dlssnr_cache(kit, card)
    return os.path.isfile(path) and sha256(path) == DLSSNR_PUBLIC[dlssnr_kind(card)][2]


def fetch_dlssnr(kit, card, log=print, fetch=None):
    """nvngx_dlssnr.dll for this card from DLSSNR_PUBLIC into downloads/dlss5/dlssnr-<kind>/ (kept, both hashes checked)."""
    import zipfile
    import launcher_thirdparty as tp
    kind = dlssnr_kind(card)
    url, zip_sha, dll_sha, mb = DLSSNR_PUBLIC[kind]
    path = dlssnr_cache(kit, card)
    folder = os.path.dirname(path)
    if have_dlssnr(kit, card):
        return path
    log("Getting nvngx_dlssnr.dll (%s, %d MB) from %s..." % (kind, mb, DLSSNR_HOST))
    packed = tp.download_file(url, os.path.join(folder, "nvngx_dlssnr.zip"), log=log, sha256=zip_sha, fetch=fetch)
    try:
        with zipfile.ZipFile(packed) as z:
            member = next((n for n in z.namelist() if n.replace("\\", "/").split("/")[-1].lower() == "nvngx_dlssnr.dll"), None)
            if not member:
                raise RuntimeError("The download has no nvngx_dlssnr.dll in it.")
            with z.open(member) as src, open(path + ".part", "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
    finally:
        os.remove(packed)
    if sha256(path + ".part") != dll_sha:
        os.remove(path + ".part")
        raise RuntimeError("The downloaded nvngx_dlssnr.dll is not the file that was tested. Nothing was installed.")
    os.replace(path + ".part", path)
    return path


def check_dlls(card, dlss_path, dlssnr_path):
    """What the setup page shows under the file boxes: (problems, notes). Problems block Install. No nvngx_dlss.dll
    picked is fine: Install fetches NVIDIA's (fetch_dlss). No nvngx_dlssnr.dll picked is fine too (fetch_dlssnr)."""
    problems, notes = [], []
    if card == "none":
        problems.append("DLSS needs an NVIDIA RTX card. GTX, AMD and Intel cards can't run it.")
    for label, path, want in (("nvngx_dlss.dll", dlss_path, "nvngx_dlss.dll"),
                              ("nvngx_dlssnr.dll", dlssnr_path, "nvngx_dlssnr.dll")):
        if not path:
            continue
        if not os.path.isfile(path):
            problems.append("%s: file not found." % label)
        elif os.path.basename(path).lower() != want:
            problems.append("That file is %s, not %s." % (os.path.basename(path), want))
        elif not is_x64_dll(path):
            problems.append("%s is not a 64-bit DLL." % label)
    if problems or card == "none" or not dlssnr_path:
        return problems, notes
    build = dlssnr_build(dlssnr_path)
    if needs_modified(card):
        if build == "original":
            problems.append("This nvngx_dlssnr.dll is NVIDIA's original. On RTX 20/30/40 cards it does nothing "
                            "(you'd only get anti-aliasing). Press \"Let the launcher get it\" for the right one.")
        elif build == "unknown":
            notes.append("Couldn't tell which nvngx_dlssnr.dll build this is. If the picture doesn't change in game, "
                         "it was NVIDIA's original: use \"Let the launcher get it\" instead.")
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

def _run_setup(package, action, bootloader, depth=None, skip_gpu=False, backup=None):
    """Clarity's Setup.ps1 -Action Check / Install / Restore: (exit code, output). On Linux, launcher_dlss5_linux's port."""
    if not IS_WINDOWS:
        import launcher_dlss5_linux
        return launcher_dlss5_linux.run(package, action, bootloader, depth=depth or 0, depth_given=depth is not None,
                                        skip_gpu=skip_gpu, backup=backup,
                                        cards=None if skip_gpu or action == "Restore" else detect_cards())
    quote = lambda s: "'%s'" % s.replace("'", "''")
    args = ["-Action", action, "-Target", quote(bootloader)]
    if depth is not None:
        args += ["-DepthFilter", str(int(depth))]
    if skip_gpu:
        args.append("-SkipGpuCheck")
    if backup:
        args += ["-Backup", quote(backup)]
    return _ps("& %s %s" % (quote(os.path.join(package, "Setup.ps1")), " ".join(args)), 300)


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
    feeder = None
    if not IS_WINDOWS:      # the feeder that works under Proton (launcher_dlss5_linux), fetched before anything is installed
        import launcher_dlss5_linux
        old_driver = driver_note(linux_driver())
        if old_driver:
            log("DLSS 5: " + old_driver)
        feeder = launcher_dlss5_linux.fetch_feeder(kit, log=log)
    if not dlss_path:
        dlss_path = fetch_dlss(kit, log=log)
    if not dlssnr_path:
        dlssnr_path = fetch_dlssnr(kit, card, log=log)
    package = unpack(zip_path, bootloader)
    deps = os.path.join(package, "Dependencies")
    os.makedirs(deps, exist_ok=True)
    shutil.copy2(dlss_path, os.path.join(deps, "nvngx_dlss.dll"))
    shutil.copy2(dlssnr_path, os.path.join(deps, "nvngx_dlssnr.dll"))
    skip_gpu = card == "other_rtx"     # the player says RTX; the system's name for it didn't match
    for action in ("Check", "Install"):
        code, out = _run_setup(package, action, bootloader, depth=int(depth), skip_gpu=skip_gpu)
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
    save_state(kit, state)  # before the steps below: if one of them stops, the page still knows it is installed (Remove works)
    if feeder:              # after the copies above: Remove puts Clarity's own two files back from them
        launcher_dlss5_linux.apply_feeder(bootloader, feeder)
    try:
        quiet_reshade(bootloader)
    except OSError as problem:
        log("DLSS 5: ReShade's welcome banner could not be switched off (%s)." % problem)
    return state


# (2026-12-13, Zadagast: 7 fps with DLSS 5 on an RTX 4070 SUPER, 58 fps with the chat AI kept away) the local AI model
# (Ollama) takes about 9 GB of the card's memory when the world starts; DLSS 5's relighting model then has no room on a
# 12 GB card and each frame takes 70-140 ms instead of 8. While DLSS 5 is on, nothing talks through the AI: the squad
# uses its written lines and the crowds theirs. It is a switch on the DLSS 5 page ("keep_ai" in dlss5.json): off to begin
# with on a card under AI_ROOM_MB, on where the card holds both.
AI_ROOM_MB = 20000


def keeps_ai(state, memory=None):
    """True when the chat AI stays on beside DLSS 5: the player's own choice, else by the card's memory."""
    if isinstance((state or {}).get("keep_ai"), bool):
        return state["keep_ai"]
    return (card_memory_mb() if memory is None else memory) >= AI_ROOM_MB


def set_keep_ai(kit, keep):
    state = load_state(kit)
    if not state:
        return False
    state["keep_ai"] = bool(keep)
    save_state(kit, state)
    return True


def card_memory_mb(run=None):
    """The NVIDIA card's memory in MB (the largest card), or 0 when nvidia-smi has no answer."""
    try:
        if run is None:
            import subprocess
            out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"], capture_output=True,
                                 text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        else:
            out = run()
        return max([int(x) for x in out.split() if x.isdigit()], default=0)
    except Exception:
        return 0


def session_rates(kit, rates, memory=None):
    """(the rates for this session, what was changed {key: your own value}): no AI chat while DLSS 5 is on."""
    state = load_state(kit)
    if not state or not state.get("enabled", True):
        return rates, {}
    if keeps_ai(state, memory):
        return rates, {}
    wanted = {"crowds_chat_ai": False, "squad_chat_written": True}
    changed = {k: rates.get(k, k == "crowds_chat_ai") for k, v in wanted.items() if bool(rates.get(k, k == "crowds_chat_ai")) != v}
    return (dict(rates, **wanted), changed) if changed else (rates, {})


def quiet_reshade(bootloader):
    """(2026-12-13, Zadagast: "the ReShade overlay at the top shouldn't be on by default") a new ReShade.ini shows
    "ReShade is now installed successfully! Press ... to start the tutorial." over the picture until the tutorial is
    done, and an fps counter in the corner. Both off, in the game's ReShade.ini and in the DLSS 5 Feed host window's
    (host64, Clarity's own file, which ships with both on). A tutorial the player has started, and an fps counter in the
    game's own ReShade.ini, stay as they are."""
    changed = [_quiet_ini(os.path.join(bootloader, "ReShade.ini"), False),
               _quiet_ini(os.path.join(bootloader, "host64", "ReShade.ini"), True)]
    return any(changed)


def _quiet_ini(path, counter_too):
    if not os.path.isfile(path):
        return False
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        old = f.read()
    end = "\r\n" if "\r\n" in old else "\n"
    old_text = old if old.endswith("\n") or not old else old + end        # a last line without its line end
    text = re.sub(r"(?mi)^TutorialProgress=0(\r?)$", r"TutorialProgress=4\1", old_text)  # 0: never started; 4: done
    if counter_too:
        text = re.sub(r"(?mi)^ShowFPS=[1-9]\d*(\r?)$", r"ShowFPS=0\1", text)
    lines = "".join(k + "=" + v + end for k, v in (("TutorialProgress", "4"), ("ShowFPS", "0"))
                    if not re.search(r"(?mi)^%s=" % k, text))
    if lines and re.search(r"(?mi)^\[OVERLAY\]\r?$", text):
        text = re.sub(r"(?mi)^(\[OVERLAY\]\r?\n)", lambda m: m.group(1) + lines, text, count=1)
    elif lines:
        text = text.rstrip("\r\n") + end + end + "[OVERLAY]" + end + lines
    if text == old:
        return False
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return True


# ---------------------------------------------------------------- the look (2026-12-14, Zadagast)
# "I want an intuitive way to control the settings through a GUI, not these command shortcuts." Four of Clarity's
# settings, as plain choices on the page. They are values in two of its files, read when the game starts:
#   host64\OptiScaler.ini [DlssNr]  Enabled (the relighting; off leaves DLSS anti-aliasing), Style 0/1/2, Intensity 0-2
#   dlss5-feed.cfg                  work_sharpness 0-1
# Everything else in those files stays as it is; a value set in game that is none of the choices shows as "Custom".
LOOK_INI = ("host64", "OptiScaler.ini")
LOOK_SECTION = "DlssNr"
LOOK_STYLES = (("Default", 0), ("Natural", 1), ("Cinematic", 2))
LOOK_STRENGTHS = (("Very mild", 0.6), ("Mild", 0.8), ("Normal", 1.0), ("Strong", 1.3), ("Very strong", 1.6))
LOOK_SHARPNESS = (("Off", 0.0), ("Soft", 0.25), ("Normal", 0.5), ("Sharp", 0.75), ("Very sharp", 1.0))
LOOK_DEFAULTS = {"relight": True, "style": 0, "strength": 1.0, "sharpness": 0.3}       # what "auto" / a missing key means
LOOK_CLARITY = {"relight": True, "style": 2, "strength": 1.3, "sharpness": 0.49}       # as Clarity 1.3.3 ships it


def _look_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace", newline="") as f:
            return f.read()
    except OSError:
        return ""


def _ini_span(text, section):
    """(start, end) of a section's body in an ini text, or None."""
    m = re.search(r"(?mi)^\[%s\][ \t]*\r?$" % re.escape(section), text)
    if not m:
        return None
    nxt = re.search(r"(?m)^\[[^\]\r\n]+\][ \t]*\r?$", text[m.end():])
    return m.end(), (m.end() + nxt.start()) if nxt else len(text)


def _ini_get(text, section, key):
    span = _ini_span(text, section) if section else (0, len(text))
    if not span:
        return None
    m = re.search(r"(?mi)^%s[ \t]*=[ \t]*([^\r\n;]*)" % re.escape(key), text[span[0]:span[1]])
    return m.group(1).strip() if m else None


def _ini_set(text, section, key, value):
    """The text with key=value in that section (the line's own spacing and line end kept; added when missing)."""
    end = "\r\n" if "\r\n" in text else "\n"
    span = _ini_span(text, section) if section else (0, len(text))
    if not span:
        return text + ("" if text.endswith("\n") or not text else end) + "[%s]%s%s=%s%s" % (section, end, key, value, end)
    body = text[span[0]:span[1]]
    new, n = re.subn(r"(?mi)^(%s[ \t]*=[ \t]*)[^\r\n]*" % re.escape(key), lambda m: m.group(1) + value, body, count=1)
    if not n:
        new = (body if body.endswith("\n") or not body else body + end) + key + "=" + value + end
        if section and not body.startswith(("\n", "\r")):
            new = end + new
    return text[:span[0]] + new + text[span[1]:]


def _number(word, default):
    try:
        return float(word)
    except (TypeError, ValueError):
        return default


def read_look(bootloader):
    """{"relight": bool, "style": 0-2, "strength": 0-2, "sharpness": 0-1} as the files have them now."""
    ini = _look_text(os.path.join(bootloader, *LOOK_INI))
    cfg = _look_text(os.path.join(bootloader, "dlss5-feed.cfg"))
    on = (_ini_get(ini, LOOK_SECTION, "Enabled") or "").lower()
    return {"relight": on == "true" if on else LOOK_DEFAULTS["relight"],       # "auto" is off, the ini's comment says
            "style": int(max(0, min(2, _number(_ini_get(ini, LOOK_SECTION, "Style"), LOOK_DEFAULTS["style"])))),
            "strength": max(0.0, min(2.0, _number(_ini_get(ini, LOOK_SECTION, "Intensity"), LOOK_DEFAULTS["strength"]))),
            "sharpness": max(0.0, min(1.0, _number(_ini_get(cfg, None, "work_sharpness"), LOOK_DEFAULTS["sharpness"])))}


def write_look(bootloader, look):
    """Writes the given ones of relight / style / strength / sharpness. Returns the look as it then is."""
    ini_path, cfg_path = os.path.join(bootloader, *LOOK_INI), os.path.join(bootloader, "dlss5-feed.cfg")
    ini, cfg = _look_text(ini_path), _look_text(cfg_path)
    new_ini, new_cfg = ini, cfg
    if "relight" in look:
        new_ini = _ini_set(new_ini, LOOK_SECTION, "Enabled", "true" if look["relight"] else "false")
    if "style" in look:
        new_ini = _ini_set(new_ini, LOOK_SECTION, "Style", str(int(max(0, min(2, look["style"])))))
    if "strength" in look:
        new_ini = _ini_set(new_ini, LOOK_SECTION, "Intensity", "%.6f" % max(0.0, min(2.0, float(look["strength"]))))
    if "sharpness" in look:
        new_cfg = _ini_set(new_cfg, None, "work_sharpness", "%.2f" % max(0.0, min(1.0, float(look["sharpness"]))))
    for path, old, new in ((ini_path, ini, new_ini), (cfg_path, cfg, new_cfg)):
        if new != old and old:              # a file that isn't there is not made: DLSS 5 isn't installed then
            with open(path + ".xifo", "w", encoding="utf-8", newline="") as f:
                f.write(new)
            os.replace(path + ".xifo", path)
    return read_look(bootloader)


def clarity_look(state):
    """Clarity's own look: what Install left (our snapshot), else the package's defaults."""
    boot = state.get("bootloader", "")
    for folder in (os.path.join(boot, SNAP_DIR), ):
        if os.path.isfile(os.path.join(folder, *LOOK_INI)):
            return read_look(folder)
    defaults = os.path.join(state.get("package", ""), "defaults")
    look = dict(LOOK_CLARITY)
    ini, cfg = _look_text(os.path.join(defaults, "OptiScaler.ini")), _look_text(os.path.join(defaults, "dlss5-feed.cfg"))
    if ini or cfg:
        tmp = {"relight": (_ini_get(ini, LOOK_SECTION, "Enabled") or "true").lower() == "true",
               "style": int(_number(_ini_get(ini, LOOK_SECTION, "Style"), look["style"])),
               "strength": _number(_ini_get(ini, LOOK_SECTION, "Intensity"), look["strength"]),
               "sharpness": _number(_ini_get(cfg, None, "work_sharpness"), look["sharpness"])}
        look.update(tmp)
    return look


def look_label(choices, value):
    """The choice's name for a value, or "Custom (x)" for one set elsewhere."""
    for name, v in choices:
        if abs(float(v) - float(value)) < 0.011:
            return name
    return "Custom (%s)" % ("%.2f" % value).rstrip("0").rstrip(".")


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
    with open(cfg, encoding="utf-8", errors="replace", newline="") as f:      # newline="": CRLF stays CRLF
        text = f.read()
    line = "enabled=%d" % (1 if on else 0)
    text, n = re.subn(r"(?m)^enabled=\d+", line, text)
    if not n:
        text = line + ("\r\n" if "\r\n" in text else "\n") + text
    with open(cfg, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    state["enabled"] = bool(on)
    save_state(kit, state)
    return True


ADDON = "dlss5"            # the look in one window in the game (addons-src/dlss5, /dlss5)


def sync_addon(kit, ashita_dir, boot_name, log=print):
    """Before PLAY: the /dlss5 window starts with the game while DLSS 5 is installed and on, and not otherwise (the
    line in Ashita's start script; the Addons page shows it like any other). It is switched on ONCE each time DLSS 5
    comes on (the marker config/addons/dlss5/enabled-once.txt, as launcher_setup.enable_new_addons does it): a player
    who unticks it on the Addons page keeps it off. Returns True when the window belongs to this install."""
    import shutil
    import launcher_core as core
    state = load_state(kit)
    want = bool(state and state.get("enabled"))
    # the window reads <Ashita>\bootloader; an install into another folder (gfxmod_target) gets no window that would
    # only say "not installed"
    if want and os.path.normcase(os.path.abspath(state.get("bootloader", ""))) != \
            os.path.normcase(os.path.abspath(os.path.join(ashita_dir, "bootloader"))):
        want = False
    src, dst = os.path.join(kit, "addons-src", ADDON), os.path.join(ashita_dir, "addons", ADDON)
    if want and os.path.isdir(src):
        shutil.copytree(src, dst, dirs_exist_ok=True)
    want = want and os.path.isfile(os.path.join(dst, ADDON + ".lua"))
    if want:                    # what the window's Defaults button goes back to: Clarity's look, as this install has it
        look = clarity_look(state)
        folder = os.path.join(ashita_dir, "config", "addons", ADDON)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "defaults.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write("relight=%d\nstyle=%d\nstrength=%.2f\nsharpness=%.2f\n"
                    % (1 if look["relight"] else 0, look["style"], look["strength"], look["sharpness"]))
    marker = os.path.join(ashita_dir, "config", "addons", ADDON, "enabled-once.txt")
    if want and os.path.exists(marker):
        return True                         # done before: on or off is the player's choice now
    manager = core.ScriptManager(ashita_dir, boot_name)
    manager.prepare()
    if (ADDON in {a.lower() for a in manager.enabled("addon")}) != want:
        manager.set("addon", ADDON, want)
        if want:
            log("DLSS 5: type /dlss5 in game for its settings.")
    if want:
        with open(marker, "w", encoding="utf-8") as f:
            f.write("on\n")
    elif os.path.exists(marker):
        os.remove(marker)                   # DLSS 5 is off or gone: the next time it comes on, the window does too
    return want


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
        log("DLSS 5: %d file(s) set back to how Install left them first (normal: the game and this launcher change them)." % fixed)
    return fixed, bad, missing


def _proton_as_it_came(kit, log):
    """Linux, after Remove: Proton and the prefix without what DLSS 5 needed (launcher_linux.prepare_dlss5)."""
    if IS_WINDOWS:
        return
    try:
        import launcher_linux
        try:
            with open(os.path.join(kit, "config.json"), encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            cfg = {}
        launcher_linux.prepare_dlss5(kit, cfg, log=log)
    except Exception as problem:        # the next PLAY does it again
        log("DLSS 5: Proton's own files could not be put back now (%s); the next PLAY does it." % problem)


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


def repair_package(kit, state, log=print):
    """(2026-12-15, Wizardmanguy: "Package is damaged: payload\\FFXI-Clarity.ini") Clarity's Setup.ps1 checks its own
    package against manifest.json before every step, Restore too, and stops on any file that changed. Restore never uses
    the payload (it puts files back from the backup folder), so: a changed settings file in the package has its line in
    manifest.json set to what is there now (manifest.json.before-xifo kept); any other changed file is put back from the
    downloaded zip when it is still there. Returns the files that stay changed."""
    package = state.get("package") or ""
    path = os.path.join(package, "manifest.json")
    try:
        with open(path, encoding="utf-8-sig") as f:
            manifest = json.load(f)
    except (OSError, ValueError):
        return []
    files = manifest.get("Files") or {}
    changed = []
    for rel, want in files.items():
        full = os.path.join(package, *str(rel).replace("\\", "/").split("/"))
        if not os.path.isfile(full) or sha256(full) != str(want).upper():
            changed.append(rel)
    if not changed:
        return []
    zip_path = os.path.join(kit, "downloads", ZIP_NAME)
    top = "FFXI-DLSS5-Clarity-%s/" % VERSION
    left, accepted = [], []
    for rel in changed:
        name = str(rel).replace("\\", "/")
        full = os.path.join(package, *name.split("/"))
        if name.lower().endswith(SETTINGS_EXT) and os.path.isfile(full):
            files[rel] = sha256(full)
            accepted.append(rel)
            continue
        try:
            with zipfile.ZipFile(zip_path) as z:
                data = z.read(top + name)
            if hashlib.sha256(data).hexdigest().upper() != str(files[rel]).upper():
                raise ValueError("not the same")
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(data)
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            left.append(rel)
    if accepted:
        keep = path + ".before-xifo"
        if not os.path.isfile(keep):
            shutil.copy2(path, keep)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
        log("DLSS 5: %s in Clarity's own folder changed since it was unpacked; that's only a settings file, so Remove goes "
            "ahead." % ", ".join(accepted))
    return left


def remove(kit, log=print):
    """Put the changed files back as installed, then run Clarity's Restore with its backup."""
    state = load_state(kit)
    if not state:
        return False
    if not IS_WINDOWS:      # Windows keeps a running game's files locked; Linux would let Proton change under it
        import launcher_dlss5_linux
        if launcher_dlss5_linux.running_game():
            raise RuntimeError("Close the game first, then press Remove again. Nothing was changed.")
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
        _proton_as_it_came(kit, log)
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
    try:
        damaged = repair_package(kit, state, log)
    except OSError as problem:
        damaged = []
        log("DLSS 5: Clarity's own folder could not be checked (%s)." % problem)
    if damaged:
        raise RuntimeError("Clarity's own folder (%s) has changed files that can't be put back: %s. Remove stopped; "
                           "nothing was changed." % (state.get("package"), ", ".join(damaged[:8])))
    code, out = _run_setup(state["package"], "Restore", boot, backup=state["backup"])
    for line in out.splitlines():
        log(line)
    if code != 0:
        raise RuntimeError("Clarity's Restore stopped (see the log). Nothing was put back.")
    os.remove(os.path.join(kit, STATE_FILE))
    _proton_as_it_came(kit, log)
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

    sure = [""]         # the card's class when the system names an RTX 50 or RTX 20/30/40 card: then there is nothing to pick

    def key():
        return sure[0] or next((k for k, label in CARD_CHOICES if label == card.get()), "none")

    tk.Label(page, text="DLSS 5 (experimental)", bg=BG, fg=FG, font=(UI, 11, "bold")).pack(anchor="w", padx=14, pady=(14, 2))
    # (2026-12-10, Torvo, from helping players: RTX 30+, Ollama, TrueFPS at 30)
    tk.Label(page, text="Through FFXI-DLSS5-Clarity. It is heavy: an RTX 30 or newer is best. If you use the TrueFPS plugin, cap it at "
                        "30 fps on a weaker card." +
                        (" A \"DLSS 5 Feed host\" window opens beside the game, and while it is installed the Shaders page "
                         "stays hands-off." if IS_WINDOWS else ""),
             bg=BG, fg=DIM, wraplength=860, justify="left", font=(UI, 9)).pack(anchor="w", padx=14)
    status_label = tk.Label(page, textvariable=status, bg=BG, fg=ACCENT, font=(UI, 11, "bold"))
    status_label.pack(anchor="w", padx=14, pady=(8, 2))
    # (2026-12-13, Zadagast: "this isn't intuitive") one thing to do at a time. Not installed: the card, the one file only
    # the player can bring, Install. Installed: the switch and Remove. What happened is one plain line; Clarity's own
    # output is behind Details.
    result = tk.StringVar()
    result_label = tk.Label(page, textvariable=result, bg=BG, fg=FG, wraplength=860, justify="left", font=(UI, 10))
    result_label.pack(anchor="w", padx=14)

    setup = tk.Frame(page, bg=BG)           # shown while DLSS 5 is not installed
    grid = tk.Frame(setup, bg=BG)
    grid.pack(fill="x", pady=4)
    tk.Label(grid, text="Your graphics card", bg=BG, fg=FG, anchor="w", width=24).grid(row=0, column=0, sticky="w")
    box = ttk.Combobox(grid, values=labels, textvariable=card, state="readonly", width=48)
    box.grid(row=0, column=1, sticky="w", padx=6)
    tk.Label(grid, textvariable=seen, bg=BG, fg=DIM, font=(UI, 8)).grid(row=1, column=1, sticky="w", padx=6)
    hint = tk.StringVar()
    # No file boxes to begin with: Install gets NVIDIA's nvngx_dlss.dll (fetch_dlss) and, after asking, nvngx_dlssnr.dll
    # (fetch_dlssnr). "Use my own file" opens one box for a player who has their own nvngx_dlssnr.dll.
    own = tk.Frame(setup, bg=BG)
    tk.Label(own, text="Your own nvngx_dlssnr.dll", bg=BG, fg=FG, anchor="w", width=24).grid(row=0, column=0, sticky="w")
    tk.Entry(own, textvariable=dlssnr, bg=PANEL2, fg=FG, insertbackground=FG, relief="flat", width=60).grid(row=0, column=1, padx=6)
    tk.Button(own, text="Browse...", bg=PANEL2, fg=FG, relief="flat", padx=8,
              command=lambda: pick(dlssnr, "nvngx_dlssnr.dll")).grid(row=0, column=2)
    tk.Label(own, textvariable=hint, bg=BG, fg=DIM, font=(UI, 8), wraplength=620, justify="left").grid(
        row=1, column=1, columnspan=2, sticky="w", padx=6)

    def show_own():
        if own.winfo_manager():
            own.pack_forget()
            dlssnr.set("")
        else:
            own.pack(fill="x", pady=4, after=grid)
        own_btn.configure(text="Let the launcher get it" if own.winfo_manager() else "Use my own file")
    verdict = tk.Label(setup, text="", bg=BG, fg=DIM, wraplength=860, justify="left", font=(UI, 9))
    verdict.pack(anchor="w", pady=(6, 2))

    def button(bar, text, command):
        b = tk.Button(bar, text=text, command=command, bg=PANEL2, fg=FG, relief="flat", padx=12, pady=4)
        b.pack(side="left", padx=(0, 6))
        return b
    bar = tk.Frame(setup, bg=BG)
    bar.pack(anchor="w", pady=4)
    install_btn = button(bar, "Install DLSS 5", lambda: do_install())
    own_btn = button(bar, "Use my own file", lambda: show_own())

    there = tk.Frame(page, bg=BG)           # shown while it is installed
    warn = tk.Label(there, text="", bg=BG, fg=BAD, wraplength=860, justify="left", font=(UI, 9))
    bar2 = tk.Frame(there, bg=BG)
    bar2.pack(anchor="w", pady=4)
    switch = tk.Checkbutton(bar2, text="DLSS 5 on", variable=on, command=lambda: do_switch(), bg=BG, fg=FG,
                            selectcolor=PANEL, activebackground=BG, activeforeground=FG)
    switch.pack(side="left", padx=(0, 12))
    # (2026-12-13, Zadagast: "the AI chat rule should be a toggle; high-end cards can still use it")
    keep_ai = tk.BooleanVar(value=False)
    keep_btn = tk.Checkbutton(there, text="Chat AI with DLSS 5", variable=keep_ai, command=lambda: set_keep_ai(kit, keep_ai.get()),
                              bg=BG, fg=FG, selectcolor=PANEL, activebackground=BG, activeforeground=FG)
    keep_btn.pack(anchor="w")
    tk.Label(there, text="Off: squad and crowd chat use written lines instead of the AI. Switch it on only if your card has 20 GB of "
                         "memory or more; on a smaller card the game gets very slow.",
             bg=BG, fg=DIM, wraplength=860, justify="left", font=(UI, 8)).pack(anchor="w", pady=(0, 6))
    # ----- the look: four of Clarity's settings as plain choices (read_look / write_look) -----
    tk.Label(there, text="Look", bg=BG, fg=FG, font=(UI, 10, "bold")).pack(anchor="w", pady=(6, 0))
    tk.Label(there, text="Changes here apply at the next PLAY. In game, type /dlss5 for the same choices.",
             bg=BG, fg=DIM, font=(UI, 8)).pack(anchor="w")
    relight = tk.BooleanVar(value=True)
    relight_btn = tk.Checkbutton(there, text="AI relighting", variable=relight, command=lambda: set_look(relight=relight.get()),
                                 bg=BG, fg=FG, selectcolor=PANEL, activebackground=BG, activeforeground=FG)
    relight_btn.pack(anchor="w")
    tk.Label(there, text="Off: only DLSS anti-aliasing (clean edges, the game's own lighting), and much lighter on the card.",
             bg=BG, fg=DIM, wraplength=860, justify="left", font=(UI, 8)).pack(anchor="w", pady=(0, 4))
    looks = tk.Frame(there, bg=BG)
    looks.pack(anchor="w", pady=(0, 4))
    look_boxes = {}
    for row, (name, text, choices) in enumerate((("style", "Style", LOOK_STYLES), ("strength", "Strength", LOOK_STRENGTHS),
                                                 ("sharpness", "Sharpness", LOOK_SHARPNESS))):
        tk.Label(looks, text=text, bg=BG, fg=FG, anchor="w", width=24).grid(row=row, column=0, sticky="w", pady=1)
        var = tk.StringVar()
        cb = ttk.Combobox(looks, values=[n for n, _v in choices], textvariable=var, state="readonly", width=22)
        cb.grid(row=row, column=1, sticky="w", padx=6, pady=1)
        cb.bind("<<ComboboxSelected>>", lambda _e, n=name, c=choices, v=var: set_look(**{n: dict(c)[v.get()]}) if v.get() in dict(c) else None)
        look_boxes[name] = (cb, var, choices)
    reset_btn = tk.Button(there, text="Defaults", bg=PANEL2, fg=FG, relief="flat", padx=12, pady=4,
                          command=lambda: set_look(**clarity_look(load_state(kit) or {})))
    reset_btn.pack(anchor="w", pady=(0, 6))

    def show_look(look):
        relight.set(look["relight"])
        for name, (cb, var, choices) in look_boxes.items():
            label = look_label(choices, look[name])
            cb.configure(values=[n for n, _v in choices] + ([label] if label not in dict(choices) else []))
            if var.get() != label:
                var.set(label)

    def set_look(**changes):
        state = load_state(kit)
        if not state:
            return
        try:
            show_look(write_look(state["bootloader"], changes))
            result.set("Saved. It applies at the next PLAY.")
        except OSError as e:
            messagebox.showerror("DLSS 5", str(e))

    memory = []             # the card's memory, asked once on a thread that only stores its answer (see detect below)
    threading.Thread(target=lambda: memory.append(card_memory_mb()), daemon=True).start()
    foot = tk.Frame(page, bg=BG)
    foot.pack(anchor="w", padx=14, pady=4, side="bottom")
    button(foot, "Clarity's page", lambda: webbrowser.open(HOME_PAGE))
    details_btn = button(foot, "Details", lambda: show_details(not log.winfo_manager()))
    # (2026-12-14, Zadagast) Remove is down here, away from the two switches; the keys are behind Details
    remove_btn = button(foot, "Remove", lambda: do_remove())
    keys = tk.Label(page, text="In game: Ctrl+Shift+F3 relighting off (anti-aliasing stays), Ctrl+Shift+F4 / F5 / F6 back on with the "
                               "Default / Natural / Cinematic style"
                               # Clarity's own panel leads to its full menu on Windows only (addons-src/dlss5, open_panel)
                               + (", Ctrl+F9 shows Clarity's own settings panel" if IS_WINDOWS else "")
                               + ". /dlss5 is the window for all of it. The switch above works in game too.",
                    bg=BG, fg=DIM, wraplength=860, justify="left", font=(UI, 8))
    log = tk.Text(page, height=9, bg=PANEL, fg=DIM, relief="flat", font=(MONO, 9), state="disabled", bd=0, highlightthickness=0)

    def show_details(yes):
        if yes:
            keys.pack(anchor="w", padx=14, pady=(8, 0))
            log.pack(fill="both", expand=True, padx=14, pady=(4, 6))
        else:
            keys.pack_forget()
            log.pack_forget()
        details_btn.configure(text="Hide details" if yes else "Details")

    def show_part(installed):
        """The setup rows or the installed controls, never both."""
        for frame, wanted in ((setup, not installed), (there, installed)):
            if wanted and not frame.winfo_manager():
                frame.pack(fill="x", padx=14, after=result_label)
            elif not wanted and frame.winfo_manager():
                frame.pack_forget()
        if installed and not remove_btn.winfo_manager():
            remove_btn.pack(side="left", padx=(0, 6))
        elif not installed and remove_btn.winfo_manager():
            remove_btn.pack_forget()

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

    old_driver = "" if IS_WINDOWS else driver_note(linux_driver())      # once: the driver doesn't change under the launcher

    found = []              # the card lookup's answer (detect, below)
    looked = [False]        # ... and whether the page has taken it in (show_cards)

    def refresh(*_):
        state = load_state(kit)
        k = key()
        if k == "rtx50":
            hint.set("RTX 50 cards use NVIDIA's own file (from a DLSS 5 game, or DLSS Swapper).")
        elif k in ("rtx2040", "other_rtx"):
            hint.set("RTX 20/30/40 cards need a MODIFIED file; NVIDIA's own does nothing on them.")
        else:
            hint.set("DLSS only runs on NVIDIA RTX cards.")
        show_part(bool(state))
        if state:
            status.set("Status: installed (Clarity %s), %s" % (state.get("version", "?"), "ON" if state.get("enabled") else "OFF"))
            keep_ai.set(keeps_ai(state, memory[0] if memory else 0))
            try:
                show_look(read_look(state["bootloader"]))
            except (OSError, KeyError):
                pass
            warn.configure(text=old_driver)
            if old_driver and not warn.winfo_manager():
                warn.pack(anchor="w", before=bar2)
            remove_btn.configure(state="disabled" if busy[0] else "normal")
            return
        status.set("Status: not installed")
        if not looked[0]:                       # the card is still being looked up: no verdict yet (it flashed "needs an RTX card")
            verdict.configure(text="")
            install_btn.configure(state="disabled")
            return
        problems, notes = check_dlls(k, dlss.get().strip(), dlssnr.get().strip())
        if not problems:        # one line when all is well; what the file is only when it is in doubt
            notes = [n for n in notes if "right for" not in n and "works on RTX 50" not in n]
            notes.insert(0, "Ready: press Install DLSS 5." + ("" if dlssnr.get().strip() else " The launcher downloads what it needs."))
        gp = graphics_problem(graphics_fn())
        if gp:
            problems.append(gp)
        if old_driver:
            notes.append(old_driver)
        verdict.configure(text="\n".join(problems + notes), fg=BAD if problems else ACCENT)
        install_btn.configure(state="disabled" if problems or busy[0] else "normal")

    def work(job, done):
        busy[0] = True
        for cb, _var, _choices in look_boxes.values():      # a Style picked mid-Remove changed a file Clarity then refused to restore
            cb.configure(state="disabled")
        for b in (install_btn, remove_btn, switch, keep_btn, own_btn, relight_btn, reset_btn):   # nothing is written mid-Remove
            b.configure(state="disabled")

        def run():
            try:
                job()
                err = None
            except Exception as e:      # shown to the player as it is
                err = str(e)
            def finish():
                busy[0] = False
                for b in (switch, keep_btn, own_btn, relight_btn, reset_btn):
                    b.configure(state="normal")
                for cb, _var, _choices in look_boxes.values():
                    cb.configure(state="readonly")
                if err:
                    write("Stopped: " + err)
                    result.set("Stopped: " + err.splitlines()[0])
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
        card_key, own_dlss, own_dlssnr = key(), dlss.get().strip(), dlssnr.get().strip()     # read here, not on the worker thread
        if not own_dlssnr and not have_dlssnr(kit, card_key):
            if not messagebox.askyesno("DLSS 5", dlssnr_question(card_key)):
                result.set("Nothing was installed. \"Use my own file\" takes an nvngx_dlssnr.dll you already have.")
                return

        result.set("Installing... this downloads a few files and takes a few minutes the first time.")

        def job():
            write("Downloading %s ..." % ZIP_NAME)
            z = download(os.path.join(kit, "downloads"))
            write("Checking and installing (Clarity's own Check, then Install) ...")
            install(kit, boot, z, own_dlss, own_dlssnr, card_key, depth=g["bg_w"], log=write)
        work(job, lambda: (on.set(True), write("Done."),
                           result.set("Installed. Press PLAY." + (" The \"DLSS 5 Feed host\" window opens beside the game."
                                                                  if IS_WINDOWS else ""))))

    def do_switch():
        try:
            set_enabled(kit, on.get())
        except OSError as e:
            messagebox.showerror("DLSS 5", str(e))
        write("DLSS 5 %s." % ("on" if on.get() else "off"))
        result.set("DLSS 5 is on." if on.get() else "DLSS 5 is off. Switch it back on any time, even in game.")
        refresh()

    def do_remove():
        if not messagebox.askyesno("DLSS 5", "Remove DLSS 5 and put back the files it replaced? Close the game first."):
            return
        result.set("Removing...")
        work(lambda: remove(kit, log=write), lambda: (write("Removed."), result.set("Removed. Your earlier files are back.")))

    for var in (card, dlss, dlssnr):
        var.trace_add("write", refresh)

    # (2026-12-10, Kenny Wong's report and fix) the lookup runs on a thread that only stores its answer: a thread may not call
    # page.after before the launcher's main loop runs (Tk raises "main thread is not in main loop" and the page stayed on
    # "Looking at your graphics card..."). The window checks for the answer itself.

    def show_cards():
        if not found:
            page.after(100, show_cards)
            return
        names = found[0]
        best = best_class(names)
        looked[0] = True
        if not card.get():
            card.set(dict(CARD_CHOICES)[best])
        seen.set(("Windows" if IS_WINDOWS else "Your system") + " reports: " + (", ".join(names) if names else "nothing (pick yours)"))
        if best in ("rtx50", "rtx2040"):
            # (2026-12-13, Zadagast: the list showed "RTX 50" on an RTX 4070 SUPER after Remove) a card the system names
            # is not asked about: the list is only for a card it can't name (a workstation RTX, or no answer)
            sure[0] = best
            card.set(dict(CARD_CHOICES)[best])
            box.grid_remove()
            seen.set(", ".join(names) + "  (" + dict(CARD_CHOICES)[best] + ")")
        refresh()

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
