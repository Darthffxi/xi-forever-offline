"""(2026-12-10, Jaymz) the servers' own logs (server\\log\\*.log) are rolled over before a server starts."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import launcher_core as core  # noqa: E402


class ServerLogRoll(unittest.TestCase):
    def test_big_log_becomes_old_small_stays(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "log"))
        for name, size in (("map-server.log", 200), ("world-server.log", 10), ("map-server.old.log", 3)):
            with open(os.path.join(d, "log", name), "wb") as f:
                f.write(b"x" * size)
        self.assertEqual(core.roll_server_logs(d, limit=100), ["map-server.log"])
        self.assertEqual(sorted(os.listdir(os.path.join(d, "log"))), ["map-server.old.log", "world-server.log"])
        self.assertEqual(os.path.getsize(os.path.join(d, "log", "map-server.old.log")), 200)   # the newest replaces the old

    def test_no_log_folder(self):
        self.assertEqual(core.roll_server_logs(tempfile.mkdtemp()), [])


if __name__ == "__main__":
    unittest.main()
