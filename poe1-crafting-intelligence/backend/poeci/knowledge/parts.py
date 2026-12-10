"""Which items, currencies and other crafting parts a guide uses, as [kind, name] pairs and kind labels for the Recipes tab."""
from __future__ import annotations

import re

from ..engine.actions import ACTIONS

_KINDS = [  # first match wins
    (r"Essence", "essence"), (r"Fossil|Resonator", "fossil"), (r"Lifeforce|Harvest", "harvest"), (r"Catalyst", "catalyst"),
    (r"Eldritch|Exceptional|Orb of Conflict", "eldritch"), (r"Fracturing", "fracture"), (r"Veiled|Unveil", "veiling"),
    (r"Recombinator", "recombinator"), (r"Lynx|Matron|Craicic|Farric|Fenumal|Saqawine|M.rrigan|Beast", "beast"),
    (r"Orb|Shard|Scroll|Exalted|Vaal|Splinter|Mirror|Chisel|Bauble|Whetstone|Scrap", "currency"),
]
_WORDS = [  # words in a guide's text -> kind label
    (r"essence", "essence"), (r"fossil|resonator", "fossil"), (r"harvest|lifeforce|reforge", "harvest"), (r"eldritch|ichor|ember", "eldritch"),
    (r"fractur", "fracture"), (r"veil", "veiling"), (r"recombinat", "recombinator"), (r"beast|aisling", "beast"),
    (r"cannot be changed|metamod|multimod|can have up to", "metamods"), (r"influenc|shaper|elder|awakener", "influenced"),
]


def kind_of(name: str) -> str:
    return next((k for pat, k in _KINDS if re.search(pat, name)), "other")


def labels(kinds, *texts: str) -> list[str]:
    """Kind labels in a fixed order: from the parts and from words in the text."""
    text = " ".join(texts).lower()
    found = set(kinds) | {k for pat, k in _WORDS if re.search(pat, text)}
    order = ["fracture", "essence", "fossil", "harvest", "eldritch", "beast", "veiling", "recombinator", "bench", "metamods", "influenced", "catalyst"]
    return [k for k in order if k in found]


def recipe_parts(r: dict) -> list[list[str]]:
    """[kind, name] for the base and every step of a simulatable guide recipe, without repeats."""
    out = [["base", r["base"]]]
    for s in r["steps"]:
        a, p = s["action"], s["params"]
        if a == "essence":
            out.append(["essence", p["essence_name"]])
        elif a == "fossil":
            out += [["fossil", f] for f in p["fossil_names"]]
        elif a == "harvest_reforge":
            out.append(["harvest", f"Harvest reforge: {p['tag']}"])
        elif a in ("bench_craft", "remove_crafted"):
            out.append(["bench", "Crafting bench"])
        elif ACTIONS[a].currency:
            out.append([kind_of(ACTIONS[a].currency) if a.startswith("beast") else "currency", ACTIONS[a].currency])
    return [list(x) for x in dict.fromkeys(map(tuple, out))]
