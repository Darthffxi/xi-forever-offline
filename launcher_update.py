"""Updates for players: is there a newer XI: Forever Offline, and install it (no GUI code here).

The kit (launcher, scripts, addons) and the server are released separately on GitHub. Installing a kit update unpacks
the player zip over the kit folder (only files that come in the zip are replaced, so config.json, rates.json, your squad
mates and every other personal file stay). Installing a server update first saves the database, then unpacks the server
zip over the server folder (settings/network.lua and the files the launcher writes are not in it), and then updates the
database the way the server's own tools/dbtool.py does: the game-data tables are imported again, the player tables
(accounts, characters, linkshells, auction house...) never are, and the migrations in tools/migrations run.
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sys
import time
import zipfile
import zlib

KIT_REPO = "Hurami89/xi-forever-offline"
SERVER_REPO = "Hurami89/xi-forever-offline-server"
# XIFO_TEST_PLATFORM=windows: the stand-in tests check the Windows paths on a Linux machine
IS_WINDOWS = os.name == "nt" or os.environ.get("XIFO_TEST_PLATFORM") == "windows"
NO_WINDOW = 0x08000000 if IS_WINDOWS else 0
# each system takes its own files from the same release
KIT_ASSET = r"^xi-forever-offline-v.+-win64\.zip$" if IS_WINDOWS else r"^xi-forever-offline-v.+-linux-x64\.tar\.gz$"
SERVER_ASSET = (r"^xi-forever-offline-server-v.+-win64\.zip$" if IS_WINDOWS
                else r"^xi-forever-offline-server-v.+-linux-x64\.tar\.gz$")
# from the server's tools/dbtool.py (player_data); read again from the server folder when it is there
PLAYER_DATA = ("account_ip_record accounts accounts_banned accounts_files accounts_friends accounts_messages accounts_profile "
               "accounts_totp auction_house_items auction_house audit_bazaar audit_chat audit_dbox audit_gm audit_trade audit_vendor "
               "char_blacklist char_chocobos char_effects char_equip char_equip_saved char_exp char_fishing_contest_history char_flags "
               "char_history char_inventory char_jobs char_job_points char_look char_merit char_monstrosity char_pet char_points "
               "char_profile char_skills char_spells char_stats char_storage char_style char_unlocks char_vars char_world_passes chars "
               "chocobo_race_quills chocobo_race_results conquest_system delivery_box fishing_contest fishing_contest_entries help_desk "
               "ip_exceptions linkshell_concierge linkshells server_variables unity_system").split()


def version_key(tag):
    """v0.1.10 -> (0, 1, 10) so versions sort as numbers."""
    return tuple(int(x) for x in re.findall(r"\d+", str(tag or ""))) or (0,)


def installed_version(folder):
    """The version in VERSION.txt (written into both release zips), or None (a self-built copy)."""
    try:
        with open(os.path.join(folder, "VERSION.txt"), encoding="utf-8") as handle:
            found = re.search(r"\bv\d[\w.\-]*", handle.readline())
        return found.group(0) if found else None
    except OSError:
        return None


def newest_release(repo, test_builds, fetch, pattern=None):
    """The newest published release (pre-releases only when test_builds), or None. With `pattern` (this platform's
    download), the newest release that has that download: (2026-12-03, jaedrix, Dexee, Zariyah) v0.4.9 shipped with
    no Linux files, and Linux players on older versions were told "no download yet" instead of getting v0.4.8. When no
    release has it, the newest one is returned as before (so the message still says why)."""
    import launcher_thirdparty as tp
    releases = json.loads(fetch(tp.API + repo + "/releases?per_page=30"))
    usable = [r for r in releases if not r.get("draft") and (test_builds or not r.get("prerelease"))]
    usable.sort(key=lambda r: version_key(r.get("tag_name")), reverse=True)
    if pattern:
        having = [r for r in usable if any(re.search(pattern, a.get("name", "")) for a in r.get("assets", []) or [])]
        if having:
            return having[0]
    return usable[0] if usable else None


def check(kit, server, test_builds, fetch):
    """{"kit": {...}, "server": {...}} each with installed, newest (tag), notes, release, and newer (bool)."""
    out = {}
    for key, repo, folder in (("kit", KIT_REPO, kit), ("server", SERVER_REPO, server)):
        have = installed_version(folder) if folder else None
        release = newest_release(repo, test_builds, fetch, KIT_ASSET if key == "kit" else SERVER_ASSET)
        tag = release.get("tag_name") if release else None
        # (2026-11-23, Ryan: "Launcher: you have ?" after an update stopped halfway, and Update now did nothing) a players'
        # launcher (the built program) with no VERSION.txt is a copy that lost it: the newest one is offered. A copy
        # run from the source (a developer's) still never updates itself.
        lost = key == "kit" and have is None and getattr(sys, "frozen", False) and bool(folder)
        out[key] = {"installed": have, "newest": tag, "notes": (release or {}).get("body", ""), "release": release,
                    "newer": bool(tag and ((have and version_key(tag) > version_key(have)) or lost)),
                    "size": asset_size(release, KIT_ASSET if key == "kit" else SERVER_ASSET)}
    return out


def asset_size(release, pattern):
    """(2026-11-24, Jaymz: "show the total download size, I have slow internet") the size in bytes of the file an
    update would download, or 0 when the release doesn't say."""
    for asset in (release or {}).get("assets", []) or []:
        if re.search(pattern, asset.get("name", "")):
            try:
                return int(asset.get("size") or 0)
            except (TypeError, ValueError):
                return 0
    return 0


