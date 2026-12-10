"""(2026-12-10) server_spells: the spell_list table while it exists, data/spells.yaml once LandSandBoat dropped it."""
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import server_spells as S  # noqa: E402

YAML = """# yaml-language-server: $schema=schemas/spells.schema.json

meta:
  enum:
    - cpp:
        underlying: uint16_t

spells:
  cure:
    id:                  1
    jobs:                {whm: 1, rdm: 3, pld: 5, sch: 5}

  sleepga:
    id:                  273
    jobs:                {blm: 31}
    content:             rotz

  aquaveil:
    id:                  55                                   # a comment after the value
    jobs:                {whm: 10, rdm: 12, sch: 13}
"""


class ServerSpells(unittest.TestCase):
    def test_table_then_yaml(self):
        server = tempfile.mkdtemp()
        os.makedirs(os.path.join(server, "data"))
        with open(os.path.join(server, "data", "spells.yaml"), "w", encoding="utf-8") as f:
            f.write(YAML)
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE spell_list (spellid INT, name TEXT, jobs BLOB, content_tag TEXT)")
        db.execute("INSERT INTO spell_list VALUES (1, 'cure', ?, NULL)", (bytes([0, 0, 1, 0, 3] + [0] * 17),))
        self.assertEqual(S.spells(db, server), [(1, "cure", bytes([0, 0, 1, 0, 3] + [0] * 17), "")])   # the table first
        db.execute("DROP TABLE spell_list")
        got = {i: (n, j, t) for i, n, j, t in S.spells(db, server)}                                   # then the YAML
        self.assertEqual(sorted(got), [1, 55, 273])
        self.assertEqual(got[1][1][:20], bytes([0, 0, 1, 0, 3, 0, 5] + [0] * 12 + [5]))               # WHM 1, RDM 3, PLD 5, SCH 5
        self.assertEqual(got[273][2], "ROTZ")
        self.assertEqual(got[55][1][2], 10)
        self.assertEqual(S.spells(db, os.path.join(server, "nowhere")), [])


if __name__ == "__main__":
    unittest.main()
