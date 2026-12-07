"""Compare one copied item with a craft goal: which wanted mods are there, what is open, what next."""
from __future__ import annotations

import random

from ..knowledge.gamedata import GameData
from .actions import InvalidAction, apply
from .item import ItemState, ItemView
from .planner import BenchCraft, Want, describe_step, worst_accepted_mods
from .recipe import Recipe
from .simulate import ModRequirement, Target, exact_next_mod_probability


def check_item(gd: GameData, item: ItemState, wants: list[Want], recipe: Recipe | None = None) -> dict:
    """verdict: 'done' (stop!), 'bench' (only bench crafts left) or 'go on'."""
    view = ItemView(gd, item)
    texts = worst_accepted_mods(gd, item, wants)
    rows = []
    for w in wants:
        hit = Target([ModRequirement(w.mod_type, w.max_tier)]).met_by(gd, item)
        there = any(m.type == w.mod_type for _, m in view.mods())
        rows.append({"mod_type": w.mod_type, "text": texts[w.mod_type].text if w.mod_type in texts else w.mod_type,
                     "state": "hit" if hit else "low tier" if there else "bench" if w.bench else "missing"})
    missing = [w for w, r in zip(wants, rows) if r["state"] in ("missing", "low tier")]
    bench = [w for w, r in zip(wants, rows) if r["state"] == "bench"]
    out = {"base": view.base.name, "rarity": item.rarity, "mods": rows, "corrupted": item.corrupted,
           "open_prefixes": view.open_slots("prefix"), "open_suffixes": view.open_slots("suffix")}
    if not missing and not bench:
        return {**out, "verdict": "done", "next": "All wanted mods are there. Stop: do not use more currency."}
    if not missing:
        return {**out, "verdict": "bench", "next": _bench_advice(gd, item, bench[0])}
    if item.corrupted:
        return {**out, "verdict": "go on", "next": "The item is corrupted: it cannot be crafted further."}
    if recipe:
        advice = _recipe_advice(gd, item, recipe)
    else:
        advice = "Not finished: carry on with your route."
        chance = exact_next_mod_probability(gd, item, Target([ModRequirement(w.mod_type, w.max_tier) for w in missing]))
        currency = {"rare": "Exalted Orb", "magic": "Orb of Augmentation"}.get(item.rarity)
        if currency and chance:
            advice += f" One {currency} would hit a missing mod with {chance:.1%}."
    return {**out, "verdict": "go on", "next": advice}


def _bench_advice(gd: GameData, item: ItemState, want: Want) -> str:
    view = ItemView(gd, item)
    try:
        craft = BenchCraft(gd, view.base.item_class, want)
        apply(gd, item, "bench_craft", random.Random(0), mod_id=craft.mod_id)
    except InvalidAction as e:
        return f"Only the bench craft {want.mod_type} is left, but: {e}."
    return f"Rolling is finished. Bench craft: {craft.text.replace(chr(10), ' / ')}"


def _recipe_advice(gd: GameData, item: ItemState, recipe: Recipe) -> str:
    """First step whose stop condition or check is not met. One-off steps before it leave no
    trace on the item, so they are named as 'if not done yet' when they are still possible."""
    maybe = []
    for n, s in enumerate(recipe.steps, 1):
        goal = s.until or s.check
        if goal is None:
            maybe.append((n, s))
            continue
        if goal.met(gd, item):
            maybe = []
            continue
        text = f"Step {n}: {describe_step(gd, s)}"
        return "".join(f"If not done yet, step {k}: {describe_step(gd, p)}. " for k, p in maybe if _possible(gd, item, p)) + text
    if maybe:
        return "Next: " + ", then ".join(f"step {k}: {describe_step(gd, p)}" for k, p in maybe)
    return "Every step is finished, but a wanted mod is missing: start over or choose another base."


def _possible(gd: GameData, item: ItemState, step) -> bool:
    try:
        apply(gd, item, step.action, random.Random(0), **step.params)
        return True
    except InvalidAction:
        return False
