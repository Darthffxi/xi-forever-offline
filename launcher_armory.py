"""Character pages on xiforever.com and the phone app (2026-11-24). No GUI here, so it can be tested on its own.

SYNC sends a *card* for each of this world's own characters to the armory on the hub (dev/armory/armory_service.py):
looks, jobs and levels, gear, crafts and fishing, quests, titles, key items, playtime, hardcore mode and the squad.
The site shows it as a 2004-style character page (xiforever.com/c/<Name>), in the Armory list and the Hall of Fame.
Each character can be public (default), link-only or hidden.

The phone app pairs with this launcher (PAIR PHONE gives a 6-character code for 10 minutes) and then sees these
characters (gil and fishing tackle too) on its ME and FISH tabs. Portable fishing on the phone sends back what was
caught; at the next PLAY, before the servers start, `fish` takes it in: fishing skill (up to the guild rank's cap),
the catches in the delivery box (sender "Phone Fishing"), gil spent on bait taken off, gil fished up added, and the
character's own bait used on the phone taken out of the bag.

Command line (the launcher runs these):
  python launcher_armory.py sync        cards of every character up to the armory (only when "sync" is on, or --now)
  python launcher_armory.py fish        take in the phone's catches (only when paired; before the servers start)
  python launcher_armory.py pair        a pairing code for the phone app
  python launcher_armory.py unpair      forget every phone paired with this launcher
  python launcher_armory.py status      what is set

armory.json (in the kit, never shared): {"key", "sync", "visibility": {name: public|link|hidden}, "url", "links",
"applied", "paired"}.
"""
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_URL = "https://xiforever.com"
JOBS = ["war", "mnk", "whm", "blm", "rdm", "thf", "pld", "drk", "bst", "brd", "rng", "sam", "nin", "drg", "smn", "blu",
        "cor", "pup", "dnc", "sch", "geo", "run"]
CRAFTS = {48: "Fishing", 49: "Woodworking", 50: "Smithing", 51: "Goldsmithing", 52: "Clothcraft", 53: "Leathercraft",
          54: "Bonecraft", 55: "Alchemy", 56: "Cooking"}
FISHING = 48
GIL = 65535
BOT_ACCOUNT_BASE = 21000000
SENDER = "Phone Fishing"
# (2026-12-03) Craftzilla, the app's crafting: its results come from this sender; CARRIED are the bags a character has
# with it everywhere (inventory, Mog Satchel, Mog Sack, Mog Case), the ones the app may take materials from
CRAFT_SENDER = "Craftzilla"
CARRIED = (0, 5, 6, 7)
# (2026-12-08, FalconX51) the bags Craftzilla takes materials from: the carried ones first, then the Mog House's (Mog Safe,
# Storage, Mog Locker, Mog Safe 2); never the wardrobes (gear)
MATERIAL_BAGS = CARRIED + (1, 2, 4, 9)
# (2026-12-09, app 2.0 Market > My bags) every bag the app lists, in the game's order (3 = the temporary items: left out)
BAG_NAMES = {0: "Inventory", 1: "Mog Safe", 9: "Mog Safe 2", 2: "Storage", 4: "Mog Locker", 5: "Mog Satchel", 6: "Mog Sack",
             7: "Mog Case", 8: "Mog Wardrobe", 10: "Mog Wardrobe 2", 11: "Mog Wardrobe 3", 12: "Mog Wardrobe 4",
             13: "Mog Wardrobe 5", 14: "Mog Wardrobe 6", 15: "Mog Wardrobe 7", 16: "Mog Wardrobe 8"}
BAG_STACKS = 1500                    # at most this many stacks in a card (a full character has about 1,000)
CRAFT_IDS = {name: skill for skill, name in CRAFTS.items() if name != "Fishing"}
FAME_LEVELS = (0, 50, 125, 225, 325, 425, 488, 550, 613)       # fame points at which fame level 1..9 starts
QUEST_AREAS = 11


# ----------------------------------------------------------------------------------------------- settings
def settings_path(kit=HERE):
    return os.path.join(kit, "armory.json")


# (2026-12-06, Hurami: "this is the second time I've had to free someone's name") The hub knows a launcher by its key,
# and a name stays with the key that put it up. A reinstall made a new key, so the old install, gone, still held the
# player's own names for NAME_IDLE_DAYS (datadecay, Helixen, Luis, Etreyu05, thatguymikee). The key is now also kept
# outside the install, in the user's own profile: a new install on the same PC takes it back, so its names are still
# its own, and the cards of characters that are gone are taken down at its first full sync, as for any install.
def profile_key_path():
    base = os.environ.get("XIFO_PROFILE_DIR")
    if not base:
        root = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
        base = os.path.join(root, "XI Forever Offline")
    return os.path.join(base, "hub-key.txt")


def _valid_key(key):
    return isinstance(key, str) and len(key) == 48 and all(c in "0123456789abcdef" for c in key)


def _profile_key():
    try:
        with open(profile_key_path(), encoding="utf-8") as handle:
            key = handle.read().strip()
    except OSError:
        return None
    return key if _valid_key(key) else None


def _real_install(kit):
    """A kit set up by the launcher has its config.json (only checked to be there). Tests and tools that load these
    settings from a scratch folder never write their key into the user's profile."""
    return os.path.isfile(os.path.join(kit, "config.json"))


def _keep_profile_key(key):
    if _profile_key() == key:
        return
    path = profile_key_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as handle:
            handle.write(key)
        os.replace(path + ".part", path)
    except OSError:
        pass                                  # never stops the launcher: only a reinstall would miss it


def load(kit=HERE):
    try:
        with open(settings_path(kit), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data.get("key"), str) or len(data["key"]) != 48:
        data["key"] = (_profile_key() if _real_install(kit) else None) or secrets.token_hex(24)   # a reinstall: same launcher
        save(data, kit)
    elif _real_install(kit) and _profile_key() is None and _valid_key(data["key"]):
        _keep_profile_key(data["key"])        # the first install on this PC (or one from before this) keeps its copy
    data.setdefault("sync", False)
    data.setdefault("visibility", {})
    data.setdefault("links", {})
    data.setdefault("applied", [])
    return data


