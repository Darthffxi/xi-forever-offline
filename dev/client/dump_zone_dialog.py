#!/usr/bin/env python3
"""Writes a zone's English dialog lines to a text file, one line per text ID, so a server script can show the
game's own words with messageSpecial / showText (XI: Forever Offline, 2026-12-12, for Pankration phase 1: The
Colosseum's managers, screeners and forgers). Read only: it opens the game file and changes nothing.

  python dev/client/dump_zone_dialog.py [zone id] [FINAL FANTASY XI folder]    (default: 71, The Colosseum; the
                                                                                 installed game)

The English dialog file of a zone is file number 6420 + zone id, found through the game's VTABLE/FTABLE the same way
the game finds it (launcher_era_paths.place). Format (as in make_tutorial_text_patch.py): a u32 size, a table of u32
offsets, then the lines; every byte of the table and the lines is XOR 0x80 / 0x80808080. A line's place in the table
is its text ID. Printable bytes are written as they are, 0x07 (a new line in the window) as " / " and every other
byte as <XX>, so the codes for names, numbers and items stay visible.
"""
import os
import struct
import sys

KIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, KIT)

import launcher_era_paths  # noqa: E402

DIALOG_BASE = 6420
NEW_LINE = 0x07


def lines_of(data):
    count = (struct.unpack_from("<I", data, 4)[0] ^ 0x80808080) // 4
    offsets = [struct.unpack_from("<I", data, 4 + i * 4)[0] ^ 0x80808080 for i in range(count)]
    ends = offsets[1:] + [len(data) - 4]
    return [bytes(b ^ 0x80 for b in data[4 + start:4 + end]) for start, end in zip(offsets, ends)]


def readable(line):
    out = []
    for b in line:
        if b == NEW_LINE:
            out.append(" / ")
        elif 0x20 <= b < 0x7F:
            out.append(chr(b))
        else:
            out.append("<%02X>" % b)
    return "".join(out).rstrip()


def main(argv):
    zone = int(argv[1]) if len(argv) > 1 else 71
    game = argv[2] if len(argv) > 2 else None
    if not game:
        import launcher_setup
        game = launcher_setup.find_ffxi()
    if not game or not os.path.isdir(game):
        print("FINAL FANTASY XI folder not found. Give it as the second argument.")
        return 1

    tables = launcher_era_paths._tables(game)
    rel = launcher_era_paths.place(tables, DIALOG_BASE + zone)
    if not rel:
        print("File %d (zone %d's dialog) is not in this game's file tables." % (DIALOG_BASE + zone, zone))
        return 1

    with open(os.path.join(game, *rel.split("/")), "rb") as handle:
        lines = lines_of(handle.read())

    out = os.path.abspath("dialog_zone%d.txt" % zone)
    with open(out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("# Zone %d dialog, file %d (%s), %d lines. Text ID: line\n" % (zone, DIALOG_BASE + zone, rel, len(lines)))
        for text_id, line in enumerate(lines):
            handle.write("%d: %s\n" % (text_id, readable(line)))
    print("%d lines from %s written to %s" % (len(lines), rel, out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
