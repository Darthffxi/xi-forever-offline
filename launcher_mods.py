"""(2026-12-14) Mods in the launcher: a mod registers itself, the launcher keeps it working across updates.

Asked by Hurami after a talk with 35Mill_ (Kingdom of Altonis, and its companion app Guardian): "we need to make a
mods.json so you can register in", "how can we make mods easier for the player". Built the same day.

How a mod registers
- It puts a folder in the launcher's mods folder, mods/<id>/, with a mod.json in it (the format is in MOD_JSON_HELP
  below and in mods/README.txt). A mod that lives somewhere else (Guardian in its own folder) can put just the mod.json
  there with "home" pointing at its own folder. The player can also press "Add a mod..." and pick a mod.json or a .zip
  with one in it.
- The launcher keeps its own list in mods/mods.json: which mods are on, which Forever version each was last applied
  for, and the player's "hold updates" switch. A mod never writes that file.

What the launcher does with it
- The MODS page (OPTIONS > Mods): each mod with a status light, On/Off, its own tool, Reapply, Restore and its links.
- Before UPDATE (before_update): a mod that does not list the new version is named, and the player chooses: update
  anyway (the mod is set aside until it supports the new version) or wait. "Hold updates until my mods support them"
  answers "wait" by itself.
- At PLAY (at_play): a mod that needs it is reapplied (its own "reapply" command, after the player says yes); its
  server modules are switched on or off in modules/init.txt; and modules/custom/lua/mods_state.lua tells the server
  which mods are on (hardcore.lua: a hardcore or Randomized character played with mods on loses its shield for good).
- Rate profiles and hidden settings a mod brings (extra_presets, extra_shown_rates): launcher_core.py reads them, so
  a mod never has to edit the launcher's own code (Guardian used to edit launcher_core.py).

Everything here is best effort: a broken mod.json shows as a broken mod on the page and never stops the launcher."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile

REGISTRY_NAME = "mods.json"
MANIFEST_NAME = "mod.json"
STATE_LUA = os.path.join("modules", "custom", "lua", "mods_state.lua")

MOD_JSON_HELP = """mod.json (in mods/<id>/, or anywhere with "home" set):
{
  "id": "altonis",                         letters, digits, - and _ only (required)
  "name": "Kingdom of Altonis",            (required)
  "version": "5.3.0",
  "author": "35Mill_",
  "description": "One or two lines for the MODS page.",
  "supports": ["v0.4.26", "v0.4.27"],      Forever versions it works on; "v0.4.*" covers a whole series (required)
  "home": "C:/Program Files/Guardian",     its own folder, when it is not this one (optional)
  "tool": "Guardian.exe",                  the mod's own app, opened by the Open button (optional)
  "tool_args": ["--world", "{server}"],    words after the tool's name when it is opened (optional)
  "commands": {                            each a list: the program first, then its words (optional)
    "reapply": ["Guardian.exe", "--reapply", "--forever", "{server}"],
    "restore": ["Guardian.exe", "--restore"]
  },
  "modules": ["altonis"],                  folders in the server's modules/ the launcher lists in modules/init.txt (optional)
  "presets": {"Altonis": {"main.EXP_RATE": 1.5}},   rate profiles shown with Era+, Era Classic, Easy mode (optional)
  "show_rates": ["main.ENABLE_WOTG"],      settings the player launcher hides that this mod needs to show (optional)
  "links": [{"name": "Guides", "url": "https://..."}],
  "update_url": "https://github.com/<owner>/<repo>/releases"   where players get a newer version of the mod (optional),
  "update": {"github": "<owner>/<repo>", "asset": "altonis-*.zip"},   the launcher installs and updates it from the
                                           repo's releases; each release needs the zip, this mod.json and SHA256SUMS.txt
  "install": "install.py",                 its install script, run by the launcher (see mod_runner.py) (optional)
  "database": true                         the script changes the world database: it is saved before each run (optional)
}
In a command, {server}, {kit}, {home} and {version} are filled in: the server folder, the launcher folder, the mod's own
folder and the installed Forever version. A command's program is looked for in the mod's home folder first."""

STATUS_TEXT = {
    "off": "Off",
    "ok": "On",
    "reapply": "On - needs reapplying for this version",
    "waiting": "Set aside - waiting for a version that supports Forever {version}",
    "broken": "Can't be read",
}


# ---------------------------------------------------------------- files
def mods_dir(kit):
    return os.path.join(kit, "mods")


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8-sig") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict if default is None else type(default)) else default
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
    os.replace(tmp, path)


def load_registry(kit):
    data = _read_json(os.path.join(mods_dir(kit), REGISTRY_NAME), {})
    data.setdefault("mods", {})
    data.setdefault("hold_updates", False)
    data.setdefault("extra", [])          # mod.json files outside mods/ that the player added (their full paths)
    if not isinstance(data["mods"], dict):
        data["mods"] = {}
    if not isinstance(data["extra"], list):
        data["extra"] = []
    return data


def save_registry(kit, data):
    _write_json(os.path.join(mods_dir(kit), REGISTRY_NAME), data)


# ---------------------------------------------------------------- manifests
_ID = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")


def check_manifest(data):
    """The problems with a mod.json (a list of plain sentences; empty when it is fine)."""
    problems = []
    if not isinstance(data, dict):
        return ["mod.json is not a { ... } object"]
    if not _ID.match(str(data.get("id", ""))):
        problems.append('"id" is missing or has characters other than letters, digits, - and _')
    if not str(data.get("name", "")).strip():
        problems.append('"name" is missing')
    sup = data.get("supports")
    if not (isinstance(sup, list) and sup and all(isinstance(v, str) for v in sup)):
        problems.append('"supports" must list the Forever versions it works on, like ["v0.4.26"]')
    for key in ("modules", "show_rates", "tool_args"):
        if key in data and not (isinstance(data[key], list) and all(isinstance(v, str) for v in data[key])):
            problems.append(f'"{key}" must be a list of names')
    if "commands" in data:
        cmds = data["commands"]
        if not isinstance(cmds, dict) or not all(isinstance(v, list) and v and all(isinstance(x, str) for x in v) for v in cmds.values()):
            problems.append('"commands" must be like {"reapply": ["Program.exe", "--word"]}')
    if "install" in data and not (isinstance(data["install"], str) and data["install"].endswith(".py")
                                  and not os.path.isabs(data["install"]) and ".." not in data["install"].replace("\\", "/").split("/")):
        problems.append('"install" must be a .py file in the mod\'s folder, like "install.py"')
    if "database" in data and not isinstance(data["database"], bool):
        problems.append('"database" must be true or false')
    if "update" in data:
        up = data["update"]
        if not (isinstance(up, dict) and re.fullmatch(r"[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+", str(up.get("github", "")))):
            problems.append('"update" must be like {"github": "owner/repo", "asset": "mymod-*.zip"}')
    if "presets" in data and not (isinstance(data["presets"], dict) and all(isinstance(v, dict) for v in data["presets"].values())):
        problems.append('"presets" must be like {"Profile name": {"main.EXP_RATE": 1.5}}')
    for name in data.get("modules", []) if isinstance(data.get("modules"), list) else []:
        if not _ID.match(name):
            problems.append(f'module "{name}" is not a plain folder name')
    return problems


def find_mods(kit):
    """Every mod.json the launcher knows: {id: {"manifest": dict, "path": mod.json, "home": folder, "problems": [..]}}.
    A folder in mods/ without a readable mod.json shows up as broken under its folder name."""
    found = {}
    reg = load_registry(kit)
    paths = []
    base = mods_dir(kit)
    if os.path.isdir(base):
        for name in sorted(os.listdir(base)):
            folder = os.path.join(base, name)
            if os.path.isdir(folder) and not name.startswith((".", "_")):
                paths.append((os.path.join(folder, MANIFEST_NAME), name))
    for extra in reg["extra"]:
        paths.append((extra, None))
    for path, folder_name in paths:
        data = _read_json(path, None) if os.path.exists(path) else None
        if data is None:
            key = folder_name or os.path.basename(os.path.dirname(path)) or path
            found[key] = {"manifest": {"id": key, "name": key, "supports": []}, "path": path, "home": os.path.dirname(path),
                          "problems": [f"{MANIFEST_NAME} is missing or is not valid JSON ({path})"]}
            continue
        problems = check_manifest(data)
        mod_id = str(data.get("id") or folder_name or path)
        home = data.get("home") or os.path.dirname(path)
        if mod_id in found:
            problems = problems + [f'another mod already uses the id "{mod_id}"']
            mod_id = f"{mod_id}@{len(found)}"
        found[mod_id] = {"manifest": data, "path": path, "home": home, "problems": problems}
    return found


# ---------------------------------------------------------------- versions
def version_key(tag):
    return tuple(int(x) for x in re.findall(r"\d+", str(tag or ""))) or (0,)


def forever_version(kit, server_dir):
    """The installed Forever version (the server's VERSION.txt, else the launcher's), or None for a self-built copy."""
    try:
        import launcher_update as lu
        found = (lu.installed_version(server_dir) if server_dir else None) or lu.installed_version(kit)
        if found:
            return found
    except Exception:
        pass
    for folder in (server_dir, kit):
        try:
            with open(os.path.join(folder, "VERSION.txt"), encoding="utf-8") as handle:
                found = re.search(r"\bv\d[\w.\-]*", handle.readline())
            if found:
                return found.group(0)
        except (OSError, TypeError):
            continue
    return None


def supports(manifest, version):
    """True when the mod lists this Forever version. "v0.4.*" covers v0.4.anything; None (a self-built copy) is
    always supported, since there is nothing to compare."""
    if not version:
        return True
    want = version_key(version)
    for entry in manifest.get("supports", []) or []:
        entry = str(entry).strip()
        if entry.endswith("*"):
            prefix = version_key(entry.rstrip("*").rstrip("."))
            if want[:len(prefix)] == prefix:
                return True
        elif version_key(entry) == want:
            return True
    return False


# ---------------------------------------------------------------- status
def status(kit, server_dir, mod_id, info=None, registry=None, version=None):
    registry = registry or load_registry(kit)
    info = info or find_mods(kit).get(mod_id)
    if info is None or info["problems"]:
        return "broken"
    entry = registry["mods"].get(mod_id, {})
    if not entry.get("enabled"):
        return "off"
    version = version if version is not None else forever_version(kit, server_dir)
    if not supports(info["manifest"], version):
        return "waiting"
    if is_script_mod(info) and not entry.get("installed_version"):
        return "reapply"                     # on, supported, not in this world (set aside before an update): installed again
    needs = (info["manifest"].get("commands") or {}).get("reapply") or is_script_mod(info)
    if needs and version and entry.get("applied_for") != version:
        return "reapply"
    if needs and reapply_requested(info):
        return "reapply"                     # its own tool asked for it (reapply.request)
    return "ok"


def active_mods(kit, server_dir):
    """The mods that are on and work with the installed version (the ones in force when the game starts)."""
    found, reg = find_mods(kit), load_registry(kit)
    version = forever_version(kit, server_dir)
    return [(mod_id, info) for mod_id, info in found.items()
            if status(kit, server_dir, mod_id, info, reg, version) in ("ok", "reapply")]


def set_enabled(kit, mod_id, enabled, server_dir=None):
    reg = load_registry(kit)
    entry = reg["mods"].setdefault(mod_id, {})
    entry["enabled"] = bool(enabled)
    if enabled and "applied_for" not in entry:
        # a mod switched on for the first time was installed by its own tool for the version the player has now
        entry["applied_for"] = forever_version(kit, server_dir) or ""
    entry["changed"] = time.strftime("%Y-%m-%d %H:%M")
    save_registry(kit, reg)


def mark_applied(kit, mod_id, version):
    reg = load_registry(kit)
    reg["mods"].setdefault(mod_id, {})["applied_for"] = version or ""
    save_registry(kit, reg)


def set_hold(kit, hold):
    reg = load_registry(kit)
    reg["hold_updates"] = bool(hold)
    save_registry(kit, reg)


# ---------------------------------------------------------------- commands
def _fill(word, values):
    for key, value in values.items():
        word = word.replace("{" + key + "}", value or "")
    return word


def command_line(info, name, kit, server_dir, version=None):
    """The mod's command as a list (program found in its home folder first), or None when it has none."""
    cmd = (info["manifest"].get("commands") or {}).get(name)
    if not cmd:
        return None
    home = info["home"]
    values = {"server": server_dir or "", "kit": kit, "home": home, "version": version or ""}
    words = [_fill(w, values) for w in cmd]
    program = words[0]
    local = os.path.join(home, program)
    if not os.path.isabs(program) and os.path.exists(local):
        words[0] = local
    return words


