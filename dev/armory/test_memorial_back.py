"""(2026-12-10, Hasuko / Hurami: "we want them forever") fallen Silver / permadeath characters the game deleted go back on the
Silver memorial: launcher_armory.fallen_characters finds them, sync sends them as memorial cards and never takes them down."""
import os, sqlite3, sys, types
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))
import launcher_armory as LA

# 1. the query, on sqlite (the same SQL; _columns is pointed at sqlite's PRAGMA)
db = sqlite3.connect(':memory:')
db.executescript("""
CREATE TABLE chars (charid INT, accid INT, charname TEXT, original_accid INT);
CREATE TABLE char_vars (charid INT, varname TEXT, value INT);
INSERT INTO chars VALUES (1, 0, 'Satsuki', 5), (2, 0, 'Bobby', 5), (3, 5, 'Alive', 0), (4, 0, 'Perma', 5),
                         (5, 0, 'Randnope', 5), (6, 0, 'Botfell', 21000005), (7, 0, 'Plaindel', 5);
INSERT INTO char_vars VALUES (1,'[HC]Mode',3),(1,'[HC]Dead',1700000000),
                             (2,'[HC]Mode',2),(2,'[HC]Dead',1700000000),
                             (3,'[HC]Mode',3),(3,'[HC]Dead',1700000000),
                             (4,'[HC]Mode',4),(4,'[HC]Dead',1700000000),(4,'[HC]Perma',1),
                             (5,'[HC]Mode',4),(5,'[HC]Dead',1700000000),
                             (6,'[HC]Mode',3),(6,'[HC]Dead',1700000000);
""")
LA._columns = lambda cur, table: [r[1] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()]
got = LA.fallen_characters(db)
assert got == [(4, 'Perma'), (1, 'Satsuki')], got
print('query OK', got)

# 2. the sync flow, with the world and the hub stubbed
sent = []
LA.load = lambda kit=None: {"links": {"Satsuki": "x"}, "visibility": {}, "sync": True}
LA.save = lambda data, kit=None: None
class C:
    def close(self): pass
LA.connect = lambda cfg: C()
LA.home_characters = lambda conn: [(3, 'Alive')]
LA.existing_names = lambda conn: {'alive'}
LA.fallen_characters = lambda conn: [(1, 'Satsuki')]
LA.build_card = lambda conn, cid, *a, **k: {"name": {1: 'Satsuki', 3: 'Alive'}[cid]}
LA.fishing_rates = lambda *a, **k: None
LA.craft_world = lambda *a, **k: None
LA._trove_on = lambda *a, **k: False
sys.modules['launcher_market'] = types.SimpleNamespace(snapshot=lambda *a, **k: None)
def call(data, path, body):
    sent.append(body)
    if body.get("remove"):
        return {"results": {}}
    return {"results": {"Alive": "ok", "Satsuki": "kept on the memorial"}, "links": {"Alive": "/c/Alive", "Satsuki": "/c/Satsuki"},
            "yours": ["Alive"]}
LA.call = call
LA.base_url = lambda data: "https://x"
logs = []
res = LA.sync({}, log=logs.append)
assert sent[0]["memorial"] == ['Satsuki'] and {c["name"] for c in sent[0]["cards"]} == {'Alive', 'Satsuki'}, sent[0]
assert not any(b.get("remove") for b in sent), sent             # nothing taken down
assert "Satsuki: on the Silver memorial, for good" in logs, logs
# the phone's refresh never sends memorial cards
sent.clear(); LA.sync({}, log=logs.append, for_phone=True)
assert all(not b.get("memorial") for b in sent) and all(c["name"] != 'Satsuki' for b in sent for c in b.get("cards", [])), sent
print('sync OK')
