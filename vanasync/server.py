"""Local VanaSync simulator host. Python standard library only."""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import tempfile
import threading
import socket
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

APP = Path(__file__).resolve().parent / "app"
PACK = APP.parent / "battle-pack"
SHARED = APP.parent / "catalog.json"   # (2026-11-27) the numbered sets: gameplay soundtrack vs listening albums


def _load_tags():
    """tags.py beside this file (the launcher loads server.py by path, so a plain import would not find it)."""
    spec = importlib.util.spec_from_file_location("vanasync_tags", APP.parent / "tags.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tags = _load_tags()
DEFAULT_DATA = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "VanaSync"
FORMATS = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg",
           ".flac": "audio/flac", ".m4a": "audio/mp4", ".opus": "audio/ogg",
           ".aac": "audio/aac", ".webm": "audio/webm"}
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/core.js": ("core.js", "text/javascript; charset=utf-8"),
          "/audio.js": ("audio.js", "text/javascript; charset=utf-8"),
          "/loudness.js": ("loudness.js", "text/javascript; charset=utf-8"),   # (0.6.0) loudness levelling
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          "/shell.js": ("shell.js", "text/javascript; charset=utf-8")}   # (0.11.0) the themed window
ID = re.compile(r"[a-f0-9]{32}")
MAX_IMPORT = 128 * 1024 * 1024
META = "meta.json"          # (2026-11-27) beside an imported track: its tags and the player's corrections
NOW_PLAYING = "NowPlaying.txt"
TEXT_LIMIT = 200


def clean_text(value):
    """A tag or a correction: text without control characters, at most TEXT_LIMIT characters ("" for anything else)."""
    if not isinstance(value, str):
        return ""
    return re.sub(r"[\x00-\x1f\x7f]", "", value).strip()[:TEXT_LIMIT]


