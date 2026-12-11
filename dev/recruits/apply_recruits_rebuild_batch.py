"""Recruits: the C++ rebuild batch (2026-12-10). Plan: claude/PLAN-recruits-and-bot-alliance-2026-12-10.md.

What it changes in the SERVER folder (every file is backed up first as <file>.before-recruits-cpp):
  1. Hardcore: bot players (and so recruits) party with every mode, Steel and Silver included.
       src/map/utils/hardcoreutils.h      isBotPlayer / isBotPlayerId
       src/map/party.cpp                  both AddMember checks leave bot players out
       modules/custom/cpp/hardcore.cpp    the invite and accept checks leave bot players out
       modules/custom/late/hardcore.lua   the two Lua guards that refused bots are taken out
  2. Level Sync: no level 10 minimum.
       src/map/party.cpp                  SetSyncTarget and RefreshSync
  3. A bot character's exp can be read from Lua (BotJobExp), for an enlisted squad mate's record.
       modules/custom/cpp/bots.cpp
  4. (added 2026-12-10, evening) Randomized characters party with anyone, as the rules always said: canGroup caught
     them with its Steel and Silver rule and kept them away from normal characters.
       src/map/utils/hardcoreutils.h      canGroup

  5. (added 2026-12-10, evening) Merits for recruits: a bot character's exp / limit points switch can be read and set
     from Lua (BotMeritMode) and its limit points read (BotLimitPoints), for squad_recruit_merits.lua.
       modules/custom/cpp/bots.cpp

Run on a server folder that already has an earlier version of this batch, --apply adds only what is new and keeps
the first backups (they are the files as they were before the batch).

After --apply the map server must be rebuilt. Nothing is changed by --check.

  python apply_recruits_rebuild_batch.py --check
  python apply_recruits_rebuild_batch.py --apply
  python apply_recruits_rebuild_batch.py --undo     (puts the backups back)
  (--server <folder> when the server is not in C:\\ffxi-local\\server)
"""
import argparse
import os
import shutil
import sys

BACKUP = ".before-recruits-cpp"

