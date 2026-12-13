#!/usr/bin/env python3
"""Writes client-patches/tutorial_text.json: what Alaune, Gulldago and Selele say in the tutorial, rewritten for
XI: Forever Offline (2026-11-29, the user): no Records of Eminence, squad mates instead of Trust, no Warp Ring,
10,000 gil and Potions instead of the A.M.A.N. voucher, the Forever Ring instead of the Echad Ring.
launcher_client.py tutorial_text() applies it at every PLAY (after the era files are put back).

  python dev/client/make_tutorial_text_patch.py [<folder with ROM/25/39.DAT, 44, 50>]    (default: Era-DATs)

The English dialog files (file 6420 + zone: ROM/25/39 Southern San d'Oria, 25/44 Bastok Markets, 25/50 Windurst Woods)
are a u32 size, a table of u32 offsets, then the lines; every byte of the table and the lines is XOR 0x80 / 0x80808080.
Each new line is no longer than the old one and is padded with spaces, so every offset and the file size stay as they
are. The tutorial block is found by its first line ("Now then, the next thing I want you to learn ..."), so the same
relative line numbers work in all three files.
"""
import json
import os
import struct
import sys

KIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FILES = ["ROM/25/39.DAT", "ROM/25/44.DAT", "ROM/25/50.DAT"]
ANCHOR = b"Now then, the next thing I want you to learn is something every modern adventurer must know."
END = b"\x7f1\x00\x07"
HI, LO = b"\x87\xb2", b"\x87\xb3"


def t(text):
    """Our text: '\\n' starts a new line in the window, <<...>> is highlighted."""
    return text.encode("ascii").replace(b"\n", b"\x07").replace(b"<<", HI).replace(b">>", LO)


# relative line -> ("body", new text) replaces everything before the line's end marks;
#                  ("sub", old bytes, new bytes) replaces one part (menus, lines with [a/b/c] parts kept)
EDITS = {
    # (2026-12-12, Akiraheaven; the user: "make it 10") step 3: this world's first weapon skills come at skill 10, as in the era
    -11: ("body", "The first weapon skill for each weapon type can be learned at a skill value of 10.\nMake that your first goal, and we'll take it from there!"),
    # step 4's end: Records of Eminence is gone, a word about the Mog House and Home Points instead
    0: ("body", "Now then, there is one more thing every adventurer should know about: your very own <<Mog House>>."),
    1: ("body", "Any residential area gate will take you there. It is where you store items and change jobs."),
    2: ("body", "Your moogle will look after your belongings, and you can rest there in peace."),
    3: ("body", "Visit it whenever you like. There is no need to report back about it."),
    4: ("body", "Also, touch a <<Home Point>> crystal to make it your return point."),
    5: ("body", "If you get lost, the map in your Main Menu shows the way."),
    6: ("body", "Food, Signet and a little caution will see you through most fights."),
    7: ("body", "That is enough for now. Speak with me once more for your next lesson."),
    # step 5 (its reward scene)
    8: ("body", "Welcome back! Ready for your next lesson?"),
    9: ("body", "Every victory brings you experience points, and with them new levels and new abilities.\nKeep at it, and you will grow stronger every day."),
    10: ("body", "Fight monsters close to your own level, and you will see your experience climb steadily."),
    11: ("body", "Patience is a virtue for every adventurer."),
    13: ("body", "Hang on to the crystals you find. They are worth more than you might think."),
    14: ("body", "There is much to discover as you adventure.\nTry a little of everything, and you may be surprised at what you find."),
    25: ("sub", b"Explain Records of Eminence again.", b"Explain experience again."),
    # step 8: squad mates instead of Trust
    54: ("body", "Now that you have surpassed the required level, it is time for you to learn about <<squad mates>>.\nThat will be your next assignment."),
    55: ("body", "Squad mates are adventurers who travel and fight at your side. They will surely become dependable companions."),
    56: ("body", "You need no instructor for this. Everything you need is at your fingertips."),
    57: ("body", "Open the Squads menu, or type !squad, and call a mate to your side."),
    58: ("body", "Open the Squads menu, or type !squad, and call a mate to your side."),
    59: ("body", "Open the Squads menu, or type !squad, and call a mate to your side."),
    60: ("body", "Choose any mate you like. You can always change them as you grow."),
    61: ("body", "Once a squad mate stands at your side, return to me."),
    62: ("body", "Congratulations! It looks like you've called your first squad mate."),
    64: ("body", "Give your mates gear and food, and they will serve you all the better."),
    65: ("body", "Talk to them often. They may surprise you."),
    66: ("body", "If you ever want them to rest, simply dismiss them from the Squads menu."),
    67: ("body", "And now, a word about traveling quickly. Every adventurer needs it."),
    68: ("body", "The Warp spell, cast by a mage or learned yourself, whisks you back to your Home Point."),
    76: ("sub", b"Tell me about Trust again.\x07Tell me about the \x01\x05#\x82\x80\x80\x80 again.",
         b"Tell me about squad mates.\x07Tell me about Warp again."),
    84: ("body", "Once you are back in town, come and see me. That will complete your task."),
    85: ("sub", b" before using the \x01\x05#\x82\x80\x80\x80.", b"."),
    # level 18
    92: ("sub", b"participating in Records of Eminence, and using alter egos", b"taking on quests, and calling your squad mates"),
    115: ("sub", b"Records of Eminence, experience-bonus enchanted items, Trust,", b"experience-bonus enchanted items, squad mates,"),
    126: ("body", "As your reward, I present you with 10,000 gil and some Potions."),
    127: ("body", "Use them wisely, adventurer."),
    128: ("body", "Potions restore your HP in a pinch. Keep a few at hand whenever you head out."),
    129: ("body", "Gil buys food, gear and the many services of the city."),
    130: ("body", "Do not spend it all in one place, now."),
    131: ("body", "Equipment makes all the difference in battle."),
    132: ("body", "I recommend buying gear suitable for your current level."),
    134: ("sub", b"Tell me about \x01\x05%\x82\x82\x80\x80.", b"About the reward."),
    # the end: the Forever Ring
    146: ("body", "Here is a most fitting reward: the <<Forever Ring>>, and a dozen chocobo passes."),
    147: ("body", "The Forever Ring is an enchanted item: a big experience point bonus for a whole day."),
    148: ("body", "It holds only three uses, and it can never be recharged.\nTreasure it, and use it when it counts."),
}
# lines whose old text is checked (the first words), so a different game file is never patched blindly
EXPECT = {-11: b"The first weapon skill for each weapon type", 0: b"Now then, the next thing", 8: b"It seems you've received", 25: b"Are you still with me?", 54: b"Now that you have surpassed",
          62: b"Congratulations! It looks like", 76: b"Are you following so far?", 84: b"After returning to town",
          92: b"Make use of defeating monsters", 115: b"Signet, food,", 126: b"Now then, as a reward", 146: b"And here I have a most fitting",
          147: b"The ", 148: b"If the item description"}