def run_command(info, name, kit, server_dir, log=print, version=None, timeout=1800, run=None):
    """Runs the mod's command and waits (half an hour at most). True when it ended with exit code 0."""
    words = command_line(info, name, kit, server_dir, version)
    if words is None:
        log(f"{info['manifest'].get('name')}: it has no {name} command.")
        return False
    log(f"{info['manifest'].get('name')}: {name}...")
    try:
        if run is not None:
            code = run(words, info["home"])
        else:
            proc = subprocess.run(words, cwd=info["home"] if os.path.isdir(info["home"]) else None, timeout=timeout,
                                  capture_output=True, text=True, errors="replace")
            for line in ((proc.stdout or "") + (proc.stderr or "")).splitlines()[-15:]:
                if line.strip():
                    log("  " + line.rstrip())
            code = proc.returncode
    except subprocess.TimeoutExpired:
        log(f"{info['manifest'].get('name')}: {name} took longer than {timeout // 60} minutes and was stopped.")
        return False
    except OSError as problem:
        log(f"{info['manifest'].get('name')}: {name} could not start ({problem}).")
        return False
    if code != 0:
        log(f"{info['manifest'].get('name')}: {name} ended with code {code}.")
        return False
    log(f"{info['manifest'].get('name')}: {name} done.")
    return True