def download_size(info):
    """The total download of the parts that are newer, in bytes."""
    return sum(int(info[k].get("size") or 0) for k in ("kit", "server") if info.get(k, {}).get("newer"))


def size_text(size):
    """'about 410 MB' / 'about 1.2 GB' / '' when unknown."""
    if not size:
        return ""
    mb = size / (1024 * 1024)
    return f"about {mb / 1024:.1f} GB" if mb >= 1024 else f"about {max(1, round(mb))} MB"


def prune_db_backups(kit, keep=3, log=print):
    """(2026-11-24, the user: "are the players' old data being deleted, I don't want them clogged up") every server update
    saves the whole database first (backups/db-before-<version>-<time>.sql, tens of MB each), and they only ever piled
    up. The newest `keep` are kept (enough to go back an update or two); older ones go. Returns the bytes freed."""
    folder = os.path.join(kit, "backups")
    try:
        names = [n for n in os.listdir(folder) if n.startswith("db-before-v") and n.endswith(".sql")]
    except OSError:
        return 0
    paths = sorted((os.path.join(folder, n) for n in names), key=os.path.getmtime, reverse=True)
    freed = 0
    for path in paths[keep:]:
        try:
            size = os.path.getsize(path)
            os.remove(path)
            freed += size
        except OSError:
            pass
    if freed:
        log(f"Removed older database copies from earlier updates ({freed // (1024 * 1024)} MB); the newest {keep} are kept.")
    return freed


def _download(release, pattern, kit, fetch, log, what):
    assets = {a["name"]: a["browser_download_url"] for a in release.get("assets", [])}
    names = [n for n in assets if re.search(pattern, n)]
    if not names:
        raise RuntimeError(f"The {what} release {release.get('tag_name')} has no download" +
                           ("." if IS_WINDOWS else " for Linux yet (the Linux files are added a while after the "
                                                    "release: try again later)."))
    name = names[0]
    log(f"Downloading {name}...")
    wanted = None
    sums_name = "SHA256SUMS.txt" if IS_WINDOWS else "SHA256SUMS-linux.txt"
    if sums_name in assets:
        sums = fetch(assets[sums_name]).decode("utf-8", "replace")
        wanted = next((line.split()[0].lower() for line in sums.splitlines() if line.strip().endswith(name)), None)
    folder = os.path.join(kit, "downloads", "updates")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    import launcher_thirdparty as tp
    if fetch is tp._get:                  # the real thing: a release zip is hundreds of MB, so it goes straight to disk
        # (2026-11-30, Unleashable: "HTTP Error 410: jwt:expired" twice, the third try worked) GitHub hands out a signed
        # link that lasts a few minutes; when something holds the download up (a virus scanner, a slow start), the
        # link has expired. Each try asks GitHub for a fresh one.
        for attempt in range(1, DOWNLOAD_TRIES + 1):
            try:
                tp.stream_to_file(assets[name], path, wanted, timeout=3600,
                                  mismatch=f"{name} does not match its published checksum: nothing was changed.")
                break
            except Exception as problem:
                if attempt == DOWNLOAD_TRIES or not _worth_retrying(problem):
                    raise
                log(f"The download stopped ({problem}); trying again ({attempt + 1} of {DOWNLOAD_TRIES})...")
                time.sleep(3)
    else:                                 # a stand-in fetch (the tests) hands over the bytes
        data = fetch(assets[name], timeout=3600)
        if wanted and hashlib.sha256(data).hexdigest() != wanted:
            raise RuntimeError(f"{name} does not match its published checksum: nothing was changed.")
        with open(path, "wb") as handle:
            handle.write(data)
    prune_updates(kit, keep=(path,), log=log)
    return path


