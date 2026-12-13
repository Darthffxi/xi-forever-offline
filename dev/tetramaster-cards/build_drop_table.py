"""Writes the server's modules/custom/lua/tetramaster_monster_cards.lua: monster name -> Tetra Master card id (251 and up).

    python build_drop_table.py <server folder>

A monster drops the card of its look: its model is one of the card's models (monster_cards_source.json), or its name
is one of the card's monsters. The server's monsters are read from data/zones/*/mobs.yaml (the "templates" of every zone).
Run it again after a Phoenix update that adds monsters."""
import collections, glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def server_monsters(server):
    """[(name, model or None)] of every monster template in every zone."""
    out = []
    for path in sorted(glob.glob(os.path.join(server, "data", "zones", "*", "mobs.yaml"))):
        cur = None
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                m = re.match(r"^  ([^\s#][^:]*):\s*$", line)
                if m:
                    cur = [m.group(1).strip().strip("\"'"), None]
                    out.append(cur)
                    continue
                if cur is not None and cur[1] is None:
                    m = re.match(r"^\s+model:\s*(\d+)", line)
                    if m:
                        cur[1] = int(m.group(1))
    return [(n, m) for n, m in out if n != "templates"]


def build(server):
    cards = json.load(open(os.path.join(HERE, "monster_cards_source.json"), encoding="utf-8"))["cards"]
    by_model, by_name, own = {}, {}, {}
    for c in cards:
        if len(c["members"]) == 1:          # a one-monster card: that monster drops it, whatever its model
            own[c["members"][0].replace(" ", "_")] = c["id"]
        for model in c["models"]:
            if model < 90000:               # 90000 and up are group pictures, not game models
                by_model.setdefault(model, c["id"])
        for name in c["members"]:
            by_name.setdefault(name.replace(" ", "_"), c["id"])
    votes = collections.defaultdict(collections.Counter)
    for name, model in server_monsters(server):
        plain = re.sub(r"(_\d+)+$", "", name)      # Promathia_3205 is Promathia
        card = own.get(name) or own.get(plain)
        if card is None and model is not None:
            card = by_model.get(model)
        if card is None:
            card = by_name.get(name) or by_name.get(plain)
        if card is not None:
            votes[name][card] += 1
    table = {name: v.most_common(1)[0][0] for name, v in votes.items()}
    # the monster a one-monster card is named after: it gives its card at the notorious chance, flagged or not
    bosses = sorted(n for n in table if table[n] == (own.get(n) or own.get(re.sub(r"(_\d+)+$", "", n))))
    return table, cards, bosses


def write(server):
    table, cards, bosses = build(server)
    lines = ["-----------------------------------",
             "-- Tetra Master (XI: Forever Offline): which monster drops which monster card (ids 251 and up).",
             "-- Written by the kit's dev/tetramaster-cards/build_drop_table.py from the monsters' models: do not edit by hand.",
             "-- A library: registers nothing.",
             "-----------------------------------",
             "return",
             "{",
             "    -- the bosses a card is named after: they give it at the notorious monsters' chance",
             "    bosses =",
             "    {"]
    def q(name):
        return name.replace("\\", "\\\\").replace('"', '\\"')
    for name in bosses:
        lines.append('        ["%s"] = true,' % q(name))
    lines += ["    },", "", "    -- [monster name] = card id", "    cards =", "    {"]
    for name in sorted(table):
        lines.append('        ["%s"] = %d,' % (q(name), table[name]))
    lines += ["    },", "}"]
    path = os.path.join(server, "modules", "custom", "lua", "tetramaster_monster_cards.lua")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    per_card = collections.Counter(table.values())
    without = [c["name"] for c in cards if per_card[c["id"]] == 0]
    return path, len(table), without


if __name__ == "__main__":
    server = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "..", "..", "ffxi-local", "server")
    path, count, without = write(server)
    print("%s: %d monsters" % (path, count))
    if without:
        print("cards no monster drops: " + ", ".join(without))
