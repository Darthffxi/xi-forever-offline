"""(2026-12-14) Runs a mod's install script (its mod.json "install": "install.py") for the launcher, in its own process.

The launcher (launcher_mods.run_script) starts it with the launcher's own Python, so players need no Python:
    python mod_runner.py <job.json>             (from source)
    "XI Forever Offline.exe" --run mod_runner.py <job.json>   (the packaged launcher)
It writes <job.json>.result.json and exits 0 when the script worked, 1 when it failed.

The script is a normal Python file with any of these functions; each gets a ModContext (ctx below):
    install(ctx)    a first install                                  (required)
    update(ctx)     a newer version over an older one (ctx.old_version)  (default: install)
    reapply(ctx)    the same version again, after a Forever update        (default: install)
    remove(ctx)     before the launcher puts back what it backed up       (optional)
    detect(ctx)     returns the version already in this world, or None   (optional: players who installed before)
A script fails by raising an exception (ctx.fail("why") raises one with a plain message).

What the launcher does around it
- Every file the script places with ctx.install_file / ctx.install_tree, or announces with ctx.backup_file before
  changing it in place, is backed up first (mods/.backups/<id>/). Removing the mod puts the originals back, unless
  something newer (a Forever update) has replaced the mod's file since: that newer file is kept.
- When the script fails, every file it touched in this run is put back as it was, and the launcher puts the database
  back to the backup it made just before (only when the script ran SQL).
- Files can only be placed in the server, Ashita and game folders (and the mod's own folder)."""
import hashlib
import json
import os
import shutil
import sys
import time
import traceback


class ModFailed(Exception):
    pass


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _norm(path):
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


class ModContext:
    def __init__(self, job):
        self.job = job
        self.action = job["action"]
        self.mod_id = job["mod_id"]
        self.mod_dir = job["mod_dir"]
        self.mod_version = job.get("mod_version")
        self.old_version = job.get("old_version")          # the mod's version before this update (update only)
        self.forever_version = job.get("forever_version")  # the installed XI: Forever Offline version, like v0.4.27
        self.server_dir = job.get("server_dir") or ""
        self.kit_dir = job.get("kit_dir") or ""
        self.ashita_dir = job.get("ashita_dir") or ""
        self.game_dir = job.get("game_dir") or ""
        self.database = bool(job.get("database"))
        self.sql_ran = False
        self.backups = job["backups"]                      # mods/.backups/<id>
        self.journal_path = os.path.join(self.backups, "journal.json")
        self.journal = self._read(self.journal_path, {})
        self.state_path = os.path.join(self.backups, "state.json")
        self.state = self._read(self.state_path, {})       # the mod's own notes, kept between runs
        self.run_dir = os.path.join(self.backups, "run")   # this run's copies, for putting things back on failure
        self.touched = {}                                  # target -> (copy of it before this run or None, journal entry before)
        if self.action == "undo":                          # a run the launcher had to stop (too slow): its list, read back
            for target, pair in self._read(os.path.join(self.run_dir, "touched.json"), {}).items():
                self.touched[target] = tuple(pair)
        else:
            shutil.rmtree(self.run_dir, ignore_errors=True)
            os.makedirs(self.run_dir, exist_ok=True)
        self.roots = [r for r in (self.server_dir, self.ashita_dir, self.game_dir, self.mod_dir) if r]

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _read(path, default):
        try:
            with open(path, encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return default

    def log(self, text):
        print(str(text), flush=True)

    def fail(self, why):
        raise ModFailed(str(why))

    def _allowed(self, target):
        t = _norm(target)
        for root in self.roots:
            r = _norm(root)
            if t == r or t.startswith(r + os.sep):
                return
        self.fail(f"{target} is outside the server, Ashita and game folders: mods can't change files there.")

    def _src(self, source):
        return source if os.path.isabs(source) else os.path.join(self.mod_dir, source)

    def _key(self, target):
        return hashlib.sha1(_norm(target).encode("utf-8")).hexdigest()[:20]

    def backup_file(self, target):
        """Call before changing a file in place (a DAT record, a config): the original is kept for removal."""
        self._allowed(target)
        target = os.path.abspath(target)
        if target in self.touched:
            return
        # this run's own copy, so a failure puts it back exactly
        before = None
        if os.path.exists(target):
            before = os.path.join(self.run_dir, self._key(target))
            shutil.copy2(target, before)
        self.touched[target] = (before, dict(self.journal[target]) if target in self.journal else None)
        with open(os.path.join(self.run_dir, "touched.json"), "w", encoding="utf-8") as handle:
            json.dump(self.touched, handle)
        entry = self.journal.get(target)
        current = sha256(target) if os.path.exists(target) else None
        if entry is not None and current is not None and current == entry.get("installed_sha"):
            return                                           # it is still the mod's own file: the original stays as backed up
        # first time, or something newer replaced the mod's file (a Forever update): what is there now is the original
        os.makedirs(os.path.join(self.backups, "files"), exist_ok=True)
        keep = None
        if current is not None:
            keep = os.path.join(self.backups, "files", self._key(target))
            shutil.copy2(target, keep)
        self.journal[target] = {"backup": keep, "installed_sha": None, "since": time.strftime("%Y-%m-%d %H:%M")}

    def install_file(self, source, target):
        """Places one of the mod's files (source: relative to the mod's folder) at target, backing up what was there."""
        source = self._src(source)
        if not os.path.isfile(source):
            self.fail(f"The mod's file {source} is missing.")
        self.backup_file(target)
        os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
        tmp = target + ".modnew"
        shutil.copy2(source, tmp)
        os.replace(tmp, target)

    def install_tree(self, source_dir, target_dir):
        """Every file under source_dir (relative to the mod's folder) placed under target_dir."""
        source_dir = self._src(source_dir)
        if not os.path.isdir(source_dir):
            self.fail(f"The mod's folder {source_dir} is missing.")
        for folder, _dirs, files in os.walk(source_dir):
            for name in files:
                src = os.path.join(folder, name)
                self.install_file(src, os.path.join(target_dir, os.path.relpath(src, source_dir)))

    def _need_db(self):
        if not self.database:
            self.fail('This mod uses the database but its mod.json doesn\'t say "database": true.')
        cfg = self._read(os.path.join(self.kit_dir, "config.json"), {})
        if "db_name" not in cfg:
            self.fail("This install has no database settings.")
        return cfg

    def sql(self, text):
        """Runs SQL on the world database (the servers are stopped; the launcher saved the database first)."""
        cfg = self._need_db()
        import launcher_trove
        self.sql_ran = True
        return launcher_trove.run_sql(cfg, text, database=cfg["db_name"])

    def sql_file(self, path):
        """Runs a .sql file (relative to the mod's folder) on the world database."""
        cfg = self._need_db()
        import launcher_trove
        path = self._src(path)
        self.sql_ran = True
        with open(path, "rb") as handle:
            return launcher_trove.run_sql(cfg, None, database=cfg["db_name"], stdin_file=handle)

    def query(self, statement, params=()):
        """Rows from the world database, as tuples of strings (reading only)."""
        cfg = self._need_db()
        import launcher_trove
        return launcher_trove.cli_runner(cfg)(statement, params)

    # ------------------------------------------------------------ the launcher's side
    def finish(self):
        """After a successful install/update/reapply: record what the mod's files look like now."""
        for target in self.touched:
            if target in self.journal:
                self.journal[target]["installed_sha"] = sha256(target) if os.path.exists(target) else None
        self._save()

    def undo_run(self):
        """After a failure: everything this run touched goes back to how it was."""
        for target, (before, entry) in self.touched.items():
            try:
                if before is not None:
                    shutil.copy2(before, target)
                elif os.path.exists(target):
                    os.remove(target)
            except OSError as problem:
                self.log(f"Could not put back {target}: {problem}")
            if entry is None:
                self.journal.pop(target, None)
            else:
                self.journal[target] = entry
        self._save()

    def put_back_all(self):
        """Removal: each original back, unless something newer replaced the mod's file since."""
        kept = []
        for target, entry in list(self.journal.items()):
            current = sha256(target) if os.path.exists(target) else None
            if entry.get("installed_sha") is not None and current != entry.get("installed_sha"):
                kept.append(target)                   # not the mod's file any more (a Forever update): leave it
            elif entry.get("backup") and os.path.exists(entry["backup"]):
                shutil.copy2(entry["backup"], target)
            elif entry.get("backup") is None and current is not None:
                os.remove(target)                     # the mod added it: it goes
            self.journal.pop(target, None)
        shutil.rmtree(os.path.join(self.backups, "files"), ignore_errors=True)
        self._save()
        if kept:
            self.log("Kept (replaced by a newer version since the mod installed them): " + ", ".join(os.path.basename(k) for k in kept))

    def _save(self):
        os.makedirs(self.backups, exist_ok=True)
        for path, data in ((self.journal_path, self.journal), (self.state_path, self.state)):
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=1)
            os.replace(tmp, path)


