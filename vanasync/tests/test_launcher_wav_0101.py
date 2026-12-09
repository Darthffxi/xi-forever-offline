"""(0.10.1) J's Post-Patch Diagnostics handoff: the launcher now ships a WAV copy beside each MP3 (it plays WAV itself).
Both files under one source id made every check swap the entry between the MP3 and the WAV and copy every song again
(26 copies per check; on Windows a song in use cannot be swapped, which made the check repeat every 5 seconds).
Runs on a stand-in launcher folder (never the real kit's)."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402

MP3 = b"\xff\xfb\x90\x64" + bytes(412)
NOTES = {"by": "JØ", "songs": {"default.mp3": "We Are Who We Choose",
                               "tomorrow_exe.mp3": {"title": "TOMORROW.EXE", "by": "JØ and Nox"}}}


def wav(n):
    body = b"WAVEfmt " + bytes(16) + b"data" + bytes(64) + b"wav-%d" % n
    return b"RIFF" + len(body).to_bytes(4, "little") + body


class WavTwinTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.press, self.data = root / "press", root / "data"
        self.press.mkdir()
        self.data.mkdir()
        (self.press / "music.json").write_text(json.dumps(NOTES, ensure_ascii=False), encoding="utf-8")
        (self.press / "default.mp3").write_bytes(MP3 + b"song-1")
        (self.press / "default.wav").write_bytes(wav(1))                         # the launcher's own WAV copy
        (self.press / "tomorrow_exe.wav").write_bytes(wav(2))                     # a song shipped only as WAV
        self.catalog = server.Catalog(self.data)

    def collection(self):
        return server.LauncherCollection(self.catalog, self.press)

    def entries(self):
        return json.loads((self.data / server.LAUNCHER_MAP).read_text(encoding="utf-8"))["entries"]

    def test_the_mp3_is_the_song_and_its_wav_twin_is_left_out(self):
        result = self.collection().sync()
        self.assertEqual(result["problems"], [])
        by_source = {v["source"]: v for v in self.entries().values()}
        self.assertEqual(set(by_source), {"default", "tomorrow_exe"})
        self.assertEqual(by_source["default"]["files"], ["default.mp3"])
        self.assertEqual(by_source["default"]["format"], "mp3")
        self.assertEqual(by_source["tomorrow_exe"]["format"], "wav", "a WAV with no MP3 beside it still counts")

    def test_a_second_check_copies_nothing(self):
        lc = self.collection()
        lc.sync()
        with mock.patch.object(server.LauncherCollection, "copy", side_effect=AssertionError("copied again")):
            again = lc.sync(force=True)
        self.assertEqual((again["added"], again["updated"]), (0, 0))

    def test_a_wav_only_song_keeps_its_mp3_credit(self):
        self.collection().sync()
        entry = [v for v in self.entries().values() if v["source"] == "tomorrow_exe"][0]
        self.assertEqual((entry["title"], entry["artist"]), ("TOMORROW.EXE", "JØ and Nox"))

    def test_a_profile_the_wav_build_already_churned_settles_on_the_mp3(self):
        # what 0.10.0 left behind: the entry pointing at the WAV
        lc = self.collection()
        with mock.patch.object(server.LauncherCollection, "files", lambda s: sorted(
                (p for p in s.folder.iterdir() if p.suffix in (".mp3", ".wav")), key=lambda p: p.name.lower())):
            lc.sync(force=True)
        lc = self.collection()
        lc.sync(force=True)
        by_source = {v["source"]: v for v in self.entries().values() if v["status"] == "available"}
        self.assertEqual(by_source["default"]["files"], ["default.mp3"])
        copy = self.catalog.find([k for k, v in self.entries().items() if v["source"] == "default"][0])
        self.assertEqual(copy.read_bytes(), MP3 + b"song-1")


if __name__ == "__main__":
    unittest.main()