REAPPLY_FLAG = "reapply.request"


def reapply_requested(info):
    """(2026-12-14, 35Mill_: Guardian picks Altonis's next world stage, then asks for a reapply) a mod's own tool can
    ask the launcher to reapply the mod by creating an empty file named reapply.request in the mod's home folder.
    The mod then shows "needs reapplying", is reapplied at the next PLAY (or with Reapply), and the file is removed."""
    return bool(info and os.path.exists(os.path.join(info["home"], REAPPLY_FLAG)))


def clear_reapply_request(info):
    try:
        os.remove(os.path.join(info["home"], REAPPLY_FLAG))
    except OSError:
        pass


def open_tool(info, kit=None, server_dir=None, version=None):
    """Opens the mod's own app (or its folder when it has none). Returns a sentence when that was not possible.
    (2026-12-14) "tool_args" in mod.json: words after the program, with {server}, {kit}, {home}, {version} filled in."""
    tool = info["manifest"].get("tool")
    target = os.path.join(info["home"], tool) if tool and not os.path.isabs(tool) else (tool or info["home"])
    if not os.path.exists(target):
        return f"Not found: {target}"
    args = info["manifest"].get("tool_args")
    try:
        if tool and isinstance(args, list) and args:
            values = {"server": server_dir or "", "kit": kit or "", "home": info["home"], "version": version or ""}
            subprocess.Popen([target] + [_fill(str(a), values) for a in args],
                             cwd=info["home"] if os.path.isdir(info["home"]) else None)
        elif sys.platform.startswith("win"):
            os.startfile(target)            # noqa: (Windows only)
        else:
            subprocess.Popen(["xdg-open", target])
    except OSError as problem:
        return str(problem)
    return None


# ---------------------------------------------------------------- the update and PLAY hooks
def before_update(kit, server_dir, new_version):
    """The mods that are on and do not list new_version: [(id, name)]. Empty: nothing to ask."""
    found, reg = find_mods(kit), load_registry(kit)
    out = []
    for mod_id, info in found.items():
        if info["problems"] or not reg["mods"].get(mod_id, {}).get("enabled"):
            continue
        if not supports(info["manifest"], new_version):
            out.append((mod_id, info["manifest"].get("name", mod_id)))
    return out


def hold_updates(kit):
    return bool(load_registry(kit).get("hold_updates"))


def needs_reapply(kit, server_dir):
    """The mods that are on, support this version and were last applied for another one: [(id, info)]."""
    found, reg = find_mods(kit), load_registry(kit)
    version = forever_version(kit, server_dir)
    return [(mod_id, info) for mod_id, info in found.items()
            if status(kit, server_dir, mod_id, info, reg, version) == "reapply"]


def reapply(kit, server_dir, mods, log=print, run=None, cfg=None, run_job=None):
    """Reapplies each mod in [(id, info)] and records the version it was applied for. Returns the ids that failed.
    A mod with an install script runs its reapply step (needs cfg); one with a "reapply" command runs that."""
    version = forever_version(kit, server_dir)
    failed = []
    for mod_id, info in mods:
        if is_script_mod(info):
            installed = load_registry(kit)["mods"].get(mod_id, {}).get("installed_version")
            action = "reapply" if installed else "install"      # (set aside before an update: it goes back in)
            ok = cfg is not None and run_script(kit, cfg, mod_id, info, action, log=log, run=run_job).get("ok")
            if ok and not installed:
                _update_entry(kit, mod_id, installed_version=info["manifest"].get("version") or "?")
        else:
            ok = run_command(info, "reapply", kit, server_dir, log=log, version=version, run=run)
        if ok:
            mark_applied(kit, mod_id, version)
            clear_reapply_request(info)
        else:
            failed.append(mod_id)
    return failed


def write_state(server_dir, names):
    """modules/custom/lua/mods_state.lua: which mods are on this session (hardcore.lua reads it at log in)."""
    path = os.path.join(server_dir, STATE_LUA)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = ", ".join(names).replace("\\", "/").replace("'", "")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("-- written by the launcher at every PLAY (launcher_mods.py): the mods on this session\n")
        handle.write(f"return {{ active = {'true' if names else 'false'}, names = '{text}' }}\n")


def at_play(kit, server_dir, log=print):
    """Before the servers start: the mods' modules in modules/init.txt (on when the mod is in force, off otherwise) and
    mods_state.lua. Returns the names of the mods in force."""
    import launcher_core as core
    found, reg = find_mods(kit), load_registry(kit)
    version = forever_version(kit, server_dir)
    live = []
    for mod_id, info in found.items():
        state = status(kit, server_dir, mod_id, info, reg, version)
        in_force = state in ("ok", "reapply")
        if in_force:
            live.append(info["manifest"].get("name", mod_id))
        if info["problems"]:
            continue
        for entry in info["manifest"].get("modules", []) or []:
            try:
                note = core.ensure_listed_module(server_dir, entry, f"# mod: {info['manifest'].get('name', mod_id)} (launcher_mods.py)", in_force)
            except Exception as problem:
                note = f"{entry}: could not be switched ({problem})"
            if note:
                log(f"Mods: {note}")
    try:
        write_state(server_dir, live)
    except OSError as problem:
        log(f"Mods: mods_state.lua could not be written ({problem}).")
    if live:
        log("Mods on: " + ", ".join(live) + ". Hardcore and Randomized characters played now lose their shield (they keep their rules).")
    return live


# ---------------------------------------------------------------- what launcher_core.py reads
def extra_presets(kit):
    """{profile name: rates} from the mods that are on (a mod's profile never replaces one of ours)."""
    out = {}
    try:
        reg = load_registry(kit)
        for mod_id, info in find_mods(kit).items():
            if info["problems"] or not reg["mods"].get(mod_id, {}).get("enabled"):
                continue
            for name, rates in (info["manifest"].get("presets") or {}).items():
                out[f"{name} ({info['manifest'].get('name', mod_id)})" if name in out else name] = dict(rates)
    except Exception:
        pass
    return out


def extra_shown_rates(kit):
    out = set()
    try:
        reg = load_registry(kit)
        for mod_id, info in find_mods(kit).items():
            if not info["problems"] and reg["mods"].get(mod_id, {}).get("enabled"):
                out.update(info["manifest"].get("show_rates") or [])
    except Exception:
        pass
    return out


