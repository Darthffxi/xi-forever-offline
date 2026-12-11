"""
talekeeper.py - what the squad talks about, and who is really there (XI: Forever Offline, 2026-12-11).

Ideas from Squad Chatter by Eric Tapia / 35 Mill Interactive (MIT License,
https://github.com/35MillInteractive/squad-chatter), reworked for squad_chat.py, the server-side sidecar:

  * Topic order. An idle line is about, highest first: the player's own story notes (story/notes.md), the mission
    they are on, the zone, the mate's own interests (goal, quirk, hooks). Sources that are empty drop out.
  * Never past the player's mission. The server sends the current and completed missions (STORY line); only those
    names are given to the model, and a reply that names any other mission of those logs is refused.
  * Presence. Only mates in the party speak; the others may be missed, but a reply that talks TO one of them, or
    places them here, is refused.

The 75-era mission names (data/story_names.json) come from Squad Chatter too. No game I/O here: squad_chat.py
hands everything in.
"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
NAMES_FILE = BASE / "data" / "story_names.json"
NOTES_FILE = BASE / "story" / "notes.md"
NOTES_LIMIT = 700

# topic weights (Squad Chatter's split): the player's story 35% when written, the rest zone 50 / mission 30 /
# interest 20, sources that are empty dropped
NOTES_SHARE = 0.35
REST_WEIGHTS = {"zone": 50, "mission": 30, "interest": 20}

# the server's "no mission" id (65535) and anything not in the names file are not shown
NO_MISSION = 65535

_names: dict | None = None


def names() -> dict:
    global _names
    if _names is None:
        try:
            _names = json.loads(NAMES_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _names = {"missions": {}, "quests": {}}
    return _names


def parse_story(field: str) -> dict:
    """The STORY line: 'sandoria:12:0,1,2|zilart:65535:' -> {'sandoria': {'current': 12, 'done': [0, 1, 2]}, ...}."""
    story = {}
    for part in (field or "").split("|"):
        bits = part.split(":")
        if len(bits) < 2 or not bits[0].strip():
            continue
        try:
            current = int(bits[1])
        except ValueError:
            current = NO_MISSION
        done = []
        for item in (bits[2] if len(bits) > 2 else "").split(","):
            item = item.strip()
            if item.isdigit():
                done.append(int(item))
        story[bits[0].strip().lower()] = {"current": current, "done": sorted(set(done))}
    return story


def mission_name(area: str, mission: int) -> str:
    return (names().get("missions", {}).get(area) or {}).get(str(mission), "")


def allowed_missions(story: dict) -> set[str]:
    """Every mission name the player has reached: current and completed."""
    out = set()
    for area, state in (story or {}).items():
        for mission in [state.get("current", NO_MISSION)] + list(state.get("done") or []):
            name = mission_name(area, mission)
            if name:
                out.add(name)
    return out


AREA_WORDS = {"sandoria": "San d'Oria", "bastok": "Bastok", "windurst": "Windurst", "zilart": "Rise of the Zilart",
              "cop": "Chains of Promathia", "toau": "Treasures of Aht Urhgan"}


def story_block(story: dict) -> str:
    """The player's missions for the prompt, current first, then the last few completed. '' when nothing is known."""
    lines = []
    for area, state in (story or {}).items():
        label = AREA_WORDS.get(area, area)
        current = mission_name(area, state.get("current", NO_MISSION))
        done = [mission_name(area, m) for m in state.get("done") or []]
        done = [d for d in done if d]
        if current:
            lines.append(f"{label}: now on \"{current}\"" + (f" (done before it: {', '.join(done[-3:])})" if done else ""))
        elif done:
            lines.append(f"{label}: finished \"{done[-1]}\"")
    if not lines:
        return ""
    return ("The leader's missions (only these exist for you; never mention a mission that is not listed, and "
            "never say what comes next):\n" + "\n".join(f"- {line}" for line in lines))


def spoiled(reply: str, story: dict) -> str:
    """A mission of the leader's logs that the reply names but the leader has not reached, or ''."""
    allowed = allowed_missions(story)
    lowered = (reply or "").lower()
    for area in (story or {}):
        for name in (names().get("missions", {}).get(area) or {}).values():
            if len(name) >= 8 and name not in allowed and name.lower() in lowered:
                return name
    return ""


def player_notes() -> str:
    """story/notes.md: what the player writes about their own story. Lines starting with # are comments."""
    try:
        text = NOTES_FILE.read_text(encoding="utf-8")
    except OSError:
        return ""
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    return " ".join(lines)[:NOTES_LIMIT]