DOWNLOAD_TRIES = 3


def _worth_retrying(problem):
    """A dropped or expired download (worth a fresh try), not a checksum mismatch or a missing file."""
    import urllib.error
    if isinstance(problem, urllib.error.HTTPError):
        return problem.code in (408, 410, 429, 500, 502, 503, 504)
    return isinstance(problem, (urllib.error.URLError, TimeoutError, ConnectionError, OSError)) and \
        not isinstance(problem, FileNotFoundError)


def prune_updates(kit, keep=(), log=print):
    """(2026-11-21, Yumainai) downloads/updates only ever grew: every release zip stayed. An update is unpacked straight
    after its download and never read again, so only the newest launcher and the newest server download are kept
    (plus anything in `keep`). Returns the bytes freed."""
    folder = os.path.join(kit, "downloads", "updates")
    if not os.path.isdir(folder):
        return 0
    files = [os.path.join(folder, n) for n in os.listdir(folder)]
    files = [f for f in files if os.path.isfile(f)]
    keep = {os.path.normcase(os.path.abspath(k)) for k in keep}
    newest = {}
    for f in sorted(files, key=os.path.getmtime, reverse=True):
        kind = "server" if "-server-" in os.path.basename(f).lower() else "launcher"
        newest.setdefault(kind, f)
    keep |= {os.path.normcase(os.path.abspath(f)) for f in newest.values()}
    freed = 0
    for f in files:
        if os.path.normcase(os.path.abspath(f)) in keep:
            continue
        try:
            size = os.path.getsize(f)
            os.remove(f)
            freed += size
        except OSError:
            pass
    if freed:
        log(f"Removed old update downloads ({freed // (1024 * 1024)} MB).")
    return freed


def _unpack_tar(tar_path, dest, keep=(), log=print):
    """Linux: the .tar.gz's single top folder over dest. Each file is written beside its target and renamed into place,
    so even the running launcher can be replaced; programs keep their run permission."""
    import tarfile
    count = 0
    with tarfile.open(tar_path, "r:*") as archive:
        for member in archive:
            if not member.isfile():
                continue
            head, _, rest = member.name.partition("/")
            if not rest:
                continue
            parts = rest.split("/")
            if ".." in parts or rest.startswith("/"):
                raise RuntimeError("refusing a path outside the folder: " + member.name)
            if rest in keep:
                continue
            target = os.path.join(dest, *parts)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with archive.extractfile(member) as src, open(target + ".part", "wb") as out:
                shutil.copyfileobj(src, out)
            os.chmod(target + ".part", 0o755 if member.mode & 0o111 else 0o644)
            os.replace(target + ".part", target)
            count += 1
    log(f"{count} files updated.")
    return count


SOUNDS = (".mp3", ".wav", ".ogg")                 # a song the launcher (or a second launcher window) may be playing
REPLACE_TRIES, REPLACE_WAIT = 10, 0.3             # a file held for a moment (a virus scanner, a song just stopped)


def _same(path, info):
    """True when the file on disk already is what the zip holds (size and checksum): nothing to write."""
    try:
        if os.path.getsize(path) != info.file_size:
            return False
        crc = 0
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                crc = zlib.crc32(block, crc)
        return (crc & 0xFFFFFFFF) == info.CRC
    except OSError:
        return False


