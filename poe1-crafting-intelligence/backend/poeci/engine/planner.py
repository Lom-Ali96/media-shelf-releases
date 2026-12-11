"""Route planner: rank crafting methods for a target by expected cost.

A *route* is a method built only from actions in actions.ACTIONS (no invented
mechanics). Each route is simulated as independent *tries*; a try ends in
success or failure, and a failed try is repeated from scratch. By Wald's
identity the expected currency spent until the first success is
(currency used over all tries) / (successful tries).

Routes:
  * Staged (keeps progress): one side (prefixes or suffixes) first with an
    essence, a Harvest tag reforge or Chaos; lock it on the bench (full lock,
    or the cheaper 1/2-modifier lock); then reroll the other side with Chaos,
    a Harvest tag reforge, or scour + Exalted Orbs, re-crafting the lock after
    each miss. If that side fills up without the wanted mods, an Orb of
    Annulment frees a slot; if it removes a wanted mod of the first side, the
    first stage starts again on the same item.
  * Alchemy, then Chaos spam; Essence spam (per essence that forces a wanted
    mod); Fossil and Harvest tag-reforge spam (experimental)
  * Fracture-then-Chaos (experimental)
  * Transmute + Alteration/Augmentation, Regal, then Exalted Orbs
  * A wanted Eldritch implicit adds an Ember/Ichor stage with exact odds.
A wanted mod marked `bench` is not rolled for: the route keeps a slot open and
finishes with that bench craft. All routes share one time budget.

Feasibility: "realistic" needs at least REALISTIC successful tries; 1 to
REALISTIC-1 is a rough estimate; 0 is "not realistic" (only a minimum cost).

Not modelled (no published odds or no engine action): see NOT_MODELLED in
api/app.py and docs/MECHANICS_3_30.md.
"""
from __future__ import annotations

import random
import time
from collections import Counter
from dataclasses import dataclass, field

from ..knowledge.gamedata import GameData, Mod
from .actions import ACTIONS, ELDRITCH_SIDES, ELDRITCH_TIERS, InvalidAction, apply, assumption, eldritch_pool
from .item import ItemState, ItemView, _tier_family, is_metamod, tier_index
from .modpool import eligible_pool
from .recipe import HARVEST, Condition, Recipe, Step, cost_of, run_once
from .simulate import ModRequirement, Target, wilson_interval


def _fmt(cost: dict) -> str:
    return ", ".join(f"{v:g} {k}" for k, v in cost.items())


@dataclass(frozen=True)
class Want:
    mod_type: str
    max_tier: int = 99
    bench: bool = False  # finish with a bench craft instead of rolling it
    implicit: bool = False  # an Eldritch implicit; max_tier is then the Ember/Ichor tier 1-4 (names overlap with affix types)


@dataclass
class Route:
    name: str
    steps: list[str]
    tries: int
    successes: int
    try_success_ci95: tuple[float, float]
    expected_units: dict[str, float]  # currency name -> expected count until success
    units_range: tuple[dict[str, float], dict[str, float]] | None  # from the 95% interval
    at_least_units: dict[str, float] | None  # lower bound when no try succeeded
    assumptions: list[dict]
    notes: list[str] = field(default_factory=list)
    feasibility: str = ""  # realistic / rough / not realistic (see REALISTIC)


REALISTIC = 30  # successful simulated tries before an estimate is called realistic


class BenchCraft:
    def __init__(self, gd: GameData, base_item_class: str, want: Want):
        options = [
            o for o in gd.bench_options
            if (mid := (o.get("actions") or {}).get("add_explicit_mod")) in gd.mods
            and gd.mods[mid].type == want.mod_type and base_item_class in o.get("item_classes", [])
        ]
        if not options:
            raise InvalidAction(f"no crafting bench option for {want.mod_type} on {base_item_class}")
        best = max(options, key=lambda o: o.get("bench_tier", 0))
        self.mod_id = best["actions"]["add_explicit_mod"]
        self.gen_type = gd.mods[self.mod_id].generation_type
        self.cost = {(gd.bases[k].name if k in gd.bases else k): v for k, v in best.get("cost", {}).items()}
        self.text = gd.mods[self.mod_id].text


def _ready(gd: GameData, item: ItemState, rolled: Target, bench: BenchCraft | None) -> bool:
    if not rolled.met_by(gd, item):
        return False
    return bench is None or ItemView(gd, item).open_slots(bench.gen_type) > 0