def interests(profile: dict) -> list[str]:
    out = [str(profile.get(key) or "").strip() for key in ("goal", "quirk")]
    out += [str(hook).strip() for hook in (profile.get("hooks") or [])]
    return [item for item in out if item]


def pick_topic(story: dict, zone: str, profile: dict, rng=random) -> tuple[str, str]:
    """(kind, what to talk about) for an idle line. kind: notes, mission, zone or interest."""
    notes = player_notes()
    if notes and rng.random() < NOTES_SHARE:
        return "notes", notes
    sources = {}
    current = [(area, mission_name(area, state.get("current", NO_MISSION))) for area, state in (story or {}).items()]
    current = [(area, name) for area, name in current if name]
    if current:
        area, name = rng.choice(current)
        sources["mission"] = f"the mission the leader is on, \"{name}\" ({AREA_WORDS.get(area, area)})"
    if zone:
        sources["zone"] = zone
    mine = interests(profile)
    if mine:
        sources["interest"] = rng.choice(mine)
    if not sources:
        return "zone", zone or "Vana'diel"
    kinds = list(sources)
    kind = rng.choices(kinds, weights=[REST_WEIGHTS[k] for k in kinds], k=1)[0]
    return kind, sources[kind]


def topic_event(kind: str, topic: str, zone: str) -> str:
    if kind == "notes":
        return (f"The party is in {zone}. Nothing is happening right now. Say one short line in character that touches "
                f"the leader's own story, as they tell it: {topic}")
    if kind == "mission":
        return (f"The party is in {zone}. Nothing is happening right now. Say one short line in character about "
                f"{topic}. Only what has happened so far; never guess what comes next.")
    if kind == "interest":
        return (f"The party is in {zone}. Nothing is happening right now. Say one short line in character that comes "
                f"from something you care about: {topic}")
    return f"The party is in {zone}. Nothing is happening right now. Say one short line in character."


def absent_block(present: list[str], everyone: list[str]) -> str:
    away = [name for name in everyone if name not in present]
    if not away:
        return ""
    return ("Squad mates NOT with the party right now: " + ", ".join(away) + ". You may miss them or mention them, "
            "but never talk to them and never act as if they were here.")


def addresses_absent(reply: str, present: list[str], everyone: list[str]) -> str:
    """The name of an away mate the reply talks to, or places here; ''."""
    text = reply or ""
    for name in everyone:
        if name in present:
            continue
        n = re.escape(name)
        patterns = (
            rf"^\s*(hey|oi|hi|yo|ok|okay|so|well)?[\s,]*{n}\s*[,!?:]",     # "Kade, ..." / "Hey Kade!"
            rf"[.!?]\s+{n}\s*,",                                           # "... Nice. Kade, ..."
            rf"\b(hey|oi|right|thanks|thank you),?\s+{n}\b",                # "thanks Kade"
            rf"\b{n}\s+(is|'s)\s+(here|right here|with us|next to me)\b",   # "Kade is here"
            rf"\b(you|ya|u)\s+(ready|okay|ok|there|coming),?\s+{n}\b",      # "you ready, Kade"
        )
        if any(re.search(p, text, re.IGNORECASE) for p in patterns):
            return name
    return ""


# ---------- group replies (2026-12-11, Squad Chatter's GROUP_RE and plan_chain) ----------
# A line to the whole group lines up several present mates (or bot players) to answer, one after another; the later
# ones hear what the earlier ones said. A plain greeting on its own counts as said to everyone.
GROUP_RE = re.compile(
    r"\b(y'?all|ya'?ll|you all|all of you|you guys|u guys|you lot|guys|everyone|everybody|every1|team|party|squad|"
    r"folks|gang|friends|peeps|both of you|you two|you three|you four|you five)\b"
    r"|^\W*(hey|hi|hello|yo|thanks|thank you|ty|gn|night|morning|evening|gj|gz|grats)\W+all\b|@all\b", re.IGNORECASE)
GREETING_RE = re.compile(r"^\W*(hey+|hi+|hello+|heya|hiya|yo+|sup|howdy|o/|morning|good morning|evening|good evening|"
                         r"gm|ge|greetings)\W*$", re.IGNORECASE)
SILENT_BELOW = 0.25   # talkativeness (0.2-3.0, the sheets' scale) under which a mate stays out of a chain


def is_group_line(text: str) -> bool:
    return bool(GROUP_RE.search(text or "") or GREETING_RE.match(text or ""))