def _into_place(part, target, sleep=time.sleep):
    """Renames the finished .part over its target. Windows refuses while another program has the target open (Hasuko,
    2026-11-22: "Access is denied ... xifo_theme...mp3": the launcher itself was playing that song), or for a moment
    while a virus scanner reads the new file: tried a few times. Returns False for a sound file that stays held (the
    old one is kept, the rest of the update goes on); anything else that stays held stops the update, saying why."""
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(part, target)
            return True
        except PermissionError:
            if attempt + 1 < REPLACE_TRIES:
                sleep(REPLACE_WAIT)
    try:
        os.remove(part)
    except OSError:
        pass
    if target.lower().endswith(SOUNDS):
        return False
    raise RuntimeError(f"Windows would not let the update replace {target}: another program has it open "
                       "(a second launcher window, the game, an editor). Close it and press Update again.")


def _unpack(zip_path, dest, keep=(), log=print, running_exe=None):
    """Unpacks the zip's single top folder over dest. A file in keep is never replaced. The running exe is renamed
    out of the way first (Windows lets a running program be renamed, not replaced). A file that already is what the
    zip holds is left alone, so a file some program has open only matters when it really changed."""
    if not zip_path.lower().endswith(".zip"):
        return _unpack_tar(zip_path, dest, keep=keep, log=log)
    count, same, held = 0, 0, []
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            head, _, rest = info.filename.partition("/")
            if not rest or info.is_dir():
                continue
            parts = rest.split("/")
            if ".." in parts or ":" in rest:
                raise RuntimeError("refusing a path outside the folder: " + info.filename)
            if rest in keep:
                continue
            target = os.path.join(dest, *parts)
            if _same(target, info):
                same += 1
                continue
            if running_exe and os.path.normcase(os.path.abspath(target)) == os.path.normcase(os.path.abspath(running_exe)):
                old = target[:-4] + ".old.exe"
                if os.path.exists(old):
                    try:
                        os.remove(old)
                    except OSError:               # still running (an old launcher or one of its helpers): move it aside
                        os.replace(old, target[:-4] + f".old-{int(time.time())}.exe")
                os.replace(target, old)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with archive.open(info) as src, open(target + ".part", "wb") as out:
                shutil.copyfileobj(src, out)
            if _into_place(target + ".part", target):
                count += 1
            else:
                held.append(rest)
    log(f"{count} files updated" + (f", {same} already up to date." if same else "."))
    for rest in held:
        log(f"Left as it was (it is being played; it is replaced at the next update): {rest}")
    return count


# (2026-11-30, Billy, Kroked: new hardcore and Randomized characters stayed WAR 1) An update only adds and replaces files,
# so a file the server no longer has stays behind. Phoenix replaced five scripts/enum files with generated ones
# (*.codegen.lua) between v0.4.1 and v0.4.3; the old inventory_location.lua still loads after the new one and puts the old
# names back into xi.inv (MOGSATCHEL for MOG_SATCHEL...), which broke the log-in and server-start steps. These are every
# file a server release ever had and later lost; any of them can be on an install that has been updated for a while.
STALE_SERVER_FILES = (
    "scripts/enum/inventory_location.lua",
    "scripts/enum/mount.lua",
    "scripts/enum/target_type.lua",
    "scripts/enum/title.lua",
    "scripts/enum/trait.lua",
    "modules/era/lua/globals/homepoint.lua",
    "modules/custom/lua/crowds_chat_ai.lua",
    "sql/traits.sql",
)
# folders whose every .lua file the server loads: a .lua there that the release does not have is left from an older one
LOADED_WHOLE = ("scripts/enum/", "scripts/commands/", "modules/era/", "modules/phoenix/")


def _archive_names(path):
    """The files in a release archive, as paths inside its single top folder."""
    names = set()
    if path.lower().endswith(".zip"):
        with zipfile.ZipFile(path) as archive:
            items = [i.filename for i in archive.infolist() if not i.is_dir()]
    else:
        import tarfile
        with tarfile.open(path, "r:*") as archive:
            items = [m.name for m in archive if m.isfile()]
    for name in items:
        rest = name.partition("/")[2]
        if rest:
            names.add(rest)
    return names


# (2026-12-11) server files that updates up to v0.4.21 took for leftovers on Windows (see remove_stale)
WRONGLY_REMOVED = (
    "modules/phoenix/lua/quests/assault_limits.lua",
    "modules/phoenix/lua/quests/hiddenquests/anniversary_ring.lua",
)


