"""Makes addons-src/Gambits/enemy_names.lua: the monster names and the names of their moves, from the server's data files.

  python make_enemy_names.py <server folder> <enemy_names.lua>

Monsters: data/zones/*/mobs.yaml (a template's display_name, else its key) - the name players see.
Moves: data/mob_skills.yaml (a move's name, else its key). Every name in the plain form the rules keep (squad_rulesets.lua
R.plainName), sorted, once. The editor only uses them for its search: a name that is not here can still be typed.
Run it again when the server's data changes. Stops when two names would be the same number in the engine."""
import glob, os, re, sys

SRV, OUT = sys.argv[1], sys.argv[2]
KEY = re.compile(r"^  (?! )('?)(.+?)\1:\s*$")


def plain(text):
    return re.sub(r"[^A-Z0-9]+", "_", text.upper().replace("'", "")).strip("_")


def number(name):  # squad_enemy_name.h HashName
    h = 7
    for c in name.encode():
        h = (h * 31 + c) % 2147483647
    return h


def entries(path, section, field):
    """the named entries of one top-level section: the value of `field` when an entry has it, else the entry's key"""
    out, key, inside = [], None, False
    for line in open(path, encoding="utf-8"):
        if line.strip() and not line.startswith((" ", "#")):
            inside, key = line.startswith(section + ":"), None
        elif inside:
            m = KEY.match(line)
            if m:
                key = m.group(2)
                out.append(key)
            else:
                m = re.match(r"^    " + field + r":\s+(.+?)\s*$", line)
                if m and key is not None:
                    out[-1] = m.group(1).strip("'\"") if m.group(1)[0] == '"' else m.group(1).strip("'").replace("''", "'")
    return out


def names(found):
    good = {plain(n) for n in found}
    return sorted(n for n in good if len(n) <= 40 and re.search("[A-Z]", n))


files = sorted(glob.glob(os.path.join(SRV, "data", "zones", "*", "mobs.yaml")))
monsters = names(n for f in files for n in entries(f, "templates", "display_name"))
moves = names(entries(os.path.join(SRV, "data", "mob_skills.yaml"), "mob_skills", "name"))
if len(files) < 100 or len(monsters) < 1000 or len(moves) < 500:
    sys.exit(f"too little found: {len(files)} zones, {len(monsters)} monsters, {len(moves)} moves")
for label, group in (("monsters", monsters), ("moves", moves)):
    seen = {}
    for n in group:
        if seen.setdefault(number(n), n) != n:
            sys.exit(f"{label}: {n} and {seen[number(n)]} have the same number")


def block(group):
    lines, row = [], ""
    for n in group:
        if len(row) + len(n) > 118:
            lines.append(row)
            row = ""
        row += n + " "
    return "\n".join(lines + [row.rstrip()])


with open(OUT, "w", encoding="ascii", newline="\n") as f:
    f.write("-- Made by dev/gambits-v2-squad/make_enemy_names.py from the server's data files: do not edit by hand.\n"
            "-- The names the rule editor searches for \"Enemy name\" and \"Enemy move\" (a name that is not here can still be typed).\n"
            f"return {{\nmonsters = [[\n{block(monsters)}\n]],\nmoves = [[\n{block(moves)}\n]],\n}}\n")
print(f"{len(files)} zones, {len(monsters)} monsters, {len(moves)} moves, {os.path.getsize(OUT)} bytes")