def load(data):
    n = (struct.unpack_from("<I", data, 4)[0] ^ 0x80808080) // 4
    offs = [struct.unpack_from("<I", data, 4 + i * 4)[0] ^ 0x80808080 for i in range(n)]
    ends = offs[1:] + [len(data) - 4]
    return offs, ends


def build(data, name):
    offs, ends = load(data)
    lines = [bytes(b ^ 0x80 for b in data[4 + o:4 + e]) for o, e in zip(offs, ends)]
    base = [i for i, line in enumerate(lines) if line.startswith(ANCHOR)]
    if len(base) != 1:
        raise SystemExit("%s: the tutorial lines were not found" % name)
    base = base[0]
    for rel, start in EXPECT.items():
        if not lines[base + rel].startswith(start):
            raise SystemExit("%s: line +%d is not the expected one: %r" % (name, rel, lines[base + rel][:60]))
    rows = []
    for rel, edit in sorted(EDITS.items()):
        i = base + rel
        old = lines[i]
        tail = END if old.endswith(END) else b""
        body = old[:len(old) - len(tail)]
        if edit[0] == "body":
            new = t(edit[1])
        else:
            if body.count(edit[1]) != 1:
                raise SystemExit("%s: line +%d has no %r" % (name, rel, edit[1]))
            new = body.replace(edit[1], edit[2])
        if len(new) > len(body):
            raise SystemExit("%s: line +%d is %d bytes too long: %r" % (name, rel, len(new) - len(body), edit[-1]))
        new = new + b" " * (len(body) - len(new)) + tail
        at = 4 + offs[i]
        for k, (a, b) in enumerate(zip(old, new)):
            if a != b:
                rows.append([at + k, a ^ 0x80, b ^ 0x80])
    return rows


def main(argv):
    src = argv[1] if len(argv) > 1 else os.path.join(KIT, "Era-DATs")
    patches = []
    for rel in FILES:
        with open(os.path.join(src, *rel.split("/")), "rb") as handle:
            data = handle.read()
        rows = build(data, rel)
        patches.append({"file": rel, "size": len(data), "bytes": rows})
        print("%s: %d bytes" % (rel, len(rows)))
    out = {
        "about": "The tutorial NPCs' lines (Alaune, Gulldago, Selele) for XI: Forever Offline: no Records of Eminence, squad "
                 "mates instead of Trust, no Warp Ring, 10,000 gil and Potions at level 18, the Forever Ring at the end. "
                 "[offset, era value, new value] per file. Made by dev/client/make_tutorial_text_patch.py.",
        "patches": patches,
    }
    with open(os.path.join(KIT, "client-patches", "tutorial_text.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(out, handle, indent=0)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