# (file, what, old text, new text, how often the old text must be there)
EDITS = [
    # ---------------------------------------------------------------- hardcoreutils.h
    ("src/map/utils/hardcoreutils.h", "isBotPlayer / isBotPlayerId",
     "    // Iron parties with anyone; Steel and Silver only with other hardcore characters (Iron, Steel, Silver) and with\n"
     "    // Randomized characters, who may join anyone. Bot players have no mode, so they never join a Steel or Silver party.\n"
     "    inline auto canGroup(int32 a, int32 b) -> bool\n",
     "    // (2026-12-10, Hurami: \"for hardcore we will just allow them to party with bots now\") A bot player, and so a\n"
     "    // recruit, parties with anyone, Steel and Silver included: the callers of canGroup leave bot players out. Bot\n"
     "    // ACCOUNTS start at 21000000 and bot CHARACTERS use 16000000-16777215 (modules/custom/cpp/bots.cpp BotAccBase,\n"
     "    // BotCharBase, BotCharEnd).\n"
     "    inline auto isBotPlayer(const CCharEntity* PChar) -> bool\n"
     "    {\n"
     "        return PChar != nullptr && PChar->accid >= 21000000;\n"
     "    }\n"
     "\n"
     "    // the same for a character that may not be loaded in this zone\n"
     "    inline auto isBotPlayerId(uint32 charId) -> bool\n"
     "    {\n"
     "        return charId >= 16000000 && charId < 0x01000000;\n"
     "    }\n"
     "\n"
     "    // Iron parties with anyone; Steel and Silver only with other hardcore characters (Iron, Steel, Silver) and with\n"
     "    // Randomized characters, who may join anyone. Bot players have no mode: they are left out before this is asked\n"
     "    // (isBotPlayer above).\n"
     "    inline auto canGroup(int32 a, int32 b) -> bool\n", 1),
    ("src/map/utils/hardcoreutils.h", "canGroup: Randomized parties with anyone",
     "    inline auto canGroup(int32 a, int32 b) -> bool\n"
     "    {\n"
     "        if (a >= 2 || b >= 2)\n"
     "        {\n"
     "            return a > 0 && b > 0;\n"
     "        }\n",
     "    inline auto canGroup(int32 a, int32 b) -> bool\n"
     "    {\n"
     "        // (2026-12-10, Hurami: \"a bug, Randomized can party with anyone\") 4 = Randomized is not a hardcore mode. The\n"
     "        // Steel and Silver rule below caught it too (4 >= 2) and kept it away from normal characters.\n"
     "        if (a == 4 || b == 4)\n"
     "        {\n"
     "            return true;\n"
     "        }\n"
     "\n"
     "        if (a >= 2 || b >= 2)\n"
     "        {\n"
     "            return a > 0 && b > 0;\n"
     "        }\n", 1),

    # ---------------------------------------------------------------- party.cpp: hardcore
    ("src/map/party.cpp", "AddMember: a bot player joining",
     "    if (const auto* PNew = dynamic_cast<const CCharEntity*>(PEntity); PNew != nullptr && m_PartyType == PARTY_PCS)\n"
     "    {\n"
     "        const int32 newMode = hardcoreutils::mode(PNew);\n",
     "    // (2026-12-10) bot players party with every mode: one that joins is not asked, and one in the party is not counted\n"
     "    if (const auto* PNew = dynamic_cast<const CCharEntity*>(PEntity); PNew != nullptr && m_PartyType == PARTY_PCS && !hardcoreutils::isBotPlayer(PNew))\n"
     "    {\n"
     "        const int32 newMode = hardcoreutils::mode(PNew);\n", 1),
    ("src/map/party.cpp", "AddMember: bot players already in the party (both checks)",
     "POld != nullptr && !hardcoreutils::canGroup(newMode, hardcoreutils::mode(POld)))",
     "POld != nullptr && !hardcoreutils::isBotPlayer(POld) && !hardcoreutils::canGroup(newMode, hardcoreutils::mode(POld)))", 2),
    ("src/map/party.cpp", "AddMember by id: a bot player joining from another area",
     "        {\n"
     "            const int32 newMode = hardcoreutils::modeOf(id);\n",
     "        if (!hardcoreutils::isBotPlayerId(id)) // (2026-12-10) bot players party with every mode\n"
     "        {\n"
     "            const int32 newMode = hardcoreutils::modeOf(id);\n", 1),

    # ---------------------------------------------------------------- party.cpp: Level Sync
    ("src/map/party.cpp", "SetSyncTarget: no level 10 minimum",
     "            // enable level sync\n"
     "            if (syncLevel < 10)\n",
     "            // enable level sync\n"
     "            // (XI: Forever Offline, 2026-12-10, Hurami: no level 10 minimum any more; this was syncLevel < 10)\n"
     "            if (syncLevel < 1)\n", 1),
    ("src/map/party.cpp", "RefreshSync: no level 10 minimum",
     "    if (syncLevel < 10)\n"
     "    {\n"
     "        SetSyncTarget(\"\", MsgStd::LevelSyncRemoveLowLevel);\n",
     "    if (syncLevel < 1) // (XI: Forever Offline, 2026-12-10: no level 10 minimum any more; this was syncLevel < 10)\n"
     "    {\n"
     "        SetSyncTarget(\"\", MsgStd::LevelSyncRemoveLowLevel);\n", 1),

    # ---------------------------------------------------------------- hardcore.cpp
    ("modules/custom/cpp/hardcore.cpp", "partyAllows: a bot player joins anyone",
     "        const int32 mine = hardcoreutils::mode(PChar);\n"
     "        if (PLeader == nullptr)\n"
     "        {\n"
     "            return true;\n"
     "        }\n",
     "        const int32 mine = hardcoreutils::mode(PChar);\n"
     "        // (2026-12-10) a bot player parties with anyone, and anyone with it (hardcoreutils::isBotPlayer)\n"
     "        if (PLeader == nullptr || hardcoreutils::isBotPlayer(PChar))\n"
     "        {\n"
     "            return true;\n"
     "        }\n", 1),
    ("modules/custom/cpp/hardcore.cpp", "partyAllows: a bot player who invites",
     "            if (!hardcoreutils::canGroup(mine, hardcoreutils::mode(PLeader)))\n",
     "            if (!hardcoreutils::isBotPlayer(PLeader) && !hardcoreutils::canGroup(mine, hardcoreutils::mode(PLeader)))\n", 1),
    ("modules/custom/cpp/hardcore.cpp", "partyAllows: bot players in the party",
     "!hardcoreutils::canGroup(mine, hardcoreutils::mode(POther)))",
     "!hardcoreutils::isBotPlayer(POther) && !hardcoreutils::canGroup(mine, hardcoreutils::mode(POther)))", 1),
    ("modules/custom/cpp/hardcore.cpp", "invite (0x06E): a bot player on either side",
     "            const int32 theirs = modeById(inv->UniqueNo);\n"
     "            if (!hardcoreutils::canGroup(mine, theirs))\n",
     "            const int32 theirs = modeById(inv->UniqueNo);\n"
     "            // (2026-12-10) a bot player on either side parties with anyone\n"
     "            const bool withBot = hardcoreutils::isBotPlayerId(inv->UniqueNo) || hardcoreutils::isBotPlayer(PChar);\n"
     "            if (!withBot && !hardcoreutils::canGroup(mine, theirs))\n", 1),
    ("modules/custom/cpp/hardcore.cpp", "invite (0x06E): bot players in the inviter's party",
     "!hardcoreutils::canGroup(theirs, hardcoreutils::mode(POther)))",
     "!hardcoreutils::isBotPlayer(POther) && !hardcoreutils::canGroup(theirs, hardcoreutils::mode(POther)))", 1),

    # ---------------------------------------------------------------- hardcore.lua
    ("modules/custom/late/hardcore.lua", "the Lua guards that refused bot players",
     "    guard('BotJoinParty', 2)\n"
     "    guard('BotInvite', 2)\n",
     "    -- (2026-12-10, Hurami: every mode may party with bot players now, recruits included) the guards are not set any\n"
     "    -- more: the core lets a bot player into a Steel or Silver party (hardcoreutils.h isBotPlayer). They were:\n"
     "    --   guard('BotJoinParty', 2)\n"
     "    --   guard('BotInvite', 2)\n", 1),
    ("modules/custom/late/hardcore.lua", "the header's rule for Steel",
     "--           only parties with hardcore characters, so no bot players.\n",
     "--           only parties with hardcore characters and with bot players (bot players and recruits since 2026-12-10).\n", 1),

    # ---------------------------------------------------------------- bots.cpp
    ("modules/custom/cpp/bots.cpp", "BotJobExp",
     "                               GP_CLI_COMMAND_TROPHY_ABSENCE pkt{};\n"
     "                               pkt.TrophyItemIndex = slot;\n"
     "                               return inject(b, pkt);\n"
     "                           });\n",
     "                               GP_CLI_COMMAND_TROPHY_ABSENCE pkt{};\n"
     "                               pkt.TrophyItemIndex = slot;\n"
     "                               return inject(b, pkt);\n"
     "                           });\n"
     "\n"
     "        // (2026-12-10, recruits) the exp a bot character has on a job, or -1. squad_recruits.lua writes an enlisted squad\n"
     "        // mate's exp back to its squad row with it (Lua has no other way to read a character's exp).\n"
     "        ::lua.set_function(\"BotJobExp\", [](uint32 charId, uint8 job) -> int32\n"
     "                           {\n"
     "                               Bot*         b     = botOf(charId);\n"
     "                               CCharEntity* PChar = charOf(b);\n"
     "                               if (!PChar || !b->online || job >= MAX_JOBTYPE)\n"
     "                               {\n"
     "                                   return -1;\n"
     "                               }\n"
     "\n"
     "                               return static_cast<int32>(PChar->jobs.exp[job]);\n"
     "                           });\n", 1),
    # ---------------------------------------------------------------- bots.cpp: merits for recruits
    ("modules/custom/cpp/bots.cpp", "the merit header",
     "#include \"map/linkshell.h\"\n",
     "#include \"map/linkshell.h\"\n"
     "#include \"map/merit.h\" // (2026-12-10, recruits) CMeritPoints::GetLimitPoints\n", 1),
    ("modules/custom/cpp/bots.cpp", "BotMeritMode / BotLimitPoints",
     "                               return static_cast<int32>(PChar->jobs.exp[job]);\n"
     "                           });\n",
     "                               return static_cast<int32>(PChar->jobs.exp[job]);\n"
     "                           });\n"
     "\n"
     "        // (2026-12-10, recruits earn their own merits) Does this character earn limit points in place of exp at 75 (the\n"
     "        // game's own switch, packet 0x0BE ChangeMode)? BotMeritMode(charId) answers for any character in the world, a\n"
     "        // real player too; BotMeritMode(botId, true | false) also sets it for a bot character, as the packet does.\n"
     "        // squad_recruit_merits.lua keeps a recruit on its owner's choice with it. -> the mode afterwards\n"
     "        ::lua.set_function(\"BotMeritMode\", [](uint32 charId, sol::object const& on) -> bool\n"
     "                           {\n"
     "                               Bot*         b     = botOf(charId);\n"
     "                               CCharEntity* PChar = b ? charOf(b) : zoneutils::GetChar(charId);\n"
     "                               if (!PChar || (b && !b->online))\n"
     "                               {\n"
     "                                   return false;\n"
     "                               }\n"
     "\n"
     "                               if (b && on.is<bool>() && PChar->MeritMode != on.as<bool>())\n"
     "                               {\n"
     "                                   const bool want = on.as<bool>();\n"
     "                                   if (db::preparedStmt(\"UPDATE char_exp SET mode = ? WHERE charid = ? LIMIT 1\", want ? 1 : 0, PChar->id))\n"
     "                                   {\n"
     "                                       PChar->MeritMode = want;\n"
     "                                   }\n"
     "                               }\n"
     "\n"
     "                               return PChar->MeritMode;\n"
     "                           });\n"
     "\n"
     "        // the limit points a bot character has toward its next merit point (0-9999), or -1\n"
     "        ::lua.set_function(\"BotLimitPoints\", [](uint32 charId) -> int32\n"
     "                           {\n"
     "                               Bot*         b     = botOf(charId);\n"
     "                               CCharEntity* PChar = charOf(b);\n"
     "                               if (!PChar || !b->online || PChar->PMeritPoints == nullptr)\n"
     "                               {\n"
     "                                   return -1;\n"
     "                               }\n"
     "\n"
     "                               return static_cast<int32>(PChar->PMeritPoints->GetLimitPoints());\n"
     "                           });\n", 1),
]


