"""python test_conversion_tools.py : the conversion's dry run report (conversion_tools.report), without a database."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conversion_tools as T

passed = failed = 0
def check(name, cond, detail=None):
    global passed, failed
    if cond: passed += 1
    else:
        failed += 1
        print("FAIL ", name, "" if detail is None else "  -- %r" % (detail,))

chars = [(5, 1000, "Hurami"), (6, 1000, "Kurami"), (16000001, 21000001, "Aldric"), (16000002, 21000002, "Mira"), (7, 1001, "Volker")]
mates = [(31, 5, 2, "Aldric", 7), (32, 5, 1, "Ayame", 0), (33, 5, 3, "Volker", 1), (34, 6, 1, "Ayame", 3), (35, 6, 2, "X2", 1),
         (36, 6, 3, "Abcdefghijklmno", 1), (37, 6, 4, "Zed", 1)]
lines, counts = T.report(chars + [(8, 1002, "Abcdefghijklmno")], mates)
text = "\n".join(lines)
check("owners by name, mates by slot", lines[0] == "Hurami (character 5): 3 squad mates" and lines[1].startswith("  slot 1 Ayame") and lines[4] == "Kurami (character 6): 4 squad mates", lines[:5])
check("a free name: plain", "  slot 4 Zed: becomes a recruit when it is called" in lines)
check("a story look becomes a Hume", "  slot 1 Ayame: becomes a recruit when it is called (it has a story character's look: as a recruit it is a Hume)" in lines)
check("a bot player has the name: a letter", "  slot 2 Aldric: becomes a recruit when it is called (as Aldrica: a bot player has the name Aldric)" in lines, text)
check("a real character has the name: a letter", "as Volkera: a character has the name Volker" in text)
check("two mates of the same name: the second gets a letter", "  slot 1 Ayame: becomes a recruit when it is called (as Ayamea: a recruit has the name Ayame)" in lines, text)
check("a name that is no character's name", "  slot 2 X2: CANNOT become a recruit: a character's name is 3 to 15 letters. It stays a squad mate; rename it first." in lines)
check("15 letters: the last one is replaced", "as Abcdefghijklmna: a character has the name Abcdefghijklmno" in text, text)
check("counts", counts == {"mates": 7, "plain": 2, "renamed": 4, "story": 1, "cannot": 1, "over": 0, "owners": 2, "already": 0}, counts)
s = T.summary(counts)
check("summary", s[1] == "7 squad mates of 2 characters." and "  4 become recruits with a letter added to the name" in s and "  1 CANNOT become recruits as they are (see above)" in s and s[-1] == "Nothing was changed.", s)
# the limit of eighteen recruits, with recruited bot players counted
many = [(100 + i, 5, i, "Mate" + chr(96 + i), 1) for i in range(1, 19)]
lines, counts = T.report([(5, 1000, "Hurami")], many, {5: 2})
check("the limit: recruited bot players count", counts["over"] == 2 and counts["plain"] == 16 and "  slot 17 Mateq: stays a squad mate (its owner would have more than 18 recruits)" in lines, counts)
# every form of a name taken
taken = [(5, 1000, "Hurami")] + [(200 + i, 1000, n) for i, n in enumerate(["Bob", "Boba", "Bobo", "Bobe", "Bobi", "Bobu"])]
lines, counts = T.report(taken, [(1, 5, 1, "Bob", 1), (2, 5, 2, "Ann", 1)])
check("every form taken: it stays a squad mate, and does not use up a place", counts["cannot"] == 1 and counts["plain"] == 1 and "CANNOT become a recruit: its name and every form" in "\n".join(lines))
check("no mates at all", T.report(chars, []) == ([], {"mates": 0, "plain": 0, "renamed": 0, "story": 0, "cannot": 0, "over": 0, "owners": 0, "already": 0}))
check("with_letter", T.with_letter("Bob", "a") == "Boba" and T.with_letter("Abcdefghijklmno", "o") == "Abcdefghijklmno"[:14] + "o")
# recruited bot players counted from the server's state file: not squad mates' characters, not ones set aside
import tempfile
with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "modules", "custom", "lua"))
    with open(os.path.join(d, "modules", "custom", "lua", "squad_recruits_state.lua"), "w", encoding="utf-8") as f:
        f.write("return {\n"
                "    [16000001] = { owner = 5, at = 1, out = 1, name = 'Humef', mj = 1, ml = 9, sj = 0, sl = 0, ws = '', mate = 0, built = 0, off = 0, snap = '', g = 0, seen = 9, lk = 0, on = 'Hurami', mn = '' },\n"
                "    [16000002] = { owner = 5, at = 1, out = 0, name = 'Aldric', mj = 1, ml = 9, sj = 0, sl = 0, ws = '', mate = 31, built = 1, off = 0, snap = '', g = 0, seen = 9, lk = 1796, on = 'Hurami', mn = 'Aldric' },\n"
                "    [16000003] = { owner = 5, at = 1, out = 0, name = 'Borin', mj = 1, ml = 9, sj = 0, sl = 0, ws = '', mate = 0, built = 1, off = 1, snap = '', g = 0, seen = 9, lk = 1796, on = 'Hurami', mn = 'Borin' },\n"
                "    [16000004] = { owner = 0, at = 1, out = 0, name = 'Free', mj = 1, ml = 9, sj = 0, sl = 0, ws = '3', mate = 0, built = 0, off = 0, snap = '' },\n"
                "}\n")
    check("state file: only recruited bot players count", T._recruited_bots(d) == {5: 1}, T._recruited_bots(d))
check("state file: none there", T._recruited_bots(os.path.join("no", "such", "folder")) == {})
# (2026-12-11) backup: the recruits' own files go beside the database copy
with tempfile.TemporaryDirectory() as d:
    lua = os.path.join(d, "server", "modules", "custom", "lua")
    os.makedirs(lua)
    for name, text in (("squad_recruits_state.lua", "return {}\n"), ("squad_recruit_merits_sheet.txt", "E|0\n")):
        with open(os.path.join(lua, name), "w", encoding="utf-8") as f:
            f.write(text)
    dump = os.path.join(d, "backups", "world", "db-by-hand-20261211.sql.gz")
    folder, copied = T.copy_recruit_files(os.path.join(d, "server"), dump)
    check("backup: the folder is named after the dump", folder == os.path.join(d, "backups", "world", "db-by-hand-20261211-recruits"), folder)
    check("backup: the files that exist are copied", copied == ["squad_recruits_state.lua", "squad_recruit_merits_sheet.txt"], copied)
    with open(os.path.join(folder, "squad_recruits_state.lua"), encoding="utf-8") as f:
        check("backup: the same text", f.read() == "return {}\n")
    folder2, copied2 = T.copy_recruit_files(os.path.join(d, "nothing"), os.path.join(d, "x.sql.gz"))
    check("backup: no files, no folder", copied2 == [] and not os.path.exists(folder2), folder2)

# (2026-12-11, Squadmates V2) the table squad_body: recruits with a squad row are recruits already
class FakeCursor:
    def __init__(self, rows, fails=False):
        self.rows, self.fails = rows, fails
    def execute(self, sql, params=()):
        if self.fails:
            raise RuntimeError("Table 'xidb.squad_body' doesn't exist")
    def fetchall(self):
        return self.rows

check("table: none in an older world", T.recruits_from_table(FakeCursor([], fails=True)) is None)
no_row, linked = T.recruits_from_table(FakeCursor([(5, 0, 0), (5, 33, 0), (5, 0, 1), (0, 0, 0), (6, 0, 0)]))
check("table: recruits with no row per owner (not the set aside, not the released)", no_row == {5: 1, 6: 1}, no_row)
check("table: the rows that are recruits", linked == {33}, linked)
lines, counts = T.report(chars, mates, no_row, linked)
check("table: a recruit's row is a recruit already", "  slot 3 Volker: is a recruit already" in lines and counts["already"] == 1, lines)
check("table: it is not counted as a new recruit", counts["plain"] + counts["renamed"] + counts["cannot"] + counts["over"] + counts["already"] == counts["mates"], counts)
check("table: the summary says so", "  1 are recruits already" in T.summary(counts))

print("%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
