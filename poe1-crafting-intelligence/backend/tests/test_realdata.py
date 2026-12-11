"""Reference cases against the real imported game data (skipped if none imported).

These pin facts that are visible in-game, so a data or engine regression after a
patch shows up as a failing test instead of a silently wrong recommendation."""
import random

import pytest

from poeci.engine.actions import InvalidAction, apply, assumption
from poeci.engine.item import ItemState, ItemView, ModInstance, tier_index
from poeci.engine.modpool import eligible_pool
from poeci.parsing.clipboard import ItemParser

pytestmark = pytest.mark.realdata


def test_sapphire_ring_life_tiers(real_gd):
    ring = real_gd.bases_by_name["Sapphire Ring"]
    assert real_gd.mods["IncreasedLife7"].name == "Virile"
    assert tier_index(real_gd, ring, real_gd.mods["IncreasedLife7"])[0] == 1


def test_pool_sums_to_one_for_many_bases(real_gd):
    for name in ["Sapphire Ring", "Vaal Regalia", "Hubris Circlet", "Stygian Vise", "Cobalt Jewel", "Divine Life Flask"]:
        b = real_gd.bases_by_name[name]
        rarity = "magic" if b.domain == "flask" else "rare"
        pool = eligible_pool(real_gd, ItemState(b.id, 86, rarity))
        assert pool, name
        assert abs(sum(e.probability for e in pool) - 1) < 1e-9, name


def test_royale_mods_never_roll(real_gd):
    for name in ["Spine Bow", "Two-Toned Boots", "Stygian Vise"]:
        b = real_gd.bases_by_name[name]
        pool = eligible_pool(real_gd, ItemState(b.id, 86, "rare"))
        assert not [e.mod.id for e in pool if "Royale" in e.mod.id], name


def test_influence_widens_pool(real_gd):
    b = real_gd.bases_by_name["Hubris Circlet"]
    plain = len(eligible_pool(real_gd, ItemState(b.id, 86, "rare")))
    shaper = len(eligible_pool(real_gd, ItemState(b.id, 86, "rare", influences=frozenset({"shaper"}))))
    assert shaper > plain


def test_parse_real_advanced_item(real_gd):
    text = """Item Class: Rings
Rarity: Rare
Kraken Coil
Sapphire Ring
--------
Item Level: 84
--------
{ Implicit Modifier — Elemental, Cold, Resistance }
+25(20-30)% to Cold Resistance
--------
{ Prefix Modifier "Virile" (Tier: 1) — Life }
+110(100-114) to maximum Life
{ Suffix Modifier "of the Magma" (Tier: 2) — Elemental, Fire, Resistance }
+44(42-45)% to Fire Resistance
"""
    item = ItemParser(real_gd).parse(text)
    assert [m.mod_id for m in item.mods] == ["IncreasedLife7", "FireResist7"]


def test_every_craft_idea_fits_the_game_data(real_gd, conn):
    from fastapi.testclient import TestClient

    from poeci.api.app import create_app

    ideas = TestClient(create_app(real_gd, conn)).get("/api/ideas").json()
    assert ideas and [i["name"] for i in ideas if i["problem"]] == []


def test_mod_pools_match_craft_of_exile(real_gd):
    """Reference cases behind pool.spawn_weights = implemented_verified (see mechanics_registry.json)."""
    import importlib.util
    from pathlib import Path

    script = Path(__file__).parents[2] / "scripts" / "compare_craftofexile.py"
    spec = importlib.util.spec_from_file_location("compare_coe", script)
    coe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(coe)
    if not coe.CACHE.exists():
        pytest.skip("Craft of Exile data not downloaded (run scripts/compare_craftofexile.py once)")
    d = coe.load_coe()
    # Both explained in the registry notes: CoE skips the data's 50% wand generation weight on these.
    known = {("Imbued Wand", None, ("suffix", "ManaLeech", 50)),
             ("Imbued Wand", "hunter", ("prefix", "AddedLightningDamagePerIntelligence", 68))}
    for ilvl in (30, 68, 86):
        for base, influence in coe.CASES:
            theirs, _ = coe.coe_tiers(d, base, ilvl, influence)
            ours, _ = coe.our_tiers(real_gd, base, ilvl, influence)
            assert set(theirs) == set(ours), (base, influence, ilvl)
            bad = [k for k in theirs if abs(theirs[k] - ours[k]) > 0.5 and (base, influence, k) not in known]
            assert not bad, (base, influence, ilvl, bad)


