import random

import pytest

from poeci.engine.actions import InvalidAction, apply, dominant_side, eldritch_pool
from poeci.engine.planner import Want, plan_routes
from poeci.engine.workbench import describe
from poeci.engine.item import ItemState, ItemView, ModInstance
from poeci.engine.recipe import cost_of
from poeci.parsing.clipboard import ItemParser

from .conftest import RING


def rare(*mods, **kw):
    return ItemState(RING, 84, "rare", tuple(ModInstance(m, (1,)) for m in mods), **kw)


def test_influence_exalt_adds_influence_and_its_mod(gd):
    out = apply(gd, rare("Life3"), "influence_exalt", random.Random(1), influence="shaper")
    assert out.influences == frozenset({"shaper"}) and out.explicits[-1].mod_id == "ShaperCrit"
    with pytest.raises(InvalidAction, match="already influenced"):
        apply(gd, out, "influence_exalt", random.Random(1), influence="hunter")
    with pytest.raises(InvalidAction, match="no hunter modifier"):  # test data has no hunter mods
        apply(gd, rare("Life3"), "influence_exalt", random.Random(1), influence="hunter")
    assert cost_of(gd, "influence_exalt", {"influence": "shaper"}, out) == {"Shaper's Exalted Orb": 1}


def test_eldritch_currency_dominance_exalt_and_annul(gd):
    r = random.Random(2)
    item = apply(gd, rare("Life3", "Cold1"), "eldritch_currency", r, side="exarch", tier=3)
    assert item.exarch == "ExarchSpeedEldritchImplicit3" and dominant_side(item) == "exarch"
    item = apply(gd, item, "eldritch_currency", r, side="eater", tier=2)
    assert item.eater == "EaterLifeEldritchImplicit2" and dominant_side(item) == "exarch"  # tier 3 beats 2
    v = ItemView(gd, apply(gd, item, "eldritch_exalted", r))
    assert v.count("prefix") == 2  # Exarch dominant -> a prefix was added
    assert ItemView(gd, apply(gd, item, "eldritch_annulment", r)).count("prefix") == 0
    assert dominant_side(rare("Life3", exarch="ExarchSpeedEldritchImplicit1", eater="EaterLifeEldritchImplicit2")) == "eater"
    tie = rare("Life3", exarch="ExarchSpeedEldritchImplicit3", eater="EaterLifeEldritchImplicit3")
    assert dominant_side(tie) is None  # equal tiers: undocumented, so no side is assumed
    with pytest.raises(InvalidAction, match="dominant"):
        apply(gd, tie, "eldritch_annulment", r)
    with pytest.raises(InvalidAction, match="dominant"):
        apply(gd, rare("Life3"), "eldritch_exalted", r)  # no Eldritch implicit at all
    with pytest.raises(InvalidAction, match="Shaper, Elder or conqueror"):
        apply(gd, rare("Life3", influences=frozenset({"shaper"})), "eldritch_currency", r, side="exarch", tier=1)
    with pytest.raises(InvalidAction, match="cannot be influenced"):
        apply(gd, item, "influence_exalt", r, influence="shaper")
    assert cost_of(gd, "eldritch_currency", {"side": "eater", "tier": 4}, item) == {"Exceptional Eldritch Ichor": 1}


def test_parser_reads_eldritch_implicits(gd):
    text = ("Item Class: Rings\nRarity: Rare\nDoom Loop\nTest Ring\n--------\nItem Level: 84\n--------\n"
            "7% increased Movement Speed (implicit)\n+20 to maximum Life (implicit)\n--------\n+45 to maximum Life\n")
    p = ItemParser(gd).parse(text)
    assert (p.exarch, p.eater) == ("ExarchSpeedEldritchImplicit3", "EaterLifeEldritchImplicit2")
    assert p.to_item_state().exarch == "ExarchSpeedEldritchImplicit3"


def test_corrupted_implicit_line_does_not_block_the_item(gd):
    text = ("Item Class: Rings\nRarity: Rare\nDoom Loop\nTest Ring\n--------\nItem Level: 84\n--------\n"
            "7% increased Movement Speed (implicit)\n--------\n+45 to maximum Life\n"
            "13% chance to gain Onslaught for 4 seconds on Kill\n")
    p = ItemParser(gd).parse(text)
    assert [o["mod_id"] for o in p.others] == ["CorruptOnslaught"] and p.others[0]["source"] == "corrupted implicit (Vaal Orb)"
    assert [m.mod_id for m in p.mods] == ["Life2"]
    assert any("does not say Corrupted" in w for w in p.warnings)
    item = p.to_item_state()
    assert item is not None and item.extra_implicits == ("CorruptOnslaught",)
    listed = {x["source"]: x["label"] for x in describe(gd, item)["implicit_list"]}
    assert listed["corrupted"] == "Corrupted implicit (Vaal Orb)" and "Grand (tier 3 of 6)" in listed["exarch"]


def test_eldritch_stage_uses_exact_odds_without_boss_presence_mods(gd):
    item = ItemState(RING, 84)
    assert [m.id for m, _ in eldritch_pool(gd, item, "exarch", 3)] == ["ExarchSpeedEldritchImplicit3"]
    routes = plan_routes(gd, RING, 84, [Want("IncreasedLife", 3), Want("ExSpeed", 3, implicit=True)], budget_s=0.2)
    assert routes and all(r.steps[0].startswith("Grand Eldritch Ember until the implicit '7% increased Movement Speed'") for r in routes)
    assert all(r.expected_units is None or r.expected_units["Grand Eldritch Ember"] == 1 for r in routes)  # p = 1: no presence twin
    with pytest.raises(InvalidAction, match="Shaper, Elder or conqueror"):
        plan_routes(gd, RING, 84, [Want("IncreasedLife", 3), Want("ExSpeed", 3, implicit=True)], influences=frozenset({"shaper"}))
