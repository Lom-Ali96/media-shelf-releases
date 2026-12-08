"""Act 1-10 levelling route from HeartofPhos/exile-leveling (MIT, see act_route_data/LICENSE).

The .txt files are unchanged copies, so a new league means copying them again. A line looks like
`Find and kill {kill|Hillock}` or `➞ {enter|1_1_town} #Lioneye's Watch`; `#sub` lines are hints and
`#ifdef LEAGUE_START ... #endif` blocks apply only to some characters."""
from __future__ import annotations

import re
from functools import cache
from pathlib import Path

DATA = Path(__file__).parent / "act_route_data"
NAMES = {"Labyrinth_Airlock": "Aspirants' Plaza", "a9q3": "The Storm Blade", "a9q5": "Queen of the Sands"}  # lines without a name
DIRECTIONS = {0: "up ↑", 45: "up right ↗", 90: "right →", 135: "down right ↘", 180: "down ↓", 225: "down left ↙", 270: "left ←", 315: "up left ↖"}
FIXED = {"waypoint": "the waypoint", "waypoint_get": "the waypoint", "trial": "the Trial of Ascendancy", "crafting": "the crafting recipe",
         "logout": "Go back to town (log out or use a portal)", "portal|set": "a portal", "portal|use": "the portal you left open",
         "ascend|normal": "Run the Labyrinth and ascend", "ascend|cruel": "Run the Cruel Labyrinth and ascend",
         "ascend|merciless": "Run the Merciless Labyrinth and ascend"}


def _text(line: str) -> str:
    body, _, name = line.partition(" #")

    def show(m: re.Match) -> str:
        kind, _, arg = m[1].partition("|")
        if m[1] in FIXED or kind == "crafting":
            return FIXED.get(m[1], FIXED["crafting"])
        if kind == "dir":
            return DIRECTIONS[int(arg)]
        if kind in ("enter", "waypoint", "area", "quest"):
            place = name or NAMES[arg.partition("|")[0]]
            return f"Waypoint to {place}" if kind == "waypoint" else f"\"{place}\"" if kind == "quest" else place
        return arg

    out = re.sub(r"\{([^}]*)\}", show, body)
    return out[:1].upper() + out[1:]


@cache
def route() -> list[dict]:
    """[{title, steps: [{text, hints, when}]}]; `when` lists conditions such as 'LEAGUE_START' or '!BANDIT_KILL'."""
    acts = []
    for n in range(1, 11):
        steps, when = [], []
        for raw in (DATA / f"act-{n}.txt").read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line.startswith("#ifdef "):
                when.append(line.split()[1])
            elif line.startswith("#ifndef "):
                when.append("!" + line.split()[1])
            elif line == "#endif":
                when.pop()
            elif line.startswith("#sub "):
                steps[-1]["hints"].append(_text(line[5:]))
            elif line and not line.startswith("#section"):
                steps.append({"text": _text(line), "hints": [], "when": list(when)})
        acts.append({"title": f"Act {n}", "steps": steps})
    return acts
