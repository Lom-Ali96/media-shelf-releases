"""Click-to-craft: one item that the user changes step by step in the Craft tab.

The browser keeps the item and its history; every call here is stateless: item in, new item out.
Nothing touches the game."""
from __future__ import annotations

import random
import re
import time
from collections import Counter

from ..knowledge.gamedata import GameData, Mod
from .actions import ACTIONS, ELDRITCH_TIERS, INFLUENCES, InvalidAction, apply, dominant_side, eldritch_tier
from .item import RARITIES, ItemState, ItemView, ModInstance, tier_index
from .modpool import eligible_pool
from .recipe import HARVEST, cost_of
from .simulate import ModRequirement, Target

MAX_REPEATS, MAX_SECONDS = 5000, 3.0
_RANGE = re.compile(r"\((-?[\d.]+)-(-?[\d.]+)\)")


# ---------------------------------------------------------------- values <-> text
def _rolled(mod: Mod, ranges: list) -> list[int] | None:
    """For each range in the text, the index of its stat; None if they do not correspond."""
    rolled = [i for i, (_, lo, hi) in enumerate(mod.stats) if lo != hi]
    if len(rolled) == 1:
        return rolled * len(ranges)  # one roll can be shown twice (flask immunities)
    return rolled if len(rolled) == len(ranges) else None


def show(mod: Mod, values: tuple[int, ...]) -> str:
    """Mod text with the rolled values instead of the ranges. Stats and text can use different units
    (leech, regeneration per minute), so the position inside the range is what counts."""
    rolled = _rolled(mod, _RANGE.findall(mod.text))
    if rolled is None or len(values) != len(mod.stats):
        return mod.text
    it = iter(rolled)

    def value(m: re.Match) -> str:
        i = next(it)
        _, lo, hi = mod.stats[i]
        a, b = float(m.group(1)), float(m.group(2))
        digits = max(len(x.partition(".")[2]) for x in m.groups())
        return f"{round(a + (values[i] - lo) / (hi - lo) * (b - a), digits):g}"
    return _RANGE.sub(value, mod.text)


def stat_values(mod: Mod, shown: list[float]) -> tuple[int, ...]:
    """The reverse of `show`: stat values from the numbers in a copied item."""
    ranges = [tuple(map(float, r)) for r in _RANGE.findall(mod.text)]
    rolled, out = _rolled(mod, ranges), [lo for _, lo, _hi in mod.stats]
    if rolled and len(shown) == len(ranges):
        for i, v, (a, b) in zip(rolled, shown, ranges):
            _, lo, hi = mod.stats[i]
            out[i] = round(lo + ((v - a) / (b - a) if a != b else 0) * (hi - lo))
    return tuple(out)


# ---------------------------------------------------------------- item <-> JSON
def to_json(item: ItemState) -> dict:
    return {"base_id": item.base_id, "item_level": item.item_level, "rarity": item.rarity, "influences": sorted(item.influences),
            "corrupted": item.corrupted, "synthesised": item.synthesised, "quality": item.quality, "sockets": item.sockets, "extra_implicits": list(item.extra_implicits), "exarch": item.exarch, "eater": item.eater,
            "explicits": [{"mod_id": m.mod_id, "values": m.values, "fractured": m.fractured, "crafted": m.crafted} for m in item.explicits]}


def from_json(gd: GameData, d: dict) -> ItemState:
    """Item sent by the browser; refuses anything the game could not produce."""
    base = gd.bases.get(d.get("base_id"))
    if base is None or not base.craftable:
        raise InvalidAction("unknown or uncraftable base")
    if d.get("rarity", "normal") not in RARITIES[:3]:
        raise InvalidAction("rarity must be normal, magic or rare")
    if not set(d.get("influences") or ()) <= set(INFLUENCES):
        raise InvalidAction(f"influences must be among {', '.join(INFLUENCES)}")
    mods = d.get("explicits") or []
    for m in mods:
        if m["mod_id"] not in gd.mods or not gd.mods[m["mod_id"]].is_affix:
            raise InvalidAction(f"unknown modifier {m['mod_id']!r}")
    for side in ("exarch", "eater"):
        if d.get(side) and d[side] not in gd.mods:
            raise InvalidAction(f"unknown Eldritch implicit {d[side]!r}")
    extra = tuple(d.get("extra_implicits") or ())
    if any(x not in gd.mods or gd.mods[x].generation_type != "corrupted" for x in extra):
        raise InvalidAction("extra implicits must be corrupted implicits")
    sockets = str(d.get("sockets") or "")
    if not re.fullmatch(r"[RGBWAD]([- ][RGBWAD]){0,5}|", sockets):
        raise InvalidAction("sockets must look like R-G-B W")
    item = ItemState(base.id, int(d.get("item_level") or 84), d.get("rarity") or "normal",
                     tuple(ModInstance(m["mod_id"], tuple(map(int, m.get("values") or ())), bool(m.get("fractured")), bool(m.get("crafted"))) for m in mods),
                     frozenset(d.get("influences") or ()), bool(d.get("corrupted")), bool(d.get("synthesised")),
                     quality=max(0, min(30, int(d.get("quality") or 0))), sockets=sockets, extra_implicits=extra, exarch=d.get("exarch"), eater=d.get("eater"))
    view = ItemView(gd, item)
    if any(view.count(g) > view.max_affixes(g) for g in ("prefix", "suffix")):
        raise InvalidAction("too many modifiers for this rarity")
    return item