def test_lock_meta_crafts_cost_what_the_3_30_patch_notes_say(real_gd):
    """Patch notes 3.30.0 (see docs/MECHANICS_3_30.md) vs the bench data."""
    cost = {}
    for o in real_gd.bench_options:
        mid = (o.get("actions") or {}).get("add_explicit_mod") or ""
        if "CannotChange" in mid:
            cost[mid] = {real_gd.bases[k].name: v for k, v in (o.get("cost") or {}).items()}
    assert cost["StrMasterItemGenerationCannotChangeOnePrefixes"] == {"Divine Orb": 1}
    assert cost["DexMasterItemGenerationCannotChangeTwoSuffixes"] == {"Divine Orb": 2}
    assert cost["StrMasterItemGenerationCannotChangePrefixes"] == {"Divine Orb": 4, "Sacred Orb": 1}
    assert cost["DexMasterItemGenerationCannotChangeSuffixesB"] == {"Divine Orb": 4, "Blessed Orb": 4}
    assert cost["StrMasterItemGenerationCannotChangePrefixesC"] == {"Divine Orb": 4, "Exalted Orb": 8}


def test_every_guide_recipe_fits_the_game_data(real_gd):
    import json
    from pathlib import Path

    from poeci.engine.recipe import recipe_from_json, start_item
    from poeci.engine.simulate import ModRequirement

    guides = json.loads((Path(__file__).parents[1] / "poeci" / "knowledge" / "guides.json").read_text(encoding="utf-8"))
    assert len(guides["index"]) >= 50
    for r in guides["recipes"]:
        b = real_gd.bases_by_name[r["base"]]
        pool = {e.mod.type for e in eligible_pool(real_gd, ItemState(b.id, r["item_level"], "rare", influences=frozenset(r["influences"])))}
        # wanted mods must roll on the base, or come from an essence the recipe uses
        essence_types = {real_gd.mods[real_gd.essences_by_name[s["params"]["essence_name"]][1]["mods"][b.item_class]].type
                         for s in r["steps"] if s["action"] == "essence"}
        assert all(w["mod_type"] in pool | essence_types for w in r["wants"]), r["name"]
        reqs = [ModRequirement(w["mod_type"], w["max_tier"]) for w in r["wants"]]
        start = start_item(real_gd, b.id, r["item_level"], frozenset(r["influences"]), [q for q, w in zip(reqs, r["wants"]) if w.get("fractured")])
        first = recipe_from_json(r["name"], r["steps"], reqs).steps[0]
        apply(real_gd, start, first.action, random.Random(1), **first.params)  # the route can be started


@pytest.mark.parametrize("base,ilvl,text,published", [
    ("Spine Bow", 86, "2 additional Arrows", 780), ("Turquoise Amulet", 75, "all Skill Gems", 2220), ("Turquoise Amulet", 86, "all Skill Gems", 2510)])
def test_alteration_odds_match_published_numbers(real_gd, base, ilvl, text, published):
    """Average Alterations published by exiledbench.com (from Craft of Exile, Nov 2026), computed exactly here."""
    item = ItemState(real_gd.bases_by_name[base].id, ilvl, "magic")
    pool = eligible_pool(real_gd, item)
    counts = assumption("magic_mod_count")["value"]
    hit = lambda p: sum(e.probability for e in p if text in e.mod.text)  # noqa: E731
    second = sum(e.probability * hit(eligible_pool(real_gd, item.with_(explicits=(ModInstance(e.mod.id),)))) for e in pool if text not in e.mod.text)
    assert 1 / (hit(pool) + counts["2"] / sum(counts.values()) * second) == pytest.approx(published, rel=0.01)


CLUSTER = """Item Class: Jewels
Rarity: Normal
Large Cluster Jewel
--------
Item Level: 84
--------
Adds 8 Passive Skills (enchant)
2 Added Passive Skills are Jewel Sockets (enchant)
Added Small Passive Skills grant: 12% increased Damage with Bows (enchant)
Added Small Passive Skills grant: 12% increased Damage Over Time with Bow Skills (enchant)
--------
Place into an allocated Large Jewel Socket on the Passive Skill Tree. Added passives do not interact with jewel radius. Right click to remove from the Socket.
"""


def test_cluster_jewel_type_decides_the_notables(real_gd):
    parsed = ItemParser(real_gd).parse(CLUSTER)
    assert parsed.base_name == "Large Cluster Jewel (Bow Damage)" and not parsed.mods and not parsed.warnings
    bow = real_gd.bases[parsed.base_id]
    assert bow.game_name == "Large Cluster Jewel"
    pool = lambda name: {e.mod.id for e in eligible_pool(real_gd, ItemState(real_gd.bases_by_name[name].id, 84, "rare"))}  # noqa: E731
    only_bow = pool(bow.name) - pool("Large Cluster Jewel (Spell Damage)")
    assert any("Notable" in m for m in only_bow)
    assert not real_gd.bases_by_name["Large Cluster Jewel"].craftable