def _run(try_fn, budget_s: float, max_successes: int, rng) -> tuple[int, int, Counter, bool]:
    """Run tries until the time budget or enough successes. A try_fn returns
    (success, currency used), or None when it ran out of time mid-try (discarded).
    Also reports whether every try cost exactly the same."""
    tries = successes = 0
    used: Counter = Counter()
    first, same_cost = None, True
    deadline = time.monotonic() + budget_s
    while time.monotonic() < deadline and successes < max_successes:
        res = try_fn(rng, deadline)
        if res is None:
            break
        ok, u = res
        tries += 1
        successes += ok
        used.update(u)
        first = first if first is not None else dict(u)
        same_cost = same_cost and dict(u) == first
    return tries, successes, used, same_cost


def _route(name, steps, action_ids, tries, successes, used, same_cost, fixed, notes) -> Route:
    lo, hi = wilson_interval(successes, tries)
    per_try = {k: v / tries for k, v in used.items()} if tries else {}

    def total(p: float) -> dict[str, float]:
        out = {k: v / p for k, v in per_try.items()}
        for k, v in fixed.items():
            out[k] = out.get(k, 0) + v
        return out

    expected = total(successes / tries) if successes else {}
    # The interval on the success chance only bounds the cost when every try costs the same.
    rng_ = (total(hi), total(lo)) if successes and lo > 0 and same_cost else None
    at_least = None
    if not tries:
        notes = notes + ["The time budget ran out before one try finished: this route needs a very large number of "
                         "attempts. Relax tiers or untick mods."]
    elif not successes:
        at_least = total(hi)
        notes = notes + [f"Never succeeded in {tries} simulated tries: the chance per try is below {hi:.2%} (95%). "
                         "The cost shown is a minimum. Relax tiers or untick mods."]
    elif successes < REALISTIC:
        notes = notes + [f"Only {successes} successful tries simulated: the estimate is rough."]
    names = sorted({a for aid in action_ids for a in ACTIONS[aid].assumptions})
    feasible = "realistic" if successes >= REALISTIC else "rough" if successes else "not realistic"
    return Route(name, steps, tries, successes, (lo, hi), expected, rng_, at_least,
                 [{"name": a, **assumption(a)} for a in names], notes, feasible)


def simulate_recipe(gd: GameData, start: ItemState, recipe: Recipe, *, seed: int = 1,
                    budget_s: float = 3.0, max_successes: int = 400) -> Route:
    """Simulate a user/community recipe exactly like a planner route (Wald cost per success)."""
    def try_fn(r, deadline):
        return run_once(gd, recipe, start, r, deadline)

    actions = sorted({s.action for s in recipe.steps})
    steps = [describe_step(gd, s) for s in recipe.steps]
    return _route(recipe.name, steps, actions, *_run(try_fn, budget_s, max_successes, random.Random(seed)), {}, [])


def describe_step(gd: GameData, s: Step) -> str:
    """A recipe step in plain words, e.g. 'Essence: Deafening Essence of Wrath, until the wanted mods appear'."""
    p = s.params
    detail = (p.get("essence_name") or ", ".join(p.get("fossil_names", [])) or p.get("tag")
              or (gd.mods[p["mod_id"]].text.replace("\n", " / ") if p.get("mod_id") in gd.mods else "")
              or " ".join(x for x in (p.get("kind"), p.get("from_element"), "to" if p.get("to_element") else None, p.get("to_element")) if x))
    text = ACTIONS[s.action].name + (f": {detail}" if detail else "")
    if s.until is not None:
        text += f", repeat until {s.until.describe()}"
    if s.check is not None:
        back = f"go back to step {int(s.on_fail[5:]) + 1}" if s.on_fail.startswith("goto:") else "start over"
        text += f"; if not {s.check.describe()}: {back}"
    return text


def worst_accepted_mods(gd: GameData, item: ItemState, wants: list[Want]) -> dict[str, Mod]:
    """For each wanted mod type that can roll on this base: the mod of the worst
    accepted tier (its text shows the lowest values the user accepts)."""
    view = ItemView(gd, item)
    tags = frozenset(view.tags())
    by_type: dict[str, Mod] = {}
    for e in eligible_pool(gd, item.with_(rarity="rare", explicits=())):
        by_type.setdefault(e.mod.type, e.mod)
    out = {}
    for w in wants:
        if (mod := by_type.get(w.mod_type)) is not None:
            family = [gd.mods[i] for i in _tier_family(gd, view.base, mod, tags)]
            out[w.mod_type] = family[min(w.max_tier, len(family)) - 1] if family else mod
    return out