# ---------------------------------------------------------------- what can be done
def choices(gd: GameData, item_class: str) -> dict[str, list[tuple[dict, str]]]:
    """Options of the actions that need one: action id -> [(params, label)]."""
    cache = gd.__dict__.setdefault("_choices", {})
    if item_class not in cache:
        bench: dict[str, tuple[dict, str]] = {}
        for o in gd.bench_options:
            mid = (o.get("actions") or {}).get("add_explicit_mod")
            if mid in gd.mods and item_class in (o.get("item_classes") or ()):
                bench.setdefault(gd.mods[mid].text, ({"mod_id": mid}, gd.mods[mid].text))
        cache[item_class] = {
            "essence": [({"essence_name": e["name"]}, e["name"]) for e in sorted(gd.essences.values(), key=lambda e: (-e.get("level", 0), e["name"]))
                        if item_class in (e.get("mods") or {})],
            "fossil": [({"fossil_names": [n]}, n) for n in sorted(gd.fossils_by_name)],
            "harvest_reforge": [({"tag": t}, t) for t in HARVEST["reforge"]],
            "harvest_add_remove": [({"tag": t}, t) for t in HARVEST["add_remove"]],
            "harvest_swap": [({"kind": k, "from_element": a, "to_element": b}, f"{a} {k} to {b}") for k in ("resistance", "damage")
                             for a in ("fire", "cold", "lightning") for b in ("fire", "cold", "lightning") if a != b],
            "influence_exalt": [({"influence": i}, f"{i.title()}'s Exalted Orb") for i in INFLUENCES],
            "eldritch_currency": [({"side": s, "tier": t}, f"{ELDRITCH_TIERS[t]} Eldritch {n}") for s, n in (("exarch", "Ember"), ("eater", "Ichor"))
                                  for t in (1, 2, 3, 4)],
            "bench_craft": sorted(bench.values(), key=lambda c: (gd.mods[c[0]["mod_id"]].generation_type, c[1])),
        }
    return cache[item_class]


def action_states(gd: GameData, item: ItemState) -> list[dict]:
    """Every action with its state on this item: 'now' (usable), 'choice' (usable once an option is picked; `options`
    lists the ones that work) or 'no' (with the reason)."""
    all_choices, out, rng = choices(gd, gd.bases[item.base_id].item_class), [], random.Random(0)
    for a in ACTIONS.values():
        options, reason = [], None
        for params, label in all_choices.get(a.id, [({}, "")]):
            try:
                apply(gd, item, a.id, rng, **params)
                options.append({"params": params, "label": label, "cost": cost_of(gd, a.id, params, item)})
            except (InvalidAction, KeyError) as e:
                reason = reason or str(e)
        state = "no" if not options else "choice" if a.id in all_choices else "now"
        out.append({"id": a.id, "name": a.name, "valid": bool(options), "state": state, "reason": None if options else reason or "nothing fits this item",
                    "experimental": a.status == "experimental", "options": options if a.id in all_choices else [],
                    "cost": options[0]["cost"] if state == "now" else None})
    return out


def describe(gd: GameData, item: ItemState, wants: list[ModRequirement] = ()) -> dict:
    """Everything the Craft tab shows about an item."""
    view = ItemView(gd, item)
    tags = view.tags()
    mods = []
    for i, (mi, m) in enumerate(view.mods()):
        tier, tiers = tier_index(gd, view.base, m, tags)
        mods.append({"index": i, "mod_id": m.id, "type": m.type, "name": m.name, "affix": m.generation_type, "text": show(m, mi.values),
                     "range": m.text, "tier": tier, "tiers": tiers, "tags": m.implicit_tags, "fractured": mi.fractured, "crafted": mi.crafted,
                     "wanted": any(_hits(gd, item, r) and r.mod_type == m.type for r in wants)})
    mods.sort(key=lambda m: m["affix"])
    b = view.base
    req = dict(zip(("level", "strength", "dexterity", "intelligence"), b.requirements))
    return {"base": b.name, "item_class": b.item_class, "rarity": item.rarity, "item_level": item.item_level,
            "base_info": {"icon": b.icon, "stats": [list(x) for x in b.stats], "requirements": {k: v for k, v in req.items() if v}, "jewel": b.jewel},
            "influences": sorted(item.influences), "corrupted": item.corrupted, "synthesised": item.synthesised,
            "quality": item.quality, "sockets": item.sockets, "mods": mods,
            "implicits": [gd.mods[i].text for i in view.base.implicits if i in gd.mods],
            "eldritch": {s: {"text": gd.mods[mid].text, "tier": ELDRITCH_TIERS.get(eldritch_tier(mid), "?")}
                         for s, mid in (("exarch", item.exarch), ("eater", item.eater)) if mid},
            "implicit_list": implicit_list(gd, item),
            "dominant": dominant_side(item), "open_prefixes": view.open_slots("prefix"), "open_suffixes": view.open_slots("suffix"),
            "actions": action_states(gd, item), "wanted_hit": sum(_hits(gd, item, r) for r in wants),
            "can_add": {e.mod.id: e.probability for e in eligible_pool(gd, item)} if item.rarity != "normal" else {}}


