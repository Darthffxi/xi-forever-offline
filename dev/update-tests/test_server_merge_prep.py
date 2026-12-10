"""(2026-12-10) server_update.py: a merge prepared ahead of time for one Phoenix commit is used when the update clashes, and
only when our files are still the ones it was prepared from. Real git repositories in a temporary folder."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import server_update as su  # noqa: E402

ID = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=beta"]


def git(cwd, *args):
    return subprocess.run(["git", *ID, *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def read(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8", newline="") as f:
        return f.read()


class MergePrep(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        up, self.srv = os.path.join(self.tmp, "phoenix"), os.path.join(self.tmp, "server")
        os.makedirs(up)
        git(up, "init", "-q")
        write(up, "src/a.cpp", "int a = SpellID::Cure;\n")
        write(up, "src/b.cpp", "int b = 1;\n")
        git(up, "add", "-A"); git(up, "commit", "-qm", "base")
        git(self.tmp, "clone", "-q", up, self.srv)
        # ours: an edit on the line Phoenix also changes, and our own use of the old name in another file
        write(self.srv, "src/a.cpp", "int a = SpellID::Cure; // ours\n")
        write(self.srv, "src/b.cpp", "int b = 1;\nint ours = SpellID::Haste;\n")
        git(self.srv, "add", "-A"); git(self.srv, "commit", "-qm", "ours")
        # Phoenix: the new type name, a migration, a new file
        write(up, "src/a.cpp", "int a = xi::Spell::Cure;\n")
        write(up, "migrations/091_drop.py", "x = 1\n")
        git(up, "add", "-A"); git(up, "commit", "-qm", "phoenix")
        self.upstream = git(up, "rev-parse", "HEAD")
        self.before = git(self.srv, "rev-parse", "HEAD")
        self.prep = os.path.join(self.tmp, "prep")
        for name, value in (("PREP", self.prep), ("BACKUPS", os.path.join(self.tmp, "backups")),
                            ("STATE_PATH", os.path.join(self.tmp, "state.json"))):
            self.addCleanup(setattr, su, name, getattr(su, name))
            setattr(su, name, value)
        self.calls = []
        self.hooks = {
            "servers_running": lambda: False,
            "backup_db": lambda cfg, path: open(path, "w").close() or True,
            "submodules": lambda cfg: True,
            "dbtool_update": lambda cfg: self.calls.append("db") or True,
            "rebuild": lambda cfg, reconfigure: self.calls.append("rebuild") or True,
        }

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_prep(self, ours_b=None):
        folder = os.path.join(self.prep, self.upstream)
        finals = {"src/a.cpp": "int a = xi::Spell::Cure; // ours\n", "src/b.cpp": "int b = 1;\nint ours = xi::Spell::Haste;\n"}
        files = {}
        for rel, text in finals.items():
            write(os.path.join(folder, "files"), rel, text)
            ours = (ours_b if rel == "src/b.cpp" and ours_b else read(self.srv, rel)).encode()
            files[rel] = {"ours_sha256": hashlib.sha256(ours).hexdigest()}
        write(folder, "manifest.json", json.dumps({"upstream": self.upstream, "files": files}))

    def run_update(self):
        return su.update({"server_dir": self.srv}, hooks=self.hooks)

    def test_prepared_merge_is_used_and_the_update_goes_on(self):
        self.make_prep()
        self.assertEqual(self.run_update(), 0)
        self.assertEqual(read(self.srv, "src/a.cpp"), "int a = xi::Spell::Cure; // ours\n")
        self.assertEqual(read(self.srv, "src/b.cpp"), "int b = 1;\nint ours = xi::Spell::Haste;\n")   # a clean file is fixed too
        self.assertTrue(os.path.exists(os.path.join(self.srv, "migrations", "091_drop.py")))
        self.assertEqual(len(git(self.srv, "rev-list", "--parents", "-n", "1", "HEAD").split()), 3)  # a real merge commit
        self.assertEqual(git(self.srv, "status", "--porcelain"), "")
        self.assertEqual(self.calls, ["db", "rebuild"])

    def test_our_file_changed_since_so_it_is_cancelled_as_before(self):
        self.make_prep(ours_b="int b = 1;\n")            # prepared from another version of b.cpp
        self.assertEqual(self.run_update(), 1)
        self.assertEqual(git(self.srv, "rev-parse", "HEAD"), self.before)
        self.assertEqual(read(self.srv, "src/a.cpp"), "int a = SpellID::Cure; // ours\n")
        self.assertEqual(git(self.srv, "status", "--porcelain"), "")
        self.assertEqual(self.calls, [])

    def test_no_prepared_merge_cancels_as_before(self):
        self.assertEqual(self.run_update(), 1)
        self.assertEqual(git(self.srv, "rev-parse", "HEAD"), self.before)
        self.assertEqual(git(self.srv, "status", "--porcelain"), "")
        self.assertEqual(self.calls, [])

    def test_a_clash_the_prep_does_not_cover_cancels(self):
        self.make_prep()
        manifest = os.path.join(self.prep, self.upstream, "manifest.json")
        man = json.load(open(manifest))
        del man["files"]["src/a.cpp"]
        json.dump(man, open(manifest, "w"))
        self.assertEqual(self.run_update(), 1)
        self.assertEqual(git(self.srv, "rev-parse", "HEAD"), self.before)
        self.assertEqual(git(self.srv, "status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