# ---------------------------------------------------------------- adding a mod
def add_mod(kit, path, log=print):
    """A mod.json (registered where it is) or a .zip with one inside (unpacked into mods/<id>/). Returns the id."""
    if path.lower().endswith(".zip"):
        with zipfile.ZipFile(path) as archive:
            names = [n for n in archive.namelist() if n.replace("\\", "/").split("/")[-1].lower() == MANIFEST_NAME]
            if not names:
                raise ValueError(f"There is no {MANIFEST_NAME} in that zip.")
            names.sort(key=lambda n: n.count("/"))
            inner = names[0].replace("\\", "/")
            prefix = inner[: -len(MANIFEST_NAME)]
            data = json.loads(archive.read(names[0]).decode("utf-8-sig"))
            problems = check_manifest(data)
            if problems:
                raise ValueError("That mod.json has problems: " + "; ".join(problems))
            target = os.path.join(mods_dir(kit), data["id"])
            os.makedirs(target, exist_ok=True)
            for member in archive.infolist():
                name = member.filename.replace("\\", "/")
                if not name.startswith(prefix) or name.endswith("/"):
                    continue
                rel = name[len(prefix):]
                dest = os.path.normpath(os.path.join(target, rel))
                if not dest.startswith(os.path.normpath(target) + os.sep):
                    continue                    # a zip entry that would land outside the mod's folder
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with archive.open(member) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
        log(f"Mods: {data['name']} unpacked into mods/{data['id']}.")
        return data["id"]
    data = _read_json(path, None)
    if data is None:
        raise ValueError("That file is not a readable mod.json.")
    problems = check_manifest(data)
    if problems:
        raise ValueError("That mod.json has problems: " + "; ".join(problems))
    inside = os.path.normpath(os.path.dirname(path)).startswith(os.path.normpath(mods_dir(kit)) + os.sep)
    if not inside:
        reg = load_registry(kit)
        full = os.path.abspath(path)
        if full not in reg["extra"]:
            reg["extra"].append(full)
            save_registry(kit, reg)
    log(f"Mods: {data['name']} registered.")
    return data["id"]


def remove_mod(kit, mod_id):
    """Takes a mod off the list (switched off first). Its files stay where they are."""
    found = find_mods(kit)
    reg = load_registry(kit)
    info = found.get(mod_id)
    reg["mods"].pop(mod_id, None)
    if info is not None and os.path.abspath(info["path"]) in reg["extra"]:
        reg["extra"].remove(os.path.abspath(info["path"]))
    save_registry(kit, reg)
    return info


def write_readme(kit):
    folder = mods_dir(kit)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "README.txt")
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8", newline="\r\n") as handle:
            handle.write("XI: Forever Offline mods\n========================\n\nEach mod has its own folder here with a mod.json in it, "
                         "or registers a mod.json from its own folder (Add a mod... on the MODS page).\nThe launcher's own list is "
                         "mods.json: don't edit it by hand.\n\n" + MOD_JSON_HELP + "\n")


# ---------------------------------------------------------------- install scripts (mod_runner.py)
# (2026-12-14, 35Mill_: "build it like that!") a mod can install and update itself through the launcher alone: its
# GitHub releases are checked, downloaded (checked against the release's SHA256SUMS.txt, required) and installed by its
# own install script, run by the launcher's Python (mod_runner.py). Files the script places are backed up and put back
# when the mod is removed; the database is saved before a mod that says "database": true runs.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def is_script_mod(info):
    return bool(info and not info["problems"] and info["manifest"].get("install"))


def backups_dir(kit, mod_id):
    return os.path.join(mods_dir(kit), ".backups", mod_id)


def runner_path(kit):
    return os.path.join(kit, "mod_runner.py")


def _entry(reg, mod_id):
    return reg["mods"].setdefault(mod_id, {})


def _update_entry(kit, mod_id, **values):
    reg = load_registry(kit)
    entry = _entry(reg, mod_id)
    for key, value in values.items():
        if value is None:
            entry.pop(key, None)
        else:
            entry[key] = value
    save_registry(kit, reg)
    return entry


def save_database(kit, cfg, mod_id, action, log=print):
    """A full backup of the world before a mod's script changes it. Raises when it can't be made (nothing is changed)."""
    import launcher_trove
    if cfg.get("mariadb_dir"):
        import launcher_setup
        launcher_setup.start_portable(cfg)
    folder = os.path.join(kit, "backups")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"db-before-mod-{mod_id}-{action}-{time.strftime('%Y%m%d-%H%M%S')}.sql")
    log("Saving your database first...")
    launcher_trove.dump_database(cfg, path, reason=f"before-mod-{mod_id}-{action}", kit=kit, log=log)
    reg = load_registry(kit)
    entry = _entry(reg, mod_id)
    entry.setdefault("db_before_first", path)       # the world before this mod was ever installed (Restore offers it)
    entry["db_last"] = path
    save_registry(kit, reg)
    return path


def restore_database(kit, cfg, dump, log=print):
    import launcher_trove
    log(f"Putting the database back to {os.path.basename(dump)}...")
    launcher_trove.restore_dump(cfg, dump, kit=kit, confirm=lambda info: True, log=log)


def run_script(kit, cfg, mod_id, info, action, log=print, old_version=None, run=None, timeout=1800, save_db=None):
    """Runs the mod's install script (install, update, reapply, remove or detect) through mod_runner.py and waits.
    Returns the runner's result: {"ok", "error", "sql_ran", "detected"}. On a failure the runner has already put the
    files back; here the database goes back too when the script ran SQL. run(job_path) -> exit code: tests."""
    server = cfg.get("server_dir") or ""
    man = info["manifest"]
    dump = None
    if man.get("database") and action in ("install", "update", "reapply", "remove"):
        dump = (save_db or save_database)(kit, cfg, mod_id, action, log)
    folder = backups_dir(kit, mod_id)
    os.makedirs(folder, exist_ok=True)
    job = {"action": action, "mod_id": mod_id, "mod_dir": info["home"], "script": man["install"],
           "mod_version": man.get("version"), "old_version": old_version,
           "forever_version": forever_version(kit, server), "server_dir": server, "kit_dir": kit,
           "ashita_dir": cfg.get("ashita_dir") or "", "game_dir": cfg.get("ffxi_client_dir") or "",
           "database": bool(man.get("database")), "backups": folder}
    job_path = os.path.join(folder, "job.json")
    _write_json(job_path, job)
    result_path = job_path + ".result.json"
    if os.path.exists(result_path):
        os.remove(result_path)
    log(f"{man.get('name', mod_id)}: {action}...")
    timed_out = False
    if run is not None:
        run(job_path)
    else:
        import launcher_core as core
        cmd = core.py_cmd(runner_path(kit), job_path, unbuffered=True)
        try:
            proc = subprocess.run(cmd, cwd=kit, capture_output=True, text=True, errors="replace", timeout=timeout,
                                  creationflags=NO_WINDOW)
            for line in ((proc.stdout or "") + (proc.stderr or "")).splitlines()[-25:]:
                if line.strip():
                    log("  " + line.rstrip())
        except subprocess.TimeoutExpired:
            timed_out = True
            log(f"{man.get('name', mod_id)}: {action} took longer than {timeout // 60} minutes and was stopped.")
        except OSError as problem:
            return {"ok": False, "error": f"the install script could not start ({problem})", "sql_ran": False}
    result = _read_json(result_path, None) or {"ok": False, "error": "the install script did not finish", "sql_ran": timed_out}
    if timed_out and action not in ("detect", "undo"):
        undo = dict(job, action="undo")
        _write_json(job_path, undo)
        try:
            if run is not None:
                run(job_path)
            else:
                import launcher_core as core
                subprocess.run(core.py_cmd(runner_path(kit), job_path), cwd=kit, timeout=600, capture_output=True,
                               creationflags=NO_WINDOW)
            log("The files it had changed were put back.")
        except Exception as problem:
            log(f"Could not put its files back ({problem}).")
    if not result.get("ok") and dump and (result.get("sql_ran") or timed_out):
        try:
            restore_database(kit, cfg, dump, log)
        except Exception as problem:
            log(f"Could not put the database back ({problem}). Your backup from just before is {dump}.")
    if not result.get("ok"):
        log(f"{man.get('name', mod_id)}: {action} failed: {result.get('error')}")
    return result


