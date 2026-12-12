#!/usr/bin/env python3
"""Checks dev/client/dump_zone_dialog.py on a made-up game folder: the file is found through VTABLE/FTABLE, lines are
decoded with their text IDs, and control bytes stay visible. python dev/client/test_dump_zone_dialog.py"""
import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dump_zone_dialog  # noqa: E402

failures = []


def check(ok, label):
    print(("ok   " if ok else "FAIL ") + label)
    if not ok:
        failures.append(label)


def dialog_file(lines):
    table = 4 * len(lines)
    offsets, body = [], b""
    for line in lines:
        offsets.append(table + len(body))
        body += line
    raw = b"".join(struct.pack("<I", o ^ 0x80808080) for o in offsets) + bytes(b ^ 0x80 for b in body)
    return struct.pack("<I", (len(raw)) | 0x10000000) + raw


with tempfile.TemporaryDirectory() as game:
    file_id, folder, number = 6491, 120, 3
    vtable = bytearray(file_id + 1)
    vtable[file_id] = 1
    ftable = bytearray(2 * (file_id + 1))
    struct.pack_into("<H", ftable, 2 * file_id, (folder << 7) | number)
    with open(os.path.join(game, "VTABLE.DAT"), "wb") as handle:
        handle.write(vtable)
    with open(os.path.join(game, "FTABLE.DAT"), "wb") as handle:
        handle.write(ftable)
    os.makedirs(os.path.join(game, "ROM", str(folder)))
    lines = [b"Obtained: \x01\x02.\x7f1\x00", b"Trade me a soul plate\x07and an ice crystal."]
    with open(os.path.join(game, "ROM", str(folder), "%d.DAT" % number), "wb") as handle:
        handle.write(dialog_file(lines))

    cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as out:
        os.chdir(out)
        try:
            code = dump_zone_dialog.main(["x", "71", game])
            with open(os.path.join(out, "dialog_zone71.txt"), encoding="utf-8") as handle:
                text = handle.read().splitlines()
        finally:
            os.chdir(cwd)

    check(code == 0, "the dump runs")
    check(text[0].startswith("# Zone 71 dialog, file 6491 (ROM/120/3.DAT), 2 lines"), "header names the file: " + text[0])
    check(text[1] == "0: Obtained: <01><02>.<7F>1<00>", "control bytes stay visible: " + text[1])
    check(text[2] == "1: Trade me a soul plate / and an ice crystal.", "a window line break reads as /: " + text[2])

    check(dump_zone_dialog.main(["x", "72", game]) == 1, "a file not in the tables is reported, not guessed")

print("%d failed" % len(failures))
sys.exit(1 if failures else 0)
