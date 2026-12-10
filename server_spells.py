"""The server's spells for the launcher's own tools (2026-12-10): id, name, the level each job learns it at, and its
expansion. LandSandBoat moved the spell list from the database's spell_list table to the file data/spells.yaml (and its
migration 078 drops the table), so this reads the table while it is there and the YAML file after.

    spells(conn, server_dir=None) -> [(spellid, name, jobs, content_tag)]
        jobs:        22 bytes, one per job (byte 0 = WAR), the level it is learned at (0 = never), as spell_list.jobs
        content_tag: upper case ("ROTZ", "COP", "TOAU", ...), "" for the base game, as spell_list.content_tag

The YAML is read line by line (no YAML library is bundled): every spell is a two-space key with four-space fields, and
"jobs:" is written on one line as {whm: 1, rdm: 3}."""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
JOBS = ("war", "mnk", "whm", "blm", "rdm", "thf", "pld", "drk", "bst", "brd", "rng", "sam", "nin", "drg", "smn", "blu",
        "cor", "pup", "dnc", "sch", "geo", "run")


def _server_dir():
    try:
        with open(os.path.join(HERE, "config.json"), encoding="utf-8") as handle:
            return json.load(handle).get("server_dir") or ""
    except (OSError, ValueError):
        return ""


def from_yaml(path):
    out, cur = [], None

    def done():
        if cur and cur.get("id") is not None:
            out.append((cur["id"], cur["name"], bytes(cur["jobs"]), cur["tag"]))

    with open(path, encoding="utf-8") as handle:
        in_spells = False
        for raw in handle:
            line = raw.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if not line.startswith(" "):
                done()
                cur = None
                in_spells = line.startswith("spells:")
                continue
            if not in_spells:
                continue
            m = re.match(r"^  ([a-z0-9_]+):\s*$", line)
            if m:
                done()
                cur = {"name": m.group(1), "id": None, "jobs": [0] * len(JOBS), "tag": ""}
                continue
            if cur is None:
                continue
            m = re.match(r"^    ([a-z_]+):\s*(.*)$", line)
            if not m:
                continue
            key, value = m.group(1), re.sub(r"\s+#.*$", "", m.group(2)).strip()      # (end-of-line comments)
            if key == "id":
                cur["id"] = int(value)
            elif key == "content":
                cur["tag"] = value.upper()
            elif key == "jobs" and value.startswith("{"):
                for job, level in re.findall(r"([a-z]+)\s*:\s*(\d+)", value):
                    if job in JOBS:
                        cur["jobs"][JOBS.index(job)] = min(255, int(level))
    done()
    return out


def spells(conn, server_dir=None):
    """The database's spell_list while it exists, else <server>/data/spells.yaml. [] when neither can be read."""
    try:
        cur = conn.cursor()
        try:
            cur.execute("SELECT spellid, name, jobs, content_tag FROM spell_list")
            return [(int(i), str(n), bytes(j or b""), str(t or "")) for i, n, j, t in cur.fetchall()]
        finally:
            cur.close()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    path = os.path.join(server_dir or _server_dir(), "data", "spells.yaml")
    try:
        return from_yaml(path)
    except OSError:
        return []
