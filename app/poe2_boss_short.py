"""A boss attack at a glance: one sign for what the boss does, one for the answer, and the answer in 2 to 4 words.

The words only shorten the checked "answer" of the boss guide (app/shared-data/bosses.json); they never add advice.
Bosses and attacks keep the IDs of that file. An attack whose text carries no clear answer has empty words and no
answer sign. The "of" of an entry is the stamp of the text it was checked against (source_stamp).
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).with_name("poe2_boss_short.json")

# What the boss does. The names are the keys of the drawn signs.
ATTACK_ICONS = (
    "charge",      # runs or dashes at the player
    "strike",      # swings or thrusts the weapon
    "slam",        # one heavy hit on the ground
    "leap",        # jumps or dives
    "wave",        # a line or front that runs across the ground
    "projectile",  # shots, throws, fans
    "beam",        # beam, laser, breath
    "ground",      # marks, circles or patches on the ground
    "explosion",   # charges up and blows up
    "summon",      # adds, totems, corpses
    "grab",        # cages, walls or pulls
    "phase",       # changes the fight: teleport, healing, shrinking arena
)

# What the player does.
ANSWER_ICONS = (
    "sideways",      # out of the line, to the side
    "flank",         # to the boss's side
    "behind",        # behind the boss or behind cover
    "back",          # keep a distance
    "away",          # leave the marked area
    "inside",        # into the safe area
    "gap",           # through or into the gap
    "dodge_roll",    # roll at the right moment
    "wait",          # let it pass first
    "stand_still",   # do not move
    "keep_moving",   # do not stop
    "clear_ground",  # onto free ground
    "kill_adds",     # clear the enemies
    "break_object",  # hit a wall, pillar, totem or use a ballista
)


@lru_cache(maxsize=1)
def _entries():
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8")).get("bosses", {})
    except (OSError, ValueError):
        return {}


def short(boss_id, attack_id):
    """{"attackIcon", "answerIcon", "de", "hybrid", "en"} of an attack, or None when it is not known.

    answerIcon and the three texts are "" when the guide's text gives no clear answer."""
    entry = _entries().get(boss_id, {}).get(attack_id)
    if entry is None:
        return None
    return {key: entry.get(key, "") for key in ("attackIcon", "answerIcon", "de", "hybrid", "en")}


def source_stamp(attack):
    """A stamp of the guide's text, so the test notices when an attack changed and its short answer did not."""
    return hashlib.blake2s(f"{attack['tell']}\n{attack['answer']}".encode(), digest_size=6).hexdigest()
