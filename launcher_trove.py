#!/usr/bin/env python3
"""XITrove safety for the launcher (M3): the one place where the kit decides whether an operation may replace
character or warehouse data.

XITrove (server module modules/custom/cpp/xitrove.cpp) keeps items of an account outside the characters' inventories.
Everything in the launcher that puts an older copy of a character or of the whole database back could bring an item
back that is now in the trove, or lose one that was taken out of it. This module is called INSIDE the functions that
do such writing (launcher_passport.py, server_update.py, the backup paths), not in the windows in front of them.

  Character replacement (restore a backup, load a carry file by hand or at start, come home from a co-op visit):
      guard_replace / guard_new - the nine-row rule of the M3 design, checked before the first row is changed.
  Whole-database backups:
      dump_database - one consistent dump, a manifest written last; a dump without its manifest is incomplete.
  Whole-world restore:
      restore_world - read the backup into a NEW MariaDB data folder beside the one in use, validate and finalize it
                      there (new world epoch), then exchange the two folders by two renames. Nothing that changes
                      anything is sent to the database in use; its folder is kept until the operator removes it.
      recover / rollback_world - after an interruption: continue from what is on disk, or put the folder of before
                      back. While the journal exists nothing starts and nothing loads.
      discard_previous - the operator's removal of the folder a finished restore set aside.
  Before the servers start:
      preflight - may XITrove be on for this start?
  Operator, offline:
      inspect, verified_unlock (python launcher_trove.py inspect|unlock|status|recover|rollback|discard-previous ...)

What is and is not promised is written at each function. Three things in one place:
  * A generation token ('[WH]gen' / warehouse_char.gen) is a random number 1..2,000,000,000. Equal values mean "the
    same state of the same trove" except for a chance of 1 in 2,000,000,000 per comparison. It is a consistency check on
    a database the player owns, not a security boundary.
  * Whoever changes the database by hand (SQL, the server's tools/dbtool.py) is outside all of this; the server's own
    restore fence is then the only protection.
  * The kit runs MariaDB with innodb_flush_log_at_trx_commit=2: a power loss can lose about the newest second of
    commits (whole transactions). Nothing here changes that setting. restore_world stops the new database cleanly
    (twice) before the folders are exchanged, so that its own result is on disk first.
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time

IS_WINDOWS = os.name == "nt"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# the kit folder (as launcher_core.KIT_DIR: next to the program when packaged; the tests point this at a temporary folder)
KIT_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))

TABLES = ("warehouse_account", "warehouse_item", "warehouse_char", "warehouse_log")
ADMIN_TABLE = "warehouse_admin"
# Merge Stacks (2026-12-03): what a merge did to each stored stack, written by the map server with the merge. A world from
# before Merge Stacks has no such table, and XITrove is complete without it (TABLES above); where it exists it is part of
# the world like the others: it must be InnoDB, and backups and the whole-world restore carry it like every table.
MERGE_TABLE = "warehouse_merge"
# Squad bags (2026-12-03): the stacks in the bags of squad mates, kept by the map server beside the trove's own rows. As
# with the merge table: a world from before squad bags has no such table and is complete without it; where it exists it
# must be InnoDB, and backups and the whole-world restore carry it like every table.
BAG_TABLE = "warehouse_squad_item"
OPTIONAL_TABLES = (MERGE_TABLE, BAG_TABLE)
# The kinds of row the map server writes to warehouse_log. A transfer moves an item between a character's inventory and
# storage (the trove: put, take; a squad mate's bag: bput, btake) and draws that character's token anew. The others
# change stored rows only: merge (Merge Stacks), bmove (between the trove and a bag), use (a mate ate, drank or took a
# medicine), badd (a trade to a mate, or what it carried before bag mode), brescue (stacks of a removed mate, to the trove).
TRANSFER_OPS = ("put", "take", "bput", "btake")
BAG_OPS = ("bput", "btake", "bmove", "use", "badd", "brescue")
GEN_VAR = "[WH]gen"
EPOCH_VARS = ("[XITrove]WorldA", "[XITrove]WorldB")       # the same two names as in xitrove.cpp (EpochVarA / EpochVarB)
MAX_EPOCH_PART = 2147483646                               # ... and the same range (MaxEpochPart)
BOT_ACCOUNT_BASE = 21000000                               # launcher_passport.BOT_ACCOUNT_BASE / bots.cpp
TEST_ACCOUNT_BASE = 20000000                              # the server's test engine
AWAY_LOGIN = "coopaway"                                   # launcher_passport.AWAY_LOGIN

JOURNAL = "xitrove-restore.journal"
EPOCH_LOG = "xitrove-epochs.log"
RESTORE_LOG = "xitrove-restores.log"
MANIFEST_EXT = ".manifest.json"
MANIFEST_FORMAT = 1
SERVER_PROGRAMS = ("xi_map", "xi_world", "xi_connect", "xi_search", "xi_profile")

# tables that must be InnoDB in a backup that is restored: everything a character, an account or an item lives in
ITEM_TABLES = ("chars", "char_inventory", "char_vars", "char_equip", "char_storage", "accounts", "delivery_box",
               "auction_house", "server_variables")

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1", "")           # db_host values that mean "this computer"

ADMIN_DDL = ("CREATE TABLE IF NOT EXISTS `warehouse_admin` (`id` bigint(20) unsigned NOT NULL AUTO_INCREMENT, "
             "`at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP, `accid` int(10) unsigned NOT NULL DEFAULT 0, "
             "`action` varchar(32) NOT NULL, `detail` text NOT NULL, `state_before` text DEFAULT NULL, "
             "`state_after` text DEFAULT NULL, `operator` varchar(64) NOT NULL DEFAULT '', PRIMARY KEY (`id`), "
             "KEY `accid_id` (`accid`, `id`)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci")
META_DDL = ("CREATE TABLE IF NOT EXISTS `coop_meta` (`k` VARCHAR(32) NOT NULL, `v` TEXT NOT NULL, PRIMARY KEY (`k`)) "
            "ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci")      # launcher_passport.DDL[0]


class TroveRefusal(Exception):
    """An operation that XITrove's safety rules do not allow. `code` names the rule; str() is for the player."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Interrupted(Exception):
    """Test only: stands for the launcher dying at a named step (nothing is cleaned up after it)."""


# ---------------------------------------------------------------------------------------------------------------------
# Running SQL: through an open cursor (launcher_passport's connection) or through the kit's MariaDB command-line client
# (no Python database driver needed - the backup paths must work on installations without one).
# A runner is q(sql, params=()) -> list of row tuples. Values from the command-line client are text (None for NULL).
# ---------------------------------------------------------------------------------------------------------------------
def cursor_runner(cur):
    def q(sql, params=()):
        cur.execute(sql, tuple(params))
        return [tuple(r) for r in cur.fetchall()] if cur.description else []
    return q


def _literal(value):
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    text = str(value)
    if "\x00" in text:
        raise ValueError("a NUL in an SQL value")
    return "'" + text.replace("\\", "\\\\").replace("'", "''") + "'"


def _bind(sql, params):
    parts = sql.split("?")
    if len(parts) - 1 != len(params):
        raise ValueError("placeholders and values do not match")
    out = [parts[0]]
    for value, rest in zip(params, parts[1:]):
        out.append(_literal(value))
        out.append(rest)
    return "".join(out)


def _unescape(field):
    if field == "NULL":
        return None
    if "\\" not in field:
        return field
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t", "0": "\x00", "\\": "\\"}.get(m.group(1), m.group(1)), field)


def _client(cfg, name):
    """A MariaDB program of the kit's own package (the same choice the other launcher files make)."""
    if cfg.get("mariadb_dir"):
        import launcher_setup
        return launcher_setup.mariadb_cmd(cfg["mariadb_dir"], name), (None if IS_WINDOWS else launcher_setup.mariadb_env(cfg["mariadb_dir"]))
    return [shutil.which(name) or name], None


def _login(cfg, root=False):
    if root:
        import launcher_setup
        try:
            return "root", launcher_setup.portable_keys(cfg)["root"]
        except (OSError, ValueError, KeyError) as e:
            raise TroveRefusal("no-root", "This needs the kit's own database (its administrator password was not found).") from e
    return cfg["db_user"], cfg["db_pass"]


def _client_args(cfg, root=False):
    """Where and as whom a MariaDB program connects. The password is NOT among the arguments (a command line can be
    read by other programs of the same PC and ends up in process listings and logs): it goes in the program's
    environment, see _client_env."""
    user, _password = _login(cfg, root)
    return [f"--host={cfg.get('db_host', '127.0.0.1')}", f"--port={int(cfg.get('db_port', 3306))}", f"--user={user}"]


def _client_env(cfg, root=False, env=None):
    """The environment for a MariaDB program of this module: the given one (or this process's), plus the password in
    MYSQL_PWD - which every MariaDB command-line program reads when it is given no password option."""
    out = dict(os.environ if env is None else env)
    out["MYSQL_PWD"] = str(_login(cfg, root)[1] or "")
    return out


def _stderr(result):
    """A program's error text without the client's notice about the password coming from the environment."""
    lines = [line for line in _text(getattr(result, "stderr", None)).splitlines() if "ssl-verify-server-cert" not in line]
    return "\n".join(lines).strip()


def run_sql(cfg, text, database=None, root=False, run=subprocess.run, stdin_file=None, timeout=3600):
    """Runs SQL text (or a file) through the command-line client, stopping at the first error. Returns the output."""
    tool, env = _client(cfg, "mariadb")
    # --skip-reconnect: if the connection is lost the client stops; it must never carry on in a new session (which would
    # have lost the session settings a dump sets, and would hide that statements were skipped)
    cmd = tool + _client_args(cfg, root) + ["--batch", "--skip-column-names", "--default-character-set=utf8mb4", "--skip-reconnect"]
    if database:
        cmd.append(database)
    extra = {"env": _client_env(cfg, root, env)}
    for attempt in range(1 + CONNECT_RETRIES):
        if stdin_file is not None:
            with open(stdin_file, "rb") as handle:
                result = run(cmd, stdin=handle, capture_output=True, creationflags=NO_WINDOW, timeout=timeout, **extra)
        else:
            result = run(cmd, input=text.encode("utf-8"), capture_output=True, creationflags=NO_WINDOW, timeout=timeout, **extra)
        # The one failure that is tried again: the connection could not be OPENED because the attempt timed out
        # (client error 2002 with the system's time-out code). Seen several times on a test PC with the database
        # running and answering before and after; cause not found. Nothing was sent in that case - the client never
        # got as far as the first line of its input - so trying again cannot run anything twice (see
        # _connect_timed_out for how that is told). A database that is not running answers with "refused", not with
        # a time-out, and is not tried again; nor is any error after the connection stood.
        if result.returncode == 0 or attempt == CONNECT_RETRIES or not _connect_timed_out(result):
            break
        connect_retried.append((time.strftime("%Y-%m-%d %H:%M:%S"), database or "", attempt + 1))
    if result.returncode != 0:
        raise RuntimeError(_stderr(result)[-600:] or "SQL failed")
    return _text(result.stdout)


CONNECT_RETRIES = 2                                        # further attempts after a connection attempt that timed out
connect_retried = []                                       # (when, database, attempt) of each such further attempt - for diagnostics


def _connect_timed_out(result):
    """Did this client call fail because its FIRST connection could not be opened in time - before it read a line of
    its input? Then, and only then, nothing was sent. All of this must hold:
      * the client printed nothing on its output;
      * its whole error text is one line, the client's own "can't connect" (2002) with the system's time-out code
        (10060 on Windows, 110 elsewhere);
      * that line does NOT say "at line N". The client adds "at line N" to every error it reports once it has read
        input - also to a connection it opens later because the input told it to (its \\r command); measured with the
        kit's client: such a failure reads "ERROR 2002 (HY000) at line 3: Can't connect ...", and is not tried again."""
    if _text(getattr(result, "stdout", None)).strip():
        return False
    return re.fullmatch(r"ERROR 2002 \(HY000\): Can't connect to [^\r\n]* \((10060|110)\)", _stderr(result)) is not None


def _text(output):
    if output is None:
        return ""
    return output if isinstance(output, str) else output.decode("utf-8", "replace")


def cli_runner(cfg, database=None, root=False, run=subprocess.run):
    database = database if database is not None else cfg["db_name"]

    def q(sql, params=()):
        out = run_sql(cfg, _bind(sql, tuple(params)) + ";\n", database=database, root=root, run=run)
        lines = out.replace("\r\n", "\n").split("\n")
        if lines and lines[-1] == "":
            lines.pop()                      # (only the end of the output: an empty line in it is a row with one empty value)
        return [tuple(_unescape(f) for f in line.split("\t")) for line in lines]
    return q


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _when(value):
    return None if value is None else str(value)[:19]


def _name(identifier):
    if not re.fullmatch(r"[A-Za-z0-9_$]{1,64}", str(identifier)):
        raise ValueError(f"not a plain database name: {identifier!r}")
    return "`" + str(identifier) + "`"


# ---------------------------------------------------------------------------------------------------------------------
# What is there
# ---------------------------------------------------------------------------------------------------------------------
def schema_state(q):
    """'none' (this database never had XITrove), 'complete' (all four tables) or 'partial'."""
    marks = ", ".join("?" for _ in TABLES)
    have = {r[0] for r in q(f"SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name IN ({marks})", TABLES)}
    return "none" if not have else ("complete" if len(have) == len(TABLES) else "partial")


def present(q):
    return schema_state(q) == "complete"


def has_table(q, table):
    return bool(q("SELECT 1 FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = ?", (table,)))


def engines(q, tables):
    marks = ", ".join("?" for _ in tables)
    return {r[0]: r[1] for r in q(f"SELECT table_name, engine FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name IN ({marks})", tuple(tables))}


def activity(q):
    """Is there anything to protect? {'accounts', 'items', 'log_rows', 'max_log_id', 'locked'}; all zero without XITrove."""
    if not present(q):
        return {"accounts": 0, "items": 0, "log_rows": 0, "max_log_id": 0, "locked": []}
    row = q("SELECT (SELECT COUNT(*) FROM warehouse_account), (SELECT COUNT(*) FROM warehouse_item), "
            "(SELECT COUNT(*) FROM warehouse_log), (SELECT COALESCE(MAX(id), 0) FROM warehouse_log)")[0]
    locked = [(_int(r[0]), r[1]) for r in q("SELECT accid, lock_state FROM warehouse_account WHERE lock_state <> '' ORDER BY accid")]
    return {"accounts": _int(row[0]), "items": _int(row[1]), "log_rows": _int(row[2]), "max_log_id": _int(row[3]), "locked": locked}


def has_activity(q):
    a = activity(q)
    return bool(a["accounts"] or a["items"] or a["log_rows"])


def setting_on(kit=None):
    """The launcher's XITrove switch (rates.json, key 'xitrove'). No settings file or no key: off. A file that cannot
    be read counts as ON (the stricter answer)."""
    path = os.path.join(kit or KIT_DIR, "rates.json")
    if not os.path.exists(path):
        return False
    try:
        with open(path, encoding="utf-8-sig") as handle:
            return bool(json.load(handle).get("xitrove", False))
    except (OSError, ValueError, AttributeError):
        return True


# ---------------------------------------------------------------------------------------------------------------------
# The restore journal (a file outside the database: restoring any table cannot remove or forge it)
# ---------------------------------------------------------------------------------------------------------------------
def journal_path(kit=None):
    return os.path.join(kit or KIT_DIR, "backups", JOURNAL)


def restore_pending(kit=None):
    """The journal of an unfinished whole-world restore, or None. A journal that cannot be read still counts."""
    path = journal_path(kit)
    if not os.path.exists(path) and not os.path.exists(path + ".part"):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {"phase": "unreadable"}
    except (OSError, ValueError):
        return {"phase": "unreadable"}


def require_no_restore(kit=None):
    if restore_pending(kit) is not None:
        raise TroveRefusal("restore", "A restore of the whole world was interrupted and has to be finished first "
                                      "(CHARACTERS page, Whole database: Finish the interrupted restore). Nothing was changed.")
    held = _held_elsewhere(kit)                            # (a backup only reads: it does not stand in the way here)
    if held is not None and held.get("what") != "backup":
        raise TroveRefusal("busy", "The whole world is being restored right now (" + _holder(held) + "). Wait until that has "
                                   "finished. Nothing was changed.")


