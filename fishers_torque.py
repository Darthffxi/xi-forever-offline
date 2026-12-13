#!/usr/bin/env python3
"""Fisher's Torque at level 75 (2026-12-12, Hurami: "leave in the fisher's torque, change it to level 75").
Retail made it a level 81 item; this world stops at 75, so nobody could wear it. The server's item table gets level 75
from house_rules.py (before the servers start). The game's own item file has a level of its own, and the equipment
menu goes by that one, so it is changed here too.
  python fishers_torque.py apply     the game's item file (the launcher does this with its other game-file changes)
  python fishers_torque.py status    what the game file says now
Only the level field of this one record is touched, and only when the record is the one expected (its id, the neck
slot, level 81 or 75). The original file is kept once in <kit>\\backups\\fishers-torque-dat.
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DAT = os.path.join("ROM", "118", "109.DAT")     # the English armor file (ids 10240 to 16383)
FIRST = 10240
SIZE = 0x1400
LEVEL_AT, SLOT_AT = 0x10, 0x12
ITEM, NECK = 10925, 0x200
RETAIL_LEVEL, LEVEL = 81, 75


def _rot_dec(data):
    return bytes(((x >> 5) | (x << 3)) & 0xFF for x in data)


def _rot_enc(data):
    return bytes(((x << 5) | (x >> 3)) & 0xFF for x in data)


def apply_dat(game, backup_dir=None, write=True):
    """Returns 'changed', 'right' (already 75) or 'skipped' (no file, or not the record we know)."""
    path = os.path.join(game or "", DAT)
    if not os.path.isfile(path) or os.path.getsize(path) % SIZE:
        return "skipped"
    with open(path, "rb") as handle:
        data = bytearray(handle.read())
    start = (ITEM - FIRST) * SIZE
    if start + SIZE > len(data):
        return "skipped"
    head = bytearray(_rot_dec(data[start:start + 0x20]))
    level, where = struct.unpack_from("<HH", head, LEVEL_AT)
    if struct.unpack_from("<I", head, 0)[0] != ITEM or where != NECK or level not in (RETAIL_LEVEL, LEVEL):
        return "skipped"
    if level == LEVEL:
        return "right"
    struct.pack_into("<H", head, LEVEL_AT, LEVEL)
    data[start:start + 0x20] = _rot_enc(head)
    if write:
        if backup_dir:
            keep = os.path.join(backup_dir, DAT.replace(os.sep, "_") + ".original")
            if not os.path.exists(keep):
                os.makedirs(backup_dir, exist_ok=True)
                with open(path, "rb") as source, open(keep, "wb") as target:
                    target.write(source.read())
        tmp = path + ".fisher-tmp"
        with open(tmp, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    return "changed"


def main(argv):
    mode = argv[1] if len(argv) > 1 else "status"
    with open(os.path.join(HERE, "config.json"), encoding="utf-8-sig") as handle:
        game = json.load(handle).get("ffxi_client_dir", "")
    if mode == "apply":
        print("Fisher's Torque in the game file: " + apply_dat(game, os.path.join(HERE, "backups", "fishers-torque-dat")))
    elif mode == "status":
        print("Fisher's Torque in the game file: " + {"changed": "still level 81", "right": "level 75", "skipped": "not found as expected"}[apply_dat(game, write=False)])
    else:
        raise SystemExit(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