def eldritch_types(gd: GameData, item: ItemState) -> dict[str, str]:
    """Eldritch implicit mod type -> side (exarch / eater) for this base."""
    return {m.type: side for side in ELDRITCH_SIDES for t in (1, 2, 3, 4) for m, _ in eldritch_pool(gd, item, side, t)}


def eldritch_stage(gd: GameData, item: ItemState, want: Want) -> tuple[str, dict[str, float]]:
    """A wanted Eldritch implicit: the Ember/Ichor of the wanted tier until that implicit appears.
    Exact: each use picks one implicit of that tier by the game's spawn weights. `want.max_tier` is the
    Ember/Ichor tier (1 Lesser ... 4 Exceptional). Explicit mods are not touched, so it can be done first."""
    if ItemView(gd, item).influence_tags():
        raise InvalidAction("Eldritch implicits cannot be added to Shaper, Elder or conqueror items")
    side = eldritch_types(gd, item).get(want.mod_type)
    tier = want.max_tier
    if side is None:
        raise InvalidAction(f"{want.mod_type} is no Eldritch implicit of this base")
    if tier not in (1, 2, 3, 4):
        raise InvalidAction("Embers and Ichors give tiers 1 to 4 (Lesser to Exceptional): choose one of those")
    pool = eldritch_pool(gd, item, side, tier)
    p = sum(w for m, w in pool if m.type == want.mod_type) / sum(w for _, w in pool)
    if not p:
        raise InvalidAction(f"{want.mod_type} does not roll from a {ELDRITCH_TIERS[tier]} {'Ember' if side == 'exarch' else 'Ichor'} on this base")
    name = next(iter(cost_of(gd, "eldritch_currency", {"side": side, "tier": tier}, item)))
    text = next(m.text for m, _ in pool if m.type == want.mod_type).replace("\n", " / ")
    return (f"{name} until the implicit '{text}' appears (chance {p:.1%} per use, about {1 / p:.0f} uses; "
            f"exact, from the game's weights). Done first: it never changes prefixes or suffixes"), {name: 1 / p}