def plan_chain(present: list[str], text: str, talkativeness, limit: int = 3, rng=random) -> list[str]:
    """Who answers a group line, in order: anyone named first, then the others drawn by talkativeness (silent ones
    left out). talkativeness: a function name -> number. At most `limit`, never more than are present."""
    lowered = (text or "").lower()
    named = [n for n in present if re.search(rf"\b{re.escape(n.lower())}\b", lowered)]
    rest = [n for n in present if n not in named and float(talkativeness(n) or 0) >= SILENT_BELOW]
    order = list(named)
    while rest and len(order) < limit:
        weights = [max(0.01, float(talkativeness(n) or 0)) for n in rest]
        pick = rng.choices(rest, weights=weights, k=1)[0]
        order.append(pick)
        rest.remove(pick)
    return order[:max(limit, len(named))]


def chain_gap(rng=random) -> float:
    """Seconds between two answers of a chain (Squad Chatter: 1.5 to 4)."""
    return rng.uniform(1.5, 4.0)


def heard_block(heard: list[tuple[str, str]]) -> str:
    """What the mates before this one just answered, for the prompt."""
    if not heard:
        return ""
    return ("Just before you, in party chat:\n" + "\n".join(f"{who}: {line}" for who, line in heard)
            + "\nYou may react to them as well, but answer the leader first and do not repeat what they said.")


# ---------- fading memory (2026-12-11, Squad Chatter's weights) ----------
# Every remembered line has a weight: the leader speaking 1.0, a mate answering the leader 0.8, another adventurer
# (a bot player) 0.6, a line about something that happened 0.4, mates bantering among themselves 0.2. Banter fades with
# a 10-minute half-life, the rest slowly (2 hours), so a long chat between mates never pushes out what the leader said.
W_LEADER, W_REPLY, W_OTHER, W_EVENT, W_BANTER = 1.0, 0.8, 0.6, 0.4, 0.2
BANTER_HALF_LIFE = 600.0
SLOW_HALF_LIFE = 7200.0
FORGET_BELOW = 0.03


def line_weight(who: str, answering: str, leader: str, mates) -> float:
    """The weight of a line `who` said, answering `answering` ('' for nobody: an idle line or an event)."""
    if who == leader:
        return W_LEADER
    if who not in mates:
        return W_OTHER
    if answering == leader:
        return W_REPLY
    if answering in mates:
        return W_BANTER
    if answering in ("", "narrator"):
        return W_EVENT
    return W_OTHER


def strength(item: dict, now: float) -> float:
    """How much a remembered line still counts. Lines saved before weights existed count as 0.5, not fading."""
    weight = float(item.get("w", 0.5) or 0)
    at = item.get("at")
    if not at:
        return weight
    age = max(0.0, now - float(at))
    half = BANTER_HALF_LIFE if weight <= W_BANTER else SLOW_HALF_LIFE
    return weight * 0.5 ** (age / half)


def select_recent(items: list, now: float, keep: int) -> list:
    """The `keep` strongest lines, in the order they were said; faded ones dropped."""
    scored = [(strength(item, now), i) for i, item in enumerate(items or [])]
    scored = [pair for pair in scored if pair[0] >= FORGET_BELOW]
    best = sorted(scored, key=lambda pair: (-pair[0], -pair[1]))[:max(0, keep)]
    return [items[i] for _, i in sorted(best, key=lambda pair: pair[1])]


# ---------- emote reactions (2026-12-11, Squad Chatter's /wave, /bow... at a mate) ----------
def emote_event(leader: str, verb: str) -> str:
    """The event for a mate the leader just did an emote at (verb from the server: 'waves', 'bows', 'pokes'...)."""
    return (f"{leader} just {verb} at you. React to that in one short, natural party-chat line, the way a friend would "
            "(no asterisks, no describing actions, do not repeat the emote).")


# ---------- written lines, no AI (2026-12-11, Squad Chatter's script mode) ----------
SCRIPT_EMOTE = {
    "waves": ["o/", "hey hey o/", "\\o", "heya!"], "waves goodbye": ["see ya o/", "later!", "bye bye~"],
    "bows": ["heh, likewise", "oh, so formal today", "right back at you"], "salutes": ["sir yes sir", "o7", "at ease, at ease"],
    "cheers": ["woo!", "yeah!!", "hehe go team"], "claps": ["thank you, thank you", "heh ty", "^^"],
    "pokes": ["hey!", "what?", "quit it lol"], "slaps": ["ow!", "what was THAT for", "rude"],
    "laughs": ["lol what", "haha", "glad you're amused"], "smiles": ["^^", ":)", "hehe"],
    "dances": ["lol go go", "nice moves", "haha"], "comforts": ["thanks... I needed that", "heh, I'm okay"],
}
SCRIPT_EMOTE_ANY = ["haha", "lol", "^^", "hm?", "heh"]


def script_emote(verb: str, rng=random) -> str:
    return rng.choice(SCRIPT_EMOTE.get((verb or "").strip().lower(), SCRIPT_EMOTE_ANY))