def implicit_list(gd: GameData, item: ItemState) -> list[dict]:
    """Every implicit with where it comes from: the base itself, the Searing Exarch / Eater of Worlds
    (tier as the currency names it) or a corruption found on a pasted item."""
    out = [{"text": gd.mods[i].text, "source": "base", "label": "Implicit of the base type", "tier": None, "tiers": None}
           for i in gd.bases[item.base_id].implicits if i in gd.mods]
    for side, mid in (("exarch", item.exarch), ("eater", item.eater)):
        if mid in gd.mods:
            t = eldritch_tier(mid)
            who = "Searing Exarch" if side == "exarch" else "Eater of Worlds"
            out.append({"text": gd.mods[mid].text, "source": side, "tier": t, "tiers": len(ELDRITCH_TIERS),
                        "label": f"{who} implicit, {ELDRITCH_TIERS.get(t, '?')} (tier {t} of {len(ELDRITCH_TIERS)})"
                                 + (", dominant" if dominant_side(item) == side else "")})
    out += [{"text": gd.mods[i].text, "source": "corrupted", "label": "Corrupted implicit (Vaal Orb)", "tier": None, "tiers": None}
            for i in item.extra_implicits if i in gd.mods]
    return out


def _hits(gd: GameData, item: ItemState, want: ModRequirement) -> bool:
    return Target([want]).met_by(gd, item)


# ---------------------------------------------------------------- changes
def craft(gd: GameData, item: ItemState, action: str, params: dict, rng: random.Random,
          wants: list[ModRequirement] = (), at_least: int = 0) -> tuple[ItemState, Counter, int]:
    """Use an action once, or again and again until `at_least` of the wanted mods are on the item.
    Returns (item, currency used, uses)."""
    used, end = Counter(), time.monotonic() + MAX_SECONDS
    for n in range(1, (MAX_REPEATS if at_least else 1) + 1):
        try:
            cost = cost_of(gd, action, params, item) if action in ACTIONS else {}
            item = apply(gd, item, action, rng, **params)
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            raise InvalidAction(f"wrong options for {action}: {e}")
        except InvalidAction:
            if n == 1:
                raise
            return item, used, n - 1  # e.g. every slot is full: no further use possible
        used.update(cost)
        if at_least and sum(_hits(gd, item, w) for w in wants) >= at_least or time.monotonic() > end:
            break
    return item, used, n


def add_mod(gd: GameData, item: ItemState, mod_id: str, rng: random.Random) -> ItemState:
    """Put a chosen modifier on the item by hand (to rebuild an item you own). Raises the rarity if needed."""
    for rarity in RARITIES[RARITIES.index(item.rarity):3]:
        if rarity == "normal" or rarity == "rare" and gd.bases[item.base_id].domain == "flask":
            continue
        higher = item.with_(rarity=rarity)
        hit = next((e.mod for e in eligible_pool(gd, higher, apply_metamods=False) if e.mod.id == mod_id), None)
        if hit:
            return higher.with_(explicits=item.explicits + (ModInstance(hit.id, tuple(rng.randint(lo, hi) for _, lo, hi in hit.stats)),))
    raise InvalidAction("this modifier does not fit: no free slot, item level too low, or a modifier of the same group is already there")


def edit_mod(gd: GameData, item: ItemState, index: int, what: str) -> ItemState:
    """'remove' a modifier or switch its 'fracture' mark, by hand."""
    if not 0 <= index < len(item.explicits):
        raise InvalidAction("no such modifier")
    mods = list(item.explicits)
    if what == "remove":
        del mods[index]
    else:
        m = mods[index]
        if ItemView(gd, item).influence_tags() or m.crafted:
            raise InvalidAction("influenced items and crafted modifiers cannot be fractured")
        mods[index] = ModInstance(m.mod_id, m.values, not m.fractured, m.crafted)
    return item.with_(explicits=tuple(mods))