def plan_routes(gd: GameData, base_id: str, item_level: int, wants: list[Want], *,
                influences: frozenset[str] = frozenset(), seed: int = 1,
                budget_s: float = 2.0, max_successes: int = 400, total_s: float = 14.0) -> list[Route]:
    """`budget_s` caps one route; all routes together share `total_s` seconds."""
    if not wants:
        raise InvalidAction("choose at least one wanted modifier")
    normal = ItemState(base_id, item_level, "normal", influences=influences)
    view = ItemView(gd, normal)
    implicit_wants = [w for w in wants if w.implicit]
    stages = [eldritch_stage(gd, normal, w) for w in implicit_wants]  # refuses influenced bases with the reason
    wants = [w for w in wants if w not in implicit_wants]
    if not wants:
        raise InvalidAction("choose at least one wanted prefix or suffix (Eldritch implicits alone need no route)")
    bench_wants = [w for w in wants if w.bench]
    if len(bench_wants) > 1:
        raise InvalidAction("only one bench-crafted mod is supported (multimod is not planned yet)")
    bench = BenchCraft(gd, view.base.item_class, bench_wants[0]) if bench_wants else None
    rolled_wants = [w for w in wants if not w.bench]
    rolled = Target([ModRequirement(w.mod_type, w.max_tier) for w in rolled_wants])
    finish = [f"Bench craft: {bench.text} ({', '.join(f'{v} {k}' for k, v in bench.cost.items())})"] if bench else []
    fixed_bench = dict(bench.cost) if bench else {}
    rng = random.Random(seed)
    jobs: list[tuple] = []

    def add(fixed: dict, try_fn, name: str, steps: list[str], action_ids: list[str], notes=()):
        """Queue a route; all are simulated at the end with a fair share of the time."""
        jobs.append((fixed, try_fn, name, steps, action_ids, notes))

    # 1. Alchemy, then Chaos spam (each Chaos reforge is independent of the last).
    rare = apply(gd, normal, "alchemy", rng)

    def chaos_try(r, _deadline):
        return _ready(gd, apply(gd, rare, "chaos", r), rolled, bench), {"Chaos Orb": 1}

    add({"Orb of Alchemy": 1}, chaos_try,
        "Chaos spam", ["Orb of Alchemy on the base", "Chaos Orb until the wanted mods appear"], ["alchemy", "chaos"])

    # 2. Essence spam: for each wanted mod type, the strongest essence that guarantees it.
    best_ess: dict[str, tuple[int, str, dict]] = {}
    for ename, (_, ess) in gd.essences_by_name.items():
        mid = (ess.get("mods") or {}).get(view.base.item_class)
        if mid not in gd.mods or gd.mods[mid].type not in {w.mod_type for w in rolled_wants}:
            continue
        restr = ess.get("item_level_restriction")
        if restr is not None and item_level > restr:
            continue
        mtype = gd.mods[mid].type
        if ess.get("level", 0) > best_ess.get(mtype, (-1,))[0]:
            best_ess[mtype] = (ess.get("level", 0), ename, ess)
    for _, ename, ess in best_ess.values():
        reforges_rare = ess.get("level", 0) >= 5 or ess.get("type", {}).get("is_corruption_only")
        per = {ename: 1} if reforges_rare else {ename: 1, "Orb of Scouring": 1}

        def ess_try(r, _deadline, ename=ename, per=per):
            return _ready(gd, apply(gd, normal, "essence", r, essence_name=ename), rolled, bench), per

        how = "" if reforges_rare else " (Orb of Scouring before each one)"
        add({}, ess_try, f"Essence spam: {ename}", [f"{ename} until the other wanted mods appear{how}"], ["essence"])

    # 3. Fossil spam (EXPERIMENTAL like the fossil action): simple fossils only (tag weights,
    #    no forced/added mods), never one that blocks a wanted mod. One route per helpful
    #    fossil, plus one with all helpful fossils together (max 4, one resonator socket each).
    pool_rare = {e.mod.type: e.mod for e in eligible_pool(gd, normal.with_(rarity="rare"))}
    wanted_tags = [set(pool_rare[w.mod_type].implicit_tags) for w in rolled_wants if w.mod_type in pool_rare]
    helpful: list[tuple[int, str]] = []
    for fname, (_, fos) in gd.fossils_by_name.items():
        if fos.get("added_mods") or fos.get("forced_mods") or fos.get("allowed_tags") or fos.get("forbidden_tags") \
                or fos.get("rolls_lucky") or fos.get("corrupted_essence_chance") or fos.get("sell_price_mods"):
            continue
        boost = {e["tag"] for e in fos.get("positive_mod_weights") or [] if e["weight"] > 100}
        block = {e["tag"] for e in fos.get("negative_mod_weights") or [] if e["weight"] == 0}
        if any(t & block for t in wanted_tags):
            continue
        hits = sum(1 for t in wanted_tags if t & boost)
        if hits:
            helpful.append((hits, fname))
    helpful.sort(reverse=True)
    combos = [[f] for _, f in helpful[:3]]
    if len(helpful) > 1:
        combos.append([f for _, f in helpful[:4]])
    resonators = {1: "Primitive Chaotic Resonator", 2: "Potent Chaotic Resonator",
                  3: "Powerful Chaotic Resonator", 4: "Prime Chaotic Resonator"}
    for combo in combos:
        per = {f: 1 for f in combo}
        per[resonators[len(combo)]] = 1

        def fos_try(r, _deadline, combo=combo, per=per):
            return _ready(gd, apply(gd, normal, "fossil", r, fossil_names=combo), rolled, bench), per

        add({}, fos_try, f"Fossil spam: {' + '.join(combo)} (experimental)",
            [f"{resonators[len(combo)]} with {', '.join(combo)} until the wanted mods appear"], ["fossil"],
            notes=["Fossil weighting is experimental (not yet checked against Craft of Exile)."])

    # 4. Harvest tag reforge spam (EXPERIMENTAL): for each wanted mod its most specific
    #    Harvest tag (the tag with the smallest total weight in this pool).
    tag_weight: Counter = Counter()
    for e in eligible_pool(gd, normal.with_(rarity="rare")):
        for t in e.mod.implicit_tags:
            tag_weight[t] += e.weight
    harvest_tags: list[str] = []
    for w in rolled_wants:
        tags = [t for t in (pool_rare[w.mod_type].implicit_tags if w.mod_type in pool_rare else ()) if t in HARVEST["reforge"]]
        if tags and (t := min(tags, key=lambda t: tag_weight[t])) not in harvest_tags:
            harvest_tags.append(t)
    for tag in harvest_tags[:3]:
        per = cost_of(gd, "harvest_reforge", {"tag": tag}, rare)

        def hv_try(r, _deadline, tag=tag, per=per):
            return _ready(gd, apply(gd, rare, "harvest_reforge", r, tag=tag), rolled, bench), per

        add({"Orb of Alchemy": 1}, hv_try, f"Harvest reforge: {tag} (experimental)",
            ["Orb of Alchemy on the base",
             f"Harvest: reforge including a {tag} modifier ({_fmt(per)}) until the wanted mods appear"],
            ["alchemy", "harvest_reforge"],
            notes=["Harvest rolling order (tagged mod first, then fill) is experimental."])

    # 5. Staged routes that keep progress (see the module docstring); simulated after the other routes.
    sides = {g: [w for w in rolled_wants if w.mod_type in pool_rare and pool_rare[w.mod_type].generation_type == g]
             for g in ("prefix", "suffix")}
    req = lambda ws: tuple(ModRequirement(w.mod_type, w.max_tier) for w in ws)  # noqa: E731
    bench_room = {f"min_open_{bench.gen_type}es": 1} if bench else {}
    done = Condition(all_of=req(rolled_wants), **bench_room)
    best_tag = {}
    for w in rolled_wants:
        tags = [t for t in (pool_rare[w.mod_type].implicit_tags if w.mod_type in pool_rare else ()) if t in HARVEST["reforge"]]
        if tags:
            best_tag[w.mod_type] = min(tags, key=lambda t: tag_weight[t])
    staged: list[dict] = []
    for first, other in (("prefix", "suffix"), ("suffix", "prefix")):
        if not sides[first] or not sides[other]:
            continue
        a_reqs = req(sides[first])
        # stage 1: an essence that forces one of the wanted mods, else a Harvest reforge with their tag, else Chaos
        ess = next((e for t, (_, e, _) in best_ess.items() if t in {w.mod_type for w in sides[first]}), None)
        tag_a = next((best_tag[w.mod_type] for w in sides[first] if w.mod_type in best_tag), None)
        a_act, a_params, a_start, a_fixed, a_text = (
            ("essence", {"essence_name": ess}, normal, {}, f"{ess} until the wanted {first}es appear") if ess else
            ("harvest_reforge", {"tag": tag_a}, rare, {"Orb of Alchemy": 1},
             f"Orb of Alchemy, then Harvest: reforge with a {tag_a} modifier until the wanted {first}es appear") if tag_a else
            ("chaos", {}, rare, {"Orb of Alchemy": 1}, f"Orb of Alchemy, then Chaos Orb until the wanted {first}es appear"))
        plural = "Prefixes" if first == "prefix" else "Suffixes"
        n = len(sides[first])
        tag_b = next((best_tag[w.mod_type] for w in sides[other] if w.mod_type in best_tag), None)
        b_modes = [("chaos", {}, "Chaos Orb")] \
            + ([("harvest_reforge", {"tag": tag_b}, f"Harvest: reforge with a {tag_b} modifier")] if tag_b else []) \
            + [("exalt", {}, "Orb of Scouring, then Exalted Orbs")]
        for word in [""] + ([("One", "Two")[n - 1]] if n <= 2 else []):  # full lock, and the cheaper 1/2-mod lock
            lock = next((m for o in gd.bench_options
                         if (m := gd.mods.get((o.get("actions") or {}).get("add_explicit_mod"))) is not None
                         and is_metamod(m) and f"CannotChange{word}{plural}" in m.id
                         and view.base.item_class in o.get("item_classes", [])), None)
            if lock is None:
                continue
            lock_cost = _fmt(cost_of(gd, "bench_craft", {"mod_id": lock.id}, rare))
            for b_act, b_params, b_text in b_modes:
                staged.append(dict(
                    stage1=(a_start, a_act, tuple(sorted(a_params.items())), Condition(all_of=a_reqs, **{f"min_open_{lock.generation_type}es": 1})),
                    kept=Condition(all_of=a_reqs), b_reqs=req(sides[other]), lock=lock, b_act=b_act, b_params=b_params, fixed=a_fixed, first=first,
                    name=f"{plural} first ({ACTIONS[a_act].name}), {'partial ' if word else ''}lock, {b_text}",
                    steps=[a_text + f" (and a free {lock.generation_type} slot for the lock)",
                           f"Bench craft '{lock.text}' ({lock_cost}): your {first}es stay"
                           + (f"; with more {first}es than the lock covers, the game protects random ones, so a wanted one can be lost" if word else ""),
                           f"{b_text}: rerolls the {other}es; the lock goes away with them"
                     + (f" (stop exalting when the free {other} slots are fewer than the wanted {other}es still missing)" if b_act == "exalt" else ""),
                           f"Not all wanted {other}es yet: craft the lock again and repeat the step before",
                           f"No free {lock.generation_type} slot for the lock: Orb of Annulment until one is free; "
                           f"if it removes a wanted {first}, go back to the first step (same item)"],
                    action_ids=[a_act, "bench_craft", "annulment"] + (["scouring", "exalted"] if b_act == "exalt" else [b_act]),
                    notes=[f"Each miss costs another lock ({lock_cost}); the cost shown includes them."]))

    # 6. Fracture the hardest wanted mod, then Chaos for the rest (EXPERIMENTAL like the orb).
    #    A wrong fracture ruins the base: the try fails and starts again on a new base.
    if len(rolled_wants) >= 2 and not ItemView(gd, rare).influence_tags():
        tags_rare = ItemView(gd, rare).tags()

        def chance(w: Want) -> float:
            return sum(e.probability for e in eligible_pool(gd, normal.with_(rarity="rare"))
                       if e.mod.type == w.mod_type and tier_index(gd, view.base, e.mod, tags_rare)[0] <= w.max_tier)

        hardest = min(rolled_wants, key=chance)
        rest = [w for w in rolled_wants if w is not hardest]
        frac = Recipe("Fracture", (
            Step("chaos", until=Condition(all_of=req([hardest]), min_mods=4)),
            Step("fracturing", check=Condition(fractured=(hardest.mod_type,))),
            Step("chaos", until=Condition(all_of=req(rest))),
        ), target=Condition(all_of=req(rolled_wants), **bench_room))

        def frac_try(r, deadline, recipe=frac):
            return run_once(gd, recipe, rare, r, deadline)

        add({"Orb of Alchemy": 1}, frac_try, "Fracture, then Chaos (experimental)",
            ["Orb of Alchemy on the base",
             f"Chaos Orb until {hardest.mod_type} appears on an item with at least 4 mods",
             "Fracturing Orb: if it fractures a different mod, the base is lost: start again on a new base",
             f"Chaos Orb until the rest appear ({', '.join(w.mod_type for w in rest)}); the fractured mod always stays"],
            ["alchemy", "chaos", "fracturing"],
            notes=["Every failed fracture also costs a new base item (not included unless you set its price).",
                   "Fracturing is experimental: crafted mods are assumed not to be fracturable."])

    # 7. Alteration for up to 1 prefix + 1 suffix, Regal, then Exalted Orbs.
    pool = {e.mod.type: e for e in eligible_pool(gd, normal.with_(rarity="magic"))}
    magic: dict[str, Want] = {}
    for w in sorted(rolled_wants, key=lambda w: pool[w.mod_type].probability if w.mod_type in pool else 1):
        g = pool[w.mod_type].mod.generation_type if w.mod_type in pool else None
        if g and g not in magic:
            magic[g] = w
    if magic:
        magic_target = Target([ModRequirement(w.mod_type, w.max_tier) for w in magic.values()])
        reserved = 1 if bench else 0

        def alt_try(r, deadline):
            used = Counter({"Orb of Scouring": 1, "Orb of Transmutation": 1, "Regal Orb": 1})
            it = apply(gd, normal, "transmutation", r)
            while not magic_target.met_by(gd, it):
                if time.monotonic() > deadline:
                    return None
                v = ItemView(gd, it)
                if len(it.explicits) < 2 and any(m.type in {w.mod_type for w in magic.values()} for _, m in v.mods()):
                    it = apply(gd, it, "augmentation", r)
                    used["Orb of Augmentation"] += 1
                else:
                    it = apply(gd, it, "alteration", r)
                    used["Orb of Alteration"] += 1
            it = apply(gd, it, "regal", r)
            while not rolled.met_by(gd, it):
                v = ItemView(gd, it)
                if v.open_slots("prefix") + v.open_slots("suffix") <= reserved:
                    break
                it = apply(gd, it, "exalted", r)
                used["Exalted Orb"] += 1
            return _ready(gd, it, rolled, bench), used

        wanted_magic = " + ".join(w.mod_type for w in magic.values())
        add({}, alt_try, "Alteration, Regal, Exalt",
            ["Orb of Transmutation on the base",
             f"Orb of Alteration (Augmentation when one wanted mod is alone) until: {wanted_magic}",
             "Regal Orb", "Exalted Orb into the open affixes until the rest appear",
             "If it fails: Orb of Scouring and start again"],
            ["transmutation", "alteration", "augmentation", "regal", "exalted", "scouring"],
            notes=["Counts one Orb of Scouring per try, also the first (small overcount)."])

    routes: list[Route] = []
    end = time.monotonic() + total_s
    spam_end = time.monotonic() + total_s * (0.35 if staged else 1.0)  # staged routes get the rest
    for i, (fixed, try_fn, name, steps, action_ids, notes) in enumerate(jobs):
        share = max(0.1, min(budget_s, (spam_end - time.monotonic()) / (len(jobs) - i)))
        try:
            result = _run(try_fn, share, max_successes, rng)
        except InvalidAction:
            continue  # the method cannot be used on this item at all
        routes.append(_route(name, steps, action_ids, *result, dict(fixed), list(notes)))

    # Staged routes, estimated stage by stage: stage 1 from single uses (every use is one sample),
    # shared by all variants of that side; stage 2 from runs that start on stage-1 results.
    stage1: dict[tuple, tuple] = {}
    n_first = len({s["stage1"] for s in staged})
    for k, s in enumerate(staged):
        left = max(0.1, end - time.monotonic())
        if s["stage1"] not in stage1:
            stage1[s["stage1"]] = _sample_stage1(gd, *s["stage1"], rng, min(2 * budget_s, left * 0.4 / max(1, n_first - len(stage1))))  # shared by every variant of that side
        uses, hits, states, per_use = stage1[s["stage1"]]
        if uses is None:
            continue  # stage 1 is impossible on this item
        left = max(0.1, end - time.monotonic())
        b = _sample_stage2(gd, states, s, done, rng, min(budget_s, left / (len(staged) - k))) if hits else None
        routes.append(_staged_route(s, uses, hits, per_use, b))

    for r in routes:  # the same Eldritch stages and bench finish for every route
        r.steps = [st for st, _ in stages] + r.steps + finish
        for units in [r.expected_units, r.at_least_units, *(r.units_range or ())]:
            if units:
                for k, v in list(fixed_bench.items()) + [kv for _, c in stages for kv in c.items()]:
                    units[k] = units.get(k, 0) + v
        if stages:
            r.assumptions = _assumptions(sorted({a["name"] for a in r.assumptions} | set(ACTIONS["eldritch_currency"].assumptions)))
    return routes