def load_script(path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("xifo_mod_install", path)
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.dirname(path))
    spec.loader.exec_module(module)
    return module


def main(job_path):
    with open(job_path, encoding="utf-8") as handle:
        job = json.load(handle)
    result = {"ok": False, "sql_ran": False, "detected": None, "error": None}
    ctx = None
    try:
        ctx = ModContext(job)
        action = job["action"]
        script = load_script(os.path.join(job["mod_dir"], job["script"])) if action != "undo" else None
        if action == "undo":
            ctx.undo_run()
        elif action == "detect":
            fn = getattr(script, "detect", None)
            found = fn(ctx) if fn is not None else None
            result["detected"] = str(found) if found else None
        elif action == "remove":
            fn = getattr(script, "remove", None)
            if fn is not None:
                fn(ctx)
            ctx.put_back_all()
        else:
            fn = getattr(script, action, None) or getattr(script, "install", None)
            if fn is None:
                raise ModFailed("The install script has no install(ctx) function.")
            fn(ctx)
            ctx.finish()
        result["ok"] = True
    except Exception as problem:
        result["error"] = str(problem) if isinstance(problem, ModFailed) else f"{type(problem).__name__}: {problem}"
        if not isinstance(problem, ModFailed):
            traceback.print_exc(limit=4)
        if ctx is not None and job["action"] not in ("detect", "undo"):
            ctx.undo_run()
    if ctx is not None:
        result["sql_ran"] = ctx.sql_ran
        shutil.rmtree(ctx.run_dir, ignore_errors=True)
    with open(job_path + ".result.json", "w", encoding="utf-8") as handle:
        json.dump(result, handle)
    if result["error"]:
        print("Failed: " + result["error"], flush=True)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
