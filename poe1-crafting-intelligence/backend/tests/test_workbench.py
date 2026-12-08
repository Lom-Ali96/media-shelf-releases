"""Craft tab: click-to-craft on one item."""
import random

import pytest
from fastapi.testclient import TestClient

from poeci.api.app import create_app
from poeci.engine import workbench
from poeci.engine.actions import InvalidAction
from poeci.engine.item import ItemState, ItemView, ModInstance

from .conftest import RING

ADVANCED = """Item Class: Rings
Rarity: Magic
Virile Test Ring of the Brute
--------
Item Level: 84
--------
{ Prefix Modifier "Virile" (Tier: 1) — Life }
+109(100-114) to maximum Life
{ Suffix Modifier "of the Brute" (Tier: 1) — Attribute }
+9(8-12) to Strength
"""


@pytest.fixture()
def client(gd, conn):
    return TestClient(create_app(gd, conn))


def post(client, **body):
    r = client.post("/api/craft", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_click_through_a_craft(client):
    s = post(client, base="Test Ring", item_level=84)
    assert s["view"]["rarity"] == "normal" and not s["view"]["mods"]
    states = {a["id"]: a for a in s["view"]["actions"]}
    assert states["alchemy"]["state"] == "now" and states["chaos"]["state"] == "no" and "rare" in states["chaos"]["reason"]
    assert states["essence"]["state"] == "choice" and states["essence"]["options"]
    s = post(client, item=s["item"], do="action", action="alchemy")
    assert s["view"]["rarity"] == "rare" and s["used"] == {"Orb of Alchemy": 1} and s["uses"] == 1
    assert all("(" not in m["text"] for m in s["view"]["mods"])  # rolled values, not ranges


def test_repeat_until_enough_wanted_mods(client):
    s = post(client, base="Test Ring")
    s = post(client, item=s["item"], do="action", action="alchemy")
    wants = [{"mod_type": "IncreasedLife", "max_tier": 1}, {"mod_type": "Strength"}]
    s = post(client, item=s["item"], do="action", action="chaos", wants=wants, at_least=2)
    assert s["reached"] and s["view"]["wanted_hit"] == 2 and s["used"]["Chaos Orb"] == s["uses"]
    r = client.post("/api/craft", json={"item": s["item"], "do": "action", "action": "chaos", "at_least": 1})
    assert r.status_code == 422  # nothing to wait for


def test_build_an_item_by_hand(client):
    s = post(client, base="Test Ring")
    s = post(client, item=s["item"], do="add", mod_id="Life3")
    assert s["view"]["rarity"] == "magic"
    s = post(client, item=s["item"], do="add", mod_id="Spell1")  # second prefix: needs a rare item
    assert s["view"]["rarity"] == "rare" and len(s["view"]["mods"]) == 2
    assert client.post("/api/craft", json={"item": s["item"], "do": "add", "mod_id": "Life1"}).status_code == 422  # same group
    assert client.post("/api/craft", json={"item": s["item"], "do": "add", "mod_id": "EssLife"}).status_code == 422
    s = post(client, item=s["item"], do="fracture", index=0)
    assert s["view"]["mods"][0]["fractured"]
    s = post(client, item=s["item"], do="remove", index=1)
    assert [m["mod_id"] for m in s["view"]["mods"]] == ["Life3"]


def test_pasted_item_keeps_its_values(client):
    s = post(client, item_text=ADVANCED)
    assert {m["text"] for m in s["view"]["mods"]} == {"+109 to maximum Life", "+9 to Strength"}


def test_impossible_items_and_options_are_refused(client, gd):
    good = workbench.to_json(ItemState(RING, 84, "magic", (ModInstance("Life1", (5,)),)))
    for change in ({"base_id": "nope"}, {"rarity": "unique"}, {"influences": ["sun"]}, {"explicits": [{"mod_id": "nope"}]},
                   {"explicits": [{"mod_id": "Life1"}, {"mod_id": "Spell1"}]}, {"exarch": "nope"}):
        with pytest.raises(InvalidAction):
            workbench.from_json(gd, good | change)
        assert client.post("/api/craft", json={"item": good | change}).status_code == 422
    for action, params in (("nope", {}), ("essence", {}), ("essence", {"essence_name": ["x"]}), ("eldritch_currency", {"side": "exarch", "tier": "x"})):
        assert client.post("/api/craft", json={"item": good, "do": "action", "action": action, "params": params}).status_code == 422


def test_values_and_text_agree_for_every_rollable_mod(real_gd):
    rng = random.Random(3)
    for m in real_gd.mods.values():
        if not m.is_affix or m.domain not in ("item", "flask", "jewel", "abyss_jewel", "affliction_jewel", "crafted"):
            continue
        low = workbench.show(m, tuple(lo for _, lo, _hi in m.stats))
        ranges = workbench._RANGE.findall(m.text)
        if ranges and low != m.text:
            assert low == workbench._RANGE.sub(lambda r: r.group(1), m.text), m.text
            values = tuple(rng.randint(lo, hi) for _, lo, hi in m.stats)
            assert "(" not in workbench.show(m, values) or "(" in workbench._RANGE.sub("", m.text)
    chill = next(m for m in real_gd.mods.values() if "(49-45)% less Duration" in m.text)
    assert "49% less Duration" in workbench.show(chill, (1, -49))


def test_harvest_influence_reforge(real_gd):
    from poeci.engine.actions import _influence_pool, apply
    from poeci.engine.recipe import cost_of
    b = real_gd.bases_by_name["Hubris Circlet"]
    item = apply(real_gd, ItemState(b.id, 86, influences=frozenset({"hunter"})), "alchemy", random.Random(1))
    influence = {e.mod.id for e in _influence_pool(real_gd, item.with_(explicits=()))}
    for seed in range(20):
        out = apply(real_gd, item, "harvest_reforge_influence", random.Random(seed))
        assert influence & {m.mod_id for m in out.explicits} and ItemView(real_gd, out).count("prefix") <= 3
    assert cost_of(real_gd, "harvest_reforge_influence", {}, item)["Primal Crystallised Lifeforce"] == 5000
    with pytest.raises(InvalidAction):
        apply(real_gd, item.with_(influences=frozenset()), "harvest_reforge_influence", random.Random(1))