def turn_on(kit, cfg, mod_id, log=print, run=None, save_db=None):
    """On. A mod with an install script that isn't installed in this world yet is installed first."""
    info = find_mods(kit).get(mod_id)
    entry = load_registry(kit)["mods"].get(mod_id, {})
    if is_script_mod(info) and not entry.get("installed_version"):
        version = forever_version(kit, cfg.get("server_dir"))
        if not supports(info["manifest"], version):
            raise RuntimeError(f"{info['manifest']['name']} doesn't support Forever {version}.")
        result = run_script(kit, cfg, mod_id, info, "install", log=log, run=run, save_db=save_db)
        if not result.get("ok"):
            raise RuntimeError(result.get("error") or "the install failed")
        _update_entry(kit, mod_id, installed_version=info["manifest"].get("version") or "?", applied_for=version or "")
    set_enabled(kit, mod_id, True, cfg.get("server_dir"))


def turn_off(kit, cfg, mod_id, log=print, run=None, keep_enabled=False, save_db=None):
    """Off. A mod with an install script is removed from this world (its remove step, then its files put back)."""
    info = find_mods(kit).get(mod_id)
    entry = load_registry(kit)["mods"].get(mod_id, {})
    if is_script_mod(info) and entry.get("installed_version"):
        result = run_script(kit, cfg, mod_id, info, "remove", log=log, run=run, save_db=save_db)
        if not result.get("ok"):
            raise RuntimeError(result.get("error") or "the removal failed")
        _update_entry(kit, mod_id, installed_version=None)
    if not keep_enabled:
        set_enabled(kit, mod_id, False, cfg.get("server_dir"))


def set_aside(kit, cfg, mod_ids, log=print, run=None, save_db=None):
    """Before a Forever update a mod doesn't support yet: a mod with an install script is removed (it goes back in when
    a version of it supports the new Forever: at PLAY), and stays on, so it shows as waiting."""
    found = find_mods(kit)
    for mod_id in mod_ids:
        if is_script_mod(found.get(mod_id)):
            turn_off(kit, cfg, mod_id, log=log, run=run, keep_enabled=True, save_db=save_db)


def adopt(kit, cfg, log=print, run=None):
    """A mod with an install script the launcher hasn't seen before: its detect step says whether it is already in
    this world (put there by an earlier installer, like Guardian). Then it shows as On with that version, as it is."""
    found, reg = find_mods(kit), load_registry(kit)
    for mod_id, info in found.items():
        if not is_script_mod(info) or mod_id in reg["mods"]:
            continue
        result = run_script(kit, cfg, mod_id, info, "detect", log=lambda line: None, run=run)
        if result.get("ok") and result.get("detected"):
            _update_entry(kit, mod_id, enabled=True, installed_version=result["detected"],
                          applied_for=forever_version(kit, cfg.get("server_dir")) or "")
            log(f"Mods: {info['manifest']['name']} {result['detected']} is already in this world: shown as On.")
        else:
            _update_entry(kit, mod_id, enabled=False)


# ---------------------------------------------------------------- updates from GitHub
SUMS = "SHA256SUMS.txt"


def _asset_re(pattern):
    import fnmatch
    return re.compile(fnmatch.translate(pattern or "*.zip"), re.I)


def _assets(release):
    return {a.get("name"): a.get("browser_download_url") for a in release.get("assets", []) or []}


def release_manifest(release, fetch):
    """The mod.json attached to a release (a separate download beside the zip), or None."""
    url = _assets(release).get(MANIFEST_NAME)
    if not url:
        return None
    try:
        raw = fetch(url)
        data = json.loads(raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw)
    except (ValueError, OSError, RuntimeError):
        return None
    return data if isinstance(data, dict) and not check_manifest(data) else None


def find_release(repo, pattern, version, fetch, test_builds=False):
    """The newest release of a mod's repo that supports this Forever version: (release, its mod.json), or (None, None).
    A release needs three downloads: the zip, mod.json and SHA256SUMS.txt."""
    import launcher_thirdparty as tp
    releases = json.loads(fetch(tp.API + repo + "/releases?per_page=30"))
    usable = [r for r in releases if not r.get("draft") and (test_builds or not r.get("prerelease"))]
    usable.sort(key=lambda r: version_key(r.get("tag_name")), reverse=True)
    wanted = _asset_re(pattern)
    for release in usable:
        names = _assets(release)
        if SUMS not in names or not any(wanted.match(n or "") for n in names):
            continue
        manifest = release_manifest(release, fetch)
        if manifest is not None and supports(manifest, version):
            return release, manifest
    return None, None


def check_updates(kit, server_dir, fetch, version=None, log=print):
    """For each mod with "update": {"github": ...}: the newest release that supports this Forever version (or
    `version`), when it is newer than the one installed or the mod is waiting. {id: (release, manifest)}."""
    found, reg = find_mods(kit), load_registry(kit)
    version = version or forever_version(kit, server_dir)
    out = {}
    for mod_id, info in found.items():
        source = (info["manifest"].get("update") or {}) if not info["problems"] else {}
        if not source.get("github"):
            continue
        try:
            release, manifest = find_release(source["github"], source.get("asset"), version, fetch)
        except Exception as problem:
            log(f"Mods: could not check {info['manifest'].get('name', mod_id)} for updates ({problem}).")
            continue
        if release is None:
            continue
        entry = reg["mods"].get(mod_id, {})
        have = entry.get("installed_version") or info["manifest"].get("version")
        if version_key(manifest.get("version")) > version_key(have) or not supports(info["manifest"], version):
            out[mod_id] = (release, manifest)
    reg = load_registry(kit)
    for mod_id in found:
        entry = reg["mods"].get(mod_id)
        if entry is not None:
            entry.pop("available", None)
    for mod_id, (release, manifest) in out.items():
        _entry(reg, mod_id)["available"] = {"tag": release.get("tag_name"), "version": manifest.get("version"),
                                            "supports": manifest.get("supports")}
    save_registry(kit, reg)
    return out