def _write_atomic(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(path + ".part", path)


def _write_journal(kit, journal):
    _write_atomic(journal_path(kit), json.dumps(journal, indent=1).encode("utf-8"))


def _remove_journal(kit):
    for path in (journal_path(kit), journal_path(kit) + ".part"):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


# ---------------------------------------------------------------------------------------------------------------------
# The guard. A whole-world restore builds a second MariaDB data folder beside the one in use and then exchanges the
# two by renaming. From before the second folder exists until after the journal is gone, the MariaDB folder holds
# xitrove-restore.guard.json. It serves two purposes:
#   * launcher_setup.start_mariadb and init_mariadb - the only functions that start MariaDB or create a data folder -
#     refuse while it is there, unless the restore itself is asking (it passes the guard's id). So nothing starts on a
#     folder that is missing for a moment or not verified yet, and a missing folder is never taken for a new install;
#   * ANY launcher folder that uses this MariaDB folder sees it - also one that has neither the journal nor the lock of
#     the folder that is restoring. Such a folder starts nothing, makes no backup, begins no restore and replaces no
#     character meanwhile.
# The journal (backups\xitrove-restore.journal) stays what decides how an unfinished restore continues.
# ---------------------------------------------------------------------------------------------------------------------
GUARD = "xitrove-restore.guard.json"                       # (= launcher_setup.RESTORE_GUARD)
MARKER = "xitrove-dir.json"                                # inside a data folder a restore built: which restore
NEW_PREFIX, OLD_PREFIX, FAILED_PREFIX = "data-new-", "data-before-restore-", "data-failed-"
ID_PATTERN = r"\d{8}-\d{6}-[0-9a-f]{8}"


def _same_path(a, b):
    norm = lambda p: os.path.normcase(os.path.realpath(os.path.abspath(str(p)))).rstrip("\\/")
    try:
        return norm(a) == norm(b)
    except (OSError, ValueError):
        return False


def _read_guard(mariadb_dir):
    import launcher_setup
    return launcher_setup.restore_guard(mariadb_dir)


def _restore_folders(mariadb_dir):
    import launcher_setup
    return launcher_setup.restore_folders(mariadb_dir)


def _write_guard(mariadb_dir, kit, restore_id):
    _write_atomic(os.path.join(mariadb_dir, GUARD), json.dumps({"id": restore_id, "kit": os.path.abspath(kit),
                                                                "made": time.strftime("%Y-%m-%dT%H:%M:%S")}).encode("utf-8"))


def _remove_guard(mariadb_dir):
    for path in (os.path.join(mariadb_dir, GUARD), os.path.join(mariadb_dir, GUARD) + ".part"):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def guard_state(mariadb_dir, kit=None):
    """What the guard in a MariaDB folder means to THIS kit folder:
      'free'      there is none
      'journal'   the guard of this kit's own unfinished restore (its journal is here and names the same restore)
      'leftover'  a guard this kit wrote and has no journal for: the restore ended between removing its journal and
                  removing its guard, or stopped before it wrote its journal - nothing is in progress
      'foreign'   anything else: another launcher folder is restoring this database, or the guard cannot be read"""
    kit = kit or KIT_DIR
    guard = _read_guard(mariadb_dir)
    if guard is None:
        return "free"
    pending = restore_pending(kit)
    if isinstance(pending, dict):
        return "journal" if guard.get("id") and guard.get("id") == pending.get("id") else "foreign"
    if guard.get("id") and guard.get("kit") and _same_path(guard["kit"], kit):
        return "leftover"
    return "foreign"


def _clear_leftover_guard(mariadb_dir, kit=None):
    """Removes a 'leftover' guard when the folder is in a state that needs nothing: "data" is there and beside it lies
    at most the folder an earlier, finished restore set aside. Returns True when no guard is left."""
    state = guard_state(mariadb_dir, kit)
    if state == "free":
        return True
    if state != "leftover" or not os.path.isdir(os.path.join(mariadb_dir, "data")):
        return False
    if any(not name.startswith(OLD_PREFIX) for name in _restore_folders(mariadb_dir)):
        return False
    _remove_guard(mariadb_dir)
    return True


def _foreign_text(mariadb_dir):
    return (f"A restore of the whole world is unfinished in the database folder {mariadb_dir}, and this launcher folder has no "
            "record of it. Another copy of the launcher that uses the same database is restoring it, or a restore it began was "
            "interrupted: finish it there (CHARACTERS, Whole database: Finish the interrupted restore). Nothing was changed. "
            "Do not remove any file or folder there by hand: the XITrove operator recovery procedure (OPERATOR-RECOVERY.md) "
            "says how such a state is recognised; python launcher_trove.py status shows what this folder sees.")


def require_not_restoring_elsewhere(q, kit=None, db=None):
    """Refuses (code 'marked') when the MariaDB folder this database runs from holds the guard of a restore that is
    not this kit's. Where the database keeps its data is asked of the database itself.
    If that question cannot be answered, or the guard cannot be looked at, the caller's operation is REFUSED (code
    'check'): what this protects - a character replaced, a backup made, a lock cleared while the whole world is being
    exchanged - must not go ahead on a check that was not made.
    A database whose data folder this computer cannot see (another computer, another user's folder): the guard cannot
    be looked for there, so for a database that HAS XITrove tables the operation is refused as well. Only a database
    without any XITrove table - an installation that does not use XITrove at all - is let through: nothing of XITrove
    is at stake in it, and the kit's backups and character functions for such an installation stay as they were."""
    try:
        rows = q("SELECT @@datadir")
        datadir = str(rows[0][0])
    except Exception as e:
        raise TroveRefusal("check", "XITrove's safety check could not be made: the database did not say where it keeps its data ("
                                    + (str(e).strip().splitlines()[-1][:120] if str(e).strip() else type(e).__name__)
                                    + "), so it is not known whether a restore of the whole world is under way. Nothing was changed.") from e
    if not datadir or datadir == "None":
        raise TroveRefusal("check", "XITrove's safety check could not be made: the database did not say where it keeps its data. Nothing was changed.")
    mariadb_dir = os.path.dirname(os.path.normpath(datadir))
    if not os.path.isdir(mariadb_dir):
        try:
            uses_xitrove = schema_state(q) != "none"
        except Exception as e:
            raise TroveRefusal("check", "XITrove's safety check could not be made: the database could not be asked whether it has "
                                        f"XITrove's tables ({type(e).__name__}). Nothing was changed.") from e
        if not uses_xitrove:
            return                                         # (no XITrove in this database: see above)
        raise TroveRefusal("check", f"XITrove's safety check could not be made: the database keeps its data in {datadir}, which this "
                                    "computer cannot look at, so it cannot be established whether a restore of the whole world is "
                                    "under way. For a database that uses XITrove this operation is only done when the database's "
                                    "folder is on this computer. Nothing was changed.")
    try:
        state = guard_state(mariadb_dir, kit)
    except Exception as e:
        raise TroveRefusal("check", f"XITrove's safety check could not be made: the database folder {mariadb_dir} could not be looked at "
                                    f"({type(e).__name__}). Nothing was changed.") from e
    if state == "foreign":
        raise TroveRefusal("marked", _foreign_text(mariadb_dir))


# ---------------------------------------------------------------------------------------------------------------------
# Character replacement: the nine-row rule (M3 design follow-up, section 3.4)
#
#  #  record here (same id and creation time)   incoming token      XITrove switch here   result
#  1  no XITrove tables at all                  -                   -                     allow
#  2  yes                                       equal               -                     allow
#  3  yes                                       different or none   -                     REFUSE (stale)
#  4  no                                        none                -                     allow
#  5  no                                        yes                 off                   allow (secondary world)
#  6  no                                        yes                 on                    REFUSE (two troves)
#  7  yes, but the file's creation time differs from the local character's               REFUSE (identity)
#  8  the account's trove is locked                                                       REFUSE (locked)
#  9  the check cannot be made                                                            REFUSE (check)
#  and always: an unfinished whole-world restore                                          REFUSE (restore)
#
# "Record" = a warehouse_char row for this character id whose char_created equals the creation time the character
# will have AFTER the operation (the same join the server's fence uses). Called after the caller's row lock and before
# its first DELETE, on the caller's cursor, so the state judged is the state protected.
# ---------------------------------------------------------------------------------------------------------------------
REFUSALS = {
    "stale": "{name} has stored or withdrawn items in XITrove since this copy was made (or the copy comes from a world "
             "with another trove). Putting it here would bring back items that are now in the trove, or lose items "
             "taken out of it. Nothing was changed.",
    "foreign": "{name}'s XITrove items are kept on another PC, and XITrove is switched on here. One character cannot "
               "use two troves. Switch XITrove off on this PC (RULES page) to play {name} here. Nothing was changed.",
    "identity": "The {name} in this file is not the {name} of this world (they were created at different times), and "
                "this world's {name} has XITrove history. Nothing was changed.",
    "locked": "The XITrove of {name}'s account is locked and has to be looked at first "
              "(python launcher_trove.py inspect). Nothing was changed.",
    "check": "XITrove's safety check could not be made ({detail}). Nothing was changed.",
    "schema": "This database has only some of XITrove's tables. Nothing was changed.",
}


def _refuse(code, name, detail=""):
    return TroveRefusal(code, REFUSALS[code].format(name=name or "This character", detail=detail))


def _records(q, charid, created):
    """warehouse_char rows of this character id whose creation time is `created` (text) -> [(accid, token)]."""
    return [(_int(r[0]), _int(r[1])) for r in q("SELECT accid, gen FROM warehouse_char WHERE charid = ? AND char_created <=> ?", (charid, created))]


def _locked_accounts(q, accids):
    accids = sorted(set(a for a in accids if a))
    if not accids:
        return []
    marks = ", ".join("?" for _ in accids)
    return [_int(r[0]) for r in q(f"SELECT accid FROM warehouse_account WHERE accid IN ({marks}) AND lock_state <> ''", tuple(accids))]


def _decide(q, charid, created_after, incoming_token, enabled, name, accids, operator):
    records = _records(q, charid, created_after)
    locked = _locked_accounts(q, list(accids) + [a for a, _t in records])
    if records:
        if incoming_token is None or any(token != incoming_token for _a, token in records):
            raise _refuse("stale", name)                                             # row 3
        if locked and not operator:                                                  # row 8 (the operator's undo of the
            raise _refuse("locked", name)                                            #  offending load is row 2 itself)
        return "match"                                                               # row 2
    if locked:
        raise _refuse("locked", name)                                                # row 8
    if incoming_token is None:
        return "untouched"                                                           # row 4
    if enabled:
        raise _refuse("foreign", name)                                               # row 6
    return "secondary"                                                               # row 5


def guard_replace(q, charid, incoming_token, incoming_created, name="", enabled=None, kit=None, operator=False):
    """May the rows of local character `charid` be replaced by an incoming copy? Returns the row's name or raises
    TroveRefusal. incoming_token: the copy's '[WH]gen' (None when it has none). incoming_created: the copy's
    chars.timecreated as 'YYYY-MM-DD HH:MM:SS' (None when the operation keeps the local value).
    operator=True (the offline undo of the load that caused a lock): a locked account does not refuse a copy whose
    token matches the record - every other row applies unchanged."""
    require_no_restore(kit)
    require_not_restoring_elsewhere(q, kit)
    try:
        state = schema_state(q)
        if state == "none":
            return "no-xitrove"                                                      # row 1
        if state == "partial":
            raise _refuse("schema", name)
        row = q("SELECT accid, timecreated FROM chars WHERE charid = ?", (charid,))
        if not row:
            raise _refuse("check", name, "the character is not there")
        accid, local_created = _int(row[0][0]), _when(row[0][1])
        incoming_created = _when(incoming_created)
        if incoming_created is not None and incoming_created != local_created and _records(q, charid, local_created):
            raise _refuse("identity", name)                                          # row 7
        created_after = incoming_created if incoming_created is not None else local_created
        return _decide(q, charid, created_after, incoming_token, setting_on(kit) if enabled is None else enabled, name, [accid], operator)
    except TroveRefusal:
        raise
    except Exception as e:                                                           # row 9
        raise _refuse("check", name, str(e)[:120] or type(e).__name__) from e


def guard_new(q, charid, accid, incoming_token, incoming_created, name="", enabled=None, kit=None):
    """May an incoming copy be added as a NEW character with this id on this account? (rows 4-6; rows 2/3 when a
    record of this very character - same id, same creation time - is still here from before it was deleted.)"""
    require_no_restore(kit)
    require_not_restoring_elsewhere(q, kit)
    try:
        state = schema_state(q)
        if state == "none":
            return "no-xitrove"
        if state == "partial":
            raise _refuse("schema", name)
        return _decide(q, charid, _when(incoming_created), incoming_token, setting_on(kit) if enabled is None else enabled, name, [accid], False)
    except TroveRefusal:
        raise
    except Exception as e:
        raise _refuse("check", name, str(e)[:120] or type(e).__name__) from e


# ---------------------------------------------------------------------------------------------------------------------
# The server's restore fence, read the same way (xitrove.cpp checkFence), for every account at once
# ---------------------------------------------------------------------------------------------------------------------
def fence_issues(q, accid=None):
    """[{'kind': 'restored'|'foreign', 'accid', 'charid', 'name', 'var', 'token'}] - empty when the fence holds.
    'restored': a record whose character carries another token, or none. 'foreign': a character that carries a token
    this world has no record for. Bots, the test engine's accounts, the co-op away account and co-op guests are left
    out, as the server never evaluates the fence for them.
    (2026-12-08, Discord: "The XITrove records of _1 do not match", XITrove off for the whole world) Deleted characters
    (chars.accid = 0) are left out too: they cannot log in, so the server's fence is never asked about them. The
    launcher's own delete (launcher_charcards.delete_character, launcher_passport's guest removal) deletes their
    char_vars, '[WH]gen' with them, while their XITrove record stays; the game's own delete keeps both. Should such a
    character ever be brought back by hand, the server's fence still judges it at its login (fail-closed for it alone)."""
    if schema_state(q) != "complete":
        return []
    issues = []
    where, params = ("AND wc.accid = ?", (accid,)) if accid is not None else ("", ())
    for r in q("SELECT wc.accid, wc.charid, c.charname, wc.gen, cv.value, (cv.charid IS NULL) FROM warehouse_char wc "
               "JOIN chars c ON c.charid = wc.charid AND c.timecreated <=> wc.char_created AND c.accid <> 0 "
               "LEFT JOIN char_vars cv ON cv.charid = wc.charid AND cv.varname = '[WH]gen' "
               f"WHERE (cv.charid IS NULL OR cv.value < 0 OR cv.value <> wc.gen) {where} ORDER BY wc.accid, wc.charid", params):
        issues.append({"kind": "restored", "accid": _int(r[0]), "charid": _int(r[1]), "name": r[2], "token": _int(r[3]),
                       "var": None if _int(r[5]) == 1 else _int(r[4])})
    guests = ""
    if has_table(q, "coop_guest"):
        guests = "AND c.accid NOT IN (SELECT accid FROM coop_guest) "
    where, params = ("AND c.accid = ?", (accid,)) if accid is not None else ("", ())
    for r in q("SELECT c.accid, c.charid, c.charname, cv.value FROM chars c "
               "JOIN char_vars cv ON cv.charid = c.charid AND cv.varname = '[WH]gen' "
               "JOIN accounts a ON a.id = c.accid "
               "LEFT JOIN warehouse_char wc ON wc.accid = c.accid AND wc.charid = c.charid AND wc.char_created <=> c.timecreated "
               f"WHERE wc.charid IS NULL AND c.accid <> 0 AND c.accid < ? AND a.login <> ? {guests}{where} ORDER BY c.accid, c.charid",
               (TEST_ACCOUNT_BASE, AWAY_LOGIN) + params):
        issues.append({"kind": "foreign", "accid": _int(r[0]), "charid": _int(r[1]), "name": r[2], "token": None, "var": _int(r[3])})
    return issues


def preflight(q, kit=None):
    """Before the servers start, when the XITrove switch is on. Reads only. Returns
    {'enable': bool, 'start': bool, 'reasons': [text], 'foreign': [names], 'restored': [names], 'locked': [(accid, state)]}.
    'start' False: the servers must not start at all (an unfinished whole-world restore).
    'enable' False: XITrove is written as OFF for this start; the reasons say why. A failed read counts as a failure."""
    out = {"enable": False, "start": True, "reasons": [], "foreign": [], "restored": [], "locked": []}
    if restore_pending(kit) is not None:
        out["start"] = False
        out["reasons"].append("A restore of the whole world was interrupted. Finish it before playing.")
        return out
    try:
        state = schema_state(q)
        if state != "complete":
            out["reasons"].append("XITrove's tables are missing (update the server first)." if state == "none"
                                  else "Only some of XITrove's tables exist.")
            return out
        checked = TABLES + tuple(t for t in OPTIONAL_TABLES if has_table(q, t))
        wrong = {t: e for t, e in engines(q, checked).items() if str(e).lower() != "innodb"}
        if wrong:
            out["reasons"].append("XITrove's tables must be InnoDB: " + ", ".join(sorted(wrong)))
            return out
        issues = fence_issues(q)
        out["foreign"] = sorted({i["name"] for i in issues if i["kind"] == "foreign"})
        out["restored"] = sorted({i["name"] for i in issues if i["kind"] == "restored"})
        out["locked"] = activity(q)["locked"]
        if out["foreign"]:
            out["reasons"].append(f"{len(out['foreign'])} character(s) keep their XITrove items on another PC "
                                  f"({', '.join(out['foreign'])}), so XITrove stays off on this PC.")
        if out["restored"]:
            out["reasons"].append("The XITrove records of " + ", ".join(out["restored"]) + " do not match the "
                                  "character(s). XITrove stays off; run: python launcher_trove.py inspect")
        out["enable"] = not issues
    except Exception as e:
        out["reasons"].append(f"XITrove could not be checked ({str(e)[:120] or type(e).__name__}), so it stays off.")
        out["enable"] = False
    return out


def gate_before_database(cfg, kit=None):
    """What the launcher asks BEFORE it starts MariaDB (PLAY, and anything else that would start it). Reads files
    only. Returns {'start': bool, 'message': text or None}. start False:
      * a whole-world restore is unfinished (its journal is here);
      * a backup or restore is running;
      * the MariaDB folder holds the guard of a restore that is not this kit's;
      * the data folder is missing while folders of a restore lie beside it (that is not a new installation).
    A guard this kit left behind after a finished restore is removed here."""
    kit = kit or KIT_DIR
    out = {"start": True, "message": None}
    held = busy(kit)
    if held is not None:
        out["start"] = False
        out["message"] = ("The database is being " + ("restored" if held.get("what") == "restore" else "backed up")
                          + " right now, so the game cannot start yet. Press PLAY again when that has finished.")
        return out
    if restore_pending(kit) is not None:
        out["start"] = False
        out["message"] = ("A restore of the whole world was interrupted, so the game cannot start yet. Open CHARACTERS and press "
                          "Finish the interrupted restore under Whole database (or run: python launcher_trove.py recover).")
        return out
    mariadb_dir = cfg.get("mariadb_dir")
    if not mariadb_dir:
        return out
    if not _clear_leftover_guard(mariadb_dir, kit):
        out["start"] = False
        out["message"] = ("A restore of the whole world is unfinished in this database's folder, and this copy of the launcher "
                          "has no record of it, so the game cannot start yet. Finish the restore in the copy that began it; "
                          "python launcher_trove.py status shows what is there.")
        return out
    if not os.path.isdir(os.path.join(mariadb_dir, "data")) and _restore_folders(mariadb_dir):
        out["start"] = False
        out["message"] = ("The database folder is missing, and folders of a whole-world restore lie beside it. Nothing was "
                          "started or created. Run: python launcher_trove.py status")
    return out


def start_gate(cfg, kit=None, rates=None, log=print, run=subprocess.run, running=None):
    """What the launcher asks right after the database is up and before anything else touches it at PLAY.
    Returns {'start': bool, 'xitrove_ok': bool, 'message': text or None}.
      start False       gate_before_database says so (it is asked again here; PLAY asks it first, before the database)
      xitrove_ok True   the switch is on and the preflight passed: apply_rates may write XITROVE_ENABLED = true
    Any failure to check leaves XITrove off; a failure to read never stops PLAY.
    (2026-12-09, F1c) A trove locked only because of a character deleted since is unlocked here (lift_deleted_locks);
    running (tests): whether the game servers run, else they are looked for."""
    kit = kit or KIT_DIR
    out = dict(gate_before_database(cfg, kit), xitrove_ok=False)
    if not out["start"]:
        return out
    if not (rates or {}).get("xitrove"):
        return out
    try:
        check = preflight(cli_runner(cfg, run=run), kit)
    except Exception as e:
        log(f"XITrove could not be checked ({str(e)[:120] or type(e).__name__}), so it stays off for this session.")
        return out
    for reason in check["reasons"]:
        log("XITrove: " + reason)
    if check["start"] and check["locked"]:
        lifted = lift_deleted_locks(cfg, check["locked"], kit, log=log, run=run, running=running)
        check["locked"] = [(accid, state) for accid, state in check["locked"] if accid not in lifted]
    for accid, state in check["locked"]:
        log(f"XITrove: the trove of account {accid} is locked ({state}); its items stay where they are. "
            "Run: python launcher_trove.py inspect " + str(accid))
    if not check["start"]:
        out["start"] = False
        out["message"] = check["reasons"][0] if check["reasons"] else "A restore of the whole world was interrupted."
        return out
    out["xitrove_ok"] = bool(check["enable"])
    log("XITrove: on for this session." if out["xitrove_ok"] else "XITrove: off for this session.")
    return out


DELETED_LOCK_OPERATOR = "launcher (deleted character)"
_LOCK_CHARACTER = re.compile(r"^character (\d+) has ")


def deleted_lock_character(q, accid):
    """(2026-12-09, F1c) The character a 'restored' lock of this account names, when that character has since been
    deleted (chars.accid = 0) and this trove holds its record; else None. Before the server left deleted characters out
    of its fence (checkFence, F1b), a character deleted in the launcher locked its account's trove for good: the
    launcher's delete removes '[WH]gen' and keeps the record. Reads only."""
    row = q("SELECT lock_state, lock_detail FROM warehouse_account WHERE accid = ?", (int(accid),))
    if not row or row[0][0] != "restored":
        return None
    hit = _LOCK_CHARACTER.match(str(row[0][1] or ""))
    if not hit:
        return None
    charid = int(hit.group(1))
    found = q("SELECT c.charname FROM chars c JOIN warehouse_char wc ON wc.charid = c.charid AND wc.accid = ? "
              "AND wc.char_created <=> c.timecreated WHERE c.charid = ? AND c.accid = 0", (int(accid), charid))
    return {"charid": charid, "name": found[0][0]} if found else None


def lift_deleted_locks(cfg, locked, kit=None, log=print, run=subprocess.run, running=None):
    """(2026-12-09, F1c; Discord: "Your trove is closed" after a character was deleted) At PLAY, before the game servers
    start: a trove locked ONLY because of a character deleted since is unlocked - through verified_unlock, so the whole
    fence must hold for the account at that moment, in the same transaction, and the audit record is written
    (operator DELETED_LOCK_OPERATOR). Any other lock stays for the operator. locked = [(accid, state)] (preflight).
    Returns the set of accounts unlocked. A failure here never stops PLAY; the lock then stays."""
    lifted = set()
    for accid, state in locked:
        if state != "restored":
            continue
        try:
            gone = deleted_lock_character(cli_runner(cfg, run=run), accid)
            if gone is None:
                continue
            verified_unlock(cfg, accid, DELETED_LOCK_OPERATOR, kit, run=run, running=running,
                            why=f"the lock named character {gone['charid']} ({gone['name']}), deleted since")
            lifted.add(accid)
            log(f"XITrove: the trove of account {accid} was locked because of a character deleted since; it is open again.")
        except TroveRefusal as e:
            log(f"XITrove: the trove of account {accid} stays locked ({e}).")
        except Exception as e:
            log(f"XITrove: the lock of account {accid} could not be checked ({str(e)[:120] or type(e).__name__}); it stays.")
    return lifted


ADDON_NAME = "XITrove"
# (2026-12-12, Jaymz: "Trove generates a lot of spam") FancyChat copies every chat line into its own window unless an add-on
# loaded before it has hidden the line already. Loaded before XITrove it shows all of XITrove's own lines (!trove, XT1|).
LOADS_AFTER = ("fancychat",)


def sync_addon(scripts, ashita_dir, on, log=print):
    """(2026-12-05, the owner: "the Trove add-on should load by itself") At PLAY, after start_gate: the XITrove add-on
    loads with the game while XITrove is on for this session (levels 2 and 3), and its line leaves the main start script
    while it is off (level 1, or the check kept it off). Until then (M3) the add-on was copied but never started.
    scripts = the launcher's core.ScriptManager for the main window (None: nothing to do). Only an add-on that is in
    Ashita's addons folder is loaded. While it is on, the add-ons in LOADS_AFTER are kept behind it in the script.
    Returns 'added', 'removed' or None. A failure here never stops PLAY."""
    if scripts is None:
        return None
    done = None
    try:
        loaded = ADDON_NAME.lower() in scripts.enabled("addon")
        present = bool(ashita_dir) and os.path.isfile(os.path.join(ashita_dir, "addons", ADDON_NAME, ADDON_NAME + ".lua"))
        if on and not loaded and present:
            scripts.set("addon", ADDON_NAME, True)
            log("XITrove: its add-on now loads with the game (/trove).")
            done = "added"
        if not on and loaded:
            scripts.set("addon", ADDON_NAME, False)
            log("XITrove is off: its add-on no longer loads with the game.")
            done = "removed"
        if on:
            for name in LOADS_AFTER:
                if scripts.keep_after("addon", name, ADDON_NAME):
                    log(f"XITrove: {name} now loads after it, so its chat window does not show XITrove's own lines.")
    except Exception as e:
        log(f"XITrove: the add-on's load line could not be set ({str(e)[:120] or type(e).__name__}).")
    return done


def finish_restore(cfg, kit=None, log=print):
    """The launcher's "Finish the interrupted restore": recover(), with the outcome as one line for the player."""
    try:
        out = recover(cfg, kit, log=log)
    except TroveRefusal as e:
        log(str(e))
        return False
    if out["outcome"] == "nothing":
        log("There is no interrupted restore.")
    return True


# ---------------------------------------------------------------------------------------------------------------------
# Summary of a database's XITrove state (for the manifest, and recomputed from the backup once it is read into the new data folder at restore time)
# ---------------------------------------------------------------------------------------------------------------------
def world_id(q):
    if not has_table(q, "coop_meta"):
        return None
    row = q("SELECT v FROM coop_meta WHERE k = 'world_id'")
    return row[0][0] if row else None


def ensure_world_id(q):
    """This world's id (launcher_passport.world_identity keeps it in coop_meta; made here the same way when missing,
    so that every backup can say which world it is of)."""
    found = world_id(q)
    if found:
        return found
    q(META_DDL)
    q("INSERT IGNORE INTO coop_meta (k, v) VALUES ('world_id', ?)", (secrets.token_hex(12),))
    return world_id(q)


def epoch(q):
    if not has_table(q, "server_variables"):
        return None
    rows = {r[0]: _int(r[1]) for r in q("SELECT name, value FROM server_variables WHERE name IN (?, ?)", EPOCH_VARS)}
    if all(rows.get(n, 0) > 0 for n in EPOCH_VARS):
        return [rows[EPOCH_VARS[0]], rows[EPOCH_VARS[1]]]
    return None


def summary(q):
    """What a transfer or a cancellation changes, in a form that can be compared: every one of them adds exactly one
    warehouse_log row in its own transaction and no row is ever removed, so two equal summaries taken before and after
    a dump mean that none committed in between."""
    out = {"present": schema_state(q), "epoch": epoch(q), "max_log_id": 0, "items": 0, "accounts": [], "chars": []}
    if out["present"] != "complete":
        return out
    out["max_log_id"] = _int(q("SELECT COALESCE(MAX(id), 0) FROM warehouse_log")[0][0])
    out["items"] = _int(q("SELECT COUNT(*) FROM warehouse_item")[0][0])
    counts = {}
    for r in q("SELECT accid, op, COUNT(*), MAX(id) FROM warehouse_log GROUP BY accid, op"):
        entry = counts.setdefault(_int(r[0]), {"put": 0, "take": 0, "merge": 0, "void": 0, "max_log_id": 0})
        entry[str(r[1])] = entry.get(str(r[1]), 0) + _int(r[2])
        entry["max_log_id"] = max(entry["max_log_id"], _int(r[3]))
    for r in q("SELECT accid, rev, lock_state, COALESCE(locked_at, '') FROM warehouse_account ORDER BY accid"):
        c = counts.get(_int(r[0]), {"put": 0, "take": 0, "merge": 0, "void": 0, "max_log_id": 0})
        out["accounts"].append({"accid": _int(r[0]), "rev": _int(r[1]), "lock": r[2] or "", "locked_at": _when(r[3]) or "",
                                "puts": c["put"], "takes": c["take"], "merges": c.get("merge", 0), "voids": c["void"],
                                "max_log_id": c["max_log_id"]})
    for r in q("SELECT accid, charid, char_created, gen FROM warehouse_char ORDER BY accid, charid"):
        out["chars"].append({"accid": _int(r[0]), "charid": _int(r[1]), "created": _when(r[2]), "token": _int(r[3])})
    return out


def table_list(q):
    return sorted([r[0], r[1]] for r in q("SELECT table_name, engine FROM information_schema.tables "
                                           "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'"))


def trigger_list(q):
    return sorted(r[0] for r in q("SELECT trigger_name FROM information_schema.triggers WHERE trigger_schema = DATABASE()"))


def other_objects(q):
    """Views, routines and events of this database: the restore handles tables and triggers only and refuses the rest."""
    found = [f"view {r[0]}" for r in q("SELECT table_name FROM information_schema.views WHERE table_schema = DATABASE()")]
    found += [f"routine {r[0]}" for r in q("SELECT routine_name FROM information_schema.routines WHERE routine_schema = DATABASE()")]
    found += [f"event {r[0]}" for r in q("SELECT event_name FROM information_schema.events WHERE event_schema = DATABASE()")]
    return found


# ---------------------------------------------------------------------------------------------------------------------
# Backups (M3 design follow-up 5.1): one dump function for every launcher path
# ---------------------------------------------------------------------------------------------------------------------
def servers_running():
    """Is a game server of this PC running? (the same test server_update.py makes, on both systems)"""
    try:
        import launcher_core
        return any(launcher_core.is_running(name) for name in SERVER_PROGRAMS)
    except Exception:
        return True                                         # cannot tell: the stricter answer


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _has_trailer(path):
    size = os.path.getsize(path)
    with open(path, "rb") as handle:
        handle.seek(max(0, size - 400))
        tail = handle.read()
    return re.search(rb"-- Dump completed( on [^\r\n]*)?\s*$", tail) is not None


def manifest_path(dump_path):
    return dump_path + MANIFEST_EXT


def dump_database(cfg, path, reason="manual", kit=None, log=print, run=subprocess.run, running=None, versions=None, hooks=None):
    """A whole-schema dump of the game database to `path`, and its manifest. Raises RuntimeError when it fails (then
    no file with the final name exists). Returns {'path', 'manifest', 'bytes', 'sha256', 'summary'}.

      B1  the summary and the table and trigger lists are read (and this world gets an id if it has none)
      B2  mariadb-dump --single-transaction ... --result-file=<path>.part
      B3  the summary is read again
      B4  the completion trailer is checked; size and SHA-256 are taken
      B5  <path>.part becomes <path>
      B6  the manifest is written last (<path>.manifest.json.part, flushed, renamed)

    What that gives: every InnoDB table in the file is one committed state (never half a transfer). Tables of other
    engines are not part of that snapshot: static game data (never written while playing) and the fishing contest's
    two tables (written by the map server). The manifest says whether the game servers were running; restore_world
    only accepts a backup made while they were NOT. The manifest's 'summary' is only there when it was the same before
    and after the dump; restore_world never trusts it - it recomputes everything from the imported file."""
    hooks = hooks or {}
    kit = kit or KIT_DIR
    if restore_pending(kit) is not None and not hooks.get("during_restore"):
        raise RuntimeError("A restore of the whole world was interrupted and has to be finished first; no backup was made.")
    try:
        # While the lock is held the launcher starts no server (start_gate). It is held until the manifest is written.
        with _Busy(kit, "backup"):
            return _dump_database(cfg, path, reason, kit, log, run, running, versions, hooks)
    except _BusyHeld as e:
        raise RuntimeError("Another backup or a restore of this database is running (" + _holder(e.held) + "); no backup was made.") from e


def _dump_database(cfg, path, reason, kit, log, run, running, versions, hooks):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    part = path + ".part"
    q = cli_runner(cfg, run=run)
    # "Were the game servers running?" is asked before the dump AND after it; the backup counts as made with the game
    # closed only if both answers are no. (The launcher itself cannot start a server in between: the busy lock. A
    # server started by hand that also ends before the second look is not seen - a stated limit.)
    observe = lambda: servers_running() if running is None else bool(running() if callable(running) else running)
    if not hooks.get("during_restore"):
        try:
            require_not_restoring_elsewhere(q, kit, cfg.get("db_name"))
        except TroveRefusal as e:
            raise RuntimeError("No backup was made: " + str(e)) from e
    try:
        world = ensure_world_id(q)
        before = summary(q)
        tables, triggers = table_list(q), trigger_list(q)
    except Exception as e:
        raise RuntimeError("The database could not be read before the backup: " + str(e)[-300:]) from e
    running_before = observe()
    _checkpoint(hooks, "dump-prepared")
    tool, env = _client(cfg, "mariadb-dump")
    cmd = tool + _client_args(cfg) + ["--single-transaction", "--hex-blob", "--triggers", "--routines", "--events",
                                      f"--result-file={part}", cfg["db_name"]]
    for leftover in (part, manifest_path(path) + ".part"):
        if os.path.exists(leftover):
            os.remove(leftover)
    if hooks.get("before_dump"):
        hooks["before_dump"]()
    result = run(cmd, capture_output=True, creationflags=NO_WINDOW, timeout=3600, env=_client_env(cfg, False, env))
    if result.returncode != 0:
        _discard(part)
        raise RuntimeError("The database could not be saved: " + _stderr(result)[-300:])
    _checkpoint(hooks, "dump-written")
    try:
        after = summary(q)
    except Exception:
        after = None
    if not os.path.exists(part) or not _has_trailer(part):
        _discard(part)
        raise RuntimeError("The database could not be saved: the file is not complete.")
    size, digest = os.path.getsize(part), _sha256(part)
    os.replace(part, path)
    _checkpoint(hooks, "dump-published")
    running_after = observe()
    is_running = bool(running_before or running_after)
    manifest = {
        "format": MANIFEST_FORMAT, "made": time.strftime("%Y-%m-%dT%H:%M:%S"), "reason": reason,
        "versions": versions or {}, "world_id": world, "database": cfg["db_name"], "whole_schema": True,
        "single_transaction": True, "servers_running": is_running, "servers_seen": [bool(running_before), bool(running_after)],
        "file": os.path.basename(path), "bytes": size,
        "sha256": digest, "tables": tables, "triggers": triggers,
        "summary": before if (after is not None and before == after) else None,
    }
    _write_atomic(manifest_path(path), json.dumps(manifest, indent=1).encode("utf-8"))
    return {"path": path, "manifest": manifest_path(path), "bytes": size, "sha256": digest, "summary": manifest["summary"]}


def _discard(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _checkpoint(hooks, name):
    if hooks and hooks.get("on"):
        hooks["on"](name)                                  # (test only: something happens at this step)
    if hooks and hooks.get("stop_after") == name:
        raise Interrupted(name)


# ---------------------------------------------------------------------------------------------------------------------
# One backup or restore at a time, and no launcher-started server meanwhile: a lock file in backups\ on which the
# holder keeps an OPERATING-SYSTEM lock (Windows: a locked byte; elsewhere: flock) for as long as it works.
#   * Held = the operating system says so. It ends when the holder releases it or when its process ends, however that
#     happens - so a crashed holder leaves nothing to clean up, and neither the lock's age nor a process id that was
#     given to another program can make a lock look free or look held.
#   * The file itself stays (deleting a lock file that somebody may just be opening is how two holders come about).
#     What is written in it - process id, what, since when - is for messages only and decides nothing.
#   * A holder that is alive but stuck keeps the lock until somebody ends that process; the message names it.
# start_gate refuses PLAY while it is held.
# ---------------------------------------------------------------------------------------------------------------------
BUSY_LOCK = "xitrove-busy.lock"
_BUSY_BYTE = 1 << 30                                       # the locked byte (far behind the note, which stays readable)
_busy_guard = threading.RLock()
_busy = {"depth": 0, "fd": None, "path": None, "thread": None, "info": None}


class _BusyHeld(Exception):
    def __init__(self, held=None):
        super().__init__("the busy lock is held")
        self.held = held or {}


def _os_lock(fd):
    """The operating system's exclusive lock on the lock file, without waiting. OSError: somebody else has it."""
    if IS_WINDOWS:
        import msvcrt
        os.lseek(fd, _BUSY_BYTE, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _os_unlock(fd):
    if IS_WINDOWS:
        import msvcrt
        os.lseek(fd, _BUSY_BYTE, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


def _lock_path(kit):
    return os.path.abspath(os.path.join(kit or KIT_DIR, "backups", BUSY_LOCK))


def _busy_note(path):
    """What a holder wrote about itself (never used to decide anything)."""
    try:
        with open(path, encoding="utf-8") as handle:
            note = json.load(handle)
        note = note if isinstance(note, dict) else {}
    except (OSError, ValueError):
        note = {}
    note.setdefault("what", "?")
    return note


def _probe(path):
    """None when no process holds the lock, else the holder's note. A lock that cannot be looked at counts as held."""
    try:
        fd = os.open(path, os.O_RDWR | getattr(os, "O_BINARY", 0))
    except FileNotFoundError:
        return None
    except OSError:
        return dict(_busy_note(path), unreadable=True)
    try:
        try:
            _os_lock(fd)
        except OSError:
            return _busy_note(path)
        _os_unlock(fd)
        return None
    finally:
        os.close(fd)


def busy(kit=None):
    """{'pid', 'what', 'since'} while a backup or restore holds the lock - in this process or in another - else None."""
    path = _lock_path(kit)
    with _busy_guard:
        if _busy["depth"] > 0 and _busy["path"] == path:
            return dict(_busy["info"])
    return _probe(path)


def _held_elsewhere(kit=None):
    """Like busy(), but None when the holder is the calling thread itself (a restore asking about its own lock)."""
    path = _lock_path(kit)
    with _busy_guard:
        if _busy["depth"] > 0 and _busy["path"] == path:
            return None if _busy["thread"] == threading.get_ident() else dict(_busy["info"])
    return _probe(path)


def _holder(held):
    """A holder, for a message: 'a restore, process 1234, since 14:02'."""
    held = held or {}
    bits = [{"restore": "a restore", "backup": "a backup"}.get(held.get("what"), "another operation")]
    if held.get("pid"):
        bits.append(f"process {held['pid']}")
    try:
        if held.get("since"):
            bits.append("since " + time.strftime("%Y-%m-%d %H:%M", time.localtime(float(held["since"]))))
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    return ", ".join(bits)


class _Busy:
    """with _Busy(kit, 'backup' | 'restore'): ... - raises _BusyHeld when another process, or another thread of this
    one, holds the lock. The holding thread may enter again (a restore makes its own backup)."""

    def __init__(self, kit, what):
        self.path = _lock_path(kit)
        self.what = what

    def __enter__(self):
        with _busy_guard:
            if _busy["depth"] > 0:
                if _busy["path"] == self.path and _busy["thread"] == threading.get_ident():
                    _busy["depth"] += 1
                    return self
                raise _BusyHeld(_busy["info"])
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            try:
                fd = os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0))
            except OSError:
                raise _BusyHeld({"what": "?", "unreadable": True})
            for _attempt in range(5):                      # (another process may only be LOOKING at the lock just now)
                try:
                    _os_lock(fd)
                    break
                except OSError:
                    time.sleep(0.05)
            else:
                os.close(fd)
                raise _BusyHeld(_busy_note(self.path))
            info = {"pid": os.getpid(), "what": self.what, "since": time.time()}
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                os.ftruncate(fd, 0)
                os.write(fd, json.dumps(info).encode("utf-8"))
            except OSError:
                pass                                       # (the note is for messages; the lock is what counts)
            _busy.update(depth=1, fd=fd, path=self.path, thread=threading.get_ident(), info=info)
            return self

    def __exit__(self, *_exc):
        with _busy_guard:
            _busy["depth"] -= 1
            if _busy["depth"] == 0:
                fd = _busy["fd"]
                _busy.update(fd=None, path=None, thread=None, info=None)
                try:
                    os.lseek(fd, 0, os.SEEK_SET)
                    os.ftruncate(fd, 0)
                    os.write(fd, b"{}")
                except OSError:
                    pass
                try:
                    _os_unlock(fd)
                except OSError:
                    pass
                os.close(fd)
        return False


def read_manifest(dump_path):
    """The manifest of a dump, checked against the file: {'ok': manifest} or raises TroveRefusal('backup', why)."""
    path = manifest_path(dump_path)
    if not os.path.exists(dump_path):
        raise TroveRefusal("backup", "That backup file does not exist.")
    if not os.path.exists(path):
        raise TroveRefusal("backup", "That backup has no manifest: it is incomplete, or older than XITrove's safe backups.")
    try:
        with open(path, encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, ValueError):
        raise TroveRefusal("backup", "That backup's manifest cannot be read.")
    if not isinstance(manifest, dict) or manifest.get("format") != MANIFEST_FORMAT:
        raise TroveRefusal("backup", "That backup's manifest is of another version of XI: Forever Offline.")
    if manifest.get("whole_schema") is not True or manifest.get("single_transaction") is not True:
        raise TroveRefusal("backup", "That backup is not a consistent copy of the whole database.")
    if not isinstance(manifest.get("tables"), list) or not isinstance(manifest.get("triggers"), list):
        raise TroveRefusal("backup", "That backup's manifest is incomplete.")
    if os.path.getsize(dump_path) != manifest.get("bytes"):
        raise TroveRefusal("backup", "That backup file is not the size its manifest gives: it was cut short or changed.")
    if not _has_trailer(dump_path):
        raise TroveRefusal("backup", "That backup file is not complete.")
    if _sha256(dump_path) != manifest.get("sha256"):
        raise TroveRefusal("backup", "That backup file is not the file its manifest was written for.")
    return manifest


# ---------------------------------------------------------------------------------------------------------------------
# Helpers of the whole-world restore
# ---------------------------------------------------------------------------------------------------------------------
def _broken_tables(q, schema):
    """Tables of a schema that MariaDB lists but cannot open (a table file is missing or damaged), as a crash
    of the database can leave a table of a non-transactional engine (Aria, MyISAM). Such a world must not be called
    intact, whatever its list of tables says."""
    # TABLE_ROWS makes MariaDB really open each table (the engine's name alone it would read from the definition file
    # without opening anything); for a table it cannot open, the row count comes back empty.
    return sorted(r[0] for r in q("SELECT table_name, table_rows FROM information_schema.tables WHERE table_schema = ? "
                                  "AND table_type = 'BASE TABLE'", (schema,)) if r[1] is None)


def _new_epoch(kit, avoid):
    seen = set(tuple(a) for a in avoid if a)
    try:
        with open(os.path.join(kit, "backups", EPOCH_LOG), encoding="utf-8") as handle:
            for line in handle:
                found = re.search(r"(\d+)/(\d+)", line)
                if found:
                    seen.add((int(found.group(1)), int(found.group(2))))
    except OSError:
        pass
    while True:
        pair = (secrets.randbelow(MAX_EPOCH_PART) + 1, secrets.randbelow(MAX_EPOCH_PART) + 1)
        if pair not in seen and all(pair[0] != a and pair[1] != b for a, b in seen):
            return list(pair)


def _append(kit, name, line):
    os.makedirs(os.path.join(kit, "backups"), exist_ok=True)
    with open(os.path.join(kit, "backups", name), "a", encoding="utf-8") as handle:
        handle.write(line.rstrip("\n") + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def force_setting_off(cfg):
    """XITROVE_ENABLED = false in the server's generated settings/main.lua (when the key is there). A map server
    started by hand during an unfinished restore then has XITrove off. Returns True when the file was changed."""
    path = os.path.join(cfg.get("server_dir") or "", "settings", "main.lua")
    try:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as handle:
            text = handle.read()
    except OSError:
        return False
    new = re.sub(r"(XITROVE_ENABLED\s*=\s*)true", r"\1false", text)
    if new == text:
        return False
    _write_atomic(path, new.encode("utf-8", "surrogateescape"))
    return True


def _setting_back_on(cfg):
    """Undoes force_setting_off for a restore that was called off before it changed anything else."""
    path = os.path.join(cfg.get("server_dir") or "", "settings", "main.lua")
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as handle:
        text = handle.read()
    _write_atomic(path, re.sub(r"(XITROVE_ENABLED\s*=\s*)false", r"\1true", text, count=1).encode("utf-8", "surrogateescape"))


def _validate(q, manifest, live_has_activity):
    """The imported backup, judged where it was read in. Returns its recomputed summary or raises TroveRefusal."""
    tables = table_list(q)
    if tables != [list(t) for t in manifest["tables"]]:
        raise TroveRefusal("backup", "The backup does not contain the tables its manifest lists.")
    if trigger_list(q) != sorted(manifest["triggers"]):
        raise TroveRefusal("backup", "The backup does not contain the triggers its manifest lists.")
    extra = other_objects(q)
    if extra:
        raise TroveRefusal("backup", "The backup contains something the restore cannot handle: " + ", ".join(extra[:5]))
    have = dict(tables)
    missing = [t for t in ITEM_TABLES if t not in have]
    if missing:
        raise TroveRefusal("backup", "The backup lacks tables a world needs: " + ", ".join(missing))
    state = schema_state(q)
    if state == "partial":
        raise TroveRefusal("backup", "The backup has only some of XITrove's tables.")
    must = list(ITEM_TABLES) + (list(TABLES) if state == "complete" else []) + [t for t in OPTIONAL_TABLES if t in have]
    wrong = [t for t in must if str(have.get(t, "")).lower() != "innodb"]
    if wrong:
        raise TroveRefusal("backup", "These tables of the backup are not InnoDB, so they are not part of its snapshot: " + ", ".join(wrong))
    if state == "none" and live_has_activity:
        raise TroveRefusal("backup", "The backup is from before XITrove was used in this world, and this world has "
                                     "XITrove items or history now. It cannot be restored.")
    found = summary(q)
    if manifest.get("summary") is not None and manifest["summary"] != found:
        raise TroveRefusal("backup", "The backup's content does not match its manifest.")
    return found


def _quiet(action):
    try:
        action()
    except Exception:
        pass


# ---------------------------------------------------------------------------------------------------------------------
# What a world looks like: every table's definition and contents, every trigger. Two schemas with equal descriptions
# hold the same world. Taken of the backup once it is read into the new data folder, and compared after the
# finalization, after that folder's restart, and once more when it has become the folder in use. Reading only.
# ---------------------------------------------------------------------------------------------------------------------
LOOSE_TABLES = ("server_variables", ADMIN_TABLE)          # the finalization writes into these: their rows are judged by _kept_problems


def _describe(q, schema):
    """{'tables': {name: {'engine', 'options', 'format', 'collation', 'auto', 'comment', 'columns', 'indexes', 'keys',
    'checks', 'sum'}}, 'triggers': {name: hash}}"""
    tables = {r[0]: {"engine": r[1] or "", "options": r[2] or "", "format": r[3] or "", "collation": r[4] or "", "auto": r[5],
                     "comment": r[6] or "", "columns": "", "indexes": "", "keys": "", "checks": "", "sum": None}
              for r in q("SELECT table_name, engine, create_options, row_format, table_collation, auto_increment, table_comment "
                         "FROM information_schema.tables WHERE table_schema = ? AND table_type = 'BASE TABLE'", (schema,))}
    for key, sql in (
            ("columns", "SELECT table_name, MD5(GROUP_CONCAT(CONCAT_WS('|', column_name, column_type, is_nullable, IFNULL(column_default, '~'), "
                        "extra, IFNULL(collation_name, ''), IFNULL(generation_expression, '')) ORDER BY ordinal_position SEPARATOR ';')) "
                        "FROM information_schema.columns WHERE table_schema = ? GROUP BY table_name"),
            ("indexes", "SELECT table_name, MD5(GROUP_CONCAT(CONCAT_WS('|', index_name, seq_in_index, column_name, non_unique, "
                        "IFNULL(sub_part, ''), index_type) ORDER BY index_name, seq_in_index SEPARATOR ';')) "
                        "FROM information_schema.statistics WHERE table_schema = ? GROUP BY table_name"),
            ("keys", "SELECT table_name, MD5(GROUP_CONCAT(CONCAT_WS('|', constraint_name, referenced_table_name, delete_rule, update_rule) "
                     "ORDER BY constraint_name SEPARATOR ';')) "
                     "FROM information_schema.referential_constraints WHERE constraint_schema = ? GROUP BY table_name"),
            ("checks", "SELECT table_name, MD5(GROUP_CONCAT(CONCAT_WS('|', constraint_name, check_clause) ORDER BY constraint_name SEPARATOR ';')) "
                       "FROM information_schema.check_constraints WHERE constraint_schema = ? GROUP BY table_name")):
        for r in q(sql, (schema,)):
            if r[0] in tables:
                tables[r[0]][key] = r[1] or ""
    names = sorted(tables)
    for start in range(0, len(names), 40):
        for r in q("CHECKSUM TABLE " + ", ".join(f"{_name(schema)}.{_name(t)}" for t in names[start:start + 40])):
            name = str(r[0]).split(".", 1)[-1]
            if name in tables:
                tables[name]["sum"] = r[1]
    triggers = {r[0]: r[1] for r in q("SELECT trigger_name, MD5(CONCAT_WS('|', event_manipulation, event_object_table, action_timing, "
                                      "action_statement, sql_mode, definer)) FROM information_schema.triggers WHERE trigger_schema = ?", (schema,))}
    return {"tables": tables, "triggers": triggers}


def _same_options(a, b, dump_side=None):
    """Are two tables' create options the same? As sets of words (their order says nothing).
    dump_side 'a' or 'b': that table was made from a dump of the other one. Then ONE difference is accepted, the one
    that was measured (every table of a world, original against the import of its dump): MariaDB's dump writes
    PAGE_CHECKSUM=1 for an Aria table whose own definition does not list the option. So: both tables Aria, the dump's
    side has exactly the one extra word `page_checksum=1`, the other side has no page_checksum word and nothing the
    dump's side lacks. Any other value, the word on the wrong side, or any other option: a difference."""
    one, two = set((a.get("options") or "").split()), set((b.get("options") or "").split())
    if one == two:
        return True
    if dump_side not in ("a", "b") or not (a.get("engine") == b.get("engine") == "Aria"):
        return False
    dump, original = (one, two) if dump_side == "a" else (two, one)
    return dump - original == {"page_checksum=1"} and not (original - dump) and not any(w.startswith("page_checksum") for w in original)


def _differences(found, want, options="exact", loose=()):
    """Names of the tables and triggers in which two descriptions differ ([] = the same world). A table that cannot be
    read has no checksum and therefore differs. options: "exact"; or "found-is-dump" / "want-is-dump" when that
    description is of a schema made from a dump of the other (see _same_options). `loose`: the tables the finalization writes into -
    their checksum and their AUTO_INCREMENT are not compared here (their rows are judged one by one in
    _kept_problems), their definition is; XITrove's audit table may be missing from `want` (the finalization creates it)."""
    if options not in ("exact", "found-is-dump", "want-is-dump"):
        raise ValueError("options: " + repr(options))
    side = {"found-is-dump": "a", "want-is-dump": "b"}.get(options)
    out = []
    keys = ("engine", "columns", "indexes", "keys", "format", "collation", "comment", "checks")
    for name in sorted(set(found["tables"]) | set(want["tables"])):
        a, b = found["tables"].get(name), want["tables"].get(name)
        if b is None and name == ADMIN_TABLE and name in loose:
            continue
        if a is None or b is None:
            out.append(name + (" (missing)" if a is None else " (not expected)"))
        elif (any(a.get(k) != b.get(k) for k in keys) or not _same_options(a, b, side)
              or (name not in loose and a.get("auto") != b.get("auto"))):
            out.append(name + " (definition)")
        elif name not in loose and (a.get("sum") is None or a.get("sum") != b.get("sum")):
            out.append(name)
    for name in sorted(set(found["triggers"]) | set(want["triggers"])):
        if found["triggers"].get(name) != want["triggers"].get(name):
            out.append("trigger " + name)
    return out


def _row_digest(rows):
    digest = hashlib.sha256()
    for row in rows:
        digest.update(json.dumps([None if v is None else str(v) for v in row]).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _variables_digest(q):
    """Every row of server_variables except the two world-epoch rows (None: no such table)."""
    if not has_table(q, "server_variables"):
        return None
    return _row_digest(q("SELECT * FROM server_variables WHERE name NOT IN (?, ?) ORDER BY name", EPOCH_VARS))


def _kept_rows(q):
    """In the database a backup was read into: the rows of the two tables the finalization writes into, as they must still be
    after it. {'variables': digest, 'admin': None | {'count', 'max_id', 'digest'}}"""
    out = {"variables": _variables_digest(q), "admin": None}
    if has_table(q, ADMIN_TABLE):
        rows = q(f"SELECT * FROM {ADMIN_TABLE} ORDER BY id")
        out["admin"] = {"count": len(rows), "max_id": max([_int(r[0]) for r in rows] or [0]), "digest": _row_digest(rows)}
    return out


def _audit_record(journal):
    """(action, detail, state_before, state_after, operator) of the ONE record a restore adds to XITrove's audit table."""
    lost = journal.get("lost") or {}
    detail = (f"whole-world restore of {os.path.basename(journal['dump'])} (sha256 {journal['dump_sha256'][:16]}), made {journal.get('dump_made')}; "
              + (f"lost: {lost.get('put', 0)} put, {lost.get('take', 0)} take, "
                 + (f"{lost['merge']} merge, " if lost.get('merge') else "")
                 + "".join(f"{lost[op]} {op}, " for op in BAG_OPS if lost.get(op)) + f"{lost.get('void', 0)} void; " if not journal.get("unstartable")
                 else "the database of before did not start and could not be compared; ")
              + f"the data folder of before is kept as {journal['names']['before']}")
    return ("restore", detail, json.dumps({"epoch": journal.get("old_epoch")}), json.dumps({"epoch": journal["new_epoch"]}),
            str(journal.get("operator") or "")[:64])


def _kept_problems(q, journal):
    """The finalization changes exactly this and nothing else: the two world-epoch rows of server_variables (compared
    with the journal's epoch by the caller), and ONE new record in XITrove's audit table when the world has XITrove.
    Every other row of the two tables must be what the verified file held."""
    want = journal["rows"]
    out = []
    if _variables_digest(q) != want.get("variables"):
        out.append("server_variables holds values that are not those of the verified world")
    writes = journal["present"] == "complete"
    was = want.get("admin") or {"count": 0, "max_id": 0, "digest": _row_digest([])}
    if not has_table(q, ADMIN_TABLE):
        if writes or want.get("admin") is not None:
            out.append("the audit table is missing")
        return out
    if want.get("admin") is None and not writes:
        return out + ["an audit table that the verified world does not have"]
    old = q(f"SELECT * FROM {ADMIN_TABLE} WHERE id <= ? ORDER BY id", (was["max_id"],))
    if len(old) != was["count"] or _row_digest(old) != was["digest"]:
        out.append("the audit records of the verified world were changed")
    new = [tuple(r) for r in q(f"SELECT accid, action, detail, state_before, state_after, operator FROM {ADMIN_TABLE} WHERE id > ? ORDER BY id",
                               (was["max_id"],))]
    expected = [("0",) + _audit_record(journal)] if writes else []
    if new != expected:
        out.append("the audit table does not hold exactly the one record of this restore")
    return out


# =====================================================================================================================
# Whole-world restore by a separate data folder (approved 2026-12-01; it replaces the in-place import, which is gone)
#
# Why: a MariaDB process that ends while it drops an InnoDB table can leave that table's file behind; no SQL removes
# it, every later CREATE of that name fails, and repeated failures can keep MariaDB from starting at all (incident
# report of 2026-12-01). So this restore sends NO statement that changes anything to the database in use:
#
#   S0   checks: only the kit's own local database, and only if nothing is in it that could not be carried over
#   S1   guard (in the MariaDB folder), journal 'building'
#   S2   a new data folder beside the one in use (mariadb-install-db), and a second server on it, on its own port
#   S3   database, game user and rights made there; the backup read in; validated
#   S4   what would be lost, in numbers; confirm() decides
#   S5   new world epoch and audit record there; full check; clean stop; the option file of the folder in use copied
#        in; marker written; started once more, full check, accounts and settings compared, clean stop. Journal 'ready'
#   S6   XITROVE_ENABLED = false; the database in use is stopped CLEANLY (never killed). Journal 'old-stopped'
#   S7a  journal 'swap-1', then ONE rename: data -> data-before-restore-<id>
#   S7b  journal 'swap-2', then ONE rename: data-new-<id> -> data
#   S8   MariaDB started on data; full check; journal 'verified'; logs
#   S9   journal removed, then the guard
#
# The folder from before is never written to, never started and never deleted here; discard_previous() is the only
# thing that removes it, on the operator's word. A folder in which anything failed is never used again: it is deleted
# as files while no server runs on it. What is on disk decides how an interrupted restore continues (_resume): every
# layout this sequence can leave has one way forward and one way back, and neither sends SQL to decide.
# =====================================================================================================================
JOURNAL_FORMAT = 4
PHASES = ("building", "ready", "old-stopped", "swap-1", "swap-2", "verified")
JOURNAL_KEYS = ("id", "live", "mariadb_dir", "names", "dump", "dump_sha256", "new_epoch", "port", "port2")
READY_KEYS = ("target", "summary", "present", "rows")      # known from 'ready' on
SYSTEM_SCHEMAS = ("information_schema", "mysql", "performance_schema", "sys")
FACT_VARIABLES = ("lower_case_table_names", "character_set_server", "collation_server", "sql_mode", "default_storage_engine",
                  "innodb_file_per_table", "innodb_page_size", "innodb_default_row_format", "innodb_strict_mode", "aria_page_checksum")
RENAME_WAIT = 30                                           # seconds a rename that is refused is tried again


def _names(restore_id):
    return {"new": NEW_PREFIX + restore_id, "before": OLD_PREFIX + restore_id, "failed": FAILED_PREFIX + restore_id}


def _usable(journal):
    """A journal this version can act on. The folder names in it must be exactly the ones its id gives: a damaged or
    foreign journal can then never point a rename or a deletion at another folder."""
    return (isinstance(journal, dict) and journal.get("format") == JOURNAL_FORMAT and journal.get("phase") in PHASES
            and all(k in journal for k in JOURNAL_KEYS) and re.fullmatch(ID_PATTERN, str(journal.get("id"))) is not None
            and journal.get("names") == _names(journal["id"])
            and (journal["phase"] == "building" or all(k in journal for k in READY_KEYS)))


def _unsupported(text):
    return TroveRefusal("unsupported", text + " Nothing was changed.")


def _is_link(path):
    """A junction or symbolic link (its contents are somewhere else - possibly on another disk)."""
    try:
        if os.path.islink(path):
            return True
        return bool(getattr(os.lstat(path), "st_file_attributes", 0) & 0x400)      # FILE_ATTRIBUTE_REPARSE_POINT
    except OSError:
        return False


def _local_fixed(path):
    """Is this folder on a fixed disk of this computer (not a network share, not a removable or virtual drive)?"""
    if not IS_WINDOWS:
        return True
    import ctypes
    drive = os.path.splitdrive(os.path.abspath(path))[0]
    return bool(drive) and not drive.startswith("\\\\") and ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") == 3


def _option_files(mariadb_dir):
    """Option files MariaDB reads besides the one in its data folder. The restore builds its new folder with the kit's
    own settings; settings that come from one of these would be somebody's it knows nothing about."""
    windir = os.environ.get("WINDIR") or r"C:\Windows"
    drive = os.path.splitdrive(os.path.abspath(mariadb_dir))[0] + os.sep
    places = [windir, drive, "C:\\", mariadb_dir]
    return [os.path.join(p, n) for p in dict.fromkeys(places) for n in ("my.ini", "my.cnf") if os.path.exists(os.path.join(p, n))]


def _folder_bytes(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def _port_open(port):
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", int(port))) == 0


def _alive(pid):
    """Is a process with this id running? (Windows; elsewhere the pid file and the port decide.)"""
    if not IS_WINDOWS or not pid:
        return False
    import ctypes
    handle = ctypes.windll.kernel32.OpenProcess(0x100000, False, int(pid))          # SYNCHRONIZE
    if not handle:
        return False
    try:
        return ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == 258         # WAIT_TIMEOUT: still running
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def _tested_system():
    """The systems a whole-world restore has been tested on. Elsewhere it is refused, not tried."""
    return IS_WINDOWS


def _require_kit_folder(cfg, kit, hooks):
    """S0, files only: is this the kit's own MariaDB, on this computer, in a state a restore can begin in? Returns
    (mariadb_dir, data). Raises TroveRefusal ('no-root': not the kit's database at all; 'unsupported'; 'previous')."""
    _login(cfg, root=True)                                 # ('no-root' when this is not the kit's own database)
    if not _tested_system():
        raise _unsupported("A whole-world restore is only done on Windows so far; it has not been tested on this system.")
    mariadb_dir = cfg.get("mariadb_dir")
    if not mariadb_dir or not os.path.isdir(mariadb_dir):
        raise _unsupported("The launcher's own MariaDB folder was not found.")
    if str(cfg.get("db_host", "127.0.0.1") or "").strip().lower() not in LOCAL_HOSTS:
        raise _unsupported(f"The launcher is set up for a database on another computer ({cfg.get('db_host')}). A whole-world "
                           "restore is only done for the launcher's own database on this computer.")
    if str(cfg.get("mariadb_service") or "").strip():
        raise _unsupported(f"The database runs as a Windows service ({cfg.get('mariadb_service')}), not from the launcher's own "
                           "folder. A whole-world restore is only done for the database the launcher itself starts.")
    data = os.path.join(mariadb_dir, "data")
    if not os.path.isdir(data):
        raise _unsupported("The database folder was not found.")
    if _is_link(data) or _is_link(mariadb_dir):
        raise _unsupported("The database folder is a link to another place. A whole-world restore exchanges folders by "
                           "renaming them, which is only safe for real folders on one disk.")
    fixed = hooks["local_fixed"](mariadb_dir) if hooks.get("local_fixed") else _local_fixed(mariadb_dir)
    if not fixed:
        raise _unsupported("The database folder is not on a fixed disk of this computer (a network or removable drive).")
    found = hooks["option_files"](mariadb_dir) if hooks.get("option_files") else _option_files(mariadb_dir)
    if found:
        raise _unsupported("MariaDB also reads settings from " + ", ".join(found[:3]) + ", which the launcher did not write. A "
                           "restore builds the new database with the launcher's own settings and cannot carry those over.")
    ini = os.path.join(data, "my.ini")
    if os.path.exists(ini):
        try:
            with open(ini, encoding="utf-8", errors="replace") as handle:
                named = re.findall(r"(?im)^\s*datadir\s*=\s*(.+?)\s*$", handle.read())
        except OSError as e:
            raise _unsupported(f"The database's option file could not be read ({e.strerror or type(e).__name__}).") from e
        if any(not _same_path(name.strip("\"'"), data) for name in named):
            raise _unsupported("The database's option file names another data folder than the launcher's own.")
    left = _restore_folders(mariadb_dir)
    if left:
        raise TroveRefusal("previous", "A folder of an earlier whole-world restore is still there (" + ", ".join(left) + "). It is the "
                                       "database as it was before that restore. A new restore begins only when it is gone: "
                                       "python launcher_trove.py discard-previous shows what it is and removes it when you say "
                                       "so. Nothing was changed.")
    return mariadb_dir, data


def _instance_facts(cfg, run):
    """What a restore has to reproduce in the new database besides the world itself: version, the game database's
    default character set, the settings that decide how tables are made and compared, and the game user's rights."""
    root = cli_runner(cfg, database="information_schema", root=True, run=run)
    db, user = cfg["db_name"], cfg["db_user"]
    row = root("SELECT default_character_set_name, default_collation_name FROM information_schema.schemata WHERE schema_name = ?", (db,))
    marks = ", ".join("@@" + name for name in FACT_VARIABLES)
    hosts = sorted(r[0] for r in root("SELECT host FROM mysql.user WHERE user = ?", (user,)))
    accounts = sorted(f"{r[0]}@{r[1]}" for r in root("SELECT user, host FROM mysql.user"))
    grants, admin = [], []
    for host in hosts:
        grants += sorted(r[0] for r in root(f"SHOW GRANTS FOR {_literal(user)}@{_literal(host)}"))
    # The administrators: how each is set up as MariaDB writes it down (every way to log in with its plug-in and, for
    # a password, its hash; whether the account is locked or its password expires; connection limits), and its rights.
    for name in accounts:
        if name.startswith("root@"):
            admin += [r[0] for r in root(f"SHOW CREATE USER 'root'@{_literal(name[5:])}")]
            admin += sorted(r[0] for r in root(f"SHOW GRANTS FOR 'root'@{_literal(name[5:])}"))
    # ...and the plug-ins accounts log in through must be there and active in both (an account can be written down
    # for a plug-in that is not loaded; nobody could then log in with it)
    plugins = sorted(f"{r[0]}={r[1]}" for r in root("SELECT plugin_name, plugin_status FROM information_schema.plugins WHERE plugin_type = 'AUTHENTICATION'"))
    return {"version": root("SELECT @@version")[0][0], "charset": list(row[0]) if row else None,
            "variables": dict(zip(FACT_VARIABLES, root("SELECT " + marks)[0])), "hosts": hosts,
            "grants": hashlib.sha256("\n".join(grants).encode("utf-8")).hexdigest(), "accounts": accounts,
            "admin": hashlib.sha256("\n".join(admin).encode("utf-8")).hexdigest(), "plugins": plugins}


def _admin_hosts():
    """The hosts MariaDB's installer makes an administrator account for on this computer. An administrator account
    for any other host was made by somebody; the new data folder would not have it."""
    import socket
    return {"localhost", "127.0.0.1", "::1", socket.gethostname().lower()}


def _require_plain_instance(cfg, data, run):
    """S0, in the database in use: it holds the game database, the game user and what MariaDB's installer made - and
    nothing else. Anything else could not be carried into the new folder, so it is a refusal, not something to drop."""
    root = cli_runner(cfg, database="information_schema", root=True, run=run)
    db, user = cfg["db_name"], cfg["db_user"]
    datadir = str(root("SELECT @@datadir")[0][0])
    if not _same_path(datadir, data):
        raise _unsupported(f"The database that answers keeps its data in {datadir}, not in the launcher's own folder.")
    extra = sorted(r[0] for r in root("SELECT schema_name FROM information_schema.schemata") if r[0] not in SYSTEM_SCHEMAS + (db, "test"))
    if extra:
        raise _unsupported("This MariaDB also holds other databases (" + ", ".join(extra[:5]) + "). A restore would leave them "
                           "behind in the folder of before, so it is not done while they are there.")
    if _int(root("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'test'")[0][0]):
        raise _unsupported("The database 'test' of this MariaDB is not empty. A restore would leave its tables behind.")
    comment = root("SELECT COALESCE(schema_comment, '') FROM information_schema.schemata WHERE schema_name = ?", (db,))
    if comment and comment[0][0]:
        raise _unsupported(f"The game database carries a comment of its own ({str(comment[0][0])[:60]!r}). A restore makes the database "
                           "anew and would not carry the comment over, so it is not done while the comment is there. (To restore: "
                           "note the comment, remove it as the database's administrator, restore, and set it again.)")
    users = [(r[0], r[1]) for r in root("SELECT user, host FROM mysql.user")]
    admin_hosts = _admin_hosts()
    strange = sorted(h for u, h in users if u == "root" and h.lower() not in admin_hosts)
    if strange:
        raise _unsupported(
            "This MariaDB has an administrator account that MariaDB's installer does not make for this computer: "
            + ", ".join("root@" + h for h in strange[:4]) + ". (The installer makes root for: " + ", ".join(sorted(admin_hosts)) + ".) "
            "If this computer was given another name after the launcher was set up, it is the account for the old name. A restore "
            "builds the database anew and would not have that account, so it is not done while the account is there; the "
            "launcher does not remove or change it. To look at it, as the database's administrator: SELECT user, host FROM "
            "mysql.user;  and  SHOW GRANTS FOR 'root'@'" + strange[0] + "';  If you are certain nobody and no program logs in "
            "with it, the administrator can remove it (DROP USER) and the restore can be done; OPERATOR-RECOVERY.md, "
            "'Other refusals', says more.")
    odd = sorted(f"{u}@{h}" for u, h in users if not (u == "root" or (u, h) in (("mariadb.sys", "localhost"), ("PUBLIC", ""))
                                                      or (u == user and h in ("localhost", "127.0.0.1"))))
    if odd:
        raise _unsupported("This MariaDB has database accounts the launcher did not make (" + ", ".join(odd[:5]) + "). A restore "
                           "would not carry them over.")
    # The administrator accounts MariaDB's installer makes have every right, and nothing else is set up for them. An
    # administrator account that is set up differently would not come out the same in the new folder.
    for u, h in users:
        if u == "root":
            for line in (r[0] for r in root(f"SHOW GRANTS FOR 'root'@{_literal(h)}")):
                plain = re.sub(r" IDENTIFIED (BY PASSWORD|VIA) .*?(?= WITH GRANT OPTION$|$)", "", line)
                if plain not in (f"GRANT ALL PRIVILEGES ON *.* TO `root`@`{h}` WITH GRANT OPTION", f"GRANT PROXY ON ``@`%` TO `root`@`{h}` WITH GRANT OPTION"):
                    raise _unsupported(f"The administrator account root@{h} of this MariaDB is not set up the way MariaDB's installer "
                                       "sets it up. A restore would not carry that over.")
    if _int(root("SELECT COUNT(*) FROM mysql.roles_mapping")[0][0]):
        raise _unsupported("This MariaDB has roles set up. A restore would not carry them over.")
    rights = [(r[0], r[1], r[2]) for r in root("SELECT user, host, db FROM mysql.db")]
    odd = sorted(f"{u}@{h} on {d}" for u, h, d in rights if not ((u == user and d == db) or (u == "PUBLIC" and d.startswith("test"))))
    if odd:
        raise _unsupported("Database rights exist that the launcher did not give (" + ", ".join(odd[:5]) + "). A restore would not "
                           "carry them over.")
    if _int(root("SELECT COALESCE(SUM(JSON_VALUE(priv, '$.access') <> 0), 0) FROM mysql.global_priv WHERE user = ?", (user,))[0][0]):
        raise _unsupported(f"The game's database user {user} has rights on the whole MariaDB, which the launcher did not give.")
    for table in ("tables_priv", "columns_priv", "procs_priv"):
        if _int(root(f"SELECT COUNT(*) FROM mysql.{table} WHERE user <> 'mariadb.sys'")[0][0]):
            raise _unsupported(f"Database rights exist that the launcher did not give (mysql.{table}).")
    for table in ("func", "plugin", "servers", "event"):
        if _int(root(f"SELECT COUNT(*) FROM mysql.{table}")[0][0]):
            raise _unsupported(f"This MariaDB has something set up that a restore would not carry over (mysql.{table}).")
    if _int(root("SELECT @@log_bin")[0][0]) or root("SHOW ALL SLAVES STATUS"):
        raise _unsupported("This MariaDB is set up for replication.")


def _require_room(kit, mariadb_dir, data, manifest, hooks):
    """Room for a second data folder (a new one is about 145 MB before any data) and for reading the backup in."""
    usage = hooks.get("disk_usage") or shutil.disk_usage
    need = _folder_bytes(data) + (200 << 20) + 2 * int(manifest["bytes"])
    for folder, wanted in ((mariadb_dir, need), (os.path.join(kit, "backups"), 64 << 20)):
        try:
            os.makedirs(folder, exist_ok=True)
            free = usage(folder).free
        except OSError as e:
            raise TroveRefusal("check", f"The free disk space of {folder} could not be checked ({e.strerror or type(e).__name__}), so "
                                        "it is not known whether a restore would fit. Nothing was changed.") from e
        if free < wanted:
            raise TroveRefusal("check", f"There is not enough free disk space for a safe restore: {folder} has {free >> 20} MB free, "
                                        f"and about {wanted >> 20} MB are needed. Nothing was changed.")


def _read_marker(folder):
    try:
        with open(os.path.join(folder, MARKER), encoding="utf-8") as handle:
            found = json.load(handle)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _layout(journal):
    """What is on disk: which of the four folders exist, and whether "data" is the one this restore built."""
    mariadb_dir, names = journal["mariadb_dir"], journal["names"]
    data = os.path.join(mariadb_dir, "data")
    there = lambda name: os.path.isdir(os.path.join(mariadb_dir, name))
    out = {"D": os.path.isdir(data), "N": there(names["new"]), "B": there(names["before"]), "F": there(names["failed"])}
    out["marker"] = out["D"] and _read_marker(data).get("id") == journal["id"]
    out["other"] = [n for n in _restore_folders(mariadb_dir) if n not in names.values()]
    return out


def _layout_text(layout):
    return ("data" + (" (the new world)" if layout["marker"] else "") if layout["D"] else "no data folder") + "".join(
        f", {label}" for key, label in (("N", "the new folder"), ("B", "the folder of before"), ("F", "a withdrawn folder")) if layout[key]) + (
        ", and other folders: " + ", ".join(layout["other"]) if layout["other"] else "")


def _rename(source, target, hooks):
    """ONE rename of a folder. Windows refuses it as a whole while any program holds a file in the folder (nothing is
    moved then); it is tried again for a while and then given up - never replaced by copying."""
    if not os.path.isdir(source) or os.path.exists(target):
        raise RuntimeError(f"{os.path.basename(source)} cannot become {os.path.basename(target)}: the folders are not as expected")
    rename = hooks.get("rename") or os.rename
    end = time.time() + float(hooks.get("rename_wait", RENAME_WAIT))
    while True:
        try:
            rename(source, target)
            return
        except OSError as e:
            if time.time() >= end:
                raise RuntimeError(f"the folder {os.path.basename(source)} could not be renamed ({e.strerror or type(e).__name__}): a "
                                   "program is holding a file in it (a virus scanner, a file-sync program, an open window)") from e
            time.sleep(0.5)


def _delete_folder(journal, key):
    """Deletes a folder this restore built and that will never be started again ('new' or 'failed'). Never "data",
    never the folder of before. Files only; no server runs on it (the callers stop it first)."""
    if key not in ("new", "failed"):
        raise ValueError(key)
    path = os.path.join(journal["mariadb_dir"], journal["names"][key])
    if os.path.basename(path) != (NEW_PREFIX if key == "new" else FAILED_PREFIX) + journal["id"] or _is_link(path):
        raise RuntimeError("not a folder of this restore: " + path)
    if os.path.isdir(path):
        shutil.rmtree(path)


def _admin_definitions(cfg, run):
    """How the database in use has its administrator accounts set up: [(host, the CREATE USER statement MariaDB shows
    for it)]. The statement holds the password's hash, never the password; it is kept in memory only (not in the
    journal, not in a log) and is sent to the new database over its connection."""
    root = cli_runner(cfg, database="information_schema", root=True, run=run)
    out = []
    for host in sorted(r[0] for r in root("SELECT host FROM mysql.user WHERE user = 'root'")):
        made = root(f"SHOW CREATE USER 'root'@{_literal(host)}")[0][0]
        if not made.startswith(f"CREATE USER `root`@`{host}`"):
            raise _unsupported(f"The administrator account root@{host} of this MariaDB is written down in a form a restore cannot carry over.")
        out.append((host, made))
    return out


def _set_root_password(cfg2, run, definitions=None):
    """The new data folder is made without a password (none is ever put on a command line). Before anything is in
    it, its administrator accounts are made the same as those of the database in use (`definitions`, see
    _admin_definitions) - which includes the second way to log in that MariaDB's installer sets up on Windows for an
    administrator of the computer. Without definitions (a database that does not start: there is nothing to read
    them from) every administrator account gets the kit's administrator password and nothing else."""
    tool, env = _client(cfg2, "mariadb")
    cmd = tool + [f"--host={cfg2['db_host']}", f"--port={int(cfg2['db_port'])}", "--user=root", "--batch", "--skip-column-names", "--skip-reconnect"]
    empty = dict(os.environ if env is None else env, MYSQL_PWD="")
    hosts = run(cmd, input=b"SELECT host FROM mysql.user WHERE user = 'root';\n", capture_output=True, creationflags=NO_WINDOW, timeout=120, env=empty)
    if hosts.returncode != 0:
        raise RuntimeError("the new database did not accept its first connection: " + _stderr(hosts)[-200:])
    password = _login(cfg2, root=True)[1]
    have = _text(hosts.stdout).split()
    if definitions is None:
        text = "".join(f"SET PASSWORD FOR 'root'@{_literal(h)} = PASSWORD({_literal(password)});\n" for h in have)
    else:
        text = ""
        for host, made in definitions:
            if host in have:
                text += "ALTER USER" + made[len("CREATE USER"):] + ";\n"
            else:                                          # (an administrator account the installer did not make this time)
                text += (made + f";\nGRANT ALL PRIVILEGES ON *.* TO 'root'@{_literal(host)} WITH GRANT OPTION;\n"
                                f"GRANT PROXY ON ''@'%' TO 'root'@{_literal(host)} WITH GRANT OPTION;\n")
        wanted = [host for host, _made in definitions]
        text += "".join(f"DROP USER 'root'@{_literal(h)};\n" for h in have if h not in wanted)
    text += "FLUSH PRIVILEGES;\n"
    done = run(cmd, input=text.encode("utf-8"), capture_output=True, creationflags=NO_WINDOW, timeout=120, env=empty)
    if done.returncode != 0:
        raise RuntimeError("the new database's administrator password could not be set")
    cli_runner(cfg2, database="information_schema", root=True, run=run)("SELECT 1")     # the kit's password is what opens it now


GAME_PORTS = frozenset((3306, 8088, 51220, 54001, 54002, 54003, 54230, 54231))


def _free_local_port():
    """A port of this computer that nothing uses now, chosen by the operating system (never a well-known database port
    another installation might be about to start on)."""
    import socket
    for _ in range(50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        # The game servers' own ports lie in the range the operating system hands out from (54230, 54231, 54001-54003,
        # 51220): the restore's second database must never sit on one of them - not on this installation's, and not
        # on those of another installation of this PC that is being played meanwhile.
        if port not in GAME_PORTS:
            return port
    raise RuntimeError("no free port for the second database")


def _folder_print(path):
    """What a folder holds, without reading the files: every file's name, size and time of last change. Taken of the
    database folder in use right after it was stopped cleanly; a folder that gives the same print later was not
    started, written to, or exchanged for another in between."""
    digest = hashlib.sha256()
    count = 0
    for root_dir, dirs, files in os.walk(path):
        dirs.sort()
        for name in sorted(files):
            info = os.stat(os.path.join(root_dir, name))
            digest.update(f"{os.path.relpath(os.path.join(root_dir, name), path)}|{info.st_size}|{info.st_mtime_ns}\n".encode("utf-8", "replace"))
            count += 1
    return f"{count}:{digest.hexdigest()}"


def _require_folder_of_before(journal):
    """Before the way back puts the folder of before in place again: it must be there under exactly its name, be a real
    folder, not be a folder this restore built, and be as it was when it was stopped. Otherwise nothing is renamed."""
    path = os.path.join(journal["mariadb_dir"], journal["names"]["before"])
    why = None
    if not os.path.isdir(path) or _is_link(path):
        why = "it is not there as a folder of its own"
    elif _read_marker(path).get("id") == journal["id"]:
        why = "it carries the marker of the folder this restore built"
    elif not journal.get("before_print"):
        why = "the journal does not say what it looked like when it was stopped"
    else:
        try:
            if _folder_print(path) != journal["before_print"]:
                why = "it is not as it was when it was stopped (a file was added, removed or changed)"
        except OSError as e:
            why = f"it could not be looked at ({e.strerror or type(e).__name__})"
    if why:
        raise TroveRefusal("mixed", f"The way back was not taken: the database folder of before ({journal['names']['before']}) cannot be "
                                    f"established as the one that was stopped - {why}. Nothing was renamed and nothing can start. "
                                    "OPERATOR-RECOVERY.md says how to tell what state the folders are in.")


def _second_cfg(cfg, port):
    return dict(cfg, db_host="127.0.0.1", db_port=int(port))


def _wait_closed(port, process=None, pid=None, pid_file=None, seconds=120):
    """After a SHUTDOWN: wait until the port is closed AND the process has ended. False when it has not by then."""
    end = time.time() + seconds
    while time.time() < end:
        gone = process.poll() is not None if process is not None else not _alive(pid)
        if gone and not _port_open(port) and not (pid_file and os.path.exists(pid_file)):
            time.sleep(1.0)                                # (its last files are closed a moment after the process is gone)
            return True
        time.sleep(0.25)
    return False


def _stop_server(cfg, folder, run, process=None):
    """A CLEAN stop of the MariaDB that answers on cfg's port - only if it is the one running on `folder` (asked of
    the server itself). Nothing answering: nothing to stop. Raises RuntimeError when it is another one, or does not
    stop; it is never killed."""
    port = int(cfg.get("db_port", 3306))
    if not _port_open(port):
        if process is not None and process.poll() is None:
            raise RuntimeError("the database's process is running but does not answer")
        return False
    root = cli_runner(cfg, database="information_schema", root=True, run=run)
    row = root("SELECT @@datadir, @@pid_file")[0]
    if not _same_path(row[0], folder):
        raise RuntimeError(f"the database on port {port} runs on {row[0]}, not on {folder}")
    pid = None
    try:
        with open(row[1], encoding="ascii", errors="replace") as handle:
            pid = int(handle.read().strip())
    except (OSError, ValueError):
        pass
    run_sql(cfg, "SHUTDOWN;\n", database="information_schema", root=True, run=run)
    if not _wait_closed(port, process, pid, row[1]):
        raise RuntimeError("the database did not stop")
    return True


def _start_server(cfg, journal, folder, port, log):
    """Starts MariaDB on one of this restore's folders (launcher_setup.start_mariadb, with the guard's id)."""
    import launcher_setup
    usual = _same_path(folder, os.path.join(journal["mariadb_dir"], "data"))
    made = []

    def popen(*args, **kw):
        made.append(subprocess.Popen(*args, **kw))
        return made[-1]
    try:
        process = launcher_setup.start_mariadb(journal["mariadb_dir"], int(port), popen=popen, wait=90, _retry=False,
                                               guard=journal["id"], data=None if usual else folder)
    except Exception:
        # A second server that does not come up is ended: it is the restore's own, on a folder that is deleted next.
        # A server on "data" is never ended here.
        if not usual:
            for process in made:
                if process.poll() is None:
                    process.kill()
                    process.wait()
        raise
    if process is None:
        raise RuntimeError(f"something else is already answering on port {port}")
    return process


def _bag_changes(lost):
    """Of a "lost" count: the changes to squad bags that are not transfers with an inventory (moves, what mates used,
    what was added to or rescued from a bag)."""
    return sum(lost.get(op, 0) for op in BAG_OPS if op not in TRANSFER_OPS)


def _lost_between(q_live, q_new):
    """S4: transfers and cancellations recorded in the world in use that the backup does not have (by account and
    request id - right also when the world in use is itself the result of an earlier restore)."""
    out = {"put": 0, "take": 0, "void": 0}                       # (+ "merge" when merges are among them: Merge Stacks)
    if not has_table(q_live, "warehouse_log"):
        return out
    have = set()
    if has_table(q_new, "warehouse_log"):
        have = {(r[0], r[1]) for r in q_new("SELECT accid, reqid FROM warehouse_log")}
    for r in q_live("SELECT op, accid, reqid FROM warehouse_log"):
        if (r[1], r[2]) not in have:
            out[str(r[0])] = out.get(str(r[0]), 0) + 1
    return out


def _world_problems(cfg, journal, run):
    """Is the game database on cfg's server the complete, finalized world this restore validated? [] when it is."""
    live = journal["live"]
    root = cli_runner(cfg, database="information_schema", root=True, run=run)
    q_live = cli_runner(cfg, database=live, root=True, run=run)
    problems = []
    unlike = _differences(_describe(root, live), journal["target"], loose=LOOSE_TABLES)
    if unlike:
        problems.append("not the verified world in: " + ", ".join(unlike[:8]))
    broken = _broken_tables(root, live)
    if broken:
        problems.append("tables that cannot be opened: " + ", ".join(broken[:8]))
    extra = other_objects(q_live)
    if extra:
        problems.append("unexpected: " + ", ".join(extra[:5]))
    if epoch(q_live) != journal["new_epoch"]:
        problems.append("the world epoch is not the new one")
    if dict(summary(q_live), epoch=None) != dict(journal["summary"], epoch=None):
        problems.append("XITrove's records are not those of the verified world")
    problems += _kept_problems(q_live, journal)
    return problems


def _unstartable_evidence(cfg, kit, mariadb_dir, data, dump_path, manifest):
    """The recovery path for a database that does not start (restore_world(unstartable=True)). Nothing can be asked of
    that database, so everything here is read from files. Returns {'charset', 'has_xitrove', 'unverified': [text]};
    raises TroveRefusal when this installation, its database folder or the backup cannot be established."""
    live = cfg["db_name"]
    port = int(cfg.get("db_port", 3306))
    if _port_open(port):
        raise TroveRefusal("check", f"Something answers on the database's port {port}. This path is only for a database that does "
                                    "not start; restore in the usual way. Nothing was changed.")
    # the database's own log: its last start did not get as far as accepting connections
    try:
        logs = [os.path.join(data, n) for n in os.listdir(data) if n.lower().endswith(".err")]
        newest = max(logs, key=os.path.getmtime)
        with open(newest, "rb") as handle:
            handle.seek(max(0, os.path.getsize(newest) - 200000))
            tail = handle.read().decode("utf-8", "replace")
    except (OSError, ValueError) as e:
        raise TroveRefusal("check", "The database's own log was not found in its folder, so it cannot be established that it does "
                                    "not start. Nothing was changed.") from e
    last = max(tail.rfind("Starting MariaDB"), tail.rfind("starting as process"))
    if last < 0 or "ready for connections" in tail[last:]:
        raise TroveRefusal("check", "The database's own log does not show a start that failed (its last start reached 'ready for "
                                    "connections', or no start is in it). Start the launcher normally and restore in the usual "
                                    "way. Nothing was changed.")
    # the folder is this installation's game database
    folder = os.path.join(data, live)
    charset = None
    try:
        with open(os.path.join(folder, "db.opt"), encoding="utf-8", errors="replace") as handle:
            opt = dict(line.strip().split("=", 1) for line in handle if "=" in line)
        charset = [opt["default-character-set"], opt["default-collation"]]
    except (OSError, KeyError, ValueError) as e:
        raise TroveRefusal("check", f"The folder of the game database ({live}) was not found in the database folder, or its settings "
                                    "cannot be read, so it cannot be established that this is the installation the backup "
                                    "belongs to. Nothing was changed.") from e
    if not all(re.fullmatch(r"[A-Za-z0-9_]+", str(part)) for part in charset):
        raise TroveRefusal("check", "The game database's character set could not be read from its folder. Nothing was changed.")
    if str(opt.get("comment") or "").strip():
        raise _unsupported("The game database carries a comment of its own. A restore makes the database anew and would not carry "
                           "the comment over.")
    schemas = sorted(n for n in os.listdir(data) if os.path.isdir(os.path.join(data, n)))
    extra = [n for n in schemas if n not in ("mysql", "performance_schema", "sys", "test", live)]
    if extra:
        raise _unsupported("The database folder also holds other databases (" + ", ".join(extra[:5]) + "). They would be left "
                           "behind in the folder of before.")
    if os.path.isdir(os.path.join(data, "test")) and [n for n in os.listdir(os.path.join(data, "test")) if n.lower() != "db.opt"]:
        raise _unsupported("The database 'test' in the database folder is not empty.")
    # the backup is of this installation: named for this database, and of the same world as this kit's newest backup
    if manifest.get("database") != live:
        raise TroveRefusal("backup", "That backup is of another database than the one this launcher uses. Nothing was changed.")
    backups = os.path.join(kit, "backups")
    known = []
    try:
        for name in os.listdir(backups):
            if name.endswith(MANIFEST_EXT):
                try:
                    with open(os.path.join(backups, name), encoding="utf-8") as handle:
                        other = json.load(handle)
                    if isinstance(other, dict) and other.get("world_id") and other.get("database") == live:
                        known.append((str(other.get("made") or ""), other["world_id"], name))
                except (OSError, ValueError):
                    pass
    except OSError:
        pass
    inside = _same_path(os.path.dirname(os.path.abspath(dump_path)), backups)
    if not manifest.get("world_id") or not known or max(known)[1] != manifest["world_id"] or not (
            inside or any(w == manifest["world_id"] for _made, w, _name in known)):
        raise TroveRefusal("backup", "It cannot be established that this backup is of the world of this installation: the newest "
                                     "backup in this launcher's backups folder is of another world, or there is none to compare "
                                     "with. Nothing was changed.")
    return {"charset": charset, "has_xitrove": all(os.path.exists(os.path.join(folder, t + ".frm")) for t in TABLES),
            "unverified": [
                "The database of before does not start, so nothing in it could be read.",
                "Database accounts and rights other than the game's own are NOT carried over; whether there were any could not be checked.",
                "The new database's administrator accounts get the launcher's administrator password and nothing else; how they were set "
                "up before could not be read.",
                "What the world of before held that the backup does not (XITrove transfers, cancellations, everything played since "
                "the backup) could not be counted.",
                "The settings of the database of before could not be compared with the new one's.",
                "The folder of before is kept unchanged as " + OLD_PREFIX + "<id>; it is never deleted automatically."]}


def restore_world(cfg, dump_path, kit=None, confirm=None, log=print, run=subprocess.run, running=None, restart=None,
                  operator="", hooks=None, preview=False, unstartable=False):
    """The whole-world restore (steps: see the comment above), holding the kit's busy lock from the first check to the
    end. preview=True: S0-S4 only - the backup is read into a new folder and judged, what a restore would lose is
    returned ({'lost': {...}, 'text': ...}), and that folder is removed again; the world in use is not touched.
    unstartable=True: the recovery path for a database that does not start (never entered by PLAY or by any automatic
    path; confirm is required). `restart` is accepted for callers of the earlier version and not used."""
    try:
        with _Busy(kit or KIT_DIR, "restore"):
            return _restore_world(cfg, dump_path, kit, confirm, log, run, running, operator, hooks, preview, unstartable)
    except _BusyHeld as e:
        raise TroveRefusal("busy", "A backup or another restore of this database is running (" + _holder(e.held) + "). Nothing was changed.")


def restore_consequences(cfg, dump_path, kit=None, log=lambda line: None, run=subprocess.run, running=None):
    """What restoring this backup would lose, without restoring it (restore_world with preview=True)."""
    return restore_world(cfg, dump_path, kit=kit, log=log, run=run, running=running, preview=True)


def _restore_world(cfg, dump_path, kit, confirm, log, run, running, operator, hooks, preview, unstartable):
    import launcher_setup
    kit = kit or KIT_DIR
    hooks = hooks or {}
    live = cfg["db_name"]

    # S0
    require_no_restore(kit)
    is_running = servers_running() if running is None else bool(running() if callable(running) else running)
    if is_running:
        raise TroveRefusal("running", "The game servers are running. Stop them (and close the game) first. Nothing was changed.")
    mariadb_dir, data = _require_kit_folder(cfg, kit, hooks)
    if not _clear_leftover_guard(mariadb_dir, kit):
        raise TroveRefusal("marked", _foreign_text(mariadb_dir))
    manifest = read_manifest(dump_path)
    if manifest.get("servers_running") is not False:
        raise TroveRefusal("backup", "That backup was made while the game servers were running, so it cannot be shown to be "
                                     "one consistent state of the whole world. Only a backup made with the game closed can "
                                     "be restored. Nothing was changed.")
    _require_room(kit, mariadb_dir, data, manifest, hooks)
    if unstartable:
        if preview or confirm is None:
            raise TroveRefusal("check", "Replacing a database that does not start is only done on an explicit confirmation. Nothing was changed.")
        evidence = _unstartable_evidence(cfg, kit, mariadb_dir, data, dump_path, manifest)
        facts, live_activity, live_epoch, admin = {"charset": evidence["charset"]}, evidence["has_xitrove"], None, None
    else:
        q_live = cli_runner(cfg, database=live, root=True, run=run)
        try:
            _require_plain_instance(cfg, data, run)
            extra = other_objects(q_live)
            if extra:
                raise _unsupported("This world's database contains something the restore cannot carry (" + ", ".join(extra[:5]) + ").")
            live_activity, live_epoch, here = has_activity(q_live), epoch(q_live), world_id(q_live)
            facts = _instance_facts(cfg, run)
            admin = _admin_definitions(cfg, run)
        except TroveRefusal:
            raise
        except Exception as e:
            raise TroveRefusal("check", f"The database could not be read ({str(e)[:160]}). Nothing was changed. (If the database "
                                        "does not start at all: OPERATOR-RECOVERY.md, 'The database does not start'.)") from e
        if not manifest.get("world_id") or (manifest["world_id"] != here and not _started_over_from(q_live, manifest)):
            raise TroveRefusal("backup", "That backup is not a backup of this world. Nothing was changed.")
        if not facts.get("charset"):
            raise TroveRefusal("check", "The game database was not found. Nothing was changed.")

    # S1
    restore_id = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(4)
    port, port2 = int(cfg.get("db_port", 3306)), int(hooks["port2"]() if hooks.get("port2") else _free_local_port())
    journal = {"format": JOURNAL_FORMAT, "phase": "building", "id": restore_id, "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "live": live, "mariadb_dir": os.path.abspath(mariadb_dir), "names": _names(restore_id), "port": port, "port2": port2,
               "dump": os.path.abspath(dump_path), "dump_sha256": manifest["sha256"], "dump_made": manifest.get("made"),
               "world_id": manifest.get("world_id"), "old_epoch": live_epoch, "new_epoch": None, "operator": operator,
               "preview": bool(preview), "unstartable": bool(unstartable)}
    new = os.path.join(mariadb_dir, journal["names"]["new"])
    cfg2 = _second_cfg(cfg, port2)
    _write_guard(mariadb_dir, kit, restore_id)
    _checkpoint(hooks, "guard-written")
    _write_journal(kit, journal)
    _checkpoint(hooks, "journal-written")
    process = None

    def abandon():
        """Building did not succeed (or was a preview, or was cancelled): the new folder goes, the world was never touched."""
        nonlocal process
        if process is not None and process.poll() is None:
            try:
                _stop_server(cfg2, new, run, process)
            except Exception:
                process.kill()                             # (the restore's OWN second server, on the folder that is deleted next)
                process.wait()
        process = None
        _delete_folder(journal, "new")
        _remove_journal(kit)
        _remove_guard(mariadb_dir)

    try:
        # S2
        log("Building a separate copy of the database to read the backup into...")
        launcher_setup.init_mariadb(mariadb_dir, None, port2, data=new, guard=restore_id)
        _checkpoint(hooks, "folder-created")
        process = _start_server(cfg, journal, new, port2, log)
        _set_root_password(cfg2, run, admin)
        _checkpoint(hooks, "second-started")

        # S3
        user, password = _login(cfg)
        charset, collation = facts["charset"]
        run_sql(cfg2, f"CREATE DATABASE {_name(live)} DEFAULT CHARACTER SET {charset} COLLATE {collation};\n"
                      + "".join(f"CREATE USER {_literal(user)}@{_literal(h)} IDENTIFIED BY {_literal(password)};\n"
                                f"GRANT ALL PRIVILEGES ON {_name(live)}.* TO {_literal(user)}@{_literal(h)};\n" for h in ("localhost", "127.0.0.1"))
                      + "FLUSH PRIVILEGES;\n", database="information_schema", root=True, run=run)
        if hooks.get("import"):
            hooks["import"](cfg2, dump_path)
        else:
            run_sql(cfg2, None, database=live, root=True, run=run, stdin_file=dump_path)
        _checkpoint(hooks, "imported")
        root2 = cli_runner(cfg2, database="information_schema", root=True, run=run)
        q_new = cli_runner(cfg2, database=live, root=True, run=run)
        found = _validate(q_new, manifest, live_activity)
        if _broken_tables(root2, live):
            raise TroveRefusal("backup", "A table of the backup could not be opened after it was read in. Nothing was changed.")
        _checkpoint(hooks, "validated")

        # S4
        if unstartable:
            lost = {"put": 0, "take": 0, "void": 0}
            info = {"made": manifest.get("made"), "reason": manifest.get("reason"), "lost": None, "backup": found,
                    "unstartable": True, "unverified": evidence["unverified"],
                    "text": (f"The database does not start. This replaces it by the backup of {str(manifest.get('made', '?')).replace('T', ' ')}. "
                             "Everything done since then is lost. " + " ".join(evidence["unverified"]))}
        else:
            lost = _lost_between(q_live, q_new)
            info = {"made": manifest.get("made"), "reason": manifest.get("reason"), "lost": lost,
                    "servers_were_running": bool(manifest.get("servers_running")), "backup": found,
                    "text": (f"This puts the whole world back to {str(manifest.get('made', '?')).replace('T', ' ')}. Everything done "
                             f"since then is lost, including {sum(lost.get(op, 0) for op in TRANSFER_OPS)} XITrove transfer(s)"
                             + (f", {lost['merge']} merge(s) of stored stacks" if lost.get('merge') else "")
                             + (f", {_bag_changes(lost)} change(s) to squad mates' bags" if _bag_changes(lost) else "") + " and "
                             f"{lost['void']} cancellation(s).")}
        if preview:
            abandon()
            return dict(info, preview=True)
        if confirm is not None and not confirm(info):
            abandon()
            raise TroveRefusal("cancelled", "The restore was cancelled. Nothing was changed.")
        _checkpoint(hooks, "confirmed")

        # S5
        log("Checking the copy...")
        journal.update(target=_describe(root2, live), rows=_kept_rows(q_new), summary=found, present=found["present"], lost=lost,
                       new_epoch=_new_epoch(kit, [live_epoch, found.get("epoch")]))
        text = "".join(f"INSERT INTO server_variables (name, value) VALUES ({_literal(n)}, {v}) ON DUPLICATE KEY UPDATE value = VALUES(value);\n"
                       for n, v in zip(EPOCH_VARS, journal["new_epoch"]))
        ddl = ""
        if journal["present"] == "complete":
            ddl = ADMIN_DDL + ";\n"
            text += _bind(f"INSERT INTO {ADMIN_TABLE} (accid, action, detail, state_before, state_after, operator) VALUES (0, ?, ?, ?, ?, ?);\n",
                          _audit_record(journal))
        run_sql(cfg2, ddl + "START TRANSACTION;\n" + text + "COMMIT;\n", database=live, root=True, run=run)
        _checkpoint(hooks, "finalized")
        problems = _world_problems(cfg2, journal, run)
        if problems:
            raise RuntimeError("the copy did not pass its checks (" + "; ".join(problems[:4]) + ")")
        _stop_server(cfg2, new, run, process)
        process = None
        # the option file of the folder in use (it names "data", which is what this folder is about to be called)
        ini, mine = os.path.join(data, "my.ini"), os.path.join(new, "my.ini")
        if os.path.exists(ini):
            shutil.copyfile(ini, mine)
        elif os.path.exists(mine):
            os.remove(mine)
        # ...and which tables this world has: every table of the validated backup, plus XITrove's audit table when
        # the finalization made it. discard_previous() later asks that all of them are still there. A world from
        # before XITrove has no warehouse tables in this list; one that used XITrove has them.
        world_tables = sorted(set(journal["target"]["tables"]) | ({ADMIN_TABLE} if journal["present"] == "complete" else set()))
        _write_atomic(os.path.join(new, MARKER), json.dumps({"id": restore_id, "dump_sha256": manifest["sha256"],
                                                             "new_epoch": journal["new_epoch"], "made": journal["started"],
                                                             "xitrove": journal["present"], "tables": world_tables}).encode("utf-8"))
        _checkpoint(hooks, "marker-written")
        process = _start_server(cfg, journal, new, port2, log)
        problems = _world_problems(cfg2, journal, run)
        mine = _instance_facts(cfg2, run)
        if not unstartable:
            problems += [f"{key} differs from the database in use" for key in ("version", "charset", "variables", "hosts", "grants", "accounts", "admin", "plugins")
                         if mine.get(key) != facts.get(key)]
        cli_runner(cfg2, run=run)("SELECT 1")              # the game's own user can log in and reach the world
        if problems:
            raise RuntimeError("the copy did not pass its checks after a restart (" + "; ".join(problems[:4]) + ")")
        _stop_server(cfg2, new, run, process)
        process = None
        journal["phase"] = "ready"
        _write_journal(kit, journal)
        _checkpoint(hooks, "ready")
    except Interrupted:
        raise                                              # (test: the launcher died here; nothing is cleaned up)
    except TroveRefusal as e:
        if os.path.exists(journal_path(kit)):
            try:
                abandon()
            except Exception as e:
                raise TroveRefusal("interrupted", "The restore could not be prepared, and the folder it had begun could not be removed ("
                                   + str(e)[:160] + "). The world in use was not touched. Finish the interrupted restore removes it.") from e
        if "Nothing was changed" not in str(e):            # (a judgement of the backup, made in the new folder, which is gone again)
            raise TroveRefusal(e.code, str(e) + " Nothing was changed.") from e
        raise
    except Exception as e:
        try:
            abandon()
        except Exception as again:
            raise TroveRefusal("interrupted", f"The restore could not be prepared ({str(e)[:200]}), and the folder it had begun could "
                               f"not be removed ({str(again)[:120]}). The world in use was not touched. Finish the interrupted "
                               "restore removes it.") from e
        raise TroveRefusal("failed", f"The backup could not be prepared ({str(e)[:240]}). The world in use was not touched. Nothing was changed.") from e

    # S6 - S9
    return _guarded(lambda: _activate(cfg, kit, journal, log, run, hooks, running))


def _guarded(action):
    """From 'ready' on: whatever goes wrong, the journal stays and says where things are."""
    try:
        return action()
    except (Interrupted, TroveRefusal):
        raise
    except Exception as e:
        raise TroveRefusal("interrupted", f"The restore stopped part-way ({str(e)[:240]}). Its journal is kept, so nothing can start. "
                                          "Finish the interrupted restore (CHARACTERS page, or: python launcher_trove.py recover) "
                                          "continues it; python launcher_trove.py rollback puts the database folder of before "
                                          "back in place.") from e


def _stop_second(cfg, journal, run):
    """The restore's second server, if it is still running after an interruption (asked whether it is that one first)."""
    new = os.path.join(journal["mariadb_dir"], journal["names"]["new"])
    if _port_open(journal["port2"]):
        _stop_server(_second_cfg(cfg, journal["port2"]), new, run)


def _activate(cfg, kit, journal, log, run, hooks, running=None):
    """S6 - S7b: the folder in use is stopped cleanly and set aside by one rename; the new one takes its name by one more."""
    mariadb_dir, names = journal["mariadb_dir"], journal["names"]
    data = os.path.join(mariadb_dir, "data")
    # Building the new folder took a while. Before the database in use is stopped, the two things the beginning made
    # sure of are made sure of again: no game server is running (one started by hand meanwhile would lose its database
    # under it), and the guard in the MariaDB folder is still this restore's (nobody replaced or removed it).
    if servers_running() if running is None else bool(running() if callable(running) else running):
        raise TroveRefusal("running", "The game servers are running, so the database was not stopped and nothing was exchanged. The "
                                      "restore is prepared and stays closed: stop the servers, then Finish the interrupted restore "
                                      "(or python launcher_trove.py rollback to call it off).")
    guard = _read_guard(mariadb_dir)
    if guard is None or guard.get("id") != journal["id"]:
        raise TroveRefusal("identity", f"The database folder {mariadb_dir} no longer carries the guard of this restore, so nothing was "
                                       "stopped and nothing was exchanged. Nothing can start; python launcher_trove.py status shows "
                                       "what is there.")
    _checkpoint(hooks, "rechecked")
    _stop_second(cfg, journal, run)
    if force_setting_off(cfg):
        journal["setting_forced"] = True
    log("Stopping the database...")
    _stop_server(cfg, data, run)                           # (clean, or not at all: it is never killed)
    journal["before_print"] = _folder_print(data)          # (what the way back will ask of the folder it puts back)
    journal["phase"] = "old-stopped"
    _write_journal(kit, journal)
    _checkpoint(hooks, "old-stopped")
    journal["phase"] = "swap-1"
    _write_journal(kit, journal)
    _checkpoint(hooks, "swap-1-intent")
    _rename(data, os.path.join(mariadb_dir, names["before"]), hooks)
    _checkpoint(hooks, "renamed-1")
    return _second_rename(cfg, kit, journal, log, run, hooks)


def _second_rename(cfg, kit, journal, log, run, hooks):
    mariadb_dir, names = journal["mariadb_dir"], journal["names"]
    journal["phase"] = "swap-2"
    _write_journal(kit, journal)
    _checkpoint(hooks, "swap-2-intent")
    _rename(os.path.join(mariadb_dir, names["new"]), os.path.join(mariadb_dir, "data"), hooks)
    _checkpoint(hooks, "renamed-2")
    return _finish(cfg, kit, journal, log, run, hooks)


def _finish(cfg, kit, journal, log, run, hooks):
    """S8 - S9: the new world, now in "data", is started and checked; then the journal and the guard go."""
    mariadb_dir = journal["mariadb_dir"]
    data = os.path.join(mariadb_dir, "data")
    if _read_marker(data).get("id") != journal["id"]:
        raise RuntimeError("the database folder is not the one this restore built")
    # The world is checked HERE, every time this is reached - also when the journal already says 'verified'. That
    # word records a check that passed once; the restore may have been interrupted after it, and what is in "data" now
    # is what the journal and the guard are about to be removed for. Only a check that passes now releases them.
    first = journal["phase"] != "verified"
    log("Starting the restored database..." if first else "Checking the restored database once more...")
    if not _port_open(journal["port"]):
        _start_server(cfg, journal, data, journal["port"], log)
    row = cli_runner(cfg, database="information_schema", root=True, run=run)("SELECT @@datadir")[0]
    if not _same_path(row[0], data):
        raise RuntimeError(f"the database that answers runs on {row[0]}")
    if first:
        _checkpoint(hooks, "started")
    problems = _world_problems(cfg, journal, run)
    if problems:
        raise RuntimeError("the restored world did not pass its checks (" + "; ".join(problems[:4]) + ")")
    cli_runner(cfg, run=run)("SELECT 1")
    if first:
        journal["phase"] = "verified"
        _write_journal(kit, journal)
        _checkpoint(hooks, "verified")
    # The two log lines of a finished restore. Written once, also when the restore was interrupted right after
    # 'verified' and is finished later: a line that is there already (it carries this restore's id) is not written again.
    new_epoch = journal["new_epoch"]

    def logged(name, mark):
        try:
            with open(os.path.join(kit, "backups", name), encoding="utf-8") as handle:
                return any(mark in line for line in handle)
        except OSError:
            return False
    if not logged(EPOCH_LOG, journal["id"]):
        _append(kit, EPOCH_LOG, f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {new_epoch[0]}/{new_epoch[1]} after restoring "
                                + os.path.basename(journal["dump"]) + " (restore " + journal["id"] + ")")
    if not logged(RESTORE_LOG, '"id": "' + journal["id"] + '"'):
        _append(kit, RESTORE_LOG, json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "id": journal["id"], "direction": "backup", "dump": journal["dump"],
                                              "dump_sha256": journal["dump_sha256"], "dump_made": journal.get("dump_made"),
                                              "previous": journal["names"]["before"], "lost": journal.get("lost"),
                                              "old_epoch": journal.get("old_epoch"), "new_epoch": new_epoch,
                                              "unstartable": bool(journal.get("unstartable")), "operator": journal.get("operator", "")}))
    _checkpoint(hooks, "logged")
    _remove_journal(kit)
    _checkpoint(hooks, "journal-removed")
    _remove_guard(mariadb_dir)
    log("The world was restored. The database as it was before is kept in the folder " + journal["names"]["before"]
        + " until you remove it (python launcher_trove.py discard-previous).")
    return {"restored": True, "outcome": "restored", "made": journal.get("dump_made"), "lost": journal.get("lost"),
            "previous": journal["names"]["before"], "epoch": journal["new_epoch"]}


def _abandon(cfg, kit, journal, log, run):
    """Nothing was exchanged yet: the new folder is deleted and the restore is over. The world in use was never touched."""
    _stop_second(cfg, journal, run)
    _delete_folder(journal, "new")
    if journal.get("setting_forced"):
        _quiet(lambda: _setting_back_on(cfg))
    _remove_journal(kit)
    _remove_guard(journal["mariadb_dir"])
    log("The interrupted restore had not changed the world. It is as it was before; nothing was restored.")
    return {"outcome": "not-restored", "restored": False}


def _back_done(cfg, kit, journal, log):
    # (if the restore had already written its line in the restore log, the log also says that it was taken back)
    try:
        with open(os.path.join(kit, "backups", RESTORE_LOG), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        lines = []
    mark = '"id": "' + journal["id"] + '"'
    if any(mark in line for line in lines) and not any(mark in line and '"rolled_back"' in line for line in lines):
        _append(kit, RESTORE_LOG, json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "id": journal["id"], "rolled_back": True,
                                              "previous": journal["names"]["before"]}))
    _delete_folder(journal, "failed")
    _delete_folder(journal, "new")
    if journal.get("setting_forced"):
        _quiet(lambda: _setting_back_on(cfg))
    _remove_journal(kit)
    _remove_guard(journal["mariadb_dir"])
    log("The database folder of before is back in place. The world is as it was before the restore.")
    return {"outcome": "rolled-back", "restored": False}


def _resume(cfg, kit, journal, back, log, run, hooks, running=None):
    """Continues an interrupted restore from what is on disk. back=False: forward; back=True: to the world of before.
    A direction once taken backwards is kept (the journal says so)."""
    hooks = hooks or {}
    mariadb_dir, names, phase = journal["mariadb_dir"], journal["names"], journal["phase"]
    data = os.path.join(mariadb_dir, "data")
    path = lambda key: os.path.join(mariadb_dir, names[key])
    L = _layout(journal)
    went_back = bool(journal.get("back"))
    back = back or went_back
    refuse = TroveRefusal("mixed", "The database folders are not in a state this restore can have left (" + _layout_text(L) + "; journal: "
                                   + phase + (", going back" if went_back else "") + "). Nothing was touched and nothing can start. "
                                   "OPERATOR-RECOVERY.md says how to tell what happened.")
    if L["other"]:
        raise refuse
    shape = (L["D"], L["N"], L["B"], L["F"])

    # the world in use was not set aside yet
    if L["D"] and not L["marker"] and not L["B"] and not L["F"] and not went_back and phase in ("building", "ready", "old-stopped", "swap-1"):
        if back or phase == "building" or not L["N"]:
            return _abandon(cfg, kit, journal, log, run)   # (a folder that was being built is never continued)
        return _activate(cfg, kit, journal, log, run, hooks, running)

    # between the two renames
    if shape == (False, True, True, False) and phase in ("swap-1", "swap-2"):
        if not back:
            return _second_rename(cfg, kit, journal, log, run, hooks)
        _require_folder_of_before(journal)
        journal["back"] = True
        _write_journal(kit, journal)
        _checkpoint(hooks, "back-intent")
        _rename(path("before"), data, hooks)
        _checkpoint(hooks, "back-renamed")
        return _back_done(cfg, kit, journal, log)

    # both renames done
    if shape == (True, False, True, False) and L["marker"] and phase in ("swap-2", "verified"):
        if not back:
            return _finish(cfg, kit, journal, log, run, hooks)
        # Also from 'verified' - under conditions (owner's decision, 2026-12-01): the journal still exists, so the
        # launcher has started nothing on the restored world and every operation on it was refused; no game server is
        # running (asked by the caller); and the folder of before is the one that was stopped, unchanged (asked here).
        # Once the journal is gone the restore is complete and the launcher offers no way back.
        _require_folder_of_before(journal)
        journal["back"] = True
        _write_journal(kit, journal)
        _checkpoint(hooks, "back-intent")
        _stop_server(cfg, data, run)                       # (the NEW world's server, if it runs; cleanly)
        _rename(data, path("failed"), hooks)
        _checkpoint(hooks, "back-renamed-1")
        _rename(path("before"), data, hooks)
        _checkpoint(hooks, "back-renamed")
        return _back_done(cfg, kit, journal, log)

    # going back, between its renames
    if shape == (False, False, True, True) and went_back:
        _require_folder_of_before(journal)
        _rename(path("before"), data, hooks)
        _checkpoint(hooks, "back-renamed")
        return _back_done(cfg, kit, journal, log)

    # going back, the folder of before is in place again; what the restore built is still to be deleted
    if L["D"] and not L["marker"] and not L["B"] and went_back:
        return _back_done(cfg, kit, journal, log)

    raise refuse


def _pending(kit, running, cfg):
    """The usable journal of an interrupted restore, or None. Refuses while servers run, when the journal cannot be
    used, and when the launcher is no longer set up for the MariaDB folder the journal was written in."""
    journal = restore_pending(kit)
    if journal is None:
        return None
    if servers_running() if running is None else bool(running() if callable(running) else running):
        raise TroveRefusal("running", "The game servers are running. Stop them first.")
    if not _usable(journal):
        raise TroveRefusal("mixed", "The restore journal cannot be read, is not complete, or is of another version, so the "
                                    "interrupted restore cannot be finished or undone automatically. Nothing was changed and "
                                    "nothing can start. OPERATOR-RECOVERY.md says how to tell what state the folders are in.")
    if not cfg.get("mariadb_dir") or not _same_path(cfg["mariadb_dir"], journal["mariadb_dir"]) or cfg.get("db_name") != journal["live"]:
        raise TroveRefusal("identity", f"The interrupted restore was begun on the database {journal['live']} in {journal['mariadb_dir']}; "
                                       f"the launcher is now set up for {cfg.get('db_name')} in {cfg.get('mariadb_dir')}. Nothing was "
                                       "touched and nothing can start.")
    guard = _read_guard(journal["mariadb_dir"])
    if guard is None or guard.get("id") != journal["id"]:
        raise TroveRefusal("identity", f"The database folder {journal['mariadb_dir']} does not carry the guard of the interrupted "
                                       "restore, so it cannot be established that this is the folder it was working on. Nothing "
                                       "was touched and nothing can start.")
    return journal


def _locked(kit, action):
    """An action of an interrupted restore, alone: under the same lock as restore_world and every backup."""
    try:
        with _Busy(kit, "restore"):
            return action()
    except _BusyHeld as e:
        raise TroveRefusal("busy", "A backup or a restore of this database is running (" + _holder(e.held) + "), so the interrupted "
                                   "restore was not touched now. Nothing was changed.")


def recover(cfg, kit=None, log=print, run=subprocess.run, running=None, restart=None, hooks=None):
    """Finishes an interrupted restore from what is on disk (_resume): a restore that was still building its new
    folder is ended with the world untouched; one that had its new folder ready is carried through. Returns
    {'outcome': 'nothing'|'restored'|'not-restored'|'rolled-back', ...}; raises TroveRefusal when it cannot (the
    journal then stays and nothing can start). `restart` is not used."""
    kit = kit or KIT_DIR
    if restore_pending(kit) is None:
        return {"outcome": "nothing"}

    def action():
        journal = _pending(kit, running, cfg)              # (read under the lock: another run may have finished it)
        if journal is None:
            return {"outcome": "nothing"}
        return _guarded(lambda: _resume(cfg, kit, journal, False, log, run, hooks, running))
    return _locked(kit, action)


def rollback_world(cfg, kit=None, log=print, run=subprocess.run, running=None, restart=None, hooks=None):
    """The way back from an interrupted restore: the database folder of before, exactly as it was stopped, in its
    place again (or, if it was never set aside, simply the end of the restore). Possible as long as the journal
    exists - that is, until the restore is complete; after that the launcher offers no way back.
    Returns {'outcome': 'not-restored'|'rolled-back', ...}."""
    kit = kit or KIT_DIR

    def action():
        journal = _pending(kit, running, cfg)
        if journal is None:
            raise TroveRefusal("check", "There is no interrupted restore, so there is nothing to go back from.")
        return _guarded(lambda: _resume(cfg, kit, journal, True, log, run, hooks, running))
    return _locked(kit, action)


def previous_folders(cfg):
    """Folders a finished restore set aside: [{'name', 'path', 'bytes'}]."""
    mariadb_dir = cfg.get("mariadb_dir") or ""
    return [{"name": n, "path": os.path.join(mariadb_dir, n), "bytes": _folder_bytes(os.path.join(mariadb_dir, n))}
            for n in _restore_folders(mariadb_dir) if n.startswith(OLD_PREFIX)]


def _require_restored_world_in_use(cfg, restore_id, run):
    """Before the folder of before is removed: is the database in use the world the restore with this id built, and
    is it usable? Everything is established here from what is there - nothing is started, created or repaired for it.
    Raises TroveRefusal('check') otherwise; the caller then removes nothing.

      * "data" is there, a real folder, and carries the marker of that restore;
      * a MariaDB is running and answers, and says that it runs on exactly that folder;
      * the game database is in it with EVERY table the restored world had - the list that restore recorded in the
        marker: the character tables, XITrove's warehouse tables if that world had them (a world from before XITrove
        has none in its list), everything else. Tables added since are no objection. What is in the tables is not
        compared: the world has been played. If the marker holds no such list, nothing can be established;
      * none of those tables is one MariaDB cannot open;
      * its world epoch is the one that restore gave it (the marker's)."""
    def refuse(why, start=False):
        return TroveRefusal("check", "The database folder of before was NOT removed: " + why + " Nothing was removed."
                            + (" The launcher does not start the database for this: start the launcher (which starts the database), "
                               "make sure the world is the one you want to keep, and give the command again." if start else ""))
    mariadb_dir = cfg.get("mariadb_dir") or ""
    data = os.path.join(mariadb_dir, "data")
    if not os.path.isdir(data) or _is_link(data):
        raise refuse("there is no database folder in use (\"data\") beside it, so the folder of before may be the only copy of "
                     "your world.")
    marker = _read_marker(data)
    if marker.get("id") != restore_id:
        raise refuse("the database folder in use is not the one that restore built (it does not carry that restore's marker), so "
                     "it cannot be established that your world is in it.")
    expected = marker.get("tables")
    if (not isinstance(expected, list) or not expected or not all(isinstance(name, str) and name for name in expected)
            or marker.get("xitrove") not in ("complete", "none")
            or (marker.get("xitrove") == "complete") != all(name in expected for name in TABLES)):
        raise refuse("the restore did not record which tables its world has (or the record cannot be used), so it cannot be "
                     "established that nothing of the world is missing.")
    port = int(cfg.get("db_port", 3306))
    if not _port_open(port):
        raise refuse("the database is not running, so it cannot be established that the restored world is there and usable.", start=True)
    try:
        root = cli_runner(cfg, database="information_schema", root=True, run=run)
        running_on = str(root("SELECT @@datadir")[0][0])
    except Exception as e:
        raise refuse(f"the database did not answer ({str(e).strip().splitlines()[-1][:120] if str(e).strip() else type(e).__name__}), so "
                     "it cannot be established that the restored world is there and usable.", start=True) from e
    if not _same_path(running_on, data):
        raise refuse(f"the database that answers runs on {running_on}, not on the database folder in use.")
    live = cfg["db_name"]
    try:
        q_live = cli_runner(cfg, database=live, root=True, run=run)
        have = {r[0] for r in root("SELECT table_name FROM information_schema.tables WHERE table_schema = ? AND table_type = 'BASE TABLE'", (live,))}
        missing = sorted(name for name in set(expected) | set(ITEM_TABLES) if name not in have)
        broken = _broken_tables(root, live)
        found_epoch = epoch(q_live) if "server_variables" in have else None
    except Exception as e:
        raise refuse(f"the world in the database could not be read ({str(e).strip().splitlines()[-1][:120] if str(e).strip() else type(e).__name__}).") from e
    if missing:
        raise refuse("the database in use does not hold a complete world: tables the restored world had are missing ("
                     + ", ".join(missing[:8]) + (f", and {len(missing) - 8} more" if len(missing) > 8 else "") + ").")
    if broken:
        raise refuse("tables of the world in use cannot be opened (" + ", ".join(broken[:5]) + ").")
    if not marker.get("new_epoch") or found_epoch != marker.get("new_epoch"):
        raise refuse("the world in the database in use is not the one that restore made (its world epoch is another).")


def discard_previous(cfg, name, kit=None, log=print, run=subprocess.run):
    """The operator's removal of the database folder a finished restore set aside. `name` must be given exactly: it is
    the confirmation. After this there is no way back to that world.

    That folder may be the only complete copy of the player's world. So it is removed only when ALL of this holds,
    every bit of it checked while this kit's lock is held (no restore or backup can run meanwhile):
      * no restore is unfinished or running; no guard of another launcher folder;
      * `name` is exactly a folder of before of this MariaDB folder (by its form and by being there), a real folder,
        not "data";
      * the database in use is the restored world of exactly that restore, running and usable
        (_require_restored_world_in_use). The database must be running; it is NOT started for this;
      * no database is running on the folder that is to go, and no program holds a file in it."""
    kit = kit or KIT_DIR

    def action():
        require_no_restore(kit)
        mariadb_dir = cfg.get("mariadb_dir") or ""
        if _read_guard(mariadb_dir) is not None and not _clear_leftover_guard(mariadb_dir, kit):
            raise TroveRefusal("marked", _foreign_text(mariadb_dir))
        # (".discard": a removal that was begun and interrupted; it is finished under the same rules)
        found = re.fullmatch(re.escape(OLD_PREFIX) + "(" + ID_PATTERN + r")(\.discard)?", str(name))
        if not found:
            raise TroveRefusal("check", "That is not the name of a folder a restore set aside. Nothing was removed.")
        path = os.path.join(mariadb_dir, name)
        if not os.path.isdir(path) or _is_link(path) or name not in _restore_folders(mariadb_dir) or _same_path(path, os.path.join(mariadb_dir, "data")):
            raise TroveRefusal("check", "There is no such folder beside the database folder. Nothing was removed.")
        _require_restored_world_in_use(cfg, found.group(1), run)
        try:
            running_on = str(cli_runner(cfg, database="information_schema", root=True, run=run)("SELECT @@datadir")[0][0])
        except Exception as e:
            raise TroveRefusal("check", f"The running database could not be asked where its data is ({str(e)[:120]}). Nothing was removed.") from e
        if _same_path(running_on, path):
            raise TroveRefusal("check", "A database is running on that folder. Nothing was removed.")
        going = path if path.endswith(".discard") else path + ".discard"
        if going != path:
            try:
                os.rename(path, going)                     # (refused as a whole while any program has a file of it open)
            except OSError as e:
                raise TroveRefusal("check", f"That folder is in use by a program ({e.strerror or type(e).__name__}). Nothing was removed.") from e
        shutil.rmtree(going)
        _append(kit, RESTORE_LOG, json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "discarded": name}))
        log(f"The folder {name} was removed.")
        return True
    return _locked(kit, action)


def restore_dump(cfg, dump_path, kit=None, confirm=None, log=print, run=subprocess.run, running=None, restart=None, legacy=None):
    """What 'put the saved database back' does (server_update.py undo --restore-db):
      * a backup with a manifest                  -> restore_world (a new data folder, verified, journaled, new epoch).
                                                     If restore_world refuses, that is the answer: there is no other
                                                     way for a world with XITrove items or history
      * no manifest, and this world has no XITrove items or history -> `legacy(cfg, path)`, the import as it always was
      * no manifest, and this world has XITrove items or history    -> refused
    Returns True when the database was put back."""
    kit = kit or KIT_DIR
    require_no_restore(kit)
    try:
        busy = has_activity(cli_runner(cfg, run=run))
    except Exception as e:
        raise TroveRefusal("check", f"XITrove's safety check could not be made ({str(e)[:160]}), so the database was not put back.") from e
    if os.path.exists(manifest_path(dump_path)):
        kit_database = True
        try:
            _login(cfg, root=True)
        except TroveRefusal:
            kit_database = False             # (a database that is not the kit's own: no folder of its own to build beside)
        if kit_database or busy:
            restore_world(cfg, dump_path, kit=kit, confirm=confirm, log=log, run=run, running=running, restart=restart)
            return True
        read_manifest(dump_path)             # still: only a complete file that is the one its manifest was written for
        return bool(legacy(cfg, dump_path)) if legacy is not None else False
    if busy:
        raise TroveRefusal("backup", "That saved database was made without XITrove's safe backup (it has no manifest), and this "
                                     "world has XITrove items or history. Putting it back could bring items back or lose them, "
                                     "so it was not put back.")
    return bool(legacy(cfg, dump_path)) if legacy is not None else False


# ---------------------------------------------------------------------------------------------------------------------
# Whole-database replacements that are NOT XITrove's (integration with upstream, 2026-12-02)
#
# The kit has three of its own: "Start the world over" (launcher_world_keep.erase_world), an open world's "put the
# database back from a copy" (launcher_world_keep.restore: the command launcher_world.py restore, and the take-back of
# an open world's update), and so the open world's update itself, whose way back is that restore. All of them drop the
# database and load it again in place: no validation, no new world epoch, no record, no folder of before. For a world
# that has ever used XITrove the restore and the update are refused here, before their first statement - also when
# XITrove is switched off now and also when the trove is empty. A world that never used XITrove is not touched by any
# of this.
#
# "Start the world over" is the exception (2026-12-07, Discord: "adding Trove prevents you from resetting your world";
# the owner: build it). Starting over throws the trove away with everything else, so nothing can be duplicated; what
# made it unsafe was only its way back. For a world with history it therefore goes the XITrove way (start_over_*):
#   1. the copy before is XITrove's own backup (dump_database, with its manifest) in backups\, not the plain copy;
#   2. right after the database is emptied, an audit record "start-over" is written (so from then on, half done or
#      done, the world has history and the in-place restore of anything stays refused);
#   3. when the server's tables and the logins are back: a new world epoch and a second record "start-over-done".
# The way back is XITrove's restore of exactly that backup (restore_world accepts it although the new world has no
# world id yet: the record names the backup's world id and SHA-256). Every other refusal (an unfinished or running
# restore, a guard, folders of a restore, a history that cannot be established) still applies to the erase.
# ---------------------------------------------------------------------------------------------------------------------
REPLACEMENTS = {
    "erase": ("Starting the world over",
              "Nothing was erased. Settle what is named above first (python launcher_trove.py status shows where things "
              "stand; dev/xitrove-docs/OPERATOR-RECOVERY.md, section 13), then start the world over again."),
    "restore": ("Putting the database back from this copy",
                "A world with XITrove history is only put back with XITrove's own restore, from a backup made by the launcher "
                "(backups\\db-*.sql with its .manifest.json; CHARACTERS page, Whole database, makes one). It builds the world in a "
                "new database folder, checks it and keeps the folder of before: python launcher_trove.py restore backups\\<file>.sql "
                "(close the game first; the launcher keeps the database running). dev/xitrove-docs/OPERATOR-RECOVERY.md describes "
                "it and what to do when it stops. Nothing was changed."),
    "update": ("This update",
               "An open world takes an update back by putting its database back in place, and that is not done for a world with "
               "XITrove history, so the update is not started either. Nothing was changed. Update this world with the launcher's "
               "own window (UPDATE), which never puts a database back by itself."),
}


def world_history(q):
    """What shows that this world has EVER used XITrove - not only what is stored now. A list of findings as text;
    empty = never used. Looked at: rows in any of XITrove's tables (accounts, items, characters' tokens, the transfer
    log), rows in its audit table, and the world epoch the backend or a restore wrote into server_variables. Tables
    that are only partly there are a finding too. Every question that cannot be answered raises (the caller refuses)."""
    found = []
    state = schema_state(q)
    if state == "partial":
        found.append("only some of XITrove's tables are there")
    elif state == "complete":
        row = q("SELECT (SELECT COUNT(*) FROM warehouse_account), (SELECT COUNT(*) FROM warehouse_item), "
                "(SELECT COUNT(*) FROM warehouse_char), (SELECT COUNT(*) FROM warehouse_log)")[0]
        for count, what in zip(row, ("trove account(s)", "stored stack(s)", "character token(s)", "transfer log row(s)")):
            if int(count):                                 # (int() of something that is not a number raises: refused)
                found.append(f"{int(count)} {what}")
    if has_table(q, ADMIN_TABLE):
        count = int(q(f"SELECT COUNT(*) FROM {_name(ADMIN_TABLE)}")[0][0])
        if count:
            found.append(f"{count} audit record(s)")
    epoch = int(q("SELECT COUNT(*) FROM server_variables WHERE name IN (?, ?)", EPOCH_VARS)[0][0])
    if epoch:
        found.append("a world epoch")
    return found


def _replacement_refusal(code, action, why):
    what, instead = REPLACEMENTS[action]
    return TroveRefusal(code, f"{what} was refused: {why} {instead}")


def require_no_history(cfg, kit=None, action="restore", run=subprocess.run):
    """The database's part of require_replaceable: asked of the database that is running. Refuses (code 'history')
    when the world has XITrove history, (code 'marked' / 'check') when another launcher folder is restoring this
    database or that cannot be established, and (code 'check') when the history cannot be read.
    For action 'erase' a history is not refused: it is returned (the list of findings; empty = never used), and the
    erase then goes the XITrove way (see above)."""
    kit = kit or KIT_DIR
    try:
        q = cli_runner(cfg, run=run)
        require_not_restoring_elsewhere(q, kit, cfg.get("db_name"))
        found = world_history(q)
    except TroveRefusal as e:
        raise _replacement_refusal(e.code, action, str(e)) from e
    except Exception as e:
        said = str(e).strip().splitlines()[-1][:160] if str(e).strip() else type(e).__name__
        raise _replacement_refusal("check", action, "it could not be established whether this world has XITrove history "
                                                     f"({said}), and without that answer the database is not replaced.") from e
    if action == "erase":
        return found
    if found:
        raise _replacement_refusal("history", action, "this world has XITrove history (" + ", ".join(found) + "). That counts "
                                   "whether or not XITrove is switched on now and whether or not anything is stored. This way of "
                                   "replacing the database is not compatible with it: it does not check the result, gives the "
                                   "world no new epoch and keeps no way back.")


def require_replaceable(cfg, kit=None, action="restore", run=subprocess.run):
    """Before one of the kit's own whole-database replacements (see above): refuses unless it is established that
    no restore of XITrove's is unfinished or under way for this database and that the world has no XITrove history.
    Reads only. The files are looked at first (an unfinished restore may mean there is no usable database to ask).
    For 'erase' a history is allowed and returned (require_no_history); the other actions return None."""
    kit = kit or KIT_DIR
    if action not in REPLACEMENTS:
        raise ValueError(action)
    try:
        require_no_restore(kit)
    except TroveRefusal as e:
        raise _replacement_refusal(e.code, action, str(e)) from e
    mariadb_dir = cfg.get("mariadb_dir")
    if mariadb_dir:
        try:
            state, folders = guard_state(mariadb_dir, kit), _restore_folders(mariadb_dir)
        except Exception as e:
            raise _replacement_refusal("check", action, f"the database folder {mariadb_dir} could not be looked at "
                                                         f"({type(e).__name__}).") from e
        if state != "free":
            raise _replacement_refusal("marked" if state == "foreign" else "restore", action,
                                       f"the database folder {mariadb_dir} carries the mark of a whole-world restore of XITrove's "
                                       "(python launcher_trove.py status shows what is there).")
        if folders:
            raise _replacement_refusal("previous", action,
                                       f"folders of a whole-world restore of XITrove's lie in {mariadb_dir} (" + ", ".join(sorted(folders)[:3])
                                       + "); python launcher_trove.py status shows what they are.")
    return require_no_history(cfg, kit, action, run)


class replacing_world:
    """with replacing_world(cfg, kit, 'erase' | 'restore'): ... - the check of require_replaceable, made under the same
    lock as every backup and restore of XITrove's, and the lock is kept until the replacement has ended: no backup and
    no restore of XITrove's can begin in the middle of it, and the launcher starts no game server meanwhile."""

    def __init__(self, cfg, kit=None, action="restore", run=subprocess.run):
        self.cfg, self.kit, self.action, self.run, self.lock = cfg, kit or KIT_DIR, action, run, None
        self.history = None                                # ('erase' only) what shows XITrove history; [] = never used

    def __enter__(self):
        lock = _Busy(self.kit, "restore")
        try:
            lock.__enter__()
        except _BusyHeld as e:
            raise _replacement_refusal("busy", self.action, "a backup or a restore of this database is running ("
                                       + _holder(e.held) + ").") from e
        try:
            self.history = require_replaceable(self.cfg, self.kit, self.action, self.run)
        except BaseException:
            lock.__exit__(None, None, None)
            raise
        self.lock = lock
        return self

    def __exit__(self, *problem):
        lock, self.lock = self.lock, None
        if lock is not None:
            lock.__exit__(*problem)
        return False


# ----- "Start the world over" for a world with XITrove history (see the comment above REPLACEMENTS) -----
START_OVER = "start-over"                                  # warehouse_admin.action of the record written when the database was emptied
START_OVER_DONE = "start-over-done"                        # ...and of the one written when the new world is complete


def start_over_backup(cfg, kit=None, history=(), log=print, run=subprocess.run, running=None):
    """Step 1: XITrove's own backup of the world before (backups\\db-before-erase-<time>.sql and its manifest).
    Called inside replacing_world(..., 'erase'), by the thread that holds the lock (dump_database enters it again).
    Returns the record the next steps write. Raises TroveRefusal when no restorable copy was made: then nothing
    was erased (a copy that was made but cannot be restored is kept and named)."""
    kit = kit or KIT_DIR
    observe = lambda: servers_running() if running is None else bool(running() if callable(running) else running)
    if observe():
        raise TroveRefusal("running", "The game servers are running. Close the game (it stops the servers), then start over. "
                                      "Nothing was erased.")
    stamp, path = time.strftime("%Y%m%d-%H%M%S"), None
    for suffix in [""] + [f"-{n}" for n in range(2, 100)]:
        candidate = os.path.join(kit, "backups", f"db-before-erase-{stamp}{suffix}.sql")
        if not any(os.path.exists(p) for p in (candidate, candidate + ".part", manifest_path(candidate))):
            path = candidate
            break
    if path is None:
        raise TroveRefusal("backup", "No free name for the copy of the world was found in backups. Nothing was erased.")
    log("Saving the whole world first with XITrove's backup (a few minutes)...")
    try:
        dump_database(cfg, path, reason="before-erase", kit=kit, log=log, run=run, running=running)
        manifest = read_manifest(path)                     # (checked against the file, as the restore will)
    except (RuntimeError, TroveRefusal) as e:
        raise TroveRefusal("backup", f"The copy of the world before could not be made ({str(e)[:300]}). Nothing was erased.") from e
    name = os.path.basename(path)
    if manifest.get("servers_running") is not False:
        raise TroveRefusal("running", f"The game servers ran while the copy was made, so {name} could not be restored. Close the "
                                      "game, then start over. Nothing was erased (that copy is kept).")
    if not manifest.get("world_id"):
        raise TroveRefusal("backup", f"The copy {name} does not say which world it is of, so it could not be restored. Nothing was erased.")
    try:
        old = epoch(cli_runner(cfg, run=run))
    except Exception as e:
        raise TroveRefusal("check", f"The world's XITrove epoch could not be read ({str(e)[:160]}). Nothing was erased.") from e
    return {"dump": os.path.abspath(path), "file": name, "sha256": manifest["sha256"], "world_id": manifest["world_id"],
            "made": manifest.get("made"), "old_epoch": old, "history": list(history or ())}


def start_over_begun(cfg, record, run=subprocess.run):
    """Step 2, right after the database was emptied and created again: the audit record that gives the new world
    history from its first moment (so a start-over that stops half way can only be put back with XITrove's restore)
    and that names the backup that restore will accept (_started_over_from)."""
    detail, before = _start_over_row(record)
    text = (ADMIN_DDL + ";\n" + _bind(f"INSERT INTO {ADMIN_TABLE} (accid, action, detail, state_before, state_after, operator) "
                                      "VALUES (0, ?, ?, ?, ?, ?);\n", (START_OVER, detail, before, "begun", "")))
    run_sql(cfg, text, database=cfg["db_name"], root=True, run=run)


def _start_over_row(record):
    """(detail, state_before) of the 'start-over' record."""
    before = {k: record[k] for k in ("world_id", "sha256", "file", "made", "old_epoch", "history")}
    return (f"The world was started over; the world before is in backups\\{record['file']}.", json.dumps(before, sort_keys=True))


def start_over_done(cfg, kit, record, run=subprocess.run):
    """Step 3, when the server's tables and the logins are back: a new world epoch (as a restore gives one) and the
    record that the new world is complete; the epoch is noted in backups\\xitrove-epochs.log. Returns the epoch."""
    kit = kit or KIT_DIR
    new = _new_epoch(kit, [record.get("old_epoch")])
    detail, before = _start_over_row(record)
    # (the server's SQL that was loaded in between creates the audit table only if it is missing; should a file of it
    # ever replace the table, the 'start-over' record is written again here, so the way back stays open)
    text = ADMIN_DDL + ";\nSTART TRANSACTION;\n" + _bind(
        f"INSERT INTO {ADMIN_TABLE} (accid, action, detail, state_before, state_after, operator) SELECT 0, ?, ?, ?, ?, '' FROM DUAL "
        f"WHERE NOT EXISTS (SELECT 1 FROM {ADMIN_TABLE} WHERE accid = 0 AND action = ? AND state_before = ?);\n",
        (START_OVER, detail, before, "begun (written again after the server's tables were loaded)", START_OVER, before))
    text += "".join(
        f"INSERT INTO server_variables (name, value) VALUES ({_literal(n)}, {v}) ON DUPLICATE KEY UPDATE value = VALUES(value);\n"
        for n, v in zip(EPOCH_VARS, new))
    text += _bind(f"INSERT INTO {ADMIN_TABLE} (accid, action, detail, state_before, state_after, operator) VALUES (0, ?, ?, ?, ?, ?);\n",
                  (START_OVER_DONE, "The new world is complete: the server's tables and the logins are in, and it has a new epoch.",
                   json.dumps({"world_id": record["world_id"], "sha256": record["sha256"]}, sort_keys=True),
                   json.dumps({"epoch": new}), ""))
    run_sql(cfg, text + "COMMIT;\n", database=cfg["db_name"], root=True, run=run)
    _append(kit, EPOCH_LOG, f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {new[0]}/{new[1]} after starting the world over "
                            f"(the world before: {record['file']})")
    return new


def _started_over_from(q, manifest):
    """Is this backup the one a start-over of THIS world made of the world before? (The world it replaced has another,
    or no, world id; the restore accepts that one backup all the same: same world id and same SHA-256 as the record.)"""
    try:
        if not has_table(q, ADMIN_TABLE):
            return False
        for row in q(f"SELECT state_before FROM {ADMIN_TABLE} WHERE accid = 0 AND action = ?", (START_OVER,)):
            try:
                before = json.loads(row[0] or "")
            except (TypeError, ValueError):
                continue
            if isinstance(before, dict) and before.get("world_id") and before.get("world_id") == manifest.get("world_id") \
                    and before.get("sha256") and before.get("sha256") == manifest.get("sha256"):
                return True
    except Exception:
        return False
    return False


# ---------------------------------------------------------------------------------------------------------------------
# Operator: inspection of a locked trove, and the verified unlock (M3 investigation, section J)
# ---------------------------------------------------------------------------------------------------------------------
def inspect(q, accid, kit=None):
    """Everything an operator needs to judge a trove, read only. Returns a dict; report() turns it into text."""
    kit = kit or KIT_DIR
    out = {"accid": accid, "present": schema_state(q), "account": None, "binding": None, "chars": [], "issues": [],
           "undone": [], "log": {"put": 0, "take": 0, "merge": 0, "void": 0}, "items": 0, "backups": [], "restores": [], "admin": []}
    if out["present"] != "complete":
        return out
    row = q("SELECT wa.accid, wa.owner_login, wa.owner_created, wa.rev, wa.lock_state, wa.lock_detail, wa.locked_at, a.login, a.timecreate "
            "FROM warehouse_account wa LEFT JOIN accounts a ON a.id = wa.accid WHERE wa.accid = ?", (accid,))
    if row:
        r = row[0]
        out["account"] = {"owner_login": r[1], "owner_created": _when(r[2]), "rev": _int(r[3]), "lock": r[4] or "",
                          "lock_detail": r[5] or "", "locked_at": _when(r[6])}
        out["binding"] = {"login_now": r[7], "created_now": _when(r[8]),
                          "matches": r[7] is not None and r[7] == r[1] and _when(r[8]) == _when(r[2])}
    for r in q("SELECT c.charid, c.charname, c.timecreated, cv.value, wc.gen, wc.char_created FROM chars c "
               "LEFT JOIN char_vars cv ON cv.charid = c.charid AND cv.varname = '[WH]gen' "
               "LEFT JOIN warehouse_char wc ON wc.accid = ? AND wc.charid = c.charid "
               "WHERE c.accid = ? OR c.charid IN (SELECT charid FROM warehouse_char WHERE accid = ?) ORDER BY c.charid", (accid, accid, accid)):
        out["chars"].append({"charid": _int(r[0]), "name": r[1], "created": _when(r[2]), "var": None if r[3] is None else _int(r[3]),
                             "token": None if r[4] is None else _int(r[4]), "record_created": _when(r[5]),
                             "same_character": r[5] is None or _when(r[5]) == _when(r[2])})
    out["issues"] = fence_issues(q, accid)
    for r in q("SELECT op, COUNT(*) FROM warehouse_log WHERE accid = ? GROUP BY op", (accid,)):
        out["log"][str(r[0])] = _int(r[1])
    out["items"] = _int(q("SELECT COUNT(*) FROM warehouse_item WHERE accid = ?", (accid,))[0][0])
    if has_table(q, BAG_TABLE):
        out["bag_items"] = _int(q(f"SELECT COUNT(*) FROM {BAG_TABLE} WHERE accid = ?", (accid,))[0][0])
    # the transfers a "restored" character's copy does not know of: its log rows AFTER the row that carries the token
    # the character has now (tokens are not ordered - the order is the log's id)
    for issue in out["issues"]:
        if issue["kind"] != "restored":
            continue
        after = 0
        if issue["var"] is not None:
            hit = q("SELECT MAX(id) FROM warehouse_log WHERE accid = ? AND actor_charid = ? AND gen = ? AND op IN ('put', 'take', 'bput', 'btake')",
                    (accid, issue["charid"], issue["var"]))
            after = _int(hit[0][0]) if hit and hit[0][0] is not None else 0
        for r in q("SELECT id, op, reqid, itemid, quantity, item_row, inv_slot, created_at FROM warehouse_log "
                   "WHERE accid = ? AND actor_charid = ? AND op IN ('put', 'take', 'bput', 'btake') AND id > ? ORDER BY id", (accid, issue["charid"], after)):
            means = {"put": "duplicate candidate (in the trove; the restored copy may hold it too)",
                     "bput": "duplicate candidate (in a squad mate's bag; the restored copy may hold it too)",
                     "take": "loss candidate (taken out; the restored copy does not hold it)",
                     "btake": "loss candidate (taken out of a squad mate's bag; the restored copy does not hold it)"}[str(r[1])]
            out["undone"].append({"charid": issue["charid"], "name": issue["name"], "log_id": _int(r[0]), "op": r[1], "reqid": r[2],
                                  "itemid": _int(r[3]), "quantity": _int(r[4]), "row": _int(r[5]), "slot": _int(r[6]), "at": _when(r[7]),
                                  "means": means})
    # A stack named above may have been changed since by Merge Stacks (joined with others, or removed): its row then no
    # longer holds what the transfer left there. The merge's own record says what became of it.
    if out["undone"] and has_table(q, MERGE_TABLE):
        for u in out["undone"]:
            if u["row"] > 0 and u["op"] in ("put", "take"):      # (a bag's rows are numbered on their own and are never merged)
                u["merged"] = [{"log_id": _int(r[0]), "before": _int(r[1]), "after": _int(r[2])} for r in
                               q(f"SELECT l.id, m.qty_before, m.qty_after FROM {MERGE_TABLE} m JOIN warehouse_log l "
                                 "ON l.accid = m.accid AND l.reqid = m.reqid WHERE m.accid = ? AND m.item_row = ? AND l.id > ? ORDER BY l.id",
                                 (accid, u["row"], u["log_id"]))]
    names = {c["name"] for c in out["chars"] if c["name"]}
    try:
        for entry in sorted(os.listdir(os.path.join(kit, "backups"))):
            if any(entry.startswith(n + "-before-") or entry.startswith("home-" + n) for n in names) or entry.startswith("db-before-restore-"):
                out["backups"].append(entry)
        with open(os.path.join(kit, "backups", RESTORE_LOG), encoding="utf-8") as handle:
            out["restores"] = [line.strip() for line in handle if line.strip()][-5:]
    except OSError:
        pass
    if has_table(q, ADMIN_TABLE):
        out["admin"] = [{"at": _when(r[0]), "action": r[1], "detail": r[2], "operator": r[3]} for r in
                        q(f"SELECT at, action, detail, operator FROM {ADMIN_TABLE} WHERE accid IN (0, ?) ORDER BY id DESC LIMIT 10", (accid,))]
    return out


def report(info):
    lines = [f"XITrove of account {info['accid']}"]
    if info["present"] != "complete":
        return "\n".join(lines + ["  This database has no (complete) XITrove tables."])
    a = info["account"]
    if a is None:
        lines.append("  This account has never used XITrove here (no warehouse_account row).")
    else:
        lines.append(f"  lock: {a['lock'] or '(none)'}   {a['lock_detail']}" + (f"   since {a['locked_at']}" if a["locked_at"] else ""))
        b = info["binding"]
        lines.append(f"  bound to login {a['owner_login']} created {a['owner_created']}; the account now: {b['login_now']} created {b['created_now']}"
                     f"  -> {'same account' if b['matches'] else 'NOT the same account'}")
        lines.append(f"  revision {a['rev']}; stored stacks {info['items']}; log: {info['log']['put']} put, {info['log']['take']} take, "
                     f"{info['log'].get('merge', 0)} merge, {info['log']['void']} void"
                     + "".join(f", {info['log'][op]} {op}" for op in BAG_OPS if info["log"].get(op))
                     + (f"; stacks in squad bags {info['bag_items']}" if info.get("bag_items") else ""))
    lines.append("  characters:")
    for c in info["chars"]:
        lines.append(f"    {c['charid']} {c['name']}: carries {c['var']}, record {c['token']}"
                     + ("" if c["same_character"] else f"  (the record is of an earlier character with this id, created {c['record_created']})"))
    if not info["issues"]:
        lines.append("  fence: holds (every record matches its character, no character carries an unknown token)")
    for i in info["issues"]:
        lines.append(f"  fence: {i['kind'].upper()} - {i['name']} ({i['charid']}) carries {i['var']}, this trove expects {i['token']}")
    for u in info["undone"]:
        lines.append(f"    log {u['log_id']} {u['at']} {u['op']} {u['quantity']} x item {u['itemid']} (row {u['row']}, slot {u['slot']}): {u['means']}")
        for m in u.get("merged") or []:
            lines.append(f"      that row was changed later by Merge Stacks (log {m['log_id']}): {m['before']} -> "
                         + (str(m['after']) if m['after'] else "removed, its quantity joined into the item's other stacks"))
    if info["backups"]:
        lines.append("  character and world backups in the backups folder that may be the way back:")
        lines += ["    " + name for name in info["backups"][-12:]]
    for line in info["restores"]:
        lines.append("  restore: " + line[:200])
    for row in info["admin"]:
        lines.append(f"  admin {row['at']} {row['action']} by {row['operator'] or '?'}: {row['detail'][:160]}")
    return "\n".join(lines)


def verified_unlock(cfg, accid, operator, kit=None, run=subprocess.run, running=None, why=None):
    """Clears the lock of ONE account - only if, at that moment and in the same transaction, the server's own fence
    holds for the whole account and the account is the one the trove is bound to. Nothing about items is decided or
    changed, and no token is touched: if the data is still inconsistent the lock stays. Writes the audit record in the
    same transaction. Returns True when the lock was cleared; raises TroveRefusal with the reason when not.
    why (optional): added to the audit record's detail (lift_deleted_locks says which deleted character it was)."""
    kit = kit or KIT_DIR
    require_no_restore(kit)
    is_running = servers_running() if running is None else bool(running() if callable(running) else running)
    if is_running:
        raise TroveRefusal("running", "The game servers are running. Stop them first.")
    if not str(operator or "").strip():
        raise TroveRefusal("check", "Say who is doing this (--operator NAME); it is written to the audit record.")
    accid = int(accid)
    q = cli_runner(cfg, run=run)
    require_not_restoring_elsewhere(q, kit, cfg.get("db_name"))
    if schema_state(q) != "complete":
        raise TroveRefusal("check", "This database has no (complete) XITrove tables.")
    before = inspect(q, accid, kit)
    if before["account"] is None or not before["account"]["lock"]:
        raise TroveRefusal("check", "That account's trove is not locked.")
    if before["issues"] or not before["binding"]["matches"]:
        raise TroveRefusal("locked", "The trove stays locked: " + (
            "; ".join(f"{i['name']} carries {i['var']}, the trove expects {i['token']}" for i in before["issues"][:4])
            or "the account is not the one this trove is bound to") + ".")
    guests = "AND c.accid NOT IN (SELECT accid FROM coop_guest) " if has_table(q, "coop_guest") else ""
    detail = f"verified unlock of '{before['account']['lock']}' ({before['account']['lock_detail']})" + (f"; {why}" if why else "")
    script = (
        ADMIN_DDL + ";\n"
        "START TRANSACTION;\n"
        + _bind("SELECT lock_state INTO @was FROM warehouse_account WHERE accid = ? FOR UPDATE;\n", (accid,))
        + _bind(
            "UPDATE warehouse_account wa JOIN accounts a ON a.id = wa.accid AND a.login = wa.owner_login AND a.timecreate <=> wa.owner_created "
            "SET wa.lock_state = '', wa.lock_detail = '', wa.locked_at = NULL "
            "WHERE wa.accid = ? AND wa.lock_state <> '' "
            # (2026-12-09) a deleted character (accid 0) is left out, as in fence_issues and the server's checkFence
            "AND NOT EXISTS (SELECT 1 FROM warehouse_char wc JOIN chars c ON c.charid = wc.charid AND c.timecreated <=> wc.char_created "
            "  AND c.accid <> 0 "
            "  LEFT JOIN char_vars cv ON cv.charid = wc.charid AND cv.varname = '[WH]gen' "
            "  WHERE wc.accid = ? AND (cv.charid IS NULL OR cv.value < 0 OR cv.value <> wc.gen)) "
            "AND NOT EXISTS (SELECT 1 FROM chars c JOIN char_vars cv ON cv.charid = c.charid AND cv.varname = '[WH]gen' "
            "  LEFT JOIN warehouse_char wc ON wc.accid = c.accid AND wc.charid = c.charid AND wc.char_created <=> c.timecreated "
            f"  WHERE c.accid = ? AND wc.charid IS NULL {guests});\n", (accid, accid, accid))
        + "SET @n = ROW_COUNT();\n"
        + _bind(f"INSERT INTO {ADMIN_TABLE} (accid, action, detail, state_before, state_after, operator) "
                "SELECT ?, 'unlock', ?, ?, ?, ? FROM DUAL WHERE @n = 1;\n",
                (accid, detail, json.dumps({"lock": before["account"]["lock"], "detail": before["account"]["lock_detail"], "chars": before["chars"]}),
                 json.dumps({"lock": ""}), str(operator).strip()[:64]))
        + "COMMIT;\nSELECT @n;\n")
    out = run_sql(cfg, script, database=cfg["db_name"], run=run)
    if out.strip().split("\n")[-1].strip() != "1":
        raise TroveRefusal("locked", "The trove stays locked: the check in the database did not pass.")
    return True


# ---------------------------------------------------------------------------------------------------------------------
# Command line (operator)
# ---------------------------------------------------------------------------------------------------------------------
def _load_config(kit):
    with open(os.path.join(kit, "config.json"), encoding="utf-8-sig") as handle:
        return json.load(handle)


def _status(cfg, kit):
    """What an operator needs to see about a restore. Reads files first; the database is asked last and may not answer."""
    pending = restore_pending(kit)
    mariadb_dir = cfg.get("mariadb_dir") or ""
    print("restore journal:", "none" if pending is None else
          f"PRESENT (phase {pending.get('phase')}" + (", going back" if pending.get("back") else "") + ") - nothing may start")
    if pending is not None:
        if _usable(pending):
            print(f"  begun {pending.get('started', '?')} on database {pending.get('live')} in {pending.get('mariadb_dir')}"
                  + (" (replacing a database that did not start)" if pending.get("unstartable") else ""))
            print("  on disk now:", _layout_text(_layout(pending)))
        else:
            print("  the journal cannot be used by this version (unreadable, incomplete, or of an earlier kind of restore)")
    guard = _read_guard(mariadb_dir) if mariadb_dir else None
    print("restore guard in the database folder:", {"free": "none", "journal": "this folder's unfinished restore",
                                                    "leftover": "left by a finished restore of this folder (removed at the next start)",
                                                    "foreign": "PRESENT, and not of this launcher folder - nothing may start"
                                                    }[guard_state(mariadb_dir, kit) if mariadb_dir else "free"]
          + (f" (id {guard.get('id')}, written by {guard.get('kit')})" if guard else ""))
    if mariadb_dir:
        print("database folder:", "present" if os.path.isdir(os.path.join(mariadb_dir, "data")) else "MISSING")
        for item in previous_folders(cfg):
            print(f"  folder of before a restore: {item['name']} ({item['bytes'] >> 20} MB) - kept until you remove it "
                  f"(python launcher_trove.py discard-previous {item['name']})")
        other = [n for n in _restore_folders(mariadb_dir) if not n.startswith(OLD_PREFIX)]
        if other:
            print("  other folders of a restore:", ", ".join(other))
    held = busy(kit)
    print("backup / restore lock:", "free" if held is None else "HELD by " + _holder(held))
    print("XITrove switch:", "on" if setting_on(kit) else "off")
    try:
        q = cli_runner(cfg)
        state = schema_state(q)
    except Exception as e:
        print(f"database: does not answer ({str(e).strip().splitlines()[-1][:120] if str(e).strip() else type(e).__name__})")
        return
    print("XITrove tables:", state)
    if state == "complete":
        a = activity(q)
        print(f"accounts {a['accounts']}, stored stacks {a['items']}, log rows {a['log_rows']}, locked: {a['locked'] or 'none'}")
        check = preflight(q, kit)
        print("preflight:", "passes" if check["enable"] else "XITrove would stay OFF")
        for reason in check["reasons"]:
            print("  " + reason)


def main(argv):
    """python launcher_trove.py status | inspect <account id or character name> | unlock <account id> --operator NAME
                               | recover | rollback | discard-previous [<folder name>]
                               | restore <backup.sql> [--confirm CODE]
                               | restore-unstartable <backup.sql> [--confirm CODE] [--operator NAME]"""
    kit = KIT_DIR
    mode = argv[1] if len(argv) > 1 else "status"
    operator = argv[argv.index("--operator") + 1] if "--operator" in argv and argv.index("--operator") + 1 < len(argv) else ""
    try:
        cfg = _load_config(kit)
        if mode == "status":
            _status(cfg, kit)
            return 0
        if mode == "inspect" and len(argv) > 2:
            q = cli_runner(cfg)
            target = argv[2]
            if not target.isdigit():
                row = q("SELECT accid FROM chars WHERE charname = ?", (target,))
                if not row:
                    print("No character of that name.")
                    return 1
                target = row[0][0]
            print(report(inspect(q, int(target), kit)))
            return 0
        if mode == "unlock" and len(argv) > 2 and argv[2].isdigit():
            verified_unlock(cfg, int(argv[2]), operator, kit)
            print("The lock was cleared; the audit record is in warehouse_admin.")
            return 0
        if mode == "recover":
            out = recover(cfg, kit)
            print({"nothing": "There is no interrupted restore.",
                   "rolled-back": "Done: the database folder of before is back in place.",
                   "not-restored": "Done: the restore had not changed the world; it is as it was before. Nothing was restored.",
                   "restored": "Done: the restore is complete."}.get(out["outcome"], str(out)))
            return 0
        if mode == "rollback":
            out = rollback_world(cfg, kit)
            print({"not-restored": "Done: the restore had not changed the world; it is as it was before.",
                   "rolled-back": "Done: the database folder of before is back in place."}.get(out["outcome"], str(out)))
            return 0
        if mode == "discard-previous":
            found = previous_folders(cfg)
            if len(argv) < 3:
                if not found:
                    print("There is no folder of before a restore.")
                for item in found:
                    print(f"{item['name']}: {item['bytes'] >> 20} MB. It is the database as it was before a restore. Removing it "
                          f"cannot be undone. It is removed only while the restored database is running and is found to be "
                          f"complete (start the launcher first; this command does not start the database). "
                          f"To remove it: python launcher_trove.py discard-previous {item['name']}")
                return 0
            discard_previous(cfg, argv[2], kit)
            return 0
        if mode == "restore" and len(argv) > 2:
            # XITrove's whole-world restore of a launcher backup (backups\db-*.sql with its manifest), for example the
            # world before "Start the world over". The game must be closed and the database running (the launcher open).
            # The first run reads the backup in beside the world, prints what would be lost and a code, and changes
            # nothing; the second, with --confirm <code>, restores.
            path = os.path.abspath(argv[2])
            code = "RESTORE-" + _sha256(path)[:8].upper() if os.path.isfile(path) else None
            given = argv[argv.index("--confirm") + 1] if "--confirm" in argv and argv.index("--confirm") + 1 < len(argv) else None
            asked = []

            def confirm(info):
                print(info["text"])
                if given is not None and given == code:
                    return True
                asked.append(1)
                return False
            try:
                restore_world(cfg, path, kit=kit, confirm=confirm, operator=operator)
            except TroveRefusal as e:
                if e.code == "cancelled" and asked:
                    print(f"Nothing was changed. To do this, run it again with: --confirm {code}")
                    return 3
                raise
            print("Done: the world was restored from the backup. The database folder of before is kept "
                  "(python launcher_trove.py discard-previous shows it).")
            return 0
        if mode == "restore-unstartable" and len(argv) > 2:
            # The recovery path for a database that does not start. Only from here, only for the backup that is named,
            # and only with the code that the first run prints together with what cannot be checked.
            path = os.path.abspath(argv[2])
            code = "REPLACE-" + _sha256(path)[:8].upper() if os.path.exists(path) else None
            given = argv[argv.index("--confirm") + 1] if "--confirm" in argv and argv.index("--confirm") + 1 < len(argv) else None
            said = []

            def confirm(info):
                print(info["text"])
                for line in info.get("unverified") or []:
                    print("  - " + line)
                if given is not None and given == code:
                    return True
                said.append(1)
                return False
            try:
                restore_world(cfg, path, kit=kit, confirm=confirm, operator=operator, unstartable=True)
            except TroveRefusal as e:
                if e.code == "cancelled" and said:
                    print(f"Nothing was changed. To do this, run it again with: --confirm {code}")
                    return 3
                raise
            print("Done: the database was replaced by the backup.")
            return 0
    except TroveRefusal as e:
        print(str(e))
        return 2
    print(main.__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
