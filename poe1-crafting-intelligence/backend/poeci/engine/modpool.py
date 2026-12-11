"""Which modifiers can roll next, and with what exact probability."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..knowledge.gamedata import GameData, Mod
from .item import ItemState, ItemView, generation_multiplier, spawn_weight

WeightFn = Callable[[Mod, float], float]  # (mod, current weight) -> new weight


@dataclass(frozen=True)
class PoolEntry:
    mod: Mod
    weight: float
    probability: float


def eligible_pool(
    gd: GameData,
    item: ItemState,
    *,
    gen_types: tuple[str, ...] = ("prefix", "suffix"),
    weight_fn: WeightFn | None = None,
    apply_metamods: bool = True,
) -> list[PoolEntry]:
    """All mods that can be *added* to `item` by one random roll, with exact
    probabilities (weights normalised over the pool).

    Rules applied (in order):
      * same domain as the base (rings roll "item" mods, flasks "flask" mods...)
      * prefix/suffix only, and only where that affix type still has an open slot
      * not essence-only
      * required item level <= item level
      * no mod sharing a modifier group with a mod already on the item
      * spawn weight from the first matching tag (base tags + influence tags +
        tags added by existing mods) times the generation-weight multiplier
      * the base's own implicit ("Cannot roll Caster Modifiers", "... of Non-Cold Damage Types")
      * metamods: "Cannot roll Attack/Caster Modifiers" remove those mods
      * optional weight_fn (fossils etc.)
    """
    view = ItemView(gd, item)
    tags = frozenset(view.tags())
    taken = view.groups()
    open_types = tuple(g for g in gen_types if view.open_slots(g) > 0)
    no_attack = apply_metamods and view.cannot_roll_attack
    no_caster = apply_metamods and view.cannot_roll_caster
    # The pool depends only on these inputs; simulations hit the same ones constantly.
    blocked = view.base.blocked_tags
    # a weight function can be cached when it names what it depends on (fossils, Harvest), see actions.py
    wkey = getattr(weight_fn, "cache_key", None)
    key = (view.base.domain, tags, blocked, item.item_level, frozenset(taken), open_types, no_attack, no_caster, wkey)
    cache = gd.__dict__.setdefault("_pool_cache", {}) if weight_fn is None or wkey is not None else None
    if cache is not None and key in cache:
        return cache[key]
    entries: list[tuple[Mod, float]] = []
    for m, w in _candidates(gd, view.base.domain, tags, item.item_level):
        if m.generation_type not in open_types:
            continue
        if not taken.isdisjoint(m.groups):
            continue
        if blocked and not blocked.isdisjoint(m.implicit_tags):
            continue
        if no_attack and "attack" in m.implicit_tags:
            continue
        if no_caster and "caster" in m.implicit_tags:
            continue
        if weight_fn is not None:
            w = weight_fn(m, w)
        if w > 0:
            entries.append((m, w))
    total = sum(w for _, w in entries)
    pool = [PoolEntry(m, w, w / total) for m, w in entries] if total else []
    if cache is not None:
        if len(cache) > 200_000:  # bound memory on very long runs
            cache.clear()
        cache[key] = pool
    return pool


def _candidates(gd: GameData, domain: str, tags: frozenset[str], ilvl: int) -> list[tuple[Mod, float]]:
    """Mods that could roll on an item with these tags and item level, ignoring
    slots and groups. Cached per game-data instance: this is the hot path of
    every simulation."""
    cache = gd.__dict__.setdefault("_candidate_cache", {})
    key = (domain, tags, ilvl)
    hit = cache.get(key)
    if hit is None:
        hit = []
        for m in gd.affix_mods_by_domain.get(domain, []):
            if m.is_essence_only or m.required_level > ilvl:
                continue
            w = spawn_weight(m, tags)
            if w <= 0:
                continue
            w *= generation_multiplier(m, tags)
            if w > 0:
                hit.append((m, w))
        cache[key] = hit
    return hit


def probability_of(pool: list[PoolEntry], predicate: Callable[[Mod], bool]) -> float:
    return sum(e.probability for e in pool if predicate(e.mod))