def download_release(kit, release, pattern, fetch, log=print):
    """The release's zip, checked against its SHA256SUMS.txt (required). Returns the file's path."""
    import hashlib
    import launcher_thirdparty as tp
    assets = _assets(release)
    wanted_re = _asset_re(pattern)
    names = [n for n in assets if n and wanted_re.match(n)]
    if not names:
        raise RuntimeError(f"The release {release.get('tag_name')} has no download matching {pattern or '*.zip'}.")
    name = names[0]
    if SUMS not in assets:
        raise RuntimeError(f"The release {release.get('tag_name')} has no {SUMS}: mods are only installed with checksums.")
    sums = fetch(assets[SUMS])
    sums = sums.decode("utf-8", "replace") if isinstance(sums, bytes) else sums
    wanted = next((line.split()[0].lower() for line in sums.splitlines()
                   if line.strip() and line.split()[-1].lstrip("*") == name), None)
    if not wanted:
        raise RuntimeError(f"{SUMS} doesn't list {name}: not installed.")
    folder = os.path.join(kit, "downloads", "mods")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    log(f"Downloading {name}...")
    if fetch is tp._get:
        tp.stream_to_file(assets[name], path, wanted, timeout=3600,
                          mismatch=f"{name} does not match its published checksum: nothing was changed.")
    else:
        data = fetch(assets[name])
        if hashlib.sha256(data).hexdigest() != wanted:
            raise RuntimeError(f"{name} does not match its published checksum: nothing was changed.")
        with open(path, "wb") as handle:
            handle.write(data)
    return path


def _unpack_mod(zip_path, dest):
    """Unpacks the folder of a zip that holds mod.json (the shallowest one) into dest. Returns its mod.json."""
    with zipfile.ZipFile(zip_path) as archive:
        names = [n for n in archive.namelist() if n.replace("\\", "/").split("/")[-1].lower() == MANIFEST_NAME]
        if not names:
            raise ValueError(f"There is no {MANIFEST_NAME} in that zip.")
        names.sort(key=lambda n: n.count("/"))
        prefix = names[0].replace("\\", "/")[: -len(MANIFEST_NAME)]
        data = json.loads(archive.read(names[0]).decode("utf-8-sig"))
        problems = check_manifest(data)
        if problems:
            raise ValueError("That mod.json has problems: " + "; ".join(problems))
        os.makedirs(dest, exist_ok=True)
        root = os.path.normpath(dest)
        for member in archive.infolist():
            name = member.filename.replace("\\", "/")
            if not name.startswith(prefix) or name.endswith("/"):
                continue
            out = os.path.normpath(os.path.join(dest, name[len(prefix):]))
            if not out.startswith(root + os.sep):
                continue                    # a zip entry that would land outside the mod's folder
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with archive.open(member) as src, open(out, "wb") as target:
                shutil.copyfileobj(src, target)
    return data


def install_release(kit, cfg, release, manifest, fetch, log=print, run=None, save_db=None):
    """Downloads a mod release and installs it (a first install or an update), its install script included. When the
    script fails, the mod's previous folder comes back and its files are put back. Returns the mod's id."""
    mod_id = manifest["id"]
    pattern = (manifest.get("update") or {}).get("asset")
    zip_path = download_release(kit, release, pattern, fetch, log=log)
    base = mods_dir(kit)
    staging = os.path.join(base, ".staging", mod_id)
    shutil.rmtree(staging, ignore_errors=True)
    data = _unpack_mod(zip_path, staging)
    if data.get("id") != mod_id:
        shutil.rmtree(staging, ignore_errors=True)
        raise RuntimeError(f"The zip's mod.json is for \"{data.get('id')}\", not \"{mod_id}\".")
    target = os.path.join(base, mod_id)
    old = os.path.join(base, ".old", mod_id)
    shutil.rmtree(old, ignore_errors=True)
    if os.path.isdir(target):
        os.makedirs(os.path.dirname(old), exist_ok=True)
        shutil.move(target, old)
    shutil.move(staging, target)
    entry = load_registry(kit)["mods"].get(mod_id, {})
    version = forever_version(kit, cfg.get("server_dir"))
    info = {"manifest": data, "path": os.path.join(target, MANIFEST_NAME), "home": target, "problems": []}
    if is_script_mod(info):
        had = entry.get("installed_version")
        result = run_script(kit, cfg, mod_id, info, "update" if had else "install", log=log, old_version=had, run=run,
                            save_db=save_db)
        if not result.get("ok"):
            shutil.rmtree(target, ignore_errors=True)
            if os.path.isdir(old):
                shutil.move(old, target)
            raise RuntimeError(f"{data['name']} {data.get('version', '')} was not installed: {result.get('error')}")
        _update_entry(kit, mod_id, enabled=True, installed_version=data.get("version") or "?", applied_for=version or "",
                      available=None, source=(data.get("update") or {}).get("github"))
    else:
        _update_entry(kit, mod_id, enabled=True, installed_version=data.get("version") or "?", available=None,
                      applied_for=None if (data.get("commands") or {}).get("reapply") else (version or ""))
    shutil.rmtree(old, ignore_errors=True)
    log(f"Mods: {data['name']} {data.get('version', '')} installed.")
    return mod_id


def add_from_github(kit, cfg, repo, fetch, log=print, run=None, save_db=None):
    """A mod straight from its GitHub repo (owner/name): its newest release for this Forever version, installed."""
    repo = repo.strip().strip("/")
    repo = re.sub(r"^https?://github\.com/", "", repo, flags=re.I)
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+", repo):
        raise ValueError("Give the mod's GitHub repo as owner/name.")
    version = forever_version(kit, cfg.get("server_dir"))
    release, manifest = find_release(repo, "*.zip", version, fetch)
    if release is None:
        raise RuntimeError(f"{repo} has no release for Forever {version or 'this version'} (with mod.json and {SUMS}).")
    manifest = dict(manifest)
    manifest.setdefault("update", {"github": repo})
    return install_release(kit, cfg, release, manifest, fetch, log=log, run=run, save_db=save_db)