def save(data, kit=HERE):
    path = settings_path(kit)
    with open(path + ".part", "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1)
    os.replace(path + ".part", path)
    if _real_install(kit) and _valid_key(data.get("key")) and _profile_key() is None:
        _keep_profile_key(data["key"])


def base_url(data):
    return (data.get("url") or DEFAULT_URL).rstrip("/")


# ---- HTTPS that works on every Windows PC --------------------------------------------------------------------------
# xiforever.com's certificate comes from Let's Encrypt. Python checks it with the PC's own certificate store, and on
# some Windows PCs that store still has the old, expired Let's Encrypt cross-certificate and not the current root (a
# browser fetches the root on demand; Python can't), so the check fails with "certificate has expired". Adding the
# current public roots of Let's Encrypt (ISRG Root X1/X2) and ZeroSSL (USERTrust) to the PC's own list fixes it.
_PUBLIC_ROOTS = """-----BEGIN CERTIFICATE-----
MIIFazCCA1OgAwIBAgIRAIIQz7DSQONZRGPgu2OCiwAwDQYJKoZIhvcNAQELBQAw
TzELMAkGA1UEBhMCVVMxKTAnBgNVBAoTIEludGVybmV0IFNlY3VyaXR5IFJlc2Vh
cmNoIEdyb3VwMRUwEwYDVQQDEwxJU1JHIFJvb3QgWDEwHhcNMTUwNjA0MTEwNDM4
WhcNMzUwNjA0MTEwNDM4WjBPMQswCQYDVQQGEwJVUzEpMCcGA1UEChMgSW50ZXJu
ZXQgU2VjdXJpdHkgUmVzZWFyY2ggR3JvdXAxFTATBgNVBAMTDElTUkcgUm9vdCBY
MTCCAiIwDQYJKoZIhvcNAQEBBQADggIPADCCAgoCggIBAK3oJHP0FDfzm54rVygc
h77ct984kIxuPOZXoHj3dcKi/vVqbvYATyjb3miGbESTtrFj/RQSa78f0uoxmyF+
0TM8ukj13Xnfs7j/EvEhmkvBioZxaUpmZmyPfjxwv60pIgbz5MDmgK7iS4+3mX6U
A5/TR5d8mUgjU+g4rk8Kb4Mu0UlXjIB0ttov0DiNewNwIRt18jA8+o+u3dpjq+sW
T8KOEUt+zwvo/7V3LvSye0rgTBIlDHCNAymg4VMk7BPZ7hm/ELNKjD+Jo2FR3qyH
B5T0Y3HsLuJvW5iB4YlcNHlsdu87kGJ55tukmi8mxdAQ4Q7e2RCOFvu396j3x+UC
B5iPNgiV5+I3lg02dZ77DnKxHZu8A/lJBdiB3QW0KtZB6awBdpUKD9jf1b0SHzUv
KBds0pjBqAlkd25HN7rOrFleaJ1/ctaJxQZBKT5ZPt0m9STJEadao0xAH0ahmbWn
OlFuhjuefXKnEgV4We0+UXgVCwOPjdAvBbI+e0ocS3MFEvzG6uBQE3xDk3SzynTn
jh8BCNAw1FtxNrQHusEwMFxIt4I7mKZ9YIqioymCzLq9gwQbooMDQaHWBfEbwrbw
qHyGO0aoSCqI3Haadr8faqU9GY/rOPNk3sgrDQoo//fb4hVC1CLQJ13hef4Y53CI
rU7m2Ys6xt0nUW7/vGT1M0NPAgMBAAGjQjBAMA4GA1UdDwEB/wQEAwIBBjAPBgNV
HRMBAf8EBTADAQH/MB0GA1UdDgQWBBR5tFnme7bl5AFzgAiIyBpY9umbbjANBgkq
hkiG9w0BAQsFAAOCAgEAVR9YqbyyqFDQDLHYGmkgJykIrGF1XIpu+ILlaS/V9lZL
ubhzEFnTIZd+50xx+7LSYK05qAvqFyFWhfFQDlnrzuBZ6brJFe+GnY+EgPbk6ZGQ
3BebYhtF8GaV0nxvwuo77x/Py9auJ/GpsMiu/X1+mvoiBOv/2X/qkSsisRcOj/KK
NFtY2PwByVS5uCbMiogziUwthDyC3+6WVwW6LLv3xLfHTjuCvjHIInNzktHCgKQ5
ORAzI4JMPJ+GslWYHb4phowim57iaztXOoJwTdwJx4nLCgdNbOhdjsnvzqvHu7Ur
TkXWStAmzOVyyghqpZXjFaH3pO3JLF+l+/+sKAIuvtd7u+Nxe5AW0wdeRlN8NwdC
jNPElpzVmbUq4JUagEiuTDkHzsxHpFKVK7q4+63SM1N95R1NbdWhscdCb+ZAJzVc
oyi3B43njTOQ5yOf+1CceWxG1bQVs5ZufpsMljq4Ui0/1lvh+wjChP4kqKOJ2qxq
4RgqsahDYVvTH9w7jXbyLeiNdd8XM2w9U/t7y0Ff/9yi0GE44Za4rF2LN9d11TPA
mRGunUHBcnWEvgJBQl9nJEiU0Zsnvgc/ubhPgXRR4Xq37Z0j4r7g1SgEEzwxA57d
emyPxgcYxn/eR44/KJ4EBs+lVDR3veyJm+kXQ99b21/+jh5Xos1AnX5iItreGCc=
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIICGzCCAaGgAwIBAgIQQdKd0XLq7qeAwSxs6S+HUjAKBggqhkjOPQQDAzBPMQsw
CQYDVQQGEwJVUzEpMCcGA1UEChMgSW50ZXJuZXQgU2VjdXJpdHkgUmVzZWFyY2gg
R3JvdXAxFTATBgNVBAMTDElTUkcgUm9vdCBYMjAeFw0yMDA5MDQwMDAwMDBaFw00
MDA5MTcxNjAwMDBaME8xCzAJBgNVBAYTAlVTMSkwJwYDVQQKEyBJbnRlcm5ldCBT
ZWN1cml0eSBSZXNlYXJjaCBHcm91cDEVMBMGA1UEAxMMSVNSRyBSb290IFgyMHYw
EAYHKoZIzj0CAQYFK4EEACIDYgAEzZvVn4CDCuwJSvMWSj5cz3es3mcFDR0HttwW
+1qLFNvicWDEukWVEYmO6gbf9yoWHKS5xcUy4APgHoIYOIvXRdgKam7mAHf7AlF9
ItgKbppbd9/w+kHsOdx1ymgHDB/qo0IwQDAOBgNVHQ8BAf8EBAMCAQYwDwYDVR0T
AQH/BAUwAwEB/zAdBgNVHQ4EFgQUfEKWrt5LSDv6kviejM9ti6lyN5UwCgYIKoZI
zj0EAwMDaAAwZQIwe3lORlCEwkSHRhtFcP9Ymd70/aTSVaYgLXTWNLxBo1BfASdW
tL4ndQavEi51mI38AjEAi/V3bNTIZargCyzuFJ0nN6T5U6VR5CmD1/iQMVtCnwr1
/q4AaOeMSQ+2b1tbFfLn
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIIF3jCCA8agAwIBAgIQAf1tMPyjylGoG7xkDjUDLTANBgkqhkiG9w0BAQwFADCB
iDELMAkGA1UEBhMCVVMxEzARBgNVBAgTCk5ldyBKZXJzZXkxFDASBgNVBAcTC0pl
cnNleSBDaXR5MR4wHAYDVQQKExVUaGUgVVNFUlRSVVNUIE5ldHdvcmsxLjAsBgNV
BAMTJVVTRVJUcnVzdCBSU0EgQ2VydGlmaWNhdGlvbiBBdXRob3JpdHkwHhcNMTAw
MjAxMDAwMDAwWhcNMzgwMTE4MjM1OTU5WjCBiDELMAkGA1UEBhMCVVMxEzARBgNV
BAgTCk5ldyBKZXJzZXkxFDASBgNVBAcTC0plcnNleSBDaXR5MR4wHAYDVQQKExVU
aGUgVVNFUlRSVVNUIE5ldHdvcmsxLjAsBgNVBAMTJVVTRVJUcnVzdCBSU0EgQ2Vy
dGlmaWNhdGlvbiBBdXRob3JpdHkwggIiMA0GCSqGSIb3DQEBAQUAA4ICDwAwggIK
AoICAQCAEmUXNg7D2wiz0KxXDXbtzSfTTK1Qg2HiqiBNCS1kCdzOiZ/MPans9s/B
3PHTsdZ7NygRK0faOca8Ohm0X6a9fZ2jY0K2dvKpOyuR+OJv0OwWIJAJPuLodMkY
tJHUYmTbf6MG8YgYapAiPLz+E/CHFHv25B+O1ORRxhFnRghRy4YUVD+8M/5+bJz/
Fp0YvVGONaanZshyZ9shZrHUm3gDwFA66Mzw3LyeTP6vBZY1H1dat//O+T23LLb2
VN3I5xI6Ta5MirdcmrS3ID3KfyI0rn47aGYBROcBTkZTmzNg95S+UzeQc0PzMsNT
79uq/nROacdrjGCT3sTHDN/hMq7MkztReJVni+49Vv4M0GkPGw/zJSZrM233bkf6
c0Plfg6lZrEpfDKEY1WJxA3Bk1QwGROs0303p+tdOmw1XNtB1xLaqUkL39iAigmT
Yo61Zs8liM2EuLE/pDkP2QKe6xJMlXzzawWpXhaDzLhn4ugTncxbgtNMs+1b/97l
c6wjOy0AvzVVdAlJ2ElYGn+SNuZRkg7zJn0cTRe8yexDJtC/QV9AqURE9JnnV4ee
UB9XVKg+/XRjL7FQZQnmWEIuQxpMtPAlR1n6BB6T1CZGSlCBst6+eLf8ZxXhyVeE
Hg9j1uliutZfVS7qXMYoCAQlObgOK6nyTJccBz8NUvXt7y+CDwIDAQABo0IwQDAd
BgNVHQ4EFgQUU3m/WqorSs9UgOHYm8Cd8rIDZsswDgYDVR0PAQH/BAQDAgEGMA8G
A1UdEwEB/wQFMAMBAf8wDQYJKoZIhvcNAQEMBQADggIBAFzUfA3P9wF9QZllDHPF
Up/L+M+ZBn8b2kMVn54CVVeWFPFSPCeHlCjtHzoBN6J2/FNQwISbxmtOuowhT6KO
VWKR82kV2LyI48SqC/3vqOlLVSoGIG1VeCkZ7l8wXEskEVX/JJpuXior7gtNn3/3
ATiUFJVDBwn7YKnuHKsSjKCaXqeYalltiz8I+8jRRa8YFWSQEg9zKC7F4iRO/Fjs
8PRF/iKz6y+O0tlFYQXBl2+odnKPi4w2r78NBc5xjeambx9spnFixdjQg3IM8WcR
iQycE0xyNN+81XHfqnHd4blsjDwSXWXavVcStkNr/+XeTWYRUc+ZruwXtuhxkYze
Sf7dNXGiFSeUHM9h4ya7b6NnJSFd5t0dCy5oGzuCr+yDZ4XUmFF0sbmZgIn/f3gZ
XHlKYC6SQK5MNyosycdiyA5d9zZbyuAlJQG03RoHnHcAP9Dc1ew91Pq7P8yF1m9/
qS3fuQL39ZeatTXaw2ewh0qpKJ4jjv9cJ2vhsE/zB+4ALtRZh8tSQZXq9EfX7mRB
VXyNWQKV3WKdwrnuWih0hKWbt5DHDAff9Yk2dDLWKMGwsAvgnEzDHNb842m1R0aB
L6KCq9NjRHDEjf8tM7qtj3u1cIiuPhnPQCjY/MiQu12ZIvVS5ljFH4gxQ+6IHdfG
jjxDah2nGN59PRbxYvnKkKj9
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIICjzCCAhWgAwIBAgIQXIuZxVqUxdJxVt7NiYDMJjAKBggqhkjOPQQDAzCBiDEL
MAkGA1UEBhMCVVMxEzARBgNVBAgTCk5ldyBKZXJzZXkxFDASBgNVBAcTC0plcnNl
eSBDaXR5MR4wHAYDVQQKExVUaGUgVVNFUlRSVVNUIE5ldHdvcmsxLjAsBgNVBAMT
JVVTRVJUcnVzdCBFQ0MgQ2VydGlmaWNhdGlvbiBBdXRob3JpdHkwHhcNMTAwMjAx
MDAwMDAwWhcNMzgwMTE4MjM1OTU5WjCBiDELMAkGA1UEBhMCVVMxEzARBgNVBAgT
Ck5ldyBKZXJzZXkxFDASBgNVBAcTC0plcnNleSBDaXR5MR4wHAYDVQQKExVUaGUg
VVNFUlRSVVNUIE5ldHdvcmsxLjAsBgNVBAMTJVVTRVJUcnVzdCBFQ0MgQ2VydGlm
aWNhdGlvbiBBdXRob3JpdHkwdjAQBgcqhkjOPQIBBgUrgQQAIgNiAAQarFRaqflo
I+d61SRvU8Za2EurxtW20eZzca7dnNYMYf3boIkDuAUU7FfO7l0/4iGzzvfUinng
o4N+LZfQYcTxmdwlkWOrfzCjtHDix6EznPO/LlxTsV+zfTJ/ijTjeXmjQjBAMB0G
A1UdDgQWBBQ64QmG1M8ZwpZ2dEl23OA1xmNjmjAOBgNVHQ8BAf8EBAMCAQYwDwYD
VR0TAQH/BAUwAwEB/zAKBggqhkjOPQQDAwNoADBlAjA2Z6EWCNzklwBBHU6+4WMB
zzuqQhFkoJ2UOQIReVx7Hfpkue4WQrO/isIJxOzksU0CMQDpKmFHjFJKS04YcPbW
RNZu9YO6bVi9JNlWSOrvxKJGgYhqOkbRqZtNyWHa0V1Xahg=
-----END CERTIFICATE-----
"""
_CTX = None


def _ssl_context():
    global _CTX
    if _CTX is None:
        import ssl
        ctx = ssl.create_default_context()
        try:
            ctx.load_verify_locations(cadata=_PUBLIC_ROOTS)
        except Exception:
            pass
        _CTX = ctx
    return _CTX


def call(data, path, body=None, timeout=25):
    req = urllib.request.Request(base_url(data) + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "X-Armory-Key": data["key"],
                                          "User-Agent": "XI-Forever-Offline-launcher"},
                                 method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as res:
            return json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        # (2026-12-12, 35Mill_: a crash here on a 502) the body of an error is not always the armory's own JSON: a
        # gateway answers with a web page, and reading it can fail or stop half way. Whatever goes wrong while reading
        # or parsing it, and any answer that is not a JSON object, becomes the plain "answered <code>" error.
        try:
            answer = json.loads(e.read() or b"{}")
        except Exception:
            answer = None
        return answer if isinstance(answer, dict) and answer else {"error": f"the armory answered {e.code}"}


# ----------------------------------------------------------------------------------------------- the database
def connect(cfg):
    import mariadb

    return mariadb.connect(host=cfg.get("db_host", "127.0.0.1"), port=int(cfg.get("db_port", 3306)), user=cfg["db_user"],
                           password=cfg["db_pass"], database=cfg["db_name"], autocommit=False)


def _all(cur, sql, params=()):
    cur.execute(sql, params)
    return cur.fetchall()


def _one(cur, sql, params=()):
    rows = _all(cur, sql, params)
    return rows[0] if rows else None


def _columns(cur, table):
    try:
        return [r[0] for r in _all(cur, "SELECT column_name FROM information_schema.columns WHERE table_schema = DATABASE() "
                                        "AND table_name = ? ORDER BY ordinal_position", (table,))]
    except Exception:
        return []


def _has(cur, table):
    return bool(_columns(cur, table))


def pretty_item(name):
    """'terras_staff' -> "Terra's Staff" (item_basic keeps lower-case names with underscores)."""
    small = {"of", "the", "a", "an", "and", "in", "on", "to"}
    words = str(name or "").replace("_", " ").split()
    out = []
    for i, w in enumerate(words):
        out.append(w if (i and w in small) else (w[:1].upper() + w[1:]))
    text = " ".join(out)
    for a, b in (("Terras ", "Terra's "), (" +1", " +1")):
        text = text.replace(a, b)
    return text


def popcount(blob, start=0, length=None, stride=None, part=None):
    """Bits set in a blob; with stride/part only the first `part` bytes of every `stride`-byte record count."""
    if not blob:
        return 0
    data = bytes(blob)
    if stride and part:
        return sum(bin(b).count("1") for i in range(0, len(data), stride) for b in data[i:i + part])
    end = len(data) if length is None else start + length
    return sum(bin(b).count("1") for b in data[start:end])


def fame_level(points):
    points = int(points or 0)
    return max(i + 1 for i, t in enumerate(FAME_LEVELS) if points >= t)


def home_characters(conn):
    """[(charid, name)] of this world's own players (no bots, no visitors, none that are away visiting)."""
    cur = conn.cursor()
    try:
        sql = ("SELECT c.charid, c.charname FROM chars c JOIN accounts a ON a.id = c.accid "
               "WHERE c.accid > 0 AND c.accid < ? AND a.login <> 'coopaway'")
        if _has(cur, "coop_guest"):
            sql += " AND c.charid NOT IN (SELECT charid FROM coop_guest WHERE state <> 'gone')"
        return [(int(r[0]), str(r[1])) for r in _all(cur, sql + " ORDER BY c.charname", (BOT_ACCOUNT_BASE,))]
    finally:
        cur.close()
        conn.rollback()


def fallen_characters(conn):
    """(2026-12-10, Hasuko: Satsuki fell off the memorial and out of the launcher; Hurami: "we want them forever") [(charid,
    name)] of this world's fallen Silver characters (and Randomized ones made with permadeath) that the game has since
    deleted (launcher_hardcore.expire_fallen takes them off the account but keeps them in the database). Their cards go
    to the armory as memorial cards, so they stay on the Silver memorial and in the launcher. Never stops a sync: [] on
    any problem."""
    try:
        cur = conn.cursor()
    except Exception:
        return []
    try:
        has_original = "original_accid" in _columns(cur, "chars")
        sql = ("SELECT c.charid, c.charname FROM chars c JOIN char_vars m ON m.charid = c.charid AND m.varname = '[HC]Mode' "
               "AND m.value IN (3, 4) JOIN char_vars d ON d.charid = c.charid AND d.varname = '[HC]Dead' AND d.value > 0 "
               "LEFT JOIN char_vars p ON p.charid = c.charid AND p.varname = '[HC]Perma' "
               "WHERE c.accid = 0 AND (m.value = 3 OR p.value = 1)")
        args = ()
        if has_original:
            sql += " AND c.original_accid > 0 AND c.original_accid < ?"
            args = (BOT_ACCOUNT_BASE,)
        return [(int(r[0]), str(r[1])) for r in _all(cur, sql + " ORDER BY c.charname", args)]
    except Exception:
        return []
    finally:
        try:
            cur.close()
            conn.rollback()
        except Exception:
            pass


def existing_names(conn):
    """The lower-case names of every player character this world still has: its own, those away visiting and visitors
    (a deleted character has account 0). Bots are left out. Used to take deleted characters off the armory."""
    cur = conn.cursor()
    try:
        return {str(r[0]).lower() for r in _all(cur, "SELECT charname FROM chars WHERE accid > 0 AND accid < ?", (BOT_ACCOUNT_BASE,))}
    finally:
        cur.close()
        conn.rollback()


def item_names(cur, ids):
    ids = sorted({int(i) for i in ids if i})
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    return {int(r[0]): pretty_item(r[1]) for r in _all(cur, f"SELECT itemid, name FROM item_basic WHERE itemid IN ({marks})", ids)}


def fishing_rates(kit=HERE, key="map.FISHING_SKILL_MULTIPLIER"):
    """{0: the world's rate, mode: a hardcore profile's} for one of the launcher's rates (by default the fishing skill-up
    rate, map.FISHING_SKILL_MULTIPLIER, which the phone uses too; main.TM_GIL_RATE for Tetra Master). Missing files: 1.0."""
    out = {0: 1.0}
    try:
        import launcher_core as core
        out[0] = float(core.load_rates(kit).get(key, 1.0))
    except Exception:
        pass
    try:
        import launcher_hardcore as hc
        for mode, rates in hc.profiles(kit).items():
            if key in rates:
                out[int(mode)] = float(rates[key])
    except Exception:
        pass
    return out


def craft_world(kit=HERE):
    """(2026-12-03) What Craftzilla needs to know about this world: the crafting rates ({0: the world's, mode: a hardcore
    profile's}), the specialization rule as launcher_core writes it to map.lua, the content switched on (recipes carry
    the server's content tags), whether the auction house simulator runs, and which items and key items its recipes
    know (craftzilla_items.json, written by dev/craftzilla/build_craft_data.py). None when that file is missing."""
    try:
        with open(os.path.join(kit, "craftzilla_items.json"), "r", encoding="utf-8") as f:
            known = json.load(f)
    except (OSError, ValueError):
        return None
    rates = {}
    try:
        import launcher_core as core
        rates = core.load_rates(kit)
    except Exception:
        pass
    on = lambda key, default=1: bool(int(float(rates.get(key, default) or 0)))
    restricted = on("main.RESTRICT_CONTENT")
    tags = ["ROTZ"] + [tag for tag, key, default in (("COP", "main.ENABLE_COP", 1), ("TOAU", "main.ENABLE_TOAU", 1),
                                                     ("WOTG", "main.ENABLE_WOTG", 0)) if not restricted or on(key, default)]
    return {"items": frozenset(int(i) for i in known.get("items", [])), "keys": [int(k) for k in known.get("keys", [])],
            "rate": fishing_rates(kit, "map.CRAFT_CHANCE_MULTIPLIER"), "hq": fishing_rates(kit, "map.CRAFT_HQ_CHANCE_MULTIPLIER"),
            "ahRate": fishing_rates(kit, "main.AH_PRICE_RATE"), "cap": 600, "spec": 3200 if rates.get("all_crafts", True) else 400,
            "modern": False, "tags": tags, "ah": bool(rates.get("ah_sim", True))}


def has_key_item(blob, ki):
    """The server's key items blob: tables of 128 bytes (64 of "have", 64 of "seen"), 512 key items a table."""
    i = (ki // 512) * 128 + (ki % 512) // 8
    return i < len(blob) and bool(blob[i] & (1 << (ki % 8)))


TM_TYPES = "PMXA"


def tetra_cards(cur, charid):
    """(2026-11-25) The character's Tetra Master cards, as the server keeps them (modules/custom/lua/tetramaster.lua):
    TM_STARTER = 1 once Luto Mewrilah gave the starter deck (that unlocks Tetra Master in the app); TM_N cards,
    TM_A<i> = id + 256 * arrows + 65536 * class, TM_B<i> = attack + 256 * physical + 65536 * magical defence;
    TM_D1..TM_D5 the deck (card numbers).
    (2026-12-12) Monster cards have ids above 255: the id's high bits sit at 262144 and up in TM_A. The app and the
    hub only know cards 1-250 so far, so the monster cards (and deck places holding one) are left out here."""
    v = {str(k): int(val or 0) for k, val in _all(cur, "SELECT varname, value FROM char_vars WHERE charid = ? AND varname LIKE ?",
                                                    (charid, "TM_%"))}
    cards = []
    for i in range(1, min(v.get("TM_N", 0), 200) + 1):
        a, b = v.get(f"TM_A{i}", 0), v.get(f"TM_B{i}", 0)
        cid = a % 256 + 256 * (a // 262144)
        if a <= 0 or not 1 <= cid <= 250:
            continue
        cards.append({"uid": i, "id": cid, "arrows": (a // 256) % 256, "type": TM_TYPES[(a // 65536) % 4],
                      "atk": b % 256, "pdef": (b // 256) % 256, "mdef": (b // 65536) % 256})
    known = {c["uid"] for c in cards}
    deck = [v.get(f"TM_D{k}", 0) for k in range(1, 6) if v.get(f"TM_D{k}", 0) in known]
    return {"unlocked": v.get("TM_STARTER", 0) == 1, "cards": cards, "deck": deck}


_TOOLS = None


def tool_gear(kit=HERE):
    """(2026-12-04) The ids of the gear that helps fishing or crafting (tool_gear.json, dev/craftzilla/build_tool_gear.py):
    the app lets a character equip what it owns of them on its Fish and Craft tabs. Missing file: none."""
    global _TOOLS
    if _TOOLS is None:
        try:
            with open(os.path.join(kit, "tool_gear.json"), encoding="utf-8") as handle:
                _TOOLS = frozenset(int(i) for i in json.load(handle))
        except (OSError, ValueError, TypeError):
            _TOOLS = frozenset()
    return _TOOLS


def build_card(conn, charid, world="", rates=None, tm_rates=None, craft=None, trove=False):
    """The card of one character, as the armory takes it (see armory_service.clean_card).
    trove (2026-12-08): XITrove is on, so the app also counts the plain stacks in the character's trove (app_trove.py)
    for Craftzilla's materials and Phone Fishing's rods and bait."""
    cur = conn.cursor()
    try:
        row = _one(cur, "SELECT charname, nation, playtime, quests, keyitems, titles, UNIX_TIMESTAMP(timecreated) FROM chars WHERE charid = ?", (charid,))
        if not row:
            raise ValueError(f"no character {charid}")
        name, nation, playtime, quests, keyitems, titles, created = row
        look = _one(cur, "SELECT race, face, size FROM char_look WHERE charid = ?", (charid,)) or (1, 0, 0)
        stats = _one(cur, "SELECT mjob, sjob, mlvl, slvl, hp, mp FROM char_stats WHERE charid = ?", (charid,)) or (1, 0, 1, 0, 0, 0)
        job_cols = [c for c in JOBS if c in _columns(cur, "char_jobs")]
        jrow = _one(cur, f"SELECT {', '.join(job_cols)} FROM char_jobs WHERE charid = ?", (charid,)) if job_cols else None
        jobs = {c.upper(): int(v) for c, v in zip(job_cols, jrow or []) if v}
        equip_rows = _all(cur, "SELECT e.equipslotid, i.itemId FROM char_equip e JOIN char_inventory i ON i.charid = e.charid "
                               "AND i.location = e.containerid AND i.slot = e.slotid WHERE e.charid = ?", (charid,))
        skills = _all(cur, "SELECT skillid, value, `rank` FROM char_skills WHERE charid = ? AND skillid BETWEEN 48 AND 56", (charid,))
        prof = None
        if _has(cur, "char_profile"):
            prof = _one(cur, "SELECT rank_sandoria, rank_bastok, rank_windurst, fame_sandoria, fame_bastok, fame_windurst, fame_norg "
                             "FROM char_profile WHERE charid = ?", (charid,))
        gil = _one(cur, "SELECT quantity FROM char_inventory WHERE charid = ? AND location = 0 AND slot = 0 AND itemId = ?", (charid, GIL))
        hcv = dict(_all(cur, "SELECT varname, value FROM char_vars WHERE charid = ? AND varname LIKE ?", (charid, "[HC]%")))
        inv = _all(cur, "SELECT itemId, SUM(quantity) FROM char_inventory WHERE charid = ? GROUP BY itemId", (charid,))
        trove_have = {}
        if trove:
            try:
                import app_trove
                trove_have = app_trove.counts(cur, charid)
            except Exception:
                trove_have = {}
        rods = {int(r[0]) for r in _all(cur, "SELECT rodid FROM fishing_rod")} if _has(cur, "fishing_rod") else set()
        baits = {int(r[0]) for r in _all(cur, "SELECT baitid FROM fishing_bait")} if _has(cur, "fishing_bait") else set()
        mates = []
        if _has(cur, "squad_mate"):
            for mid, mname, mrace, mface, mjob, msjob in _all(cur, "SELECT id, name, race, face, mjob, sjob FROM squad_mate WHERE charid = ? "
                                                                   "ORDER BY slot", (charid,)):
                lvl = _one(cur, "SELECT level FROM squad_job WHERE squad_id = ? AND job = ?", (mid, mjob))
                gear = _all(cur, "SELECT slot, itemid FROM squad_equip WHERE squad_id = ? AND job = ?", (mid, mjob)) \
                    if _has(cur, "squad_equip") else []
                mates.append({"name": str(mname), "race": int(mrace or 1), "face": int(mface or 0), "mjob": int(mjob or 1),
                              "sjob": int(msjob or 0), "level": int((lvl or [1])[0] or 1), "gear": [(int(s), int(i)) for s, i in gear if i and 0 <= int(s) <= 15]})   # (2026-12-08, shandi235) slot 255 is squad.lua's "starter gear given" mark (item 1, Chocobo Bedding on the website)
        tetra = tetra_cards(cur, charid)
        bag_rows = _all(cur, "SELECT itemId, location, slot, quantity FROM char_inventory WHERE charid = ? AND location IN (%s)" % ", ".join(map(str, MATERIAL_BAGS)),
                        (charid,)) if craft else []
        worn = {(int(c), int(s)) for c, s in _all(cur, "SELECT containerid, slotid FROM char_equip WHERE charid = ?", (charid,))} if craft else set()
        # (app 2.0) every bag, for Market > My bags; what is worn is marked (it can't be sold from the phone)
        all_rows = _all(cur, "SELECT itemId, location, slot, quantity FROM char_inventory WHERE charid = ? AND location IN (%s)"
                        % ", ".join(map(str, BAG_NAMES)), (charid,))
        worn_all = {(int(c), int(s)) for c, s in _all(cur, "SELECT containerid, slotid FROM char_equip WHERE charid = ?", (charid,))}
        names = item_names(cur, [i for _, i in equip_rows] + [i for m in mates for _, i in m["gear"]]
                           + [i for i, _l, _s, _q in all_rows] + list(trove_have)
                           + [i for i, _ in inv if int(i) in rods or int(i) in baits]
                           + [i for i in trove_have if i in rods or i in baits])
    finally:
        cur.close()
        conn.rollback()

    # rods and bait the app can use: the character's own, plus (XITrove on) the trove's
    gear_have = {}
    for i, q in list(inv) + list(trove_have.items()):
        if int(i) in rods or int(i) in baits:
            gear_have[int(i)] = gear_have.get(int(i), 0) + int(q or 0)
    crafts = {CRAFTS[int(s)]: {"skill": round(int(v) / 10, 1), "rank": int(r)} for s, v, r in skills if int(s) in CRAFTS}
    fish_skill = crafts.get("Fishing", {"skill": 0.0, "rank": 0})
    card = {
        "name": name, "race": int(look[0] or 1), "face": int(look[1] or 0), "size": int(look[2] or 0),
        "nation": int(nation or 0), "mjob": int(stats[0] or 1), "sjob": int(stats[1] or 0), "mlvl": int(stats[2] or 1),
        "slvl": int(stats[3] or 0), "hp": int(stats[4] or 0), "mp": int(stats[5] or 0), "jobs": jobs,
        "equip": [{"slot": int(s), "id": int(i), "name": names.get(int(i), f"Item {i}")} for s, i in equip_rows],
        "crafts": {k: v for k, v in crafts.items() if k != "Fishing"},
        "quests": _quests_done(quests),
        "titles": popcount(titles), "keyitems": popcount(keyitems, stride=128, part=64),
        "playtime": int(playtime or 0), "created": int(created or 0), "gil": int((gil or [0])[0] or 0), "world": world,
        "fishing": {"skill": fish_skill["skill"], "rank": fish_skill["rank"], "cap": (fish_skill["rank"] + 1) * 10,
                    "rods": [{"id": i, "name": names.get(i, f"Item {i}")} for i, q in sorted(gear_have.items()) if i in rods],
                    "bait": [{"id": i, "name": names.get(i, f"Item {i}"), "qty": q} for i, q in sorted(gear_have.items()) if i in baits]},
        "squad": [{"name": m["name"], "race": m["race"], "face": m["face"], "mjob": m["mjob"], "sjob": m["sjob"], "level": m["level"],
                   "equip": [{"slot": s, "id": i, "name": names.get(i, f"Item {i}")} for s, i in m["gear"]]} for m in mates],
    }
    if prof:
        card["rank"] = int(prof[int(nation or 0)] or 0)
        card["fame"] = {"sandoria": fame_level(prof[3]), "bastok": fame_level(prof[4]), "windurst": fame_level(prof[5]),
                        "jeuno": fame_level((int(prof[3] or 0) + int(prof[4] or 0) + int(prof[5] or 0)) // 2),   # as the server (getFame: Jeuno)
                        "norg": fame_level(prof[6])}
    mode = int(hcv.get("[HC]Mode", 0) or 0)
    rates = rates or {0: 1.0}
    card["fishing"]["rate"] = round(max(0.0, min(20.0, float(rates.get(mode, rates.get(0, 1.0))))), 2)
    # (2026-12-04) the fishing and crafting gear this character owns, anywhere (the app's gear slots on Fish and Craft)
    tools = tool_gear()
    card["tools"] = sorted({int(i) for i, q in inv if int(i) in tools and int(q or 0) > 0})[:60]
    tm_rates = tm_rates or {0: 1.0}
    tetra["gilRate"] = round(max(0.0, min(10.0, float(tm_rates.get(mode, tm_rates.get(0, 1.0))))), 2)
    card["tetra"] = tetra
    if craft:
        # (2026-12-03) Craftzilla: the materials in the carried and Mog House bags (never gil, never what is worn), the crafting key
        # items, and this character's own crafting rules (a hardcore character has no auction house)
        bags = {}
        for item, loc, slot, qty in bag_rows:
            item = int(item)
            if item != GIL and (int(loc), int(slot)) not in worn and item in craft["items"]:
                bags[item] = bags.get(item, 0) + int(qty)
        for item, qty in trove_have.items():           # (2026-12-08) XITrove on: the trove's materials too
            if item != GIL and item in craft["items"]:
                bags[item] = bags.get(item, 0) + int(qty)
        blob = bytes(keyitems or b"")
        pick = lambda key: float(craft[key].get(mode, craft[key].get(0, 1.0)))
        card["craft"] = {"bags": [[i, q] for i, q in sorted(bags.items())][:400], "keys": [k for k in craft["keys"] if has_key_item(blob, k)],
                         "rate": round(pick("rate"), 3), "hq": round(pick("hq"), 3), "ahRate": round(pick("ahRate"), 3),
                         "cap": craft["cap"], "spec": craft["spec"], "modern": craft["modern"], "tags": list(craft["tags"]),
                         "ah": bool(craft["ah"]) and mode not in (1, 2, 3)}
    # (2026-12-09, app 2.0) Market > My bags: every bag (gil left out), then XITrove when it is on: [item, count, name, worn]
    order = list(BAG_NAMES)
    per_bag = {}
    for item, loc, slot, qty in all_rows:
        item, loc = int(item), int(loc)
        if item == GIL or int(qty or 0) <= 0:
            continue
        per_bag.setdefault(loc, []).append([item, int(qty), names.get(item, f"Item {item}"), 1 if (loc, int(slot)) in worn_all else 0])
    bag_list, total = [], 0
    for loc in sorted(per_bag, key=order.index):
        items = sorted(per_bag[loc], key=lambda r: r[2])[:max(0, BAG_STACKS - total)]
        total += len(items)
        if items:
            bag_list.append({"bag": BAG_NAMES[loc], "items": items})
    if trove and trove_have and total < BAG_STACKS:
        items = sorted(([int(i), int(q), names.get(int(i), f"Item {i}"), 0] for i, q in trove_have.items() if int(i) != GIL and int(q) > 0),
                       key=lambda r: r[2])[:BAG_STACKS - total]
        if items:
            bag_list.append({"bag": "XITrove", "items": items})
    card["bags"] = bag_list
    if mode:
        card["hardcore"] = {"mode": int(hcv["[HC]Mode"]), "dead": bool(int(hcv.get("[HC]Dead", 0) or 0)),
                            "deaths": int(hcv.get("[HC]Deaths", 0) or 0), "resets": int(hcv.get("[HC]Resets", 0) or 0),
                            "start": int(hcv.get("[HC]Start", 0) or 0)}
    return card


def _quests_done(blob):
    """Completed quests: the server keeps 11 quest logs of 64 bytes (32 bytes "current", then 32 bytes "complete")."""
    if not blob:
        return 0
    data = bytes(blob)
    return sum(bin(b).count("1") for area in range(QUEST_AREAS) for b in data[area * 64 + 32: area * 64 + 64])


# ----------------------------------------------------------------------------------------------- sync / pair
SYNC_PART = 380 * 1024


def sync_parts(cards, limit=SYNC_PART):
    """The cards in groups whose JSON stays under `limit` bytes (a single bigger card goes alone)."""
    parts, now, size = [], [], 0
    for c in cards:
        n = len(json.dumps(c)) + 2
        if now and size + n > limit:
            parts.append(now)
            now, size = [], 0
        now.append(c)
        size += n
    if now:
        parts.append(now)
    return parts


def sync(cfg, kit=HERE, log=print, names=None, for_phone=False):
    """Send the cards. Returns {name: result}.
    for_phone (2026-11-27, Hurami: the app's fishing showed the rod and bait of an old session): a refresh for the paired
    XIFO app while you play, made whether or not the character pages switch is on. It never makes a page public: a
    character the pages never showed goes up hidden (the phone sees its own cards whatever they show), and the others
    keep what they show now."""
    data = load(kit)
    conn = connect(cfg)
    try:
        chars = [c for c in home_characters(conn) if names is None or c[1] in names]
        still_here = existing_names(conn) if names is None else None
        fallen = fallen_characters(conn) if names is None and not for_phone else []
        if still_here is not None:
            still_here |= {name.lower() for _cid, name in fallen}     # (memorial cards are never taken down)
        world = cfg.get("world_name") or ""
        rates = fishing_rates(kit)
        tm_rates = fishing_rates(kit, "main.TM_GIL_RATE")
        craft = craft_world(kit)
        trove = _trove_on(kit)
        cards = []
        for charid, name in chars + fallen:
            try:
                cards.append(build_card(conn, charid, world, rates, tm_rates, craft, trove))
            except Exception as e:                    # one odd character never stops the others
                log(f"{name}: not synced ({e})")
        memorial = [name for _cid, name in fallen]
        # (2026-12-09, app 2.0) the world's auction house for the app's Market tab (with what the phone's orders did)
        market = None
        try:
            import launcher_market as mk
            cur = conn.cursor()
            try:
                bag_ids = {r[0] for c in cards for b in c.get("bags") or [] for r in b["items"]}
                market = mk.snapshot(cur, home_characters(conn), lambda ids: item_names(cur, ids), market_fees(), bag_ids,
                                     mods=mk.mod_names(cfg.get("server_dir")))
                market["news"] = data.get("market_news", [])[-60:]
            finally:
                cur.close()
                conn.rollback()
        except Exception as e:
            log(f"The auction house was not sent to your phone ({e}).")
    finally:
        conn.close()
    if not cards:
        log("No characters to sync.")
        return {}
    if for_phone and not data.get("sync"):
        vis = {c["name"]: data["visibility"][c["name"]] for c in cards if c["name"] in data["visibility"]}
        vis.update({c["name"]: "hidden" for c in cards if c["name"] not in vis and c["name"] not in data.get("links", {})})
    else:
        vis = {c["name"]: data["visibility"].get(c["name"], "public") for c in cards}
    # (2026-12-09, app 2.0) with every bag in each card, many characters no longer fit one request (the armory takes
    # 512 KB): sent in parts of at most SYNC_PART bytes, the answers put together
    out = {"results": {}, "links": {}}
    yours = None
    for part in sync_parts(cards):
        names_here = {c["name"] for c in part}
        got = call(data, "/armory/api/sync", {"cards": part, "visibility": {c["name"]: vis[c["name"]] for c in part if c["name"] in vis},
                                              "memorial": [n for n in memorial if n in names_here]})
        if got.get("error"):
            raise RuntimeError(got["error"])
        out["results"].update(got.get("results") or {})
        out["links"].update(got.get("links") or {})
        if got.get("yours") is not None:
            yours = got["yours"]
    if yours is not None:
        out["yours"] = yours
    if market:                                    # (its own request: it can be big. An older armory server lets it go by.)
        try:
            # (2026-12-14, Dragus) trimmed to what the armory takes (512 KB): a bigger request was dropped without a word
            import launcher_market as mk
            sent = mk.fit(market)
            got = call(data, "/armory/api/sync", {"cards": [], "market": sent})
            if got.get("error"):
                log(f"The auction house was not sent to your phone ({got['error']}).")
            elif len(sent.get("on") or []) < len(market.get("on") or []):
                # (2026-12-15, Dragus and Leith) the lines that didn't fit go in more parts of the same snapshot
                more = mk.rest_parts(market, sent)
                for part in more:
                    got = call(data, "/armory/api/sync", {"cards": [], "market_more": part})
                    if got.get("error"):
                        log(f"The rest of the auction house was not sent to your phone ({got['error']}).")
                        break
                else:
                    if more:
                        log(f"Auction house for your phone: the other {len(market['on']) - len(sent['on'])} lines sent in {len(more)} more parts.")
        except Exception as e:
            log(f"The auction house was not sent to your phone ({e}).")
    data = load(kit)
    data["links"].update({k: base_url(data) + v for k, v in (out.get("links") or {}).items()})
    data["synced"] = int(time.time())
    save(data, kit)
    results = out.get("results") or {}
    if for_phone:
        return results                       # (quietly: the phone's cards, not the pages; deleted characters wait for a full sync)
    for name, res in results.items():
        log(f"{name}: " + ("on your character page" if res == "ok" else
                           "on the Silver memorial, for good" if res == "kept on the memorial" else res))
    # (2026-11-25, the user: deleted characters stayed on the armory) a full sync takes down the cards of characters
    # that are gone from this world; an older armory server sends no "yours" and nothing happens
    gone = [n for n in (out.get("yours") or []) if still_here is not None and str(n).lower() not in still_here]
    if gone:
        try:
            removed = call(data, "/armory/api/sync", {"cards": [], "remove": gone[:40]})
            for name, res in (removed.get("results") or {}).items():
                log(f"{name}: " + ("kept on the Silver memorial (the character was deleted)" if res == "kept on the memorial"
                                   else "taken off the armory (the character was deleted)"))
                results[name] = res
                if res != "kept on the memorial":               # (a memorial card keeps its link in the launcher)
                    data["links"].pop(name, None)
                    data["visibility"].pop(name, None)
            save(data, kit)
        except Exception as e:
            log(f"Deleted characters could not be taken off the armory ({e}).")
    return results


def pair(kit=HERE):
    data = load(kit)
    out = call(data, "/armory/api/pair", {})
    if out.get("error") or not out.get("code"):
        raise RuntimeError(out.get("error") or "no code")
    data["paired"] = True
    save(data, kit)
    return out["code"]


def unpair(kit=HERE):
    data = load(kit)
    call(data, "/armory/api/unpair", {})
    data["paired"] = False
    save(data, kit)


# ----------------------------------------------------------------------------------------------- the phone's catches
# (2026-12-04, Quaiton: "the delivery box will be a challenge, I'm already at 140 items"; Hurami: yes to putting them
# away) what the app sends home goes into the Mog House storage first, where there is room: the Mog Safe, the Mog
# Locker (when rented), then the Mog Sack, Mog Case and Mog Satchel. Never the inventory (the bags you fight with) and
# never a Rare item (the game allows one; the delivery box asks first). Only what doesn't fit goes to the delivery box.
# The launcher takes the reports in at PLAY before the servers start, so the game never holds these rows in memory.
STASH_ORDER = ((1, "safe"), (4, "locker"), (6, "sack"), (7, "case"), (5, "satchel"))
STASH_NAMES = {1: "Mog Safe", 4: "Mog Locker", 5: "Mog Satchel", 6: "Mog Sack", 7: "Mog Case"}
RARE = 0x8000
last_put = {}               # {container: items} of the last deliver(), for the log line
last_trove = [0]            # how many of the last deliver() went into XITrove
EX = 0x4000


VANADIEL_EPOCH = 1009810800         # earth_time.h: the Vana'diel epoch, in Unix seconds


def locker_open(cur, charid, now=None):
    """True while the character's Mog Locker lease runs (the game lets it be opened)."""
    try:
        row = _one(cur, "SELECT value FROM char_vars WHERE charid = ? AND varname = 'mog-locker-expiry-timestamp'", (charid,))
    except Exception:                  # no char_vars table (a stand-in database): no lease to read
        return False
    expiry = int(row[0]) if row and row[0] is not None else 0
    return expiry > 0 and expiry > int((time.time() if now is None else now) - VANADIEL_EPOCH)


def stash(cur, charid, stacks, sizes, flags):
    """Puts what fits into the Mog House storage; returns {item: how many} still to deliver. Fills last_put."""
    last_put.clear()
    if not _has(cur, "char_storage"):
        return stacks
    row = _one(cur, "SELECT safe, locker, sack, `case`, satchel FROM char_storage WHERE charid = ?", (charid,))
    if not row:
        return stacks
    room = dict(zip((1, 4, 6, 7, 5), (int(v or 0) for v in row)))
    # (2026-12-14, Miraglyth) the Mog Locker keeps its size after the rent runs out, but the game only opens it while the
    # lease runs ("mog-locker-expiry-timestamp", seconds since the Vana'diel epoch, charutils::hasMogLockerAccess):
    # catches put there after that could not be reached. Without a running lease the locker is skipped.
    if not locker_open(cur, charid):
        room[4] = 0
    left = dict(stacks)
    for loc, _col in STASH_ORDER:
        size = min(80, room.get(loc, 0))
        if size <= 0:
            continue
        held = _all(cur, "SELECT slot, itemId, quantity FROM char_inventory WHERE charid = ? AND location = ?", (charid, loc))
        used = {int(slot) for slot, _i, _q in held}
        for item in list(left):
            count = left[item]
            if count <= 0 or int(flags.get(item, 0)) & RARE:
                continue
            if sizes[item] > 1:                       # top up the stacks already there
                for slot, have_item, qty in held:
                    if count <= 0:
                        break
                    if int(have_item) == item and int(qty) < sizes[item]:
                        add = min(count, sizes[item] - int(qty))
                        cur.execute("UPDATE char_inventory SET quantity = quantity + ? WHERE charid = ? AND location = ? AND slot = ?",
                                    (add, charid, loc, int(slot)))
                        count -= add
                        last_put[loc] = last_put.get(loc, 0) + add
            slot = 1
            while count > 0:
                while slot <= size and slot in used:
                    slot += 1
                if slot > size:
                    break
                q = min(count, sizes[item])
                cur.execute("INSERT INTO char_inventory (charid, location, slot, itemId, quantity) VALUES (?, ?, ?, ?, ?)",
                            (charid, loc, slot, item, q))
                used.add(slot)
                count -= q
                last_put[loc] = last_put.get(loc, 0) + q
            left[item] = count
    return {i: n for i, n in left.items() if n > 0}


def put_away_text():
    """ "3 in the Mog Safe, 2 in the Mog Sack" for the log, from the last deliver()."""
    return ", ".join(f"{n} in the {STASH_NAMES[loc]}" for loc, n in last_put.items() if n)


def deliver(cur, charid, name, stacks, sender, storage=True, trove=None, seq="f"):
    """{item: how many} home: the Mog House storage where there is room (storage=True), the rest into the delivery box,
    in stacks, as mail from `sender`. Returns how many in all.
    trove (2026-12-12, FalconX51; Hurami: "straight to the trove for those that have it"): the report's id when XITrove
    is switched on. Everything that is not Rare or Exclusive then goes into the character's trove first (app_trove.put),
    and only what the trove has no room for takes the old way. seq: what starts the trove's request ids for each item
    (one report's deliveries of the same item need different ones, or the second goes the old way)."""
    stacks = {int(i): int(n) for i, n in stacks.items() if int(n) > 0}
    last_put.clear()
    last_trove[0] = 0
    if not stacks:
        return 0
    marks = ",".join("?" * len(stacks))
    try:
        rows = _all(cur, f"SELECT itemid, stackSize, flags FROM item_basic WHERE itemid IN ({marks})", list(stacks))
    except Exception:                         # (a stand-in database without the flags column)
        rows = [(r[0], r[1], 0) for r in _all(cur, f"SELECT itemid, stackSize FROM item_basic WHERE itemid IN ({marks})", list(stacks))]
    sizes = {int(r[0]): max(1, int(r[1])) for r in rows}
    flags = {int(r[0]): int(r[2] or 0) for r in rows}
    total = sum(n for i, n in stacks.items() if i in sizes)
    if trove is not None:
        import app_trove
        try:
            import launcher_core as _core
            room = int(getattr(_core, "XITROVE_CAPACITY", 1000))
        except Exception:
            room = 1000
        # (a failure in here stops the whole report, as app_trove.take's does: the caller rolls back and the report is
        #  taken again at the next PLAY, so nothing is ever in the trove and in the delivery box at once)
        for item in sorted(stacks):
            if item in sizes and not int(flags.get(item, 0)) & (RARE | EX):
                went = app_trove.put(cur, charid, item, stacks[item], sizes[item], trove, f"{seq}{item}", room)
                stacks[item] -= went
                last_trove[0] += went
        stacks = {i: n for i, n in stacks.items() if n > 0}
    if storage:
        stacks = stash(cur, charid, {i: n for i, n in stacks.items() if i in sizes}, sizes, flags)
    # (the server's own trigger, delivery_box_insert, numbers incoming items from slot 8 up: they wait there
    # until the box has room, like mail from another player)
    slot = int((_one(cur, "SELECT IFNULL(MAX(slot) + 1, 8) FROM delivery_box WHERE charid = ? AND box = 1", (charid,)) or [8])[0])
    sent = 0
    for item, count in stacks.items():
        if item not in sizes:
            continue                          # not an item of this server
        sent += count
        # (2026-11-26, Frost: 200 catches came as 200 deliveries) the phone reports a few catches at a time,
        # and each report used to start its own stacks. The stacks of this item that still wait in the box
        # are filled up first; only what is left over starts a new one.
        if sizes[item] > 1:
            for waiting, held in _all(cur, "SELECT slot, quantity FROM delivery_box WHERE charid = ? AND box = 1 AND itemid = ? "
                                           "AND itemsubid = 0 AND sender = ? AND quantity < ? ORDER BY slot",
                                      (charid, item, sender, sizes[item])):
                if count <= 0:
                    break
                add = min(count, sizes[item] - int(held))
                cur.execute("UPDATE delivery_box SET quantity = quantity + ? WHERE charid = ? AND box = 1 AND slot = ?",
                            (add, charid, int(waiting)))
                count -= add
        while count > 0:
            q = min(count, sizes[item])
            cur.execute("INSERT INTO delivery_box (charid, charname, box, slot, itemid, itemsubid, quantity, senderid, sender) "
                        "VALUES (?, ?, 1, ?, ?, 0, ?, 0, ?)", (charid, name[:15], slot, item, q, sender))
            slot += 1
            count -= q
    return total


def where_text(count):
    """ "in the delivery box" / "3 in the Mog Safe, 2 in the delivery box" for `count` items of the last deliver()."""
    put = sum(last_put.values())
    box = max(0, count - put - last_trove[0])
    parts = ([f"{last_trove[0]} in XITrove"] if last_trove[0] else []) + ([put_away_text()] if put else [])
    if box:
        parts.append(f"{box} in the delivery box" if parts else "in the delivery box")
    return ", ".join(parts) if parts else "in the delivery box"


def _trove_on(kit=HERE):
    """(2026-12-08) XITrove is switched on in the launcher: the app also uses the trove (app_trove.py)."""
    try:
        import app_trove
        return app_trove.switched_on(kit)
    except Exception:
        return False


def _from_trove(cur, charid, item, count, report_id, seq):
    """Takes what the bags did not have out of the character's XITrove (app_trove.take). Returns how many."""
    import app_trove
    return app_trove.take(cur, charid, item, count, report_id, seq)


def apply_craft(cur, charid, name, craft, trove=False, report_id=None):
    """(2026-12-03) One report of Craftzilla's crafting into the database; returns the line for the log.
    - the character's own materials used: out of the carried bags first, then wherever else they are (never what is
      worn, never gil). What is no longer there (used in the game since) is let go: nothing else is held back for it;
    - gil spent in the app's shop (never below 0);
    - the results: the Mog House storage where there is room, the rest the delivery box, from "Craftzilla" (deliver);
    - skill: up to the guild rank's cap, as the server would; a negative amount is the specialization rule's."""
    worn = {(int(c), int(s)) for c, s in _all(cur, "SELECT containerid, slotid FROM char_equip WHERE charid = ?", (charid,))}
    gone = 0
    for ui, u in enumerate(craft.get("used") or []):
        item, left = int(u.get("item", 0) or 0), int(u.get("count", 0) or 0)
        if not item or item == GIL:
            continue
        rows = [(int(loc), int(slot), int(qty)) for loc, slot, qty in
                _all(cur, "SELECT location, slot, quantity FROM char_inventory WHERE charid = ? AND itemId = ?", (charid, item))
                if (int(loc), int(slot)) not in worn]
        rows.sort(key=lambda r: (r[0] not in CARRIED, r[0], r[1]))
        for loc, slot, qty in rows:
            if left <= 0:
                break
            take = min(left, qty)
            if take >= qty:
                cur.execute("DELETE FROM char_inventory WHERE charid = ? AND location = ? AND slot = ?", (charid, loc, slot))
            else:
                cur.execute("UPDATE char_inventory SET quantity = quantity - ? WHERE charid = ? AND location = ? AND slot = ?",
                            (take, charid, loc, slot))
            left -= take
        if left > 0 and trove and report_id is not None:          # (2026-12-08) then the trove's, XITrove on
            left -= _from_trove(cur, charid, item, left, report_id, f"c{ui}")
        gone += max(0, left)
    # (2026-12-06, notsensible) gil from results sold in the app: added before what was spent is taken (the app lets it
    # be spent at once), never above the game's 999,999,999
    earned = max(0, int(craft.get("earned", 0) or 0))
    if earned:
        g = _one(cur, "SELECT quantity FROM char_inventory WHERE charid = ? AND location = 0 AND slot = 0 AND itemId = ?", (charid, GIL))
        if g is not None:
            cur.execute("UPDATE char_inventory SET quantity = ? WHERE charid = ? AND location = 0 AND slot = 0 AND itemId = ?",
                        (min(999999999, int(g[0]) + earned), charid, GIL))
    spent = max(0, int(craft.get("gil", 0) or 0))
    if spent:
        g = _one(cur, "SELECT quantity FROM char_inventory WHERE charid = ? AND location = 0 AND slot = 0 AND itemId = ?", (charid, GIL))
        if g is not None:
            cur.execute("UPDATE char_inventory SET quantity = ? WHERE charid = ? AND location = 0 AND slot = 0 AND itemId = ?",
                        (max(0, int(g[0]) - spent), charid, GIL))
    made = deliver(cur, charid, name, {int(m.get("item", 0) or 0): int(m.get("count", 0) or 0)
                                      for m in craft.get("made") or [] if int(m.get("item", 0) or 0) not in (0, GIL)}, CRAFT_SENDER)
    made_where = where_text(made)
    ups = []
    for craft_name, change in (craft.get("skills") or {}).items():
        skill, change = CRAFT_IDS.get(craft_name), int(change or 0)
        if not skill or not change:
            continue
        row = _one(cur, "SELECT value, `rank` FROM char_skills WHERE charid = ? AND skillid = ?", (charid, skill))
        value, rank = (int(row[0]), int(row[1])) if row else (0, 0)
        new = max(0, min(value + change, max(value, (rank + 1) * 100))) if change > 0 else max(0, value + change)
        if new == value:
            continue
        if row:
            cur.execute("UPDATE char_skills SET value = ? WHERE charid = ? AND skillid = ?", (new, charid, skill))
        else:
            cur.execute("INSERT INTO char_skills (charid, skillid, value, `rank`) VALUES (?, ?, ?, 0)", (charid, skill, new))
        ups.append(f"{craft_name} {'+' if new > value else '-'}{abs(new - value) / 10:.1f} (now {new / 10:.1f})")
    n = int(craft.get("n", 0) or 0)
    return (f"Craftzilla: {n} craft{'s' if n != 1 else ''} on your phone"
            + (f", {made} item{'s' if made != 1 else ''} {made_where}" if made else "")
            + (", " + ", ".join(ups) if ups else "")
            + (f", sold for {earned} gil" if earned else "")
            + (f", gil -{spent}" if spent else "")
            + (f" ({gone} material{'s' if gone != 1 else ''} had already left your bags)" if gone else "") + ".")


def market_fees():
    """(2026-12-09, app 2.0) The auction house fees as this kit runs them (launcher_core writes AH_LIST_LIMIT = 0: no limit)."""
    import launcher_market as mk
    return dict(mk.FEES, AH_LIST_LIMIT=0)


def apply_reports(conn, reports, log=print, trove=False, news=None):
    """Take the phone's fishing reports into the database (the characters must be logged out). Returns the ids done.
    trove (2026-12-08): XITrove is on, so bait and Craftzilla materials the bags no longer have come out of the trove.
    news (2026-12-09, app 2.0): a list that gets [time, character, line] for each auction house order, for the phone."""
    done = []
    cur = conn.cursor()
    try:
        home = {name.lower(): charid for charid, name in home_characters(conn)}
        for rep in reports:
            charid = home.get(str(rep.get("char", "")).lower())
            if not charid:
                log(f"{rep.get('char')}: not here (or away visiting) - the phone's catches wait for the next PLAY.")
                continue
            name = str(rep["char"])
            # fishing skill, up to the cap of the character's guild rank (the server's own rule)
            gained = max(0, int(rep.get("skill", 0) or 0))
            applied, capped_at = 0, None
            if gained:
                row = _one(cur, "SELECT value, `rank` FROM char_skills WHERE charid = ? AND skillid = ?", (charid, FISHING))
                value, rank = (int(row[0]), int(row[1])) if row else (0, 0)
                new = min(value + gained, (rank + 1) * 100)
                # (2026-12-02, Kluze, Frost, Bleekers: the app shows more fishing skill than the game) say what was really
                # added, and when the guild rank's cap held some of it back
                applied = max(0, new - value)
                if applied < gained:
                    capped_at = (rank + 1) * 10
                if row:
                    cur.execute("UPDATE char_skills SET value = ? WHERE charid = ? AND skillid = ?", (new, charid, FISHING))
                else:
                    cur.execute("INSERT INTO char_skills (charid, skillid, value, `rank`) VALUES (?, ?, ?, 0)", (charid, FISHING, new))
            # gil: bait bought on the phone, gil fished up (Craftzilla's shop: apply_craft, below)
            delta = int(rep.get("gilFound", 0) or 0) - int(rep.get("gil", 0) or 0)
            if delta:
                g = _one(cur, "SELECT quantity FROM char_inventory WHERE charid = ? AND location = 0 AND slot = 0 AND itemId = ?", (charid, GIL))
                if g is not None:
                    cur.execute("UPDATE char_inventory SET quantity = ? WHERE charid = ? AND location = 0 AND slot = 0 AND itemId = ?",
                                (max(0, int(g[0]) + delta), charid, GIL))
            # the character's own bait used on the phone
            for bi, b in enumerate(rep.get("bait") or []):
                left = int(b.get("count", 0) or 0)
                for loc, slot, qty in _all(cur, "SELECT location, slot, quantity FROM char_inventory WHERE charid = ? AND itemId = ? "
                                                "ORDER BY location, slot", (charid, int(b["item"]))):
                    if left <= 0:
                        break
                    take = min(left, int(qty))
                    if take >= int(qty):
                        cur.execute("DELETE FROM char_inventory WHERE charid = ? AND location = ? AND slot = ?", (charid, loc, slot))
                    else:
                        cur.execute("UPDATE char_inventory SET quantity = quantity - ? WHERE charid = ? AND location = ? AND slot = ?",
                                    (take, charid, loc, slot))
                    left -= take
                if left > 0 and trove:                    # (2026-12-08) then the trove's, XITrove on
                    left -= _from_trove(cur, charid, int(b["item"]), left, rep["id"], f"b{bi}")
            # (2026-11-25) Tetra Master on the phone: gil won (above, in gilFound) and cards that went up a class
            tm = rep.get("tetra") or {}
            upgraded = 0
            for u in tm.get("upgrades") or []:
                uid, cid, kind = int(u.get("uid", 0) or 0), int(u.get("id", 0) or 0), str(u.get("type", ""))
                if kind not in ("X", "A") or not 1 <= uid <= 200:
                    continue
                row = _one(cur, "SELECT value FROM char_vars WHERE charid = ? AND varname = ?", (charid, f"TM_A{uid}"))
                if not row or int(row[0]) % 256 + 256 * (int(row[0]) // 262144) != cid:   # the whole id (2026-12-12)
                    continue                          # that card was sold or changed in the game since
                a = int(row[0])
                old = TM_TYPES[(a // 65536) % 4]
                if TM_TYPES.index(kind) > TM_TYPES.index(old):
                    a = (a % 65536) + 65536 * TM_TYPES.index(kind) + 262144 * (a // 262144)  # keeps a monster card's high id bits
                    cur.execute("UPDATE char_vars SET value = ? WHERE charid = ? AND varname = ?", (a, charid, f"TM_A{uid}"))
                    upgraded += 1
            # (2026-11-29) online Tetra Master matches finished in the app: counted in TM_PVP (20 earn a mount in the game)
            pvp = max(0, int(tm.get("pvp", 0) or 0))
            if pvp:
                row = _one(cur, "SELECT value FROM char_vars WHERE charid = ? AND varname = 'TM_PVP'", (charid,))
                if row:
                    cur.execute("UPDATE char_vars SET value = value + ? WHERE charid = ? AND varname = 'TM_PVP'", (pvp, charid))
                else:
                    cur.execute("INSERT INTO char_vars (charid, varname, value) VALUES (?, 'TM_PVP', ?)", (charid, pvp))
            # the catches, in stacks, into the delivery box
            stacks = {}
            for c in rep.get("catches") or []:
                item = int(c.get("item", 0) or 0)
                if item and item != GIL:
                    stacks[item] = stacks.get(item, 0) + int(c.get("count", 0) or 0)
            fish_where = where_text(deliver(cur, charid, name, stacks, SENDER, trove=rep["id"] if trove else None))
            # (2026-12-03) Craftzilla: crafting done in the app
            craft_note = apply_craft(cur, charid, name, rep.get("craft"), trove, rep["id"]) if rep.get("craft") else ""
            fish = sum(int(c.get("count", 0) or 0) for c in rep.get("catches") or [] if int(c.get("item", 0) or 0) != GIL)
            if craft_note:
                log(f"{name}: {craft_note}")
            # (2026-12-09, app 2.0) the auction house: buys and sells sent from the phone, with the game's rules
            market_lines = []
            if rep.get("market"):
                import launcher_market as mk
                hc = _one(cur, "SELECT value FROM char_vars WHERE charid = ? AND varname = '[HC]Mode'", (charid,))
                names_here = {}

                def _name(i):
                    if i not in names_here:
                        names_here.update(item_names(cur, [i]))
                    return names_here.get(i, f"Item {i}")
                # (2026-12-13, Hasuko: "App is also eating AH items"; koaka_koala: Craftzilla didn't see what the app
                #  bought) with XITrove on, a sell from the phone's XITrove bag comes out of the trove (it used to be
                #  taken from the Inventory), and what is bought goes into the trove first, as the catches do, where
                #  Craftzilla sees it; without the trove it goes to the Mog House storage or the delivery box as before
                tv = None
                if trove:
                    import app_trove
                    rid = rep["id"]
                    tv = {"count": lambda i: app_trove.counts(cur, charid, {int(i)}).get(int(i), 0),
                          "take": lambda i, k, seq: app_trove.take(cur, charid, int(i), int(k), rid, seq),
                          "put": lambda i, k, seq: deliver(cur, charid, name, {int(i): int(k)}, "Auction House",
                                                           storage=True, trove=rid, seq=seq)}
                bought = [0]

                def _deliver(c, cid, n, stacks):
                    bought[0] += 1
                    return deliver(c, cid, n, stacks, "Auction House", trove=rep["id"] if trove else None, seq=f"m{bought[0]}.")
                market_lines = mk.apply(cur, charid, name, rep["market"], _deliver,
                                        _name, market_fees(), int(hc[0]) if hc else 0, trove=tv)
                for line in market_lines:
                    log(f"{name}: {line}")
                    if news is not None:
                        news.append([int(time.time()), name, line])
            if market_lines and not fish and not gained and not tm and not delta and not craft_note:
                pass                                      # (auction house orders alone: their own lines say it all)
            elif craft_note and not fish and not gained and not tm and not delta:
                pass                                      # (a report of crafting alone: its own line says it all)
            elif tm and tm.get("pvp") and not fish and not gained and not tm.get("wins") and not upgraded and delta <= 0:
                log(f"{name}: {pvp} online Tetra Master match{'es' if pvp != 1 else ''} counted.")
            elif tm and not fish and not gained:
                wins = int(tm.get("wins", 0) or 0)
                log(f"{name}: Tetra Master on your phone, {wins} win{'s' if wins != 1 else ''}"
                    + (f", gil +{delta}" if delta > 0 else "")
                    + (f", {upgraded} card{'s' if upgraded != 1 else ''} up a class" if upgraded else "") + ".")
            else:
                log(f"{name}: {fish} catch{'es' if fish != 1 else ''} from your phone {fish_where}"
                    + (f", fishing +{applied / 10:.1f} (now {new / 10:.1f})" if gained else "")
                    + (f" - the rest of the phone's +{gained / 10:.1f} is held back by your guild rank's cap of {capped_at}"
                       if capped_at is not None else "")
                    + (f", gil {'+' if delta > 0 else ''}{delta}" if delta else "") + ".")
            done.append(str(rep["id"]))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
    return done


def fish(cfg, kit=HERE, log=print):
    """Fetch the phone's reports, take them in, tell the armory. A report is never taken in twice."""
    data = load(kit)
    out = call(data, "/armory/api/fish")
    if out.get("error"):
        raise RuntimeError(out["error"])
    reports = [r for r in out.get("reports") or [] if str(r.get("id")) not in set(data.get("applied", []))]
    already = [str(r.get("id")) for r in out.get("reports") or [] if str(r.get("id")) in set(data.get("applied", []))]
    done = []
    if reports:
        conn = connect(cfg)
        try:
            news = []
            done = apply_reports(conn, reports, log, _trove_on(kit), news)
        finally:
            conn.close()
        data = load(kit)
        data["applied"] = (data.get("applied", []) + done)[-500:]          # kept first: a lost answer can't apply it twice
        if news:
            data["market_news"] = (data.get("market_news", []) + news)[-60:]   # (app 2.0) shown on the phone
        save(data, kit)
    if done or already:
        call(data, "/armory/api/fish/done", {"ids": done + already})
    return len(done)


# ----------------------------------------------------------------------------------------------- command line
def _main(argv):
    with open(os.path.join(HERE, "config.json"), encoding="utf-8-sig") as handle:
        cfg = json.load(handle)
    what = argv[1] if len(argv) > 1 else "status"
    data = load()
    try:
        if what == "sync":
            if not data.get("sync") and "--now" not in argv:
                return 0
            results = sync(cfg)
            ok = sum(1 for r in results.values() if r == "ok")
            print(f"character pages: {ok} character(s) synced to xiforever.com" if ok else "character pages: nothing synced")
        elif what == "fish":
            # (2026-12-13, Hasuko, Amikron) before anything else, with XITrove on: the trove stacks the app or a venture
            # made before v0.4.25 lacked their extra bytes and showed as invalid data. Mended once, paired or not.
            if _trove_on():
                try:
                    import app_trove
                    conn = connect(cfg)
                    try:
                        app_trove.repair_world(conn)
                    finally:
                        conn.close()
                except Exception as e:
                    print(f"XITrove: the app's stacks were not mended ({e})", file=sys.stderr)
            if not data.get("paired"):
                return 0
            n = fish(cfg)
            if n:
                print(f"phone fishing: {n} trip(s) taken in")
            try:                              # (the app's cards as they are now: gear, rods, bait, skill)
                sync(cfg, for_phone=True)
            except (OSError, RuntimeError, urllib.error.URLError, ValueError) as e:
                print(f"phone cards: not updated ({e})", file=sys.stderr)
            # (2026-12-14) the Crystal Boy in the app: its saves and play time in, the PC's saves out
            try:
                import launcher_crystalboy_sync as cbs
                conn = connect(cfg)
                try:
                    cbs.sync(cfg, conn, home_characters(conn), call, load(), log=print)
                finally:
                    conn.close()
            except Exception as e:
                print(f"Crystal Boy saves: not synced ({e})", file=sys.stderr)
        elif what == "pair":
            print(pair())
        elif what == "unpair":
            unpair()
            print("Every phone paired with this launcher was forgotten.")
        else:
            print(json.dumps({k: v for k, v in data.items() if k != "key"}, indent=1))
    except (OSError, RuntimeError, urllib.error.URLError) as e:
        print(f"{what}: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))