def put_back_wrongly_removed(server, log=print):
    """Puts WRONGLY_REMOVED back from backups/removed-files, once: an update runs the launcher of before it, so the one that
    brings this fix still moves them away. A later release that really drops one of them is not undone. Returns the paths."""
    kept = os.path.join(server, "backups", "removed-files")
    done = os.path.join(kept, "put-back-quests.txt")
    if not os.path.isdir(kept) or os.path.exists(done):
        return []
    back = []
    for rel in WRONGLY_REMOVED:
        source, target = (os.path.join(root, *rel.split("/")) for root in (kept, server))
        try:
            if os.path.isfile(source) and not os.path.exists(target):
                os.makedirs(os.path.dirname(target), exist_ok=True)
                os.replace(source, target)
                back.append(rel)
        except OSError as problem:
            log(f"Could not put a server file back ({rel}): {problem}")
            return back                    # (tried again at the next PLAY)
    if back:
        with open(done, "w", encoding="utf-8") as f:
            f.write("\n".join(back) + "\n")
        log(f"Put back {len(back)} server file(s) an update had moved away by mistake: " + ", ".join(back))
    return back


def remove_stale(server, log=print, release_names=None):
    """Moves files an older server release left behind into server/backups/removed-files (nothing is deleted).
    Always the known ones (STALE_SERVER_FILES); with release_names (the new release's files) also any .lua in a folder
    the server loads whole that the release does not have. Returns the paths moved."""
    if not server or not os.path.isdir(os.path.join(server, "scripts")):
        return []
    stale = set(STALE_SERVER_FILES)
    if release_names:
        # (2026-12-11) compared the way the system compares file names: the release has modules/phoenix/lua/Quests and .../quests,
        # which are one folder on Windows, and the two files of the second were taken for leftovers at every update
        release_names = {os.path.normcase(name) for name in release_names}
        for folder in LOADED_WHOLE:
            root = os.path.join(server, *folder.strip("/").split("/"))
            for dirpath, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if d not in ("tests", "backups") and not d.startswith(".")]
                for name in files:
                    if name.endswith(".lua"):
                        rel = os.path.relpath(os.path.join(dirpath, name), server).replace(os.sep, "/")
                        if os.path.normcase(rel) not in release_names:
                            stale.add(rel)
    moved = []
    for rel in sorted(stale):
        path = os.path.join(server, *rel.split("/"))
        if not os.path.isfile(path):
            continue
        target = os.path.join(server, "backups", "removed-files", *rel.split("/"))
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            if os.path.exists(target):
                os.remove(target)
            os.replace(path, target)
            moved.append(rel)
        except OSError as problem:
            log(f"Could not move an old server file out of the way ({rel}): {problem}")
    if moved:
        log(f"Moved {len(moved)} file(s) an older server version left behind to backups\\removed-files: " + ", ".join(moved))
    return moved


