"""(2026-12-14, Hurami: "can they play their Crystal Boy games in the app, with cross save") the launcher's half of the
Crystal Boy cross-save (the hub's half is dev/armory/crystalboy_hub.py, the app's player static/cb/).

At PLAY, after the phone's fishing reports (launcher_armory.py fish):
1. what the app sent (GET /armory/api/cb/pending):
   * a save newer than the PC's goes to <Ashita>\\config\\addons\\crystalboy\\sync\\<Char>\\incoming\\<TITLE>.sav; the
     Crystal Boy loads it the next time that cartridge starts (crystalboy-lua\\xifo.lua take_phone_save), in place of
     its own state;
   * play time is added to the character's play time (claims\\<Char>\\playtime.lua), and a game that reaches its hours
     is written to claims.lua, so the server pays its reward at the next log in (crystalboy_quests.lua).
   Then POST /armory/api/cb/done.
2. what the PC has (POST /armory/api/cb/pc): per character the Crystal Boy and the Recollections it owns (database), the
   newest battery save of each game (the one the Crystal Boy exported to sync\\<Char>\\<TITLE>.sav, or a phone save still
   waiting in incoming\\), the play time and the finished games.
Nothing here ever runs while the game does (PLAY), and nothing stops the launcher: every step is best effort.
"""
import base64
import os
import re
import time

CRYSTAL_BOY = 8100
# item -> (title, save size, hours to count as finished). Keep in step with crystalboy_hub.GAMES and the addon's
# rewards_default.lua.
GAMES = {
    8110: ("FOREVER XI DUEL", 8192, 2),
    8111: ("FLAPPY MOOGLE", 8192, 2),
    8112: ("FOREVERFOLKN GB", 32768, 10),
    8113: ("SHANTOTTO POP", 8192, 3),          # (2026-12-15) Hex Pop, Gobbiebag Part V
}
NAMES = {"FOREVER XI DUEL": "Forever XI Duel", "FLAPPY MOOGLE": "Flappy Moogle", "FOREVERFOLKN GB": "Forever Folk",
         "SHANTOTTO POP": "Hex Pop"}
BY_TITLE = {t: (item, size, hours) for item, (t, size, hours) in GAMES.items()}
PART = 400 * 1024


def clean(s):
    """The Crystal Boy's folder and file names (xifo.lua clean)."""
    s = re.sub(r"[^A-Za-z0-9\-_ .()\[\]]", "_", str(s or ""))
    return s or "default"


def cb_dir(cfg):
    ashita = cfg.get("ashita_dir") or ""
    return os.path.join(ashita, "config", "addons", "crystalboy") if ashita else ""


# ---------------------------------------------------------------- the addon's small Lua tables
_KEY_NUM = re.compile(r'(?:\[\s*"((?:[^"\\]|\\.)*)"\s*\]|([A-Za-z_]\w*))\s*=\s*(-?\d+(?:\.\d+)?)')
_KEY_TABLE = re.compile(r'(?:\[\s*"((?:[^"\\]|\\.)*)"\s*\]|([A-Za-z_]\w*))\s*=\s*\{')


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(path + ".tmp", path)


