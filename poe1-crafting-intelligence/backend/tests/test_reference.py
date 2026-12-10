from fastapi.testclient import TestClient

from poeci.api.app import create_app
from poeci.knowledge import parts


def test_base_reference_lists_limits(gd, conn):
    r = TestClient(create_app(gd, conn)).get("/api/base-reference", params={"q": "test ring"}).json()
    ring = next(b for b in r["bases"] if b["name"] == "Test Ring")
    assert (ring["prefixes"], ring["suffixes"]) == (3, 3) and ring["top_tier_ilvl"] > 0 and ring["mods"] > 0
    assert set(ring) >= {"requires", "stats", "implicits", "influences", "blocked", "drop_level", "icon"}
    assert "HiddenItem" not in r["classes"]


def test_recipe_parts_and_labels():
    recipe = {"base": "Hubris Circlet", "steps": [{"action": "alchemy", "params": {}}, {"action": "fossil", "params": {"fossil_names": ["Dense Fossil"]}},
                                                   {"action": "bench_craft", "params": {"mod_id": "x"}}, {"action": "fossil", "params": {"fossil_names": ["Dense Fossil"]}}]}
    got = parts.recipe_parts(recipe)
    assert got == [["base", "Hubris Circlet"], ["currency", "Orb of Alchemy"], ["fossil", "Dense Fossil"], ["bench", "Crafting bench"]]
    assert parts.labels([k for k, _ in got]) == ["fossil", "bench"]  # a bench craft is not always a meta-mod
    assert parts.labels([], "Spam Deafening Essence, then bench Prefixes Cannot Be Changed") == ["essence", "metamods"]
    assert [parts.kind_of(n) for n in ("Black Mórrigan", "Veiled Chaos Orb", "Orb of Annulment", "Sinistral Catalyst")] == ["beast", "veiling", "currency", "catalyst"]