def cleanup_old_exes(kit):
    """Deletes the launcher copies an update moved aside (XI Forever Offline.old.exe, .old-<time>.exe). Called when the
    launcher starts (the old one has closed by then) and before an update. One still running is left for next time."""
    running = os.path.normcase(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else None
    removed = 0
    try:
        names = os.listdir(kit)
    except OSError:
        return 0
    for name in names:
        low = name.lower()
        if low.endswith(".exe") and (low.endswith(".old.exe") or ".old-" in low):
            path = os.path.join(kit, name)
            if running and os.path.normcase(os.path.abspath(path)) == running:
                continue
            try:
                os.remove(path)
                removed += 1
            except OSError:
                pass
    return removed


def update_kit(kit, release, fetch, log=print):
    """Installs a kit release over the kit folder. Returns True: the launcher must restart."""
    cleanup_old_exes(kit)                         # leftovers from an update made while an old copy was still running
    path = _download(release, KIT_ASSET, kit, fetch, log, "launcher")
    running = sys.executable if getattr(sys, "frozen", False) else None
    _unpack(path, kit, log=log, running_exe=running)
    return True


def broken_game_table(stderr, server_dir):
    """The table a failed mariadb-dump names as missing its tablespace (InnoDB error 194 / 1030), when it is game data
    the server's sql folder makes again (not a player table); else None."""
    m = re.search(r"table `([A-Za-z0-9_]+)`.*?(?:Tablespace is missing|error 194\b)", stderr or "", re.S)
    if not m:
        m = re.search(r"Tablespace is missing for table [`'\"]?(?:[A-Za-z0-9_]+[`'\"]?\.[`'\"]?)?([A-Za-z0-9_]+)", stderr or "")
    if not m:
        return None
    table = m.group(1)
    if table in player_tables(server_dir) or table in PLAYER_DATA:
        return None
    return table if os.path.isfile(os.path.join(server_dir, "sql", table + ".sql")) else None


def player_tables(server_dir):
    """The player tables from the server's own dbtool.py, else the list above."""
    try:
        with open(os.path.join(server_dir, "tools", "dbtool.py"), encoding="utf-8") as handle:
            text = handle.read()
        block = text[text.index("player_data = ["):]
        block = block[:block.index("]")]
        found = re.findall(r'"([a-z_0-9]+)\.sql"', block)
        if found:
            return found
    except (OSError, ValueError):
        pass
    return list(PLAYER_DATA)


def update_database(cfg, server_dir, log=print, run=None, connect=None):
    """Like 'dbtool.py update': import every SQL file again except the player tables that exist, then run the migrations."""
    import subprocess
    import launcher_setup as setup
    run = run or subprocess.run
    mdb, port, pw = cfg["mariadb_dir"], int(cfg.get("db_port", 3306)), cfg["db_pass"]
    existing = set(setup.sql(mdb, port, cfg["db_user"], pw, "SHOW TABLES", database=cfg["db_name"], run=run).split())
    protected = {t + ".sql" for t in player_tables(server_dir) if t in existing}
    files = [f for f in setup.import_order(server_dir)
             if not (os.path.dirname(f) == os.path.join(server_dir, "sql") and os.path.basename(f) in protected)]
    log(f"Database: importing {len(files)} files (your {len(protected)} player tables are kept)...")
    setup.import_sql(mdb, port, pw, files, log=log, run=run)
    folder = os.path.join(server_dir, "tools", "migrations")
    if not os.path.isdir(folder):
        return
    if connect is None:
        import mariadb
        connect = lambda: mariadb.connect(host="127.0.0.1", port=port, user=cfg["db_user"], password=pw, database=cfg["db_name"])
    db = connect()
    cur = db.cursor()
    ran = 0
    try:
        for name in sorted(n for n in os.listdir(folder) if n.endswith(".py")):
            spec = importlib.util.spec_from_file_location("migration_" + name[:-3], os.path.join(folder, name))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.check_preconditions(cur)
            if module.needs_to_run(cur):
                log("Database: " + module.migration_name())
                module.migrate(cur, db)
                ran += 1
        db.commit()
    finally:
        db.close()
    log(f"Database up to date ({ran} migration(s) run).")


def update_server(kit, cfg, release, fetch, log=print, run=None, connect=None):
    """Saves the database, installs a server release over the server folder, updates the database."""
    import subprocess
    import launcher_setup as setup
    run = run or subprocess.run
    server = cfg["server_dir"]
    path = _download(release, SERVER_ASSET, kit, fetch, log, "server")
    backups = os.path.join(kit, "backups")
    os.makedirs(backups, exist_ok=True)
    dump = os.path.join(backups, f"db-before-{release.get('tag_name')}-{time.strftime('%Y%m%d-%H%M%S')}.sql")
    log("Saving your database first...")
    import launcher_trove                    # (XITrove M3: one dump function - complete with its manifest, or not there)
    dropped = []
    while True:
        try:
            launcher_trove.dump_database(cfg, dump, reason=f"before-{release.get('tag_name')}", kit=kit, log=log, run=run)
            break
        except (RuntimeError, launcher_trove.TroveRefusal) as e:
            said = str(e)
            broken = None if isinstance(e, launcher_trove.TroveRefusal) else broken_game_table(said, server)
            if broken is None or broken in dropped or len(dropped) >= 20:
                raise RuntimeError("Could not save the database, so nothing was changed: " + said[-300:])
        # (2026-11-30, Unleashable: "Tablespace is missing for a table" on abilities_charges) a game-data table whose
        # file is gone. It holds no player data and the update imports it again from the server's sql folder below,
        # so it is dropped and the save is tried again. A broken player table still stops the update.
        setup.sql(cfg["mariadb_dir"], int(cfg.get("db_port", 3306)), cfg["db_user"], cfg["db_pass"],
                  f"DROP TABLE IF EXISTS `{broken}`", database=cfg["db_name"], run=run)
        dropped.append(broken)
        log(f"The game-data table {broken} was damaged (its file is missing); it is made again from the new version.")
    _unpack(path, server, keep=("settings/network.lua",), log=log)
    try:                                   # (2026-11-30) files the new release no longer has (see STALE_SERVER_FILES)
        remove_stale(server, log=log, release_names=_archive_names(path))
    except Exception as problem:
        log(f"Could not check for old server files ({problem}).")
    update_database(cfg, server, log=log, run=run, connect=connect)
    log(f"Server updated to {release.get('tag_name')}. Your database from before is in {dump}.")
    try:
        prune_db_backups(kit, keep=3, log=log)
    except Exception:
        pass

# Tools a server release depends on: when the kit pins another version (thirdparty.json "tag"), the installed copy is
# replaced. xiloader has to match the server (Phoenix's server from 2026-11 refuses any xiloader older than 3.0).
PINNED_REFRESH = ("xiloader", "ashita", "proton", "umu")      # (proton and umu: Linux only)


def refresh_pinned(kit, cfg, fetch, log=print, ids=PINNED_REFRESH):
    """Reinstalls pinned tools whose recorded version differs from the pin. Returns the ids reinstalled."""
    import launcher_thirdparty as tp
    state = tp.load_state(kit)
    done = []
    for item in tp.load_manifest(kit):
        source = item.get("source", {})
        tag = source.get("tag") or source.get("ref") or (source.get("version") if source.get("type") == "kit" else None)
        have = (state.get(item["id"]) or {}).get("version")
        # pinned tools always; items marked refresh_if_installed (Nameplate shipped with the kit) only when installed
        wanted = item.get("id") in ids or (item.get("refresh_if_installed") and have)
        if not wanted or not tag or tag == "latest":
            continue
        if have == tag:
            continue
        log(f"{item['name']}: updating {have or 'the installed copy'} to {tag} (this release needs it)...")
        tp.install(item, kit, cfg.get("ashita_dir"), fetch=fetch, log=log, server=cfg.get("server_dir"))
        done.append(item["id"])
    return done + ensure_required(kit, cfg, fetch, log=log, skip=done)


def ensure_required(kit, cfg, fetch, log=print, skip=()):
    """(2026-11-30, the user: "all of those need to be installed, so why is it an option") Every item thirdparty.json
    marks "required" (Ashita, the Visual C++ runtimes, xiloader, the Era-DATs; umu and GE-Proton on Linux) is put back
    when it is missing, at every launcher start. The Downloads page shows them without buttons. The server package has its
    own updater and a self-built (dev) server is never replaced, so it is left out. Era-DATs that had to be fetched again
    are also applied to the game (the originals are kept in dat-backup, as at setup). Returns the ids installed."""
    import launcher_thirdparty as tp
    state = tp.load_state(kit)
    done = []
    for item in tp.load_manifest(kit):
        if not item.get("required") or item["id"] in skip or item.get("into") == "server" or item["id"] == "server":
            continue
        try:
            installed, _version = tp.status(item, kit, cfg.get("ashita_dir"), state, server=cfg.get("server_dir"))
        except Exception:
            continue
        if installed:
            continue
        log(f"{item['name']}: missing, the launcher needs it - installing...")
        try:
            tp.install(item, kit, cfg.get("ashita_dir"), fetch=fetch, log=log, server=cfg.get("server_dir"))
            done.append(item["id"])
        except Exception as error:
            log(f"{item['name']}: could not be installed ({error}). The launcher tries again at its next start.")
            continue
        if item.get("apply") == "era_dats" and cfg.get("ffxi_client_dir"):
            try:
                import launcher_setup
                for line in launcher_setup.install_era_dats(kit, cfg["ffxi_client_dir"], log=log):
                    log(line)
            except Exception as error:
                log(f"Era-DATs: not applied to the game ({error}).")
    return done
