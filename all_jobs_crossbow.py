#!/usr/bin/env python3
"""Every job can wear the level-1 crossbow and bolts (2026-12-09, Hurami), so anyone can shoot to pull.
The server lets every job wear them (server: modules/custom/sql/all_jobs_crossbow.sql); the game's own item file has a
jobs list of its own, and the equipment menu only offers an item to the jobs that list names, so it is changed here too.
  Light Crossbow (17216)  WAR/DRK/RNG -> every job
  Rusty Bolt (17335)      RNG         -> every job
  Crossbow Bolt (17336)   WAR/DRK/RNG -> every job (the server already had every job)
  Bronze Bolt (17339)     WAR/DRK/RNG -> every job
Higher crossbows and bolts keep their jobs.
  python all_jobs_crossbow.py apply     the game's item file (the launcher does this with its other game-file changes)
  python all_jobs_crossbow.py status    what the game file says now
Only the jobs field of these four records is touched, and only when the record is the one expected (its id, level 1,
the ranged or ammo slot). The original file is kept once in <kit>\\backups\\crossbow-dat.
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DAT = os.path.join("ROM", "118", "108.DAT")     # the English weapon file (ids 16384 and up)
FIRST = 16384
SIZE = 0x1400                                   # this file's records (the jobs field sits after a 4-byte race field)
JOBS_AT = 0x18
LEVEL_AT, SLOT_AT = 0x10, 0x12
RANGED, AMMO = 4, 8
ITEMS = {17216: RANGED, 17335: AMMO, 17336: AMMO, 17339: AMMO}
ALL_JOBS = 0x007FFFFE                           # bit n = job n, WAR (1) to RUN (22); bit 0 is no job


def _rot_dec(data):
    return bytes(((x >> 5) | (x << 3)) & 0xFF for x in data)


def _rot_enc(data):
    return bytes(((x << 5) | (x >> 3)) & 0xFF for x in data)


def apply_dat(game, backup_dir=None, write=True):
    """Gives the four items every job. Returns (changed, already right, left alone)."""
    path = os.path.join(game or "", DAT)
    if not os.path.isfile(path) or os.path.getsize(path) % SIZE:
        return 0, 0, len(ITEMS) if os.path.isfile(path) else 0
    with open(path, "rb") as handle:
        data = bytearray(handle.read())
    changed = right = skipped = 0
    for item, slot in ITEMS.items():
        start = (item - FIRST) * SIZE
        if start + SIZE > len(data):
            skipped += 1
            continue
        head = bytearray(_rot_dec(data[start:start + 0x20]))
        level, where = struct.unpack_from("<HH", head, LEVEL_AT)
        if struct.unpack_from("<I", head, 0)[0] != item or level != 1 or where != slot:
            skipped += 1                          # another item, or not the record we know
            continue
        jobs = struct.unpack_from("<I", head, JOBS_AT)[0]
        if jobs == ALL_JOBS:
            right += 1
            continue
        struct.pack_into("<I", head, JOBS_AT, ALL_JOBS)
        data[start:start + 0x20] = _rot_enc(head)
        changed += 1
    if changed and write:
        if backup_dir:
            keep = os.path.join(backup_dir, DAT.replace(os.sep, "_") + ".original")
            if not os.path.exists(keep):
                os.makedirs(backup_dir, exist_ok=True)
                with open(path, "rb") as source, open(keep, "wb") as target:
                    target.write(source.read())
        tmp = path + ".crossbow-tmp"
        with open(tmp, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    return changed, right, skipped


def main(argv):
    mode = argv[1] if len(argv) > 1 else "status"
    with open(os.path.join(HERE, "config.json"), encoding="utf-8-sig") as handle:
        game = json.load(handle).get("ffxi_client_dir", "")
    if mode == "apply":
        changed, right, skipped = apply_dat(game, os.path.join(HERE, "backups", "crossbow-dat"))
        print(f"level-1 crossbow and bolts: {changed} changed, {right} already every job, {skipped} left alone")
    elif mode == "status":
        changed, right, skipped = apply_dat(game, write=False)
        print(f"Game file: {right} of {len(ITEMS)} for every job, {changed} not yet, {skipped} unexpected.")
    else:
        raise SystemExit(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