def _lua_str(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def read_playtime(path):
    text = _read(path) or ""
    out = {}
    for m in _KEY_NUM.finditer(text):
        key = m.group(1) if m.group(1) is not None else m.group(2)
        out[key.replace('\\"', '"')] = float(m.group(3))
    return out


def write_playtime(path, table):
    lines = ["-- Written by Crystal Boy.", "return {"]
    for key in sorted(table):
        value = table[key]
        value = int(value) if float(value).is_integer() else value
        lines.append(f"    [{_lua_str(key)}] = {value},")
    _write(path, "\n".join(lines) + "\n}\n")


def claimed_titles(path):
    text = _read(path) or ""
    return {(m.group(1) if m.group(1) is not None else m.group(2)) for m in _KEY_TABLE.finditer(text)}


def add_claim(path, title, name):
    """A finished game in claims.lua, as xifo.lua writes them (kept: whatever is in the file already)."""
    text = _read(path)
    entry = (f"    [{_lua_str(title)}] = {{\n        delivered = false,\n        finished = {_lua_str(time.strftime('%Y-%m-%d %H:%M'))},\n"
             f"        name = {_lua_str(name)},\n        rom = \"(XIFO app)\",\n    }},\n")
    if not text or "{" not in text:
        _write(path, "-- Written by Crystal Boy.\nreturn {\n" + entry + "}\n")
        return
    end = text.rstrip().rfind("}")
    _write(path, text[:end] + entry + text[end:])


# ---------------------------------------------------------------- 1. what the app sent
def take_in(cfg, call, data, log=print):
    """Applies the app's saves and play time. Returns how many were taken in."""
    base = cb_dir(cfg)
    if not base or not os.path.isdir(base):
        return 0
    out = call(data, "/armory/api/cb/pending")
    if not isinstance(out, dict) or out.get("error"):
        return 0
    done = []
    for s in (out.get("saves") or [])[:200]:
        char, title = str(s.get("char", "")), str(s.get("title", ""))
        g = BY_TITLE.get(title)
        if not g or not re.fullmatch(r"[A-Za-z]{3,15}", char):
            continue
        folder = os.path.join(base, "sync", clean(char))
        at, played = int(s.get("at") or 0), int(s.get("played") or 0)
        if s.get("data"):
            try:
                raw = base64.b64decode(s["data"])
            except (ValueError, TypeError):
                raw = b""
            pc = os.path.join(folder, clean(title) + ".sav")
            waiting = os.path.join(folder, "incoming", clean(title) + ".sav")
            newest = max([int(os.path.getmtime(p)) for p in (pc, waiting) if os.path.exists(p)] or [0])
            if len(raw) == g[1] and at > newest:
                os.makedirs(os.path.dirname(waiting), exist_ok=True)
                with open(waiting + ".tmp", "wb") as handle:
                    handle.write(raw)
                os.replace(waiting + ".tmp", waiting)
                os.utime(waiting, (at, at))
                log(f"Crystal Boy: {char}'s {NAMES[title]} save from the app is ready for the next time it starts.")
        if played > 0:
            claims = os.path.join(base, "claims", clean(char))
            table = read_playtime(os.path.join(claims, "playtime.lua"))
            table[title] = table.get(title, 0) + played
            write_playtime(os.path.join(claims, "playtime.lua"), table)
            if table[title] >= g[2] * 3600 and title not in claimed_titles(os.path.join(claims, "claims.lua")):
                add_claim(os.path.join(claims, "claims.lua"), title, NAMES[title])
                log(f"Crystal Boy: {char} finished {NAMES[title]} (played in the app): the reward comes at the next log in.")
        done.append({"char": char, "title": title, "at": at, "played": played})
    if done:
        call(data, "/armory/api/cb/done", {"done": done})
    return len(done)


# ---------------------------------------------------------------- 2. what the PC has
def owned(conn):
    """{charid: set(item ids)} of the Crystal Boy and the Recollections the app plays, anywhere on the character."""
    cur = conn.cursor()
    try:
        ids = [CRYSTAL_BOY] + list(GAMES)
        cur.execute("SELECT charid, itemId FROM char_inventory WHERE itemId IN (%s)" % ",".join("?" * len(ids)), ids)
        out = {}
        for charid, item in cur.fetchall():
            out.setdefault(int(charid), set()).add(int(item))
        return out
    finally:
        cur.close()
        conn.rollback()


def pc_state(cfg, chars, items):
    """{Name: {...}} for /armory/api/cb/pc. chars = [(charid, name)], items = owned(conn)."""
    base = cb_dir(cfg)
    out = {}
    for charid, name in chars:
        have = items.get(charid, set())
        carts = sorted(i for i in GAMES if i in have)
        if CRYSTAL_BOY not in have and not carts:
            continue
        folder = os.path.join(base, "sync", clean(name)) if base else ""
        saves = {}
        for item in carts:
            title, size, _hours = GAMES[item]
            best = None
            for path in (os.path.join(folder, clean(title) + ".sav"), os.path.join(folder, "incoming", clean(title) + ".sav")):
                if folder and os.path.isfile(path) and os.path.getsize(path) == size:
                    if best is None or os.path.getmtime(path) > os.path.getmtime(best):
                        best = path
            if best:
                with open(best, "rb") as handle:
                    saves[title] = {"data": base64.b64encode(handle.read()).decode(), "at": int(os.path.getmtime(best))}
        claims = os.path.join(base, "claims", clean(name)) if base else ""
        played = {t: int(v) for t, v in read_playtime(os.path.join(claims, "playtime.lua")).items() if t in BY_TITLE} if claims else {}
        finished = sorted(t for t in claimed_titles(os.path.join(claims, "claims.lua")) if t in BY_TITLE) if claims else []
        out[name] = {"boy": CRYSTAL_BOY in have, "carts": carts, "saves": saves, "played": played, "finished": finished}
    return out


def send(cfg, conn, chars, call, data, log=print):
    """POST /armory/api/cb/pc, in parts the armory takes. Returns how many characters were sent."""
    state = pc_state(cfg, chars, owned(conn))
    names = [n for _cid, n in chars]
    parts, cur, size = [], {}, 0
    for name, c in state.items():
        n = len(str(c))
        if cur and size + n > PART:
            parts.append(cur)
            cur, size = {}, 0
        cur[name], size = c, size + n
    parts.append(cur)
    for part in parts:
        got = call(data, "/armory/api/cb/pc", {"all": names, "chars": part})
        if isinstance(got, dict) and got.get("error"):
            log(f"Crystal Boy saves were not sent to your phone ({got['error']}).")
            return 0
    return len(state)


def sync(cfg, conn, chars, call, data, log=print):
    """Both steps, never raising."""
    try:
        take_in(cfg, call, data, log)
    except Exception as e:
        log(f"Crystal Boy: the app's saves were not taken in ({e}).")
    try:
        return send(cfg, conn, chars, call, data, log)
    except Exception as e:
        log(f"Crystal Boy: saves were not sent to your phone ({e}).")
        return 0