def _assumptions(names) -> list[dict]:
    return [{"name": a, **assumption(a)} for a in names]


def _sample_stage1(gd, start, act, params, cond, rng, seconds):
    """Stage 1 from single uses: each use rerolls the whole item, so every use is an independent sample.
    Returns (uses, hits, hit items, currency per use); uses is None when the method cannot be used."""
    params = dict(params)
    try:
        per_use = cost_of(gd, act, params, start)
        uses, hits, states = 0, 0, []
        end = time.monotonic() + seconds
        while time.monotonic() < end or not uses:
            it = apply(gd, start, act, rng, **params)
            uses += 1
            if cond.met(gd, it):
                hits += 1
                states.append(it)
    except InvalidAction:
        return None, 0, [], {}
    return uses, hits, states, per_use


def _sample_stage2(gd, states, s, done, rng, seconds, cap: int = 3_000):
    """Stage 2 runs, each starting on a stage-1 result: lock, reroll the other side, repeat. A run ends
    when the item is done (success) or a wanted stage-1 mod was lost (back to stage 1).
    Returns (runs, successes, currency used)."""
    lock, b_act, b_params, kept = s["lock"], s["b_act"], s["b_params"], s["kept"]
    runs = ok = 0
    total: Counter = Counter()
    end = time.monotonic() + seconds
    while time.monotonic() < end or not runs:
        it, used, ops = rng.choice(states), Counter(), 0

        def use(action, **params):
            nonlocal it
            used.update(cost_of(gd, action, params, it))
            it = apply(gd, it, action, rng, **params)

        result, late = False, False
        try:
            while kept.met(gd, it) and ops < cap:
                if done.met(gd, it):
                    result = True
                    break
                if runs and time.monotonic() > end:
                    late = True  # cut off by the time limit: this run is not counted
                    break
                ops += 1
                if ItemView(gd, it).open_slots(lock.generation_type) == 0:
                    use("annulment")
                    continue
                use("bench_craft", mod_id=lock.id)
                if b_act == "exalt":
                    use("scouring")
                    # stop once the lock side has fewer free slots than wanted mods are missing: then the
                    # lock still fits next time and no Annulment (which can hit a wanted mod) is needed
                    v = ItemView(gd, it)
                    while not done.met(gd, it) and v.open_slots("prefix") + v.open_slots("suffix") > 0 \
                            and v.open_slots(lock.generation_type) >= sum(not Target([q]).met_by(gd, it) for q in s["b_reqs"]):
                        use("exalted")
                        v = ItemView(gd, it)
                else:
                    use(b_act, **b_params)
        except InvalidAction:
            pass  # a step became impossible: this run fails
        if late:
            break
        runs += 1
        ok += result
        total.update(used)
    return runs, ok, total


