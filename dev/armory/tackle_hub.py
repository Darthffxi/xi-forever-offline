"""The fishing tackle box of the XIFO app, shared between a player's devices (2026-12-12, Hasuko: "I bought a fly lure
on the Windows app and it's not appearing on my phone"; Hurami: "sure, let's do this too").

Bait and lures bought in the app's Tackle Shop (and the starter pack) never go to the game: they lived on the one
device they were bought on. Now the hub keeps one tackle box per character, and every paired device adds what it
bought and takes off what it used:

  the phone (paired):   GET  /armory/api/tackle?char=<Name>                 -> {"ok", "exists", "bait": {"<item>": n}, "rev"}
                        POST /armory/api/tackle  {"char", "id", "delta": {"<item>": +n / -n}}   -> the same

A change has an id and counts once, however often it is sent (a phone that never saw the answer sends it again).
Counts never go below zero. The hub checks nothing else: tackle is paid for with the character's gil in the fishing
report, as before, and a device's first change simply brings the stock it already had.
"""
import json
import os
import re

MAX_KINDS = 80                 # different baits and lures in one tackle box
MAX_COUNT = 9999
KEEP_IDS = 60                  # change ids remembered per tackle box
ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,40}$")


class Tackle:
    def __init__(self, folder, lock):
        self.path = os.path.join(folder, "tackle.json")
        self.lock = lock
        self.boxes = {}
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as handle:
                    data = json.load(handle)
                if isinstance(data, dict):
                    self.boxes = data
            except (OSError, ValueError):
                self.boxes = {}

    def _save(self):
        with open(self.path + ".part", "w", encoding="utf-8") as handle:
            json.dump(self.boxes, handle)
        os.replace(self.path + ".part", self.path)

    @staticmethod
    def _key(owner, char):
        return owner + "|" + str(char).lower()

    @staticmethod
    def _view(box):
        if box is None:
            return {"ok": True, "exists": False, "bait": {}, "rev": 0}
        return {"ok": True, "exists": True, "bait": dict(box["bait"]), "rev": box["rev"]}

    def get(self, owner, char):
        with self.lock:
            return self._view(self.boxes.get(self._key(owner, char)))

    def change(self, owner, char, body):
        op = str(body.get("id", ""))
        if not ID_RE.fullmatch(op):
            return {"error": "bad change id"}
        raw = body.get("delta")
        if not isinstance(raw, dict) or len(raw) > MAX_KINDS:
            return {"error": "bad change"}
        delta = {}
        for item, n in raw.items():
            try:
                item, n = int(item), int(n)
            except (TypeError, ValueError):
                return {"error": "bad change"}
            if not 1 <= item <= 65535 or not -MAX_COUNT <= n <= MAX_COUNT:
                return {"error": "bad change"}
            if n:
                delta[str(item)] = n
        with self.lock:
            key = self._key(owner, char)
            box = self.boxes.get(key)
            if box is not None and op in box["ids"]:
                return self._view(box)                       # (sent again: counted already)
            if box is None:
                box = {"bait": {}, "rev": 0, "ids": []}
            bait = dict(box["bait"])
            for item, n in delta.items():
                left = max(0, min(MAX_COUNT, bait.get(item, 0) + n))
                if left:
                    bait[item] = left
                else:
                    bait.pop(item, None)
            if len(bait) > MAX_KINDS:
                return {"error": "The tackle box is full."}
            box["bait"], box["rev"] = bait, box["rev"] + 1
            box["ids"] = (box["ids"] + [op])[-KEEP_IDS:]
            self.boxes[key] = box
            self._save()
            return self._view(box)