def read(path):
    with open(path, "rb") as f:
        return f.read().decode("utf-8")


def batch_on(rel, text):
    """The text with every edit of this batch for that file, or None when one of them does not fit."""
    for erel, _what, old, new, count in EDITS:
        if erel != rel:
            continue
        if text.count(new) == count:
            continue
        if text.count(new) != 0 or text.count(old) != count:
            return None
        text = text.replace(old, new)
    return text


def plan(server):
    """-> (files: {rel: (text before, text after)}, problems, state per edit)"""
    texts, after, problems, states = {}, {}, [], []
    for rel, what, old, new, count in EDITS:
        path = os.path.join(server, *rel.split("/"))
        if rel not in texts:
            if not os.path.isfile(path):
                problems.append(f"missing file: {rel}")
                texts[rel] = after[rel] = None
            else:
                texts[rel] = read(path)
                after[rel] = texts[rel]
        text = after[rel]
        if text is None:
            states.append((rel, what, "missing"))
            continue
        # (the new text can contain the old one, so "done already" is asked first: never applied twice)
        found, done = text.count(old), text.count(new)
        if done == count:
            states.append((rel, what, "done already"))
        elif done == 0 and found == count:
            after[rel] = text.replace(old, new)
            states.append((rel, what, "to do"))
        else:
            states.append((rel, what, f"NOT AS EXPECTED (old text {found}x, new text {done}x, expected {count}x)"))
            problems.append(f"{rel}: {what}: the old text is there {found} time(s) and the new text {done} time(s), expected {count}")
    return texts, after, problems, states


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--server", default=r"C:\ffxi-local\server")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--undo", action="store_true")
    args = ap.parse_args()
    server = args.server
    files = sorted({rel for rel, *_ in EDITS})

    if args.undo:
        missing = [rel for rel in files if not os.path.isfile(os.path.join(server, *rel.split("/")) + BACKUP)]
        if missing:
            print("No backup for:", ", ".join(missing), "- nothing was changed.")
            return 1
        # (a backup is the file as it was BEFORE the batch: putting it back over a file somebody changed since, a team
        # update for one, would take that change out too)
        changed = []
        for rel in files:
            path = os.path.join(server, *rel.split("/"))
            now = batch_on(rel, read(path)) if os.path.isfile(path) else None
            if now is None or now != batch_on(rel, read(path + BACKUP)):
                changed.append(rel)
        if changed:
            print("Changed by something else since the batch went in:", ", ".join(changed))
            print("Nothing was put back. Take the batch's lines out of those files by hand (they are dated 2026-12-10).")
            return 1
        for rel in files:
            path = os.path.join(server, *rel.split("/"))
            shutil.copy2(path + BACKUP, path)
            print("put back:", rel)
        print("Done. The backups are kept. Rebuild the map server if it was rebuilt with the batch.")
        return 0

    texts, after, problems, states = plan(server)
    for rel, what, state in states:
        print(f"  {state:12}  {rel}: {what}")
    if problems:
        print("\nNOT applicable as it is: nothing was changed.")
        for p in problems:
            print("  -", p)
        return 1
    todo = [rel for rel in files if texts[rel] != after[rel]]
    if not todo:
        print("\nEverything is applied already.")
        return 0
    if args.check:
        print(f"\nOK: every change applies cleanly ({len(todo)} file(s) would change). Nothing was changed.")
        return 0
    for rel in todo:
        path = os.path.join(server, *rel.split("/"))
        # (a backup from an earlier run is fine when the file is that backup again, as after --undo, or that backup
        # with a part of this batch in it, as after an earlier version of this script: the result is the same)
        if os.path.exists(path + BACKUP) and batch_on(rel, read(path + BACKUP)) != after[rel]:
            print(f"\nA backup is there already ({rel}{BACKUP}) and the file is not that backup plus this batch: nothing was changed. Look first.")
            return 1
    for rel in todo:
        path = os.path.join(server, *rel.split("/"))
        if not os.path.exists(path + BACKUP):
            shutil.copy2(path, path + BACKUP)
        with open(path, "wb") as f:
            f.write(after[rel].encode("utf-8"))
        print("changed:", rel)
    print("\nDone. Now rebuild the map server (the changes do nothing until then).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