def write_atomic(path, text):
    """UTF-8 text written to a temporary file in the same folder, then put in place in one step."""
    handle, temporary = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def load_shared():
    """catalog.json: {track id: details} and the list of sets (without their tracks). Broken or missing: empty."""
    try:
        raw = json.loads(SHARED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, []
    tracks, sets = {}, []
    for entry in raw.get("sets") or []:
        if not isinstance(entry, dict) or not re.fullmatch(r"[GAP]\d{3}", str(entry.get("id", ""))):
            continue
        # (0.12.0, J's Podcasts handoff) "podcast": a series of episodes (set ids P###), in order, never in Radio
        group = entry.get("group") if entry.get("group") in ("album", "podcast") else "gameplay"
        sets.append({"id": entry["id"], "group": group, "name": clean_text(entry.get("name")) or entry["id"],
                     "section": clean_text(entry.get("section")), "artist": clean_text(entry.get("artist"))})
        if group == "album":
            # (0.8.0, J's Growing Album Library handoff) the album's locked size, its project identity, and the titles
            # approved but not released yet (no audio): shown as Upcoming, never queued
            planned = [{"no": t["no"], "title": clean_text(t.get("title"))} for t in entry.get("planned") or []
                       if isinstance(t, dict) and isinstance(t.get("no"), int) and clean_text(t.get("title"))]
            sets[-1].update({"project": clean_text(entry.get("project")), "planned": planned[:40],
                             "size": entry["size"] if isinstance(entry.get("size"), int) else 0})
        for track in entry.get("tracks") or []:
            if not isinstance(track, dict) or not ID.fullmatch(str(track.get("id", ""))):
                continue
            if track["id"] in tracks:       # one track, one set: the first one listed wins
                continue
            no = track.get("no")
            tracks[track["id"]] = {"set": entry["id"], "group": group, "no": no if isinstance(no, int) else 0,
                                   "title": clean_text(track.get("title")), "artist": clean_text(track.get("artist")),
                                   # (2026-11-29) a gameplay set may name its soundtrack ("Melodies of Forever")
                                   "album": sets[-1]["name"] if group in ("album", "podcast") else clean_text(entry.get("album")),
                                   "role": clean_text(track.get("role")) or ("listening" if group == "album" else "episode"
                                                                              if group == "podcast" else "")}
            # (0.9.0) a bonus track (sorted after the main tracks, never counted in the album's size); a battle theme's
            # mode, song and variant (0 = that mode's default, N = Alternative NN) for the assignment menus
            if track.get("bonus") is True:
                tracks[track["id"]]["bonus"] = True
            # (0.12.0, J's Complete Album handoff) older or alternate titles the library's search also finds
            aliases = [clean_text(a) for a in track.get("aliases") or [] if clean_text(a)][:8]
            if aliases:
                tracks[track["id"]]["aliases"] = aliases
            if clean_text(track.get("mode")):
                variant = track.get("variant")
                tracks[track["id"]].update({"mode": clean_text(track.get("mode")), "song": clean_text(track.get("song")),
                                            "variant": variant if isinstance(variant, int) and 0 <= variant < 100 else 0})
        if group == "album" and isinstance(entry.get("bonus"), int):
            sets[-1]["bonus"] = max(0, min(entry["bonus"], 10))
    return tracks, sets


def load_replacements():
    """(0.9.0, J's Resonance Album Release handoff) launcher songs an album recording replaces in the player:
    {launcher source id: album track id}. The launcher's own file and theme are never touched."""
    try:
        raw = json.loads(SHARED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for entry in raw.get("replacements") or []:
        if (isinstance(entry, dict) and isinstance(entry.get("launcher"), str) and ID.fullmatch(str(entry.get("by", "")))
                and re.fullmatch(r"[a-z0-9_\-]{1,80}", entry["launcher"])):
            out[entry["launcher"]] = entry["by"]
    return out


# (0.8.0, J's Growing Album Library handoff) when each album song first became playable on this PC, kept in VanaSync's
# data folder (releases.json), by the track's stable id (its audio's sha256), never by file name, tags or file times.
#   first: the PC clock (UTC) when the song first became playable here; "" for a song that was already here when this
#          record began (the first run seeds every playable song as existing, so they never all turn NEW)
#   expired: the NEW badge ran out once; a clock set back later never brings it back
#   announced: the one-time "New on VanaSync" notice was shown (or the song was here before the record began)
NEW_DAYS = 7
RELEASES = "releases.json"


class Releases:
    def __init__(self, root):
        self.path = root / RELEASES
        self.lock = threading.Lock()
        self.arrived = set()        # songs this start's update brought (seeded now on a VanaSync already in use)
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.state = raw if isinstance(raw, dict) and isinstance(raw.get("tracks"), dict) else None
        except (OSError, ValueError):
            self.state = None

    def save(self):
        write_atomic(self.path, json.dumps(self.state, indent=1))

    def update(self, tracks, now=None):
        """Marks the album songs that are playable now. Returns {id: {"isNew", "firstAvailable"}} and the pending notice
        ids. tracks: the library ({id: track}); only listening-album songs (catalog group "album", not imports) count."""
        now = now if now is not None else time.time()
        playable = sorted(i for i, t in tracks.items() if t.get("group") == "album" and t.get("origin") == "bundled"
                          and not t.get("unavailable") and not t.get("removed"))
        with self.lock:
            changed = False
            if self.state is None:
                self.state = {"seeded": now, "tracks": {i: {"first": "", "announced": True} for i in playable
                                                        if i not in self.arrived}}
                changed = True
            records = self.state["tracks"]
            for track_id in playable:
                if track_id not in records:
                    records[track_id] = {"first": now, "announced": False}
                    changed = True
            out = {}
            for track_id in playable:
                record = records[track_id]
                first = record.get("first")
                fresh = isinstance(first, (int, float)) and not record.get("expired")
                if fresh and now - first >= NEW_DAYS * 86400:
                    record["expired"] = True
                    changed = True
                    fresh = False
                out[track_id] = {"isNew": bool(fresh), "firstAvailable": first if isinstance(first, (int, float)) else None}
            pending = [i for i in playable if not records[i].get("announced")]
            if changed:
                try:
                    self.save()
                except OSError:
                    pass
            return out, pending

    def announced(self, ids):
        with self.lock:
            if self.state is None:
                return
            for track_id in ids:
                if track_id in self.state["tracks"]:
                    self.state["tracks"][track_id]["announced"] = True
            try:
                self.save()
            except OSError:
                pass


# (0.5.0, J's Launcher Collection handoff) the launcher's own songs, read where the launcher keeps them: the kit's
# assets\press folder (beside this vanasync folder) and its music.json credits. Nothing else on the PC is scanned.
LAUNCHER_DIR = (Path(os.environ["VANASYNC_LAUNCHER_DIR"]) if os.environ.get("VANASYNC_LAUNCHER_DIR")
                else APP.parent.parent / "assets" / "press")
LAUNCHER_SET = {"id": "L001", "group": "album", "section": "launcher", "artist": "", "launcher": True,
                "name": "FFXI Forever Offline \u2014 Launcher Collection"}
LAUNCHER_MAP = "launcher.json"        # in VanaSync's data folder: launcher source -> launcher entry, fingerprint, status
LAUNCHER_TAG = " (Launcher Version)"
LAUNCHER_SOUNDS = (".mp3", ".wav")
LAUNCHER_CHECK = 5.0                  # seconds between two looks at the launcher folder (a few file stats)


def launcher_key(name):
    """A launcher song's source id: its file name up to the first tag and without the extension, as the launcher counts
    it (no_signal_all_vibes__until-2026-12-02.mp3 -> no_signal_all_vibes). Never the title."""
    return Path(name).stem.split("__")[0].strip().lower()


def launcher_id(source):
    """The launcher entry's stable id, from the launcher's source id (so a changed song keeps its entry). It can never be
    the id of an import or a bundled track: those are a file's content hash."""
    return hashlib.sha256(("xifo-launcher:" + source).encode("utf-8")).hexdigest()[:32]


def launcher_title(title):
    """'Title (Launcher Version)', the label added exactly once."""
    title = clean_text(title)
    if title.lower().endswith(LAUNCHER_TAG.strip().lower()):
        return title
    return clean_text(title + LAUNCHER_TAG) if title else ""


def valid_sound(path):
    """An MP3 that really is one, or a RIFF/WAVE file. Anything else (a renamed file, a cut-off download) is refused."""
    with path.open("rb") as handle:
        if path.suffix.lower() == ".mp3":
            return tags.is_mp3(handle)
        head = handle.read(12)
        return len(head) == 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE"


class LauncherCollection:
    """The launcher's songs as one official album, L001. Each song gets its own entry (never an import, never touching
    the original track VanaSync may already have) and its own managed copy in the catalog, so playback never depends
    on the launcher folder staying as it is. Reconciled at start, then whenever the launcher folder changes (an update
    put a new song there), and on request. Repeated runs change nothing; a failed run keeps the last good catalog."""

    def __init__(self, catalog, folder=LAUNCHER_DIR):
        self.catalog = catalog
        self.folder = Path(folder)
        self.path = catalog.root / LAUNCHER_MAP
        self.lock = threading.Lock()
        self.signature = None
        self.checked = 0.0
        self.state = self.load()
        self.publish()

    def load(self):
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"version": 1, "entries": {}, "problems": [], "syncedAt": ""}
        entries = raw.get("entries") if isinstance(raw, dict) else None
        if not isinstance(entries, dict):
            return {"version": 1, "entries": {}, "problems": [], "syncedAt": ""}
        good = {k: v for k, v in entries.items() if ID.fullmatch(k) and isinstance(v, dict)}
        return {"version": 1, "entries": good, "problems": raw.get("problems") if isinstance(raw.get("problems"), list)
                else [], "syncedAt": clean_text(raw.get("syncedAt"))}

    def publish(self):
        """What the catalog shows: every entry, and which ones may not play (gone from the launcher)."""
        self.catalog.launcher = {k: dict(v) for k, v in self.state["entries"].items()}
        # (0.9.0) an entry an album recording replaces is off too: kept on disk and in launcher.json, never played
        replaced = load_replacements()
        self.catalog.launcher_off = {k for k, v in self.state["entries"].items() if v.get("status") != "available"
                                     or str(v.get("source", "")).split("#")[0] in replaced}

    def files(self):
        """The launcher's song files: regular files right in its folder (no sub-folders, no links)."""
        if not safe_entry(self.folder, stat.S_ISDIR):
            return None
        found = [p for p in self.folder.iterdir() if p.suffix.lower() in LAUNCHER_SOUNDS and safe_entry(p, stat.S_ISREG)]
        # (0.10.1) the launcher keeps a WAV copy of each song beside its MP3 (it plays WAV itself): one song, so the WAV
        # twin of an MP3 is left out. Both under one source id made each check swap the entry between the two files and
        # copy every song again. A WAV with no MP3 beside it still counts.
        mp3 = {p.stem.lower() for p in found if p.suffix.lower() == ".mp3"}
        return sorted((p for p in found if not (p.suffix.lower() == ".wav" and p.stem.lower() in mp3)),
                      key=lambda p: p.name.lower())

    def look(self):
        found = self.files()
        if found is None:
            return None
        marks = []
        for path in found + [self.folder / "music.json"] + sorted(self.folder.glob("*.json")):
            try:
                info = path.stat()
                marks.append((path.name, info.st_size, info.st_mtime_ns))
            except OSError:
                pass
        return tuple(marks)

    def check(self, now=None):
        """Cheap: at most every few seconds, a look at the launcher folder; a new or changed song starts a
        reconciliation in the background (playback and the game are never held up by it)."""
        now = time.monotonic() if now is None else now
        if now - self.checked < LAUNCHER_CHECK:
            return False
        self.checked = now
        if self.look() == self.signature or self.lock.locked():
            return False
        threading.Thread(target=self.sync, daemon=True).start()
        return True

    def notes(self):
        try:
            raw = json.loads((self.folder / "music.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def themes(self):
        """{song file (lower case): [theme names]} from the launcher's theme files ("sound")."""
        used = {}
        for path in sorted(self.folder.glob("*.json")):
            if path.name.lower() == "music.json" or not safe_entry(path, stat.S_ISREG):
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            if isinstance(raw, dict) and isinstance(raw.get("sound"), str):
                name = clean_text(raw.get("name")) or launcher_key(path.name).replace("_", " ").title()
                used.setdefault(Path(raw["sound"]).name.lower(), []).append(name)
        return used

    @staticmethod
    def credit(name, notes):
        """(title, artist) as the launcher's music.json has them. A song it does not list gets no artist (nobody is named
        unless the launcher names them) and its file name as its title."""
        songs = notes.get("songs") if isinstance(notes.get("songs"), dict) else {}
        listed = [v for k, v in songs.items() if isinstance(k, str) and k.lower() == name.lower()]
        if not listed:      # (0.10.1) a song shipped only as WAV keeps the credit music.json gives its MP3 name
            stem = Path(name).stem.lower()
            listed = [v for k, v in songs.items() if isinstance(k, str) and Path(k).stem.lower() == stem]
        fallback = launcher_key(name).replace("_", " ").title()
        if not listed:
            return fallback, ""
        entry = listed[0]
        title, by = (entry.get("title"), entry.get("by")) if isinstance(entry, dict) else (entry, None)
        by = notes.get("by") if by is None else by
        return clean_text(title) or fallback, clean_text(by)

    def sync(self, force=False):
        """Reconcile the collection with the launcher folder. Returns a summary. Never raises."""
        if not self.lock.acquire(blocking=force):
            return {"busy": True}
        try:
            return self._sync(force)
        except Exception as error:          # the last good catalog stays as it was
            print(f"Launcher Collection not refreshed ({type(error).__name__})", flush=True)
            return {"error": "The launcher's songs could not be checked; the last collection is kept."}
        finally:
            self.lock.release()

    def _sync(self, force):
        signature = self.look()
        if signature is None:
            self.signature = None
            return {"folder": False, "entries": len(self.state["entries"])}
        if signature == self.signature and not force:
            return {"unchanged": True}
        notes, used = self.notes(), self.themes()
        problems, groups, broken, retry = [], {}, set(), False
        for path in self.files() or []:
            try:
                if not valid_sound(path):
                    problems.append({"file": path.name, "problem": "not a valid MP3 or WAV file"})
                    broken.add(launcher_key(path.name))
                    continue
                with path.open("rb") as handle:
                    digest = sha256_of(handle)
            except OSError:
                problems.append({"file": path.name, "problem": "could not be read"})
                broken.add(launcher_key(path.name))
                continue
            groups.setdefault(launcher_key(path.name), {}).setdefault(digest, []).append(path)
        entries = {k: dict(v) for k, v in self.state["entries"].items()}
        seen, added, updated, kept = set(), [], [], []
        for key in sorted(groups):
            versions = groups[key]
            for digest, paths in sorted(versions.items(), key=lambda kv: kv[1][0].name.lower()):
                # one song, one entry: the same recording under two names (a theme and its limited-time copy) is one
                # entry; two different recordings under one source id stay two entries
                # the undated file keeps the plain source id, so a second variant arriving later never moves it
                source = key if len(versions) == 1 or paths[0].stem.lower() == key else key + "#" + paths[0].stem.lower()
                track_id = launcher_id(source)
                seen.add(track_id)
                title, artist = self.credit(paths[0].name, notes)
                old = entries.get(track_id) or {}
                themes = sorted({t for p in paths for t in used.get(p.name.lower(), [])})
                if old.get("sha256") != digest or self.catalog.find(track_id) is None:
                    try:
                        copied = self.copy(track_id, paths[0], digest)
                    except OSError:             # e.g. Windows holds the old copy open while it plays
                        copied = False
                    if not copied:
                        retry = True
                        problems.append({"file": paths[0].name, "problem": "not copied yet (changed or in use); "
                                         "the last copy is kept and it is tried again"})
                        continue
                    (updated if old else added).append(track_id)
                else:
                    kept.append(track_id)
                no = old.get("no") or max([v.get("no", 0) for v in entries.values()] + [0]) + 1
                entries[track_id] = {"source": source, "files": [p.name for p in paths], "sha256": digest,
                                     "title": title, "artist": artist, "themes": themes, "no": no,
                                     "status": "available", "format": paths[0].suffix.lower().lstrip(".")}
        gone = []
        for track_id, entry in entries.items():
            if (track_id not in seen and entry.get("status") == "available"
                    and str(entry.get("source", "")).split("#")[0] not in broken):   # a damaged file: keep the last copy
                entry["status"] = "unavailable"      # gone from the launcher: kept, never deleted
                gone.append(track_id)
        self.state = {"version": 1, "entries": entries, "problems": problems,
                      "syncedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        write_atomic(self.path, json.dumps(self.state, ensure_ascii=False, indent=1))
        self.signature = None if retry else signature
        self.publish()
        return {"added": len(added), "updated": len(updated), "kept": len(kept), "unavailable": len(gone),
                "problems": problems}

    def copy(self, track_id, source, digest):
        """VanaSync's own copy of a launcher song, put in place in one step; the old copy goes only once the new one is
        verified. The launcher's file is only read."""
        tracks = self.catalog.tracks
        with tempfile.TemporaryDirectory(prefix=".launcher-", dir=tracks) as temporary:
            stage = Path(temporary) / "ready"
            stage.mkdir()
            target = stage / source.name
            check = hashlib.sha256()
            with source.open("rb") as handle, target.open("xb") as out:
                for chunk in iter(lambda: handle.read(256 * 1024), b""):
                    out.write(chunk)
                    check.update(chunk)
            if check.hexdigest() != digest:
                return False
            folder = tracks / track_id
            with self.catalog.lock:
                if folder.exists():
                    old = Path(temporary) / "old"
                    folder.rename(old)
                stage.rename(folder)
        return True

    def status(self):
        entries = self.state["entries"]
        return {"set": LAUNCHER_SET["id"], "name": LAUNCHER_SET["name"], "syncedAt": self.state.get("syncedAt", ""),
                "available": sum(1 for v in entries.values() if v.get("status") == "available"),
                "unavailable": sum(1 for v in entries.values() if v.get("status") != "available"),
                "problems": self.state.get("problems", [])[:20], "folder": safe_entry(self.folder, stat.S_ISDIR)}


def safe_entry(path, kind):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return (kind(info.st_mode) and
            not (getattr(info, "st_file_attributes", 0) & 0x400) and
            (kind is not stat.S_ISREG or info.st_nlink == 1))


class Catalog:
    def __init__(self, root):
        self.root = root
        self.tracks = root / "tracks"
        self.tracks.mkdir(parents=True, exist_ok=True)
        if not safe_entry(self.tracks, stat.S_ISDIR):
            raise ValueError("Invalid tracks directory")
        self.lock = threading.Lock()
        self.launcher = {}          # (0.5.0) the Launcher Collection's entries, kept up to date by LauncherCollection
        self.launcher_off = set()   # entries whose song left the launcher: kept, not played

    def find(self, track_id):
        if not ID.fullmatch(track_id):
            return None
        folder = self.tracks / track_id
        if not safe_entry(folder, stat.S_ISDIR):
            return None
        tracks = [p for p in folder.iterdir() if p.suffix.lower() in FORMATS
                  and safe_entry(p, stat.S_ISREG)]
        return tracks[0] if len(tracks) == 1 else None

    def list(self):
        """The playable tracks. (0.4.0) An import taken out of the library is left out: nothing plays, offers or
        shuffles it, while its folder, credits and every reference to it are kept for Restore."""
        with self.lock:
            return {folder.name: path.name for folder in self.tracks.iterdir()
                    if (path := self.find(folder.name)) is not None and not self.removed(folder.name)
                    and folder.name not in self.launcher_off}

    def removed(self, track_id):
        return self.meta(track_id).get("removed") is True

    def set_removed(self, track_id, removed):
        """(0.4.0, J's Library handoff) Take an import out of the library, or bring it back. Only the record changes:
        the catalog's copy stays (so Restore never needs the original file) and the player's own file is never
        touched. Bundled tracks cannot be removed this way."""
        with self.lock:
            record = self.meta(track_id)
            if record.get("origin") != "import" or self.find(track_id) is None:
                raise ValueError("Not an imported track")
            if removed:
                record["removed"] = True
                record["removedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            else:
                record.pop("removed", None)
                record.pop("removedAt", None)
            write_atomic(self.tracks / track_id / META, json.dumps(record, ensure_ascii=False))
        return record

    def add(self, filename, size, reader, track_id=None, mp3_only=False):
        """Copy one file into the catalog. track_id given: bundled. Otherwise (a player's import, 2026-11-27) the id
        comes from the file's content, so importing the same song again finds the copy already there; mp3_only refuses
        anything that is not really an MP3 (renamed files too), and the file's tags are kept beside it (meta.json).
        Returns (id, tags or None, already_there)."""
        if mp3_only and Path(filename).suffix.lower() != ".mp3":
            raise ValueError("Only MP3 files can be added")
        if (not 0 < size <= MAX_IMPORT or len(filename) > 240
                or re.search(r'[<>:"/\\|?*\x00-\x1f]', filename)
                or filename.endswith((" ", "."))
                or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])",
                                filename.split(".")[0].rstrip())
                or Path(filename).suffix.lower() not in FORMATS):
            raise ValueError("Unsupported filename, format or size")
        bundled = track_id is not None
        with tempfile.TemporaryDirectory(prefix=".import-", dir=self.tracks) as temporary:
            stage = Path(temporary) / "ready"
            stage.mkdir()
            digest = hashlib.sha256()
            with (stage / filename).open("xb") as output:
                remaining = size
                while remaining:
                    chunk = reader.read(min(remaining, 256 * 1024))
                    if not chunk:
                        raise ValueError("Incomplete import")
                    output.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
            found = None
            if not bundled:
                with (stage / filename).open("rb") as check:
                    if mp3_only and not tags.is_mp3(check):
                        raise ValueError("Not an MP3 file")
                    if Path(filename).suffix.lower() == ".mp3":
                        found = tags.read_tags(check)
                track_id = digest.hexdigest()[:32]
                record = {"origin": "import", "tags": found or {}, "edit": {}, "listening": False}
                (stage / META).write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            with self.lock:
                if not bundled and self.find(track_id) is not None:
                    record = self.meta(track_id)
                    if record.get("removed") is True:
                        # (0.4.0) the same song again (same content, same id): the removed entry comes back with its
                        # credits and every playlist place it had, instead of a second copy
                        record.pop("removed", None)
                        record.pop("removedAt", None)
                        write_atomic(self.tracks / track_id / META, json.dumps(record, ensure_ascii=False))
                    return track_id, (record.get("tags") or found), True
                stage.rename(self.tracks / track_id)
        return track_id, found, False

    def meta(self, track_id):
        """meta.json of an imported track ({} for bundled tracks and anything unreadable)."""
        if not ID.fullmatch(track_id):
            return {}
        path = self.tracks / track_id / META
        if not safe_entry(path, stat.S_ISREG):
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def set_meta(self, track_id, edit=None, listening=None):
        """The player's own corrections (title, artist, album, track) and whether an import is listening music
        (Radio may play it). Only for imports: the bundled tracks' credits come from catalog.json."""
        with self.lock:
            record = self.meta(track_id)
            if record.get("origin") != "import" or self.find(track_id) is None:
                raise ValueError("Not an imported track")
            if edit is not None:
                record["edit"] = {k: clean_text(edit.get(k)) for k in ("title", "artist", "album", "track")
                                  if clean_text(edit.get(k))}
            if listening is not None:
                record["listening"] = listening is True
            write_atomic(self.tracks / track_id / META, json.dumps(record, ensure_ascii=False))
        return record

    def remove(self, track_id):
        """Take an import out of the catalog again (the "Cancel" of an import's credits check). Bundled tracks stay.
        Only the catalog's own copy goes; the player's original file was never touched."""
        with self.lock:
            if self.meta(track_id).get("origin") != "import" or self.find(track_id) is None:
                raise ValueError("Not an imported track")
            folder = self.tracks / track_id
            for entry in folder.iterdir():
                entry.unlink()
            folder.rmdir()

    def library(self, shared):
        """Every playable track with its credits: catalog.json first, then the player's corrections, then the file's
        own tags, then the file name. Imports that nobody classified have no role (never in Radio)."""
        out = {}
        replaced = load_replacements()
        playable = self.list()
        with self.lock:
            every = {folder.name: path.name for folder in self.tracks.iterdir()
                     if (path := self.find(folder.name)) is not None}
        for track_id, filename in every.items():
            launch = self.launcher.get(track_id)
            if launch and track_id not in shared:
                out[track_id] = {"file": filename, "origin": "launcher", "set": LAUNCHER_SET["id"], "group": "album",
                                 "no": launch.get("no", 0), "title": launcher_title(launch.get("title")),
                                 "artist": clean_text(launch.get("artist")), "album": LAUNCHER_SET["name"],
                                 "role": "listening", "launcher": {
                                     "source": clean_text(launch.get("source")), "title": clean_text(launch.get("title")),
                                     "themes": [clean_text(t) for t in launch.get("themes") or []][:8],
                                     "files": [clean_text(f) for f in launch.get("files") or []][:8]}}
                if track_id in self.launcher_off:
                    out[track_id]["unavailable"] = True
                by = replaced.get(str(launch.get("source", "")).split("#")[0])
                if by:
                    out[track_id]["replacedBy"] = by     # (0.9.0) hidden from browsing; playlists move to the album track
                continue
            known = shared.get(track_id)
            if known:
                out[track_id] = {**known, "file": filename, "origin": "bundled"}
                continue
            record = self.meta(track_id)
            edit, found = record.get("edit") or {}, record.get("tags") or {}
            pick = lambda key: clean_text(edit.get(key)) or clean_text(found.get(key))
            out[track_id] = {"file": filename, "origin": "import", "set": "", "group": "",
                             "no": 0, "title": pick("title"), "artist": pick("artist"), "album": pick("album"),
                             "track": pick("track"), "tagged": {k: clean_text(found.get(k)) for k in
                                                                ("title", "artist", "album", "track")},
                             "role": "listening" if record.get("listening") is True else ""}
            if track_id not in playable:
                out[track_id]["removed"] = True
                out[track_id]["removedAt"] = clean_text(record.get("removedAt"))
        return out

    def seed_battle_pack(self):
        manifest_path = PACK.with_suffix(".json")
        if not manifest_path.is_file():
            return {}
        records = json.loads(manifest_path.read_text(encoding="utf-8"))
        defaults = {}
        # (2026-11-26, J's Choose to Fight update) "extras": bundled tracks that belong to no slot. They are seeded into
        # the catalog like the three themes, so they show in the library and can be picked, and no assignment changes.
        extras = records.get("extras") or []
        if not isinstance(extras, list):
            raise ValueError("Invalid bundled battle manifest")
        for slot, record in [(s, records[s]) for s in ("solo", "party", "alliance")] + [(None, e) for e in extras]:
            filename = record["file"]
            digest = record["sha256"]
            if not re.fullmatch(r"[a-f0-9]{64}", digest):
                raise ValueError("Invalid bundled battle manifest")
            track_id = digest[:32]
            if filename != Path(filename).name or "/" in filename or "\\" in filename:
                raise ValueError("Invalid bundled filename")
            # (2026-11-27) an extra may name its slot too: fishing, venture, moghouse
            # (2026-11-29) and mount (Mount Music)
            slot = slot or (record.get("slot") if record.get("slot") in ("fishing", "venture", "moghouse", "mount") else None)
            if slot is not None:
                defaults[slot] = track_id
            marker = self.root / (".seeded-" + track_id)
            if marker.exists():
                continue
            if safe_entry(self.tracks / track_id, stat.S_ISDIR):
                marker.touch()
                continue
            # (0.6.0) "from": "launcher": the file is the launcher's own (assets\press), read from there, so the kit holds
            # a song that is both a launcher theme and an album track once (VSR's Straight Outta Vana'diel)
            source = (LAUNCHER_DIR if record.get("from") == "launcher" else PACK) / filename
            try:
                if not safe_entry(source, stat.S_ISREG):
                    continue
                with source.open("rb") as handle:
                    if sha256_of(handle) != digest:
                        print(f"Bundled {slot or filename} file failed verification", flush=True)
                        continue
                    handle.seek(0)
                    self.add(filename, os.fstat(handle.fileno()).st_size, handle, track_id)
                marker.touch()
            except (OSError, ValueError):
                print(f"Bundled {slot or filename} file could not be copied", flush=True)
        return defaults


def sha256_of(handle):
    """hashlib.file_digest (Python 3.11+), with the same result on older Pythons."""
    if hasattr(hashlib, "file_digest"):
        return hashlib.file_digest(handle, "sha256").hexdigest()
    digest = hashlib.sha256()
    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


class Lease:
    """(0.7.0, J's Single Playback handoff) Which player page may make sound. Every page (the launcher's window, a
    browser tab, another copy of VanaSync's page) asks every second; the first one in holds it, the others stay
    silent and offer "Play here". The host is the one place that decides, so it holds for every window and tab
    talking to this host, and a second host cannot start (the port is taken). A page that closes says goodbye and lets
    go at once; the launcher lets go for a window it had to close. A holder that just stopped asking lets go after
    FRESH seconds: longer than the launcher waits before it closes a frozen window (25 s), because a frozen page can
    still be sounding and nobody else may start until it is gone. A deliberate "Play here" moves it at once, but the
    new page waits HANDOVER seconds before it plays, which is longer than the old page's next check (one second),
    so the old page is quiet first. Pages from before 0.7.0 never ask and are not covered."""
    FRESH = 30.0
    HANDOVER = 1.5
    PAGE = re.compile(r"[A-Za-z0-9-]{8,64}")

    def __init__(self):
        self.lock = threading.Lock()
        self.holder = None
        self.at = 0.0
        self.handover_until = 0.0

    @classmethod
    def valid(cls, page):
        return isinstance(page, str) and cls.PAGE.fullmatch(page) is not None

    def claim(self, page, take=False, now=None):
        """{"mine": True, "wait": s, "changed": bool} for the holder, {"mine": False} for anyone else."""
        now = time.monotonic() if now is None else now
        with self.lock:
            live = self.holder is not None and now - self.at < self.FRESH
            if self.holder == page or not live or take:
                changed = self.holder != page
                if changed:
                    self.handover_until = now + self.HANDOVER if (take and live) else 0.0
                    self.holder = page
                self.at = now
                return {"mine": True, "wait": round(max(0.0, self.handover_until - now), 2), "changed": changed}
            return {"mine": False}

    def may(self, page, now=None):
        """True for the holder; a request without a page (an older page) only while nobody holds it."""
        now = time.monotonic() if now is None else now
        with self.lock:
            live = self.holder is not None and now - self.at < self.FRESH
            return (page is not None and page == self.holder and live) or (page is None and not live)

    def release(self, page):
        with self.lock:
            if page is not None and page == self.holder:
                self.holder = None
                return True
            return False

    def reset(self):
        """The launcher's recovery: the page that held it is gone (its window was closed by force)."""
        with self.lock:
            self.holder = None


class GameBridge:
    """Live game state from the XI Forever Offline add-on over loopback UDP.

    The add-on sends a small JSON snapshot several times a second. Each reply
    says whether the player tab is really playing a VanaSync mix, so the add-on
    only fades the game's own music while VanaSync owns it.
    """
    FRESH = 3.0
    OWNER_FRESH = 2.0
    OPEN_QUIET = 10.0   # one "/vanasync open" in game is one window: later requests are ignored this long
    HUD_FRESH = 3.0     # (0.4.0) the player page's own report counts as live this long
    WINDOW_QUIET = 0.8  # one click on the in-game icon is one show / hide
    NOTE_FRESH = 20.0   # (0.7.0) a recovery line is offered to the add-on this long (it shows each one once)
    # (0.4.0, In-Game Integration phase I) what the in-game icon may ask the player to do. Anything else is ignored;
    # the page is the only authority over modes, playback and the library, so these are requests it checks itself.
    COMMANDS = {"playpause", "next", "prev", "start", "listen:game", "listen:playlist", "listen:radio",
                "listen:fishing", "listen:venture", "listen:mount"}

    def __init__(self, port):
        self.lock = threading.Lock()
        self.state = None
        self.received = 0.0
        self.owner = False
        self.owner_at = 0.0
        self.battle = False       # (0.6.0) a fight starting now would get VanaSync's battle music
        self.open_asked = False
        self.open_taken = -self.OPEN_QUIET
        self.page_at = None
        self.hud = None           # (0.4.0) the player's own report for the in-game icon
        self.hud_at = 0.0
        self.commands = []        # requests from the icon, waiting for the page
        self.seen_seq = None      # the icon's last request number (each request comes a few times)
        self.window_asked = None  # "toggle" or "open", for whoever hosts the window
        self.window_at = -self.WINDOW_QUIET
        self.bye_at = None        # (0.7.0) a page said goodbye (its window or tab was closed, or it reloaded)
        self.note = None          # (0.7.0) [number, "recovered" | "failed"]: a line for the game's chat log
        self.note_at = 0.0
        self.closing = False
        self.thread = None
        self.sock = None
        if port:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.bind(("127.0.0.1", port))
            self.sock.settimeout(0.5)
            self.start_thread()

    def start_thread(self):
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def alive(self):
        """(0.7.0) True while the add-on's listener runs (always True with the bridge switched off)."""
        return self.sock is None or (self.thread is not None and self.thread.is_alive())

    def ensure(self):
        """(0.7.0) Starts the listener again if it ever stopped (the launcher checks every few seconds)."""
        if self.sock is not None and not self.closing and not self.alive():
            self.start_thread()
            return True
        return False

    @staticmethod
    def parse(data):
        raw = json.loads(data.decode("utf-8"))
        if not isinstance(raw, dict) or raw.get("v") != 1:
            raise ValueError("bad snapshot")
        members = raw.get("members")
        zone = raw.get("zone")
        if (not isinstance(members, int) or isinstance(members, bool)
                or not isinstance(zone, int) or isinstance(zone, bool)):
            raise ValueError("bad snapshot")
        # (2026-11-27) fishing: the character is fishing now; venture: the Ventures window is open; mog: inside a Mog
        # House (the zone-in's Mog House state). Older add-ons do not send them: false.
        return {"engaged": raw.get("engaged") is True, "alliance": raw.get("alliance") is True,
                "cutscene": raw.get("cutscene") is True,
                "members": max(1, min(18, members)), "zone": max(0, min(9999, zone)),
                "fishing": raw.get("fishing") is True, "venture": raw.get("venture") is True,
                "mog": raw.get("mog") is True, "mount": raw.get("mount") is True,   # (2026-11-29) riding (add-on 0.3.0)
                "addon": clean_text(raw.get("addon"))[:16],
                # (0.6.0, J's Battle Synchronization fix) add-on 0.6.0: "battle" (a fight is really on: engaged with a
                # monster fighting the character or the party, or party combat going on), "threat" (such a monster
                # is there). An older add-on sends neither, and the player goes by "engaged" as before.
                **({"battle": raw["battle"], "threat": raw.get("threat") is True}
                   if isinstance(raw.get("battle"), bool) else {})}

    @staticmethod
    def asks_open(data):
        """True when a snapshot carries "open": true: the player typed /vanasync open in game."""
        if b'"open"' not in data:
            return False
        try:
            raw = json.loads(data.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return False
        return isinstance(raw, dict) and raw.get("open") is True

    def run(self):
        while not self.closing:
            try:
                data, address = self.sock.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                if self.closing:
                    return
                # (0.7.0, J's Long-Session Stability handoff) on Windows a UDP socket reports "connection reset"
                # (WSAECONNRESET) on the next receive after a reply went to an add-on that had just gone (an add-on
                # reload, the game restarting). This used to end the listener for good: the player said "not connected
                # to the game" and the game's own music came back until the world was started again.
                time.sleep(0.05)
                continue
            if address[0] != "127.0.0.1":
                continue
            try:
                state = self.parse(data)
            except (ValueError, UnicodeDecodeError):
                continue
            asks = self.asks_open(data)
            request = self.request_of(data)
            now = time.monotonic()
            with self.lock:
                self.state, self.received = state, now
                own = self.owner and now - self.owner_at < self.OWNER_FRESH
                battle = self.battle and now - self.owner_at < self.OWNER_FRESH
                if asks and now - self.open_taken > self.OPEN_QUIET:
                    self.open_asked = True
                if request and request[0] != self.seen_seq:
                    self.seen_seq = request[0]
                    self.take_request(request[1], now)
                reply = {"own": own}
                if battle:
                    reply["battle"] = True
                if request:
                    reply["ack"] = request[0]
                if self.note is not None and now - self.note_at < self.NOTE_FRESH:
                    reply["note"] = self.note
                if self.hud is not None:
                    # (0.4.0) the icon's view: what the player says, or "page": false when no player page reports
                    fresh = now - self.hud_at < self.HUD_FRESH
                    reply["hud"] = self.hud if fresh else {"page": False}
            try:
                self.sock.sendto(json.dumps(reply, ensure_ascii=False, separators=(",", ":")).encode(), address)
            except OSError:
                pass

    @staticmethod
    def request_of(data):
        """(0.4.0) An icon request in a snapshot: "req": [number, "name"]. None when there is none or it is unknown."""
        if b'"req"' not in data:
            return None
        try:
            raw = json.loads(data.decode("utf-8")).get("req")
        except (ValueError, UnicodeDecodeError, AttributeError):
            return None
        if (not isinstance(raw, list) or len(raw) != 2 or not isinstance(raw[0], int) or isinstance(raw[0], bool)
                or not isinstance(raw[1], str)):
            return None
        name = raw[1][:24]
        if name in ("toggle", "open") or name in GameBridge.COMMANDS or re.fullmatch(r"vol:(?:100|\d{1,2})", name):
            return raw[0] % 1000000, name
        return None

    def take_request(self, name, now):
        if name in ("toggle", "open"):
            if now - self.window_at >= self.WINDOW_QUIET:
                self.window_asked, self.window_at = name, now
        elif len(self.commands) < 16:
            self.commands.append(name)

    def ask_window(self, kind):
        """(0.11.0) The page asks whoever hosts the window: "reopen" = close this window and open the other kind
        (Themed / Standard was switched). Not quietened like the icon's clicks: it is asked once, on purpose."""
        with self.lock:
            self.window_asked = kind

    def take_window(self):
        """(0.4.0) "toggle" or "open" once after the icon asked for the player window; None otherwise."""
        with self.lock:
            asked, self.window_asked = self.window_asked, None
            return asked

    def take_commands(self):
        with self.lock:
            out, self.commands = self.commands, []
            return out

    def set_hud(self, raw):
        """(0.4.0) The player page's report for the icon: checked, bounded, never a file path."""
        if not isinstance(raw, dict):
            raise ValueError("bad report")
        text = lambda key, size=80: clean_text(raw.get(key))[:size]
        settings = raw.get("settings") if isinstance(raw.get("settings"), dict) else {}
        hud = {"page": True, "mode": text("mode", 16), "label": text("label", 40), "paused": raw.get("paused") is True,
               "playing": raw.get("playing") is True, "started": raw.get("started") is True,
               "title": text("title"), "artist": text("artist"), "source": text("source", 60),
               "context": text("context", 12), "combat": raw.get("combat") is True,
               # (0.7.0) what really plays: Zone, Battle, Mount, Fishing, Venture, Radio or Playlist ("" when nothing)
               "play": text("play", 12),
               "track": raw.get("track") if isinstance(raw.get("track"), int) and not isinstance(raw.get("track"), bool)
               else 0,
               "volume": max(0, min(100, int(raw.get("volume")))) if isinstance(raw.get("volume"), (int, float))
               and not isinstance(raw.get("volume"), bool) else 0,
               # (0.6.0) the icon's look (one of four, else Music Box), the sound profile's name, NOX's remarks
               "skin": raw.get("skin") if raw.get("skin") in ("musicbox", "crystal", "nox", "vsr") else "musicbox",
               "profile": text("profile", 20), "jokes": raw.get("jokes") is True,
               "set": {**{k: settings.get(k) is True for k in ("show", "badge", "glow", "toast", "artist",
                                                               "quietInCombat", "hideInCutscene", "strictLock")},
                       # (0.7.0) restart the player window by itself after a crash (on unless switched off)
                       "autoRecover": settings.get("autoRecover") is not False}}
        for key, low, high in (("toastSeconds", 2, 10), ("reset", 0, 1000000)):
            value = settings.get(key)
            hud["set"][key] = max(low, min(high, int(value))) if isinstance(value, (int, float)) \
                and not isinstance(value, bool) else low
        with self.lock:
            self.hud, self.hud_at = hud, time.monotonic()
        return hud

    def snapshot(self):
        with self.lock:
            age = time.monotonic() - self.received if self.state else None
            return {"live": age is not None and age < self.FRESH, "state": self.state,
                    "age": None if age is None else round(age, 3)}

    def set_owner(self, own, battle=False):
        with self.lock:
            self.owner, self.owner_at = bool(own), time.monotonic()
            self.battle = bool(battle)

    def take_open(self):
        """True once after the add-on asked for the player window. Whoever hosts the window (the launcher) asks this."""
        with self.lock:
            asked, self.open_asked = self.open_asked, False
            if asked:
                self.open_taken = time.monotonic()
            return asked

    def seen_page(self):
        with self.lock:
            self.page_at = time.monotonic()

    def said_bye(self):
        """(0.7.0) A page is going away (pagehide). A crash never says this, so a window that ends after it was closed
        on purpose (or is reloading: then the page asks again within a moment)."""
        with self.lock:
            self.bye_at = time.monotonic()

    def closed_on_purpose(self):
        """(0.7.0) True when the last page said goodbye and no page has asked since."""
        with self.lock:
            return self.bye_at is not None and (self.page_at is None or self.page_at <= self.bye_at + 1.0)

    def page_since(self, moment):
        """(0.7.0) True when a page asked for the game's state at or after `moment` (time.monotonic())."""
        with self.lock:
            return self.page_at is not None and self.page_at >= moment

    def notify(self, kind):
        """(0.7.0) "recovered" or "failed": the add-on prints it once in the game's chat log."""
        with self.lock:
            number = (self.note[0] + 1) if self.note else 1
            self.note, self.note_at = [number, kind], time.monotonic()

    def auto_recover(self):
        """(0.7.0) The player's "restart it by itself" choice, as its last report said (on before any report)."""
        with self.lock:
            return self.hud is None or self.hud.get("set", {}).get("autoRecover") is not False

    def page_age(self):
        """Seconds since a player page last asked for the game's state; None when none ever did."""
        with self.lock:
            return None if self.page_at is None else time.monotonic() - self.page_at

    def close(self):
        self.closing = True
        if self.sock:
            self.sock.close()


class WindowPrefs:
    """(0.11.0, JØ's Theme-Shaped Window handoff) Two things every player window shares, whichever program draws it:
    - window.json: {"shape": "standard" | "themed"}. The launcher reads it when it opens the window: "themed" opens the
      see-through window shaped like the look (music box...), "standard" the usual app window (the default).
    - prefs.json: a copy of the player's settings and playlists. Each kind of window keeps its own browser storage, so
      without this a switch between them would start with empty settings. The newer copy wins (savedAt)."""
    SHAPES = ("standard", "themed")
    PREFS_LIMIT = 2 * 1024 * 1024

    def __init__(self, data):
        self.data = Path(data)
        self.lock = threading.Lock()
        self.themed_available = False      # set by the launcher when it has a see-through window to offer

    def _read(self, name):
        try:
            value = json.loads((self.data / name).read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def shape(self):
        shape = self._read("window.json").get("shape")
        return shape if shape in self.SHAPES else "standard"

    def set_shape(self, shape):
        if shape not in self.SHAPES:
            raise ValueError("bad shape")
        with self.lock:
            self.data.mkdir(parents=True, exist_ok=True)
            write_atomic(self.data / "window.json", json.dumps({"shape": shape}) + "\n")

    def prefs(self):
        return self._read("prefs.json")

    def set_prefs(self, raw):
        if not isinstance(raw, dict) or not isinstance(raw.get("prefs"), dict):
            raise ValueError("bad prefs")
        saved = raw.get("savedAt")
        if not isinstance(saved, (int, float)) or isinstance(saved, bool):
            raise ValueError("bad savedAt")
        with self.lock:
            if (self.prefs().get("savedAt") or 0) > saved:
                return False                    # an older copy (a window that was closing) does not win
            self.data.mkdir(parents=True, exist_ok=True)
            write_atomic(self.data / "prefs.json", json.dumps({"savedAt": saved, "prefs": raw["prefs"]}))
            return True


class Server(ThreadingHTTPServer):
    def __init__(self, port, data, bundled=True, game_port=0):
        self.catalog = Catalog(data)
        self.releases = Releases(data)      # (0.8.0) when each album song first became playable here
        self.game = GameBridge(game_port)
        self.lease = Lease()                      # (0.7.0) one player page makes sound at a time
        self.window = WindowPrefs(data)           # (0.11.0) Themed / Standard window, settings shared between them
        self.now_playing = Path(data) / NOW_PLAYING
        super().__init__(("127.0.0.1", port), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        # (0.8.0) an update that brings a new album song to a VanaSync that was already in use: that song is new here
        # even when releases.json does not exist yet (the first start of 0.8.0); a brand-new install has nothing new
        used_before = any(Path(data).glob(".seeded-*"))
        before = {p.name.removeprefix(".seeded-") for p in Path(data).glob(".seeded-*")}
        try:
            self.defaults = self.catalog.seed_battle_pack() if bundled else {}
            if used_before:
                self.releases.arrived = {p.name.removeprefix(".seeded-") for p in Path(data).glob(".seeded-*")} - before
        except (OSError, ValueError, TypeError, KeyError):
            print("Bundled battle manifest could not be loaded", flush=True)
            self.defaults = {}
        # (0.5.0) the launcher's songs: reconciled in the background, so the window opens at once
        self.launcher = LauncherCollection(self.catalog, LAUNCHER_DIR if bundled else Path(data) / ".no-launcher")
        if bundled:
            threading.Thread(target=self.launcher.sync, daemon=True).start()

    def server_close(self):
        self.game.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(15)
        super().setup()

    def log_message(self, *_):
        pass

    def allowed(self, write=False):
        if self.headers.get("Host") != self.server.origin.removeprefix("http://"):
            return False
        origin = self.headers.get("Origin")
        if origin is not None and origin != self.server.origin:
            return False
        return not write or (origin == self.server.origin
                             and self.headers.get("X-VanaSync") == "1")

    def headers_for(self, status, media_type, length, **extra):
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "media-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        for name, value in extra.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()

    def reply(self, status, payload, media_type="application/json; charset=utf-8"):
        content = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.headers_for(status, media_type, len(content))
        if self.command != "HEAD":
            self.wfile.write(content)

    def do_GET(self):
        try:
            self.route_get()
        except (ConnectionError, TimeoutError):
            return
        except OSError:
            self.reply(503, {"error": "Local catalog unavailable"})

    do_HEAD = do_GET

    def route_get(self):
        if not self.allowed():
            return self.reply(403, {"error": "Invalid local origin"})
        path = self.path.partition("?")[0]
        if path in STATIC:
            name, media_type = STATIC[path]
            return self.reply(200, (APP / name).read_bytes(), media_type)
        if path == "/api/tracks":
            self.server.launcher.check()        # (0.5.0) a new launcher song shows up within a few seconds
            return self.reply(200, self.server.catalog.list())
        if path == "/api/launcher":
            return self.reply(200, self.server.launcher.status())
        if path == "/api/window":
            return self.reply(200, {"shape": self.server.window.shape(),
                                    "themedAvailable": self.server.window.themed_available})
        if path == "/api/prefs":
            return self.reply(200, self.server.window.prefs())
        if path == "/api/game":
            self.server.game.seen_page()
            # (0.7.0) the in-game icon's requests go to the page that plays, never to a silent one
            page = self.page_of_query()
            commands = self.server.game.take_commands() if self.server.lease.may(page) else []
            return self.reply(200, {**self.server.game.snapshot(), "commands": commands})
        if path == "/api/bootstrap":
            return self.reply(200, {"defaults": self.server.defaults, "tracks": self.server.catalog.list(),
                                    "nowPlayingFile": str(self.server.now_playing)})
        if path == "/api/library":
            shared, sets = load_shared()
            tracks = self.server.catalog.library(shared)
            if any(t.get("origin") == "launcher" for t in tracks.values()):
                sets = sets + [dict(LAUNCHER_SET)]
            fresh, pending = self.server.releases.update(tracks)
            for track_id, info in fresh.items():
                tracks[track_id].update(info)
            return self.reply(200, {"sets": sets, "tracks": tracks, "launcher": self.server.launcher.status(),
                                    "newDays": NEW_DAYS, "announce": pending})
        if path.startswith("/media/"):
            track = self.server.catalog.find(path.removeprefix("/media/"))
            if track:
                try:
                    handle = track.open("rb")
                except FileNotFoundError:
                    return self.reply(404, {"error": "Track moved"})
                with handle:
                    return self.stream(handle, FORMATS[track.suffix.lower()])
        self.reply(404, {"error": "Not found"})

    def page_of_query(self):
        """(0.7.0) "?page=<id>" on a request from a 0.7.0 page; None from an older page."""
        for part in self.path.partition("?")[2].split("&"):
            name, _, value = part.partition("=")
            if name == "page" and Lease.valid(value):
                return value
        return None

    def stream(self, handle, media_type):
        length = os.fstat(handle.fileno()).st_size
        start, end, status = 0, length - 1, 200
        extra = {"Accept_Ranges": "bytes"}
        requested = self.headers.get("Range")
        if requested:
            match = re.fullmatch(r"bytes=(\d{0,18})-(\d{0,18})", requested)
            if match and match[1]:
                start = int(match[1])
                end = min(end, int(match[2])) if match[2] else end
            elif match and match[2]:
                start = max(0, length - int(match[2]))
            else:
                start = length
            if start > end:
                return self.headers_for(416, media_type, 0, Content_Range=f"bytes */{length}")
            status = 206
            extra["Content_Range"] = f"bytes {start}-{end}/{length}"
        remaining = end - start + 1
        self.headers_for(status, media_type, remaining, **extra)
        if self.command != "HEAD":
            handle.seek(start)
            while remaining:
                chunk = handle.read(min(remaining, 256 * 1024))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def do_POST(self):
        try:
            if not self.allowed(write=True):
                return self.reply(403, {"error": "Invalid local origin"})
            if self.path in ("/api/owner", "/api/claim", "/api/bye"):
                size = int(self.headers.get("Content-Length", "") or 0)
                if size > 256:
                    return self.reply(413, {"error": "Too large"})
                body = json.loads(self.rfile.read(size) or b"{}")
                body = body if isinstance(body, dict) else {}
                page = body.get("page") if Lease.valid(body.get("page")) else None
                if self.path == "/api/claim":
                    # (0.7.0) every second from each 0.7.0 page: which one may play
                    if page is None:
                        return self.reply(400, {"error": "bad page"})
                    answer = self.server.lease.claim(page, take=body.get("take") is True)
                    if answer.pop("changed", False):
                        self.server.game.set_owner(False)   # the game's music is back until the new page plays
                    return self.reply(200, answer)
                if self.path == "/api/bye":
                    self.server.game.said_bye()
                    if self.server.lease.release(page):
                        self.server.game.set_owner(False)
                    return self.reply(200, {"ok": True})
                if not self.server.lease.may(page):
                    return self.reply(200, {"ok": False, "mine": False})   # a silent page has no say
                self.server.game.set_owner(body.get("own") is True, body.get("battle") is True)
                return self.reply(200, {"ok": True})
            if self.path in ("/api/window", "/api/prefs"):
                # (0.11.0) the window's shape (and asking the launcher to open the other kind), the shared settings
                size = int(self.headers.get("Content-Length", "") or 0)
                if size > (WindowPrefs.PREFS_LIMIT if self.path == "/api/prefs" else 1024):
                    return self.reply(413, {"error": "Too large"})
                body = json.loads(self.rfile.read(size) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("bad body")
                if self.path == "/api/prefs":
                    return self.reply(200, {"ok": self.server.window.set_prefs(body)})
                if "shape" in body:
                    self.server.window.set_shape(body.get("shape"))
                if body.get("reopen") is True:
                    self.server.game.ask_window("reopen")
                return self.reply(200, {"ok": True, "shape": self.server.window.shape()})
            if self.path == "/api/launcher/refresh":
                # (0.5.0) the manual "Check the launcher's songs" in the Music library
                return self.reply(200, {**self.server.launcher.sync(force=True), **self.server.launcher.status()})
            if self.path in ("/api/meta", "/api/nowplaying", "/api/remove", "/api/library/remove",
                             "/api/library/restore", "/api/hud", "/api/releases/announced"):
                size = int(self.headers.get("Content-Length", "") or 0)
                if size > 4096:
                    return self.reply(413, {"error": "Too large"})
                body = json.loads(self.rfile.read(size) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("bad body")
                if self.path == "/api/remove":
                    self.server.catalog.remove(str(body.get("id", "")))
                    return self.reply(200, {"ok": True})
                if self.path == "/api/releases/announced":
                    # (0.8.0) the page that plays showed the one-time "New on VanaSync" notice for these songs
                    if not self.server.lease.may(body.get("page") if Lease.valid(body.get("page")) else None):
                        return self.reply(200, {"ok": False, "mine": False})
                    ids = [str(i) for i in body.get("ids") or [] if isinstance(i, str) and ID.fullmatch(i)][:50]
                    self.server.releases.announced(ids)
                    return self.reply(200, {"ok": True})
                if self.path in ("/api/library/remove", "/api/library/restore"):
                    # (0.4.0) soft removal and Restore of an import (the "Cancel" of a new import stays /api/remove)
                    self.server.catalog.set_removed(str(body.get("id", "")), self.path.endswith("/remove"))
                    return self.reply(200, {"ok": True})
                if self.path == "/api/hud":
                    # (0.7.0) only the page that plays speaks for the in-game icon
                    if not self.server.lease.may(body.get("page") if Lease.valid(body.get("page")) else None):
                        return self.reply(200, {"ok": False, "mine": False})
                    self.server.game.set_hud(body)
                    return self.reply(200, {"ok": True})
                if self.path == "/api/meta":
                    track_id = str(body.get("id", ""))
                    edit = body.get("edit") if isinstance(body.get("edit"), dict) else None
                    listening = body.get("listening") if isinstance(body.get("listening"), bool) else None
                    self.server.catalog.set_meta(track_id, edit, listening)
                    return self.reply(200, {"ok": True})
                # Now Playing text for streaming software: "Title — Artist", "(Paused) ...", or empty when stopped
                if not self.server.lease.may(body.get("page") if Lease.valid(body.get("page")) else None):
                    return self.reply(200, {"ok": False, "mine": False})   # (0.7.0) only the page that plays
                if body.get("enabled") is True:
                    text = clean_text(body.get("text"))
                    write_atomic(self.server.now_playing, text + ("\n" if text else ""))
                return self.reply(200, {"ok": True, "file": str(self.server.now_playing)})
            if self.path != "/api/tracks":
                return self.reply(404, {"error": "Not found"})
            if (self.headers.get("Transfer-Encoding")
                    or self.headers.get_content_type() != "application/octet-stream"):
                return self.reply(415, {"error": "Unsupported upload encoding"})
            filename = unquote(self.headers.get("X-Filename", ""), errors="strict")
            size = int(self.headers.get("Content-Length", "") or 0)
            track_id, found, existed = self.server.catalog.add(filename, size, self.rfile, mp3_only=True)
            self.reply(201, {"id": track_id, "filename": self.server.catalog.list().get(track_id, filename),
                             "tags": found or {}, "existed": existed})
        except (TimeoutError, ConnectionError):
            return
        except ValueError as error:
            message = str(error)
            if message in ("Only MP3 files can be added", "Not an MP3 file", "Not an imported track"):
                return self.reply(400, {"error": message})
            self.reply(400, {"error": "Unsupported filename, format, size or incomplete upload"})
        except OSError:
            self.reply(503, {"error": "Could not write to the local catalog"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("--no-bundled", action="store_true")
    parser.add_argument("--game-port", type=int, default=8766,
                        help="loopback UDP port for the game add-on (0 turns it off)")
    args = parser.parse_args()
    with Server(args.port, args.data, bundled=not args.no_bundled,
                game_port=args.game_port) as server:
        print(f"VanaSync simulator: {server.origin}", flush=True)
        print(f"Game add-on bridge: UDP {args.game_port or 'off'}", flush=True)
        if not args.no_open:
            webbrowser.open(server.origin)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
