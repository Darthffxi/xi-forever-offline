"""clean_stale_unpack_folders: only our old, unused _MEI folders go (rilinyth, 2026-12-09)."""
import os, sys, tempfile, time, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))
import launcher_core as core


class MeiClean(unittest.TestCase):
    def make(self, root, name, ours=True, age=3600):
        p = os.path.join(root, name)
        os.makedirs(os.path.join(p, "mariadb") if ours else p)
        open(os.path.join(p, "base_library.zip"), "w").close()
        t = time.time() - age
        os.utime(p, (t, t))
        return p

    def test_only_old_ours(self):
        with tempfile.TemporaryDirectory() as root:
            old = self.make(root, "_MEI1001")
            new = self.make(root, "_MEI1002", age=10)
            other = self.make(root, "_MEI1003", ours=False)
            odd = self.make(root, "_MEIabc")
            left = self.make(root, "_MEI1004.xifo-old")
            n = core.clean_stale_unpack_folders(root)
            self.assertEqual(n, 1)
            self.assertFalse(os.path.exists(old))
            self.assertFalse(os.path.exists(left))
            for p in (new, other, odd):
                self.assertTrue(os.path.exists(p), p)

    def test_in_use_kept_linux(self):
        if core.IS_WINDOWS or not os.path.isdir("/proc"):
            self.skipTest("Linux only")
        with tempfile.TemporaryDirectory() as root:
            p = self.make(root, "_MEI2001")
            f = os.path.join(p, "lib.so")
            with open(f, "wb") as fh:
                fh.write(b"\0" * 4096)
            t = time.time() - 3600
            os.utime(p, (t, t))
            import mmap
            with open(f, "rb") as fh:
                m = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
                self.assertEqual(core.clean_stale_unpack_folders(root), 0)
                self.assertTrue(os.path.exists(p))
                m.close()
            self.assertEqual(core.clean_stale_unpack_folders(root), 1)


if __name__ == "__main__":
    unittest.main()