def _staged_route(s, uses, hits, per_use, b) -> Route:
    """Expected currency per finished item = stage-1 cost x stage-1 completions needed + stage-2 cost.
    Each stage-2 run needs one stage-1 completion; runs/successes of them are needed per item."""
    fixed, notes = dict(s["fixed"]), list(s["notes"])
    lo1, hi1 = wilson_interval(hits, uses)
    if not hits:
        notes.append(f"Stage 1 never succeeded in {uses} simulated uses: below {hi1:.2%} per use (95%). Relax tiers or untick mods.")
        at_least = {k: v / hi1 for k, v in per_use.items()}
        for k, v in fixed.items():
            at_least[k] = at_least.get(k, 0) + v
        return Route(s["name"], s["steps"], 0, 0, (0.0, hi1), {}, None, at_least, _assumptions(_names_of(s)), notes, "not realistic")
    runs, ok, used2 = b
    if not ok:
        notes.append(f"Stage 2 never finished in {runs} simulated runs (each starts on a finished stage 1).")
        return Route(s["name"], s["steps"], runs, 0, wilson_interval(0, runs), {}, None, None, _assumptions(_names_of(s)), notes, "not realistic")
    per_item = runs / ok  # stage-1 completions needed per finished item
    expected = {k: v / (hits / uses) * per_item for k, v in per_use.items()}
    for k, v in used2.items():
        expected[k] = expected.get(k, 0) + v / ok
    for k, v in fixed.items():
        expected[k] = expected.get(k, 0) + v
    rel = (1 / hits + 1 / ok) ** 0.5  # relative uncertainty, like 1/sqrt(successes) for a spam route
    notes.append(f"Stage 1: {hits} hits in {uses} simulated uses (about {uses / hits:.0f} uses each). "
                 f"Stage 2: {ok} of {runs} simulated runs finished"
                 + (f"; {runs - ok} lost a wanted {s['first']} and went back to stage 1." if runs > ok else "."))
    feasible = "realistic" if rel <= REALISTIC ** -0.5 else "rough"
    if feasible == "rough":
        notes.append(f"Rough estimate (about ±{min(rel, 1) * 100:.0f}%): too few simulated hits for a firm number.")
    return Route(s["name"], s["steps"], runs, ok, wilson_interval(ok, runs), expected, None, None,
                 _assumptions(_names_of(s)), notes, feasible)


def _names_of(s) -> list[str]:
    return sorted({a for aid in s["action_ids"] for a in ACTIONS[aid].assumptions})

__all__ = ["Want", "Route", "BenchCraft", "plan_routes", "simulate_recipe", "worst_accepted_mods"]