def test_bases_with_tags_missing_in_the_export(real_gd):
    blade = real_gd.bases_by_name["Ghostflame Blade"]
    assert any("deepwater_sword" in dict(e.mod.spawn_weights) for e in eligible_pool(real_gd, ItemState(blade.id, 86, "rare")))


def test_bases_whose_implicit_changes_crafting(real_gd):
    """Focused/Simplex Amulets and the Cogwork family change the number of affixes, breach rings and
    kinetic wands refuse some modifiers, and the Astrolabe Amulet has every influence."""
    def view(name, rarity="rare"):
        return ItemView(real_gd, ItemState(real_gd.bases_by_name[name].id, 86, rarity))

    slots = {n: (view(n).open_slots("prefix"), view(n).open_slots("suffix")) for n in
             ("Focused Amulet", "Simplex Amulet", "Cogwork Ring", "Ratcheting Ring", "Onyx Amulet")}
    assert slots == {"Focused Amulet": (2, 1), "Simplex Amulet": (1, 2), "Cogwork Ring": (2, 4), "Ratcheting Ring": (0, 6), "Onyx Amulet": (3, 3)}
    assert view("Focused Amulet", "magic").open_slots("suffix") == 1
    tags = {t for e in eligible_pool(real_gd, view("Cryonic Ring").item) for t in e.mod.implicit_tags}
    assert "cold" in tags and not tags & {"fire", "lightning", "physical", "chaos"}
    assert not any("caster" in e.mod.implicit_tags for e in eligible_pool(real_gd, view("Kinetic Wand").item))
    astro = apply(real_gd, view("Astrolabe Amulet").item, "harvest_reforge_influence", random.Random(1))
    assert len(astro.explicits) >= 4
    with pytest.raises(InvalidAction, match="influenced"):
        apply(real_gd, astro, "harvest_add_remove", random.Random(1), tag="life")


def test_spreadsheet_crafts_match_the_game_data(real_gd):
    """Crafts marked as working (or working with changes) may only use things that exist in this patch."""
    import json
    from collections import Counter
    from pathlib import Path

    know = Path(__file__).parents[1] / "poeci" / "knowledge"
    sheet = json.loads((know / "guides.json").read_text(encoding="utf-8"))["sheet"]["crafts"]
    beasts = {b for c in json.loads((know / "craft_catalogue.json").read_text(encoding="utf-8"))["beasts"] for b in c["beasts"]}
    known = beasts | set(real_gd.bases_by_name) | set(real_gd.essences_by_name) | set(real_gd.fossils_by_name)
    assert set(Counter(c["viability"] for c in sheet)) == {"works", "changed", "gone", "unclear"} and len(sheet) == 42
    for c in sheet:
        assert set(c["uses"]) <= known, (c["name"], set(c["uses"]) - known)
        if c["base"]:
            item = ItemState(real_gd.bases_by_name[c["base"]].id, 86, "rare", influences=frozenset(c["influences"]))
            texts = [e.mod.text for e in eligible_pool(real_gd, item)]
            missing = [m for m in c["mods"] if not any(m in t for t in texts)]
            assert not missing, (c["name"], missing)


def test_carrion_slippers_onslaught_line_is_a_corrupted_implicit(real_gd):
    """A user's boots: 13% Onslaught on kill cannot be a boots affix; only the Vaal implicit has that range."""
    text = ("Item Class: Boots\nRarity: Rare\nCarrion Slippers\nShagreen Boots\n--------\nItem Level: 85\n--------\n"
            "23% increased Cooldown Recovery Rate of Travel Skills (implicit)\n6% increased Action Speed (implicit)\n--------\n"
            "+13% chance to Suppress Spell Damage\n75% increased Evasion Rating\n+121 to maximum Life\n+36% to Lightning Resistance\n"
            "30% increased Movement Speed\n13% chance to gain Onslaught for 4 seconds on Kill\n"
            "+15% to Cold and Chaos Resistances (crafted)\n--------\nSearing Exarch Item\nEater of Worlds Item\n")
    p = ItemParser(real_gd).parse(text)
    assert [o["mod_id"] for o in p.others] == ["V2ChanceToGainOnslaughtOnKillCorrupted_"]
    assert p.exarch and "Presence" not in p.exarch and p.eater and "Presence" not in p.eater
    assert p.to_item_state() is not None
