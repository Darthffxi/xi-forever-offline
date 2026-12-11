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