def at_play_updates(kit, cfg, fetch, log=print):
    """At PLAY: a mod that is on but waiting (it didn't support this Forever version) gets a version that does, when
    its repo has one. Other updates are the player's choice (the Mods page)."""
    found, reg = find_mods(kit), load_registry(kit)
    version = forever_version(kit, cfg.get("server_dir"))
    waiting = [m for m, i in found.items() if status(kit, cfg.get("server_dir"), m, i, reg, version) == "waiting"
               and (i["manifest"].get("update") or {}).get("github")]
    if not waiting:
        return
    for mod_id, (release, manifest) in check_updates(kit, cfg.get("server_dir"), fetch, log=log).items():
        if mod_id in waiting:
            try:
                install_release(kit, cfg, release, manifest, fetch, log=log)
            except Exception as problem:
                log(f"Mods: {manifest.get('name', mod_id)} could not be updated ({problem}).")


# ---------------------------------------------------------------- the MODS page
def build_tab(parent, kit, app, colours, fonts):
    """The MODS page (a tk.Frame). colours: bg, panel, panel2, fg, dim, accent, good, warn, bad. fonts: (ui, mono)."""
    import tkinter as tk
    from tkinter import filedialog, messagebox

    ui = fonts[0]
    bg, panel, fg, dim, accent = colours["bg"], colours["panel"], colours["fg"], colours["dim"], colours["accent"]
    lights = {"ok": colours.get("good", "#4caf50"), "reapply": colours.get("warn", "#e0a030"),
              "waiting": colours.get("bad", "#d05050"), "broken": colours.get("bad", "#d05050"), "off": dim}
    write_readme(kit)
    page = tk.Frame(parent, bg=bg)

    def server_dir():
        return (getattr(app, "cfg", {}) or {}).get("server_dir") or ""

    tk.Label(page, text="Mods made by other players. They register here, and the launcher keeps them working across "
                        "updates: it warns before an update a mod doesn't support yet and reapplies a mod after one.",
             bg=bg, fg=dim, font=(ui, 9), wraplength=820, justify="left").pack(anchor="w", padx=10, pady=(10, 2))
    tk.Label(page, text="Hardcore and Randomized characters can play with mods on, but they lose their shield for good.",
             bg=bg, fg=dim, font=(ui, 9), wraplength=820, justify="left").pack(anchor="w", padx=10, pady=(0, 6))

    hold = tk.BooleanVar(value=hold_updates(kit))
    tk.Checkbutton(page, text="Hold updates until my mods support them", variable=hold, command=lambda: set_hold(kit, hold.get()),
                   bg=bg, fg=fg, selectcolor=panel, activebackground=bg, activeforeground=fg, font=(ui, 10)).pack(anchor="w", padx=10)

    rows = tk.Frame(page, bg=bg)
    rows.pack(fill="both", expand=True, padx=6, pady=6)
    log_box = tk.Text(page, height=5, bg=colours.get("panel2", panel), fg=fg, relief="flat", font=(fonts[1], 9), state="disabled")

    def say(text):
        log_box.configure(state="normal")
        log_box.insert("end", text + "\n")
        log_box.see("end")
        log_box.configure(state="disabled")

    def running():
        return bool(getattr(app, "running", False))

    def cfg():
        return getattr(app, "cfg", {}) or {}

    busy = {"on": False}

    def say_safe(text):
        page.after(0, lambda: say(text))

    def background(job, done_text=None):
        """Long steps (an install script, a download) off the window's thread; the page refreshes after."""
        if busy["on"]:
            messagebox.showinfo("Mods", "Another mod step is still running.", parent=page)
            return
        busy["on"] = True

        def work():
            try:
                job()
                if done_text:
                    say_safe(done_text)
            except Exception as problem:
                say_safe(f"Stopped: {problem}")
                page.after(0, lambda p=str(problem): messagebox.showerror("Mods", p, parent=page))
            finally:
                busy["on"] = False
                page.after(0, refresh)
        import threading
        threading.Thread(target=work, daemon=True).start()

    def fetch():
        import launcher_thirdparty as tp
        return tp._get

    def act(mod_id, what):
        info = find_mods(kit).get(mod_id)
        if info is None:
            return refresh()
        script = is_script_mod(info)
        if (what in ("reapply", "restore", "update") or (script and what in ("on", "off"))) and running():
            messagebox.showwarning("Close the game first", "Close the game (it stops the servers) first.", parent=page)
            return
        name = info["manifest"].get("name", mod_id)
        if what == "open":
            problem = open_tool(info, kit, server_dir(), forever_version(kit, server_dir()))
            if problem:
                messagebox.showerror("Open", problem, parent=page)
        elif what == "on":
            if script:
                return background(lambda: turn_on(kit, cfg(), mod_id, log=say_safe), f"{name} is on.")
            set_enabled(kit, mod_id, True, server_dir())
        elif what == "off":
            if script:
                if not messagebox.askyesno("Turn off", f"Turn {name} off? It is removed from your world: its own remove "
                                           "step runs, then the files it changed are put back.", parent=page):
                    return
                return background(lambda: turn_off(kit, cfg(), mod_id, log=say_safe), f"{name} is off.")
            set_enabled(kit, mod_id, False, server_dir())
        elif what == "reapply":
            return background(lambda: reapply(kit, server_dir(), [(mod_id, info)], log=say_safe, cfg=cfg()) and None)
        elif what == "update":
            def job():
                found = check_updates(kit, server_dir(), fetch(), log=say_safe).get(mod_id)
                if not found:
                    raise RuntimeError(f"No newer version of {name} for this Forever version.")
                install_release(kit, cfg(), found[0], found[1], fetch(), log=say_safe)
            return background(job)
        elif what == "restore":
            if script:
                entry = load_registry(kit)["mods"].get(mod_id, {})
                first = entry.get("db_before_first")
                if not messagebox.askyesno("Restore", f"Remove {name} from your world and put back every file it changed?", parent=page):
                    return
                world = bool(first and os.path.exists(first) and messagebox.askyesno(
                    "Restore your world too?", f"Also put your world (the database) back to how it was before {name} was "
                    f"first installed ({os.path.basename(first)})?\n\nEverything since then is lost: levels, items, "
                    "squad mates. Only say yes if the mod broke your world.", icon="warning", parent=page))

                def job():
                    turn_off(kit, cfg(), mod_id, log=say_safe)
                    if world:
                        restore_database(kit, cfg(), first, log=say_safe)
                return background(job, f"{name} was removed.")
            if messagebox.askyesno("Restore", f"Run {name}'s restore (it puts back what it changed)?", parent=page):
                if run_command(info, "restore", kit, server_dir(), log=say):
                    set_enabled(kit, mod_id, False, server_dir())
        elif what == "remove":
            if messagebox.askyesno("Remove from the list", "Take this mod off the list? Its files stay where they are; use its "
                                   "Restore (or its own app) first to undo what it changed.", parent=page):
                remove_mod(kit, mod_id)
        refresh()

    def link(url):
        import webbrowser
        webbrowser.open(url)

    def refresh():
        for kid in rows.winfo_children():
            kid.destroy()
        found, reg = find_mods(kit), load_registry(kit)
        version = forever_version(kit, server_dir())
        if not found:
            tk.Label(rows, text="No mods yet. A mod adds itself here when you install it, or press Add a mod... and pick its "
                                "mod.json or .zip.", bg=bg, fg=dim, font=(ui, 10), wraplength=800, justify="left").pack(anchor="w", padx=4)
        for mod_id, info in found.items():
            man = info["manifest"]
            state = status(kit, server_dir(), mod_id, info, reg, version)
            box = tk.Frame(rows, bg=panel, highlightthickness=1, highlightbackground=colours.get("border", dim))
            box.pack(fill="x", pady=3)
            head = tk.Frame(box, bg=panel)
            head.pack(fill="x", padx=8, pady=(6, 0))
            tk.Label(head, text="\u25cf", fg=lights.get(state, dim), bg=panel, font=(ui, 12)).pack(side="left")
            shown = reg["mods"].get(mod_id, {}).get("installed_version") or man.get("version")
            title = man.get("name", mod_id) + (f"  {shown}" if shown and shown != "?" else "") + (f"  by {man['author']}" if man.get("author") else "")
            tk.Label(head, text=title, fg=fg, bg=panel, font=(ui, 11, "bold")).pack(side="left", padx=(4, 0))
            words = STATUS_TEXT.get(state, state).format(version=version or "?")
            if state != "broken":
                words += f"   (works on: {', '.join(man.get('supports', [])) or '?'})"
            tk.Label(box, text=words, fg=lights.get(state, dim) if state != "off" else dim, bg=panel, font=(ui, 9),
                     wraplength=800, justify="left").pack(anchor="w", padx=8)
            if info["problems"]:
                tk.Label(box, text="; ".join(info["problems"]), fg=dim, bg=panel, font=(ui, 9), wraplength=800,
                         justify="left").pack(anchor="w", padx=8)
            elif man.get("description"):
                tk.Label(box, text=man["description"], fg=dim, bg=panel, font=(ui, 9), wraplength=800,
                         justify="left").pack(anchor="w", padx=8)
            bar = tk.Frame(box, bg=panel)
            bar.pack(anchor="w", padx=8, pady=6)

            def button(text, cmd, strong=False):
                tk.Button(bar, text=text, command=cmd, relief="flat", padx=10, bg=accent if strong else colours.get("panel2", panel),
                          fg="white" if strong else fg).pack(side="left", padx=(0, 6))
            if not info["problems"]:
                enabled = bool(reg["mods"].get(mod_id, {}).get("enabled"))
                button("Turn off" if enabled else "Turn on", lambda m=mod_id, e=enabled: act(m, "off" if e else "on"), strong=not enabled)
                if man.get("tool") or man.get("home"):
                    button("Open " + (os.path.splitext(os.path.basename(man["tool"]))[0] if man.get("tool") else "folder"),
                           lambda m=mod_id: act(m, "open"))
                avail = reg["mods"].get(mod_id, {}).get("available")
                if avail:
                    button(f"Update to {avail.get('version') or avail.get('tag')}", lambda m=mod_id: act(m, "update"), strong=True)
                if (man.get("commands") or {}).get("reapply") or (is_script_mod(info) and enabled):
                    button("Reapply", lambda m=mod_id: act(m, "reapply"), strong=state == "reapply")
                if (man.get("commands") or {}).get("restore") or (is_script_mod(info) and enabled):
                    button("Restore", lambda m=mod_id: act(m, "restore"))
                for item in man.get("links", []) or []:
                    if isinstance(item, dict) and item.get("url"):
                        button(item.get("name", "Link"), lambda u=item["url"]: link(u))
                if man.get("update_url"):
                    button("Get a newer version", lambda u=man["update_url"]: link(u), strong=state == "waiting")
            button("Remove from list", lambda m=mod_id: act(m, "remove"))

    def add():
        path = filedialog.askopenfilename(parent=page, title="Choose the mod's mod.json, or a .zip with one in it",
                                          filetypes=[("Mod", "mod.json *.zip"), ("mod.json", "*.json"), ("Zip file", "*.zip")])
        if not path:
            return
        try:
            mod_id = add_mod(kit, path, log=say)
        except (ValueError, OSError, zipfile.BadZipFile) as problem:
            messagebox.showerror("Add a mod", str(problem), parent=page)
            return
        if messagebox.askyesno("Add a mod", "Added. Turn it on now? (Install it with its own app first, if it has one.)", parent=page):
            set_enabled(kit, mod_id, True, server_dir())
        refresh()

    def open_folder():
        folder = mods_dir(kit)
        os.makedirs(folder, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(folder)        # noqa
            else:
                subprocess.Popen(["xdg-open", folder])
        except OSError:
            pass

    def add_github():
        from tkinter import simpledialog
        if running():
            messagebox.showwarning("Close the game first", "Close the game (it stops the servers) first.", parent=page)
            return
        repo = simpledialog.askstring("Add a mod from GitHub", "The mod's GitHub repo (owner/name), as its author gives it:",
                                      parent=page)
        if repo:
            background(lambda: add_from_github(kit, cfg(), repo, fetch(), log=say_safe))

    def check_now():
        def job():
            found = check_updates(kit, server_dir(), fetch(), log=say_safe)
            say_safe("Mod updates: " + (", ".join(f"{m['name']} {m.get('version', '')}" for _r, m in found.values()) or "none"))
        background(job)

    bottom = tk.Frame(page, bg=bg)
    bottom.pack(pady=(0, 6))
    tk.Button(bottom, text="Add a mod...", command=add, relief="flat", bg=accent, fg="white", padx=12).pack(side="left", padx=4)
    tk.Button(bottom, text="Add from GitHub...", command=add_github, relief="flat", bg=accent, fg="white", padx=12).pack(side="left", padx=4)
    tk.Button(bottom, text="Check for mod updates", command=check_now, relief="flat", bg=panel, fg=fg, padx=10).pack(side="left", padx=4)
    tk.Button(bottom, text="Open mods folder", command=open_folder, relief="flat", bg=panel, fg=fg, padx=10).pack(side="left", padx=4)
    tk.Button(bottom, text="Refresh", command=lambda: refresh(), relief="flat", bg=panel, fg=fg, padx=10).pack(side="left", padx=4)
    log_box.pack(fill="x", padx=10, pady=(0, 10))
    page.refresh = refresh
    page.say = say
    refresh()

    def first_look():               # mods installed before (Guardian) are found; repos are checked for updates
        try:
            adopt(kit, cfg(), log=say_safe)
        except Exception as problem:
            say_safe(f"Could not check your mods ({problem}).")
        if any((i["manifest"].get("update") or {}).get("github") for i in find_mods(kit).values() if not i["problems"]):
            try:
                check_updates(kit, server_dir(), fetch(), log=lambda line: None)
            except Exception:
                pass
    background(first_look)
    return page
