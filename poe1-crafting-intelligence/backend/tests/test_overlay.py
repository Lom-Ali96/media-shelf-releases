import subprocess

from fastapi.testclient import TestClient

from poeci.api.app import create_app
from poeci.engine.advisor import check_item
from poeci.engine.item import ItemState, ModInstance
from poeci.engine.planner import Want
from poeci.engine.recipe import recipe_from_json
from poeci.engine.simulate import ModRequirement

from .conftest import RING


def rare(*ids):
    return ItemState(RING, 84, "rare", tuple(ModInstance(i) for i in ids))


def test_verdicts(gd):
    wants = [Want("IncreasedLife", 1), Want("FireResistance", 1)]
    done = check_item(gd, rare("Life3", "Fire2"), wants)
    assert done["verdict"] == "done" and done["open_prefixes"] == 2
    r = check_item(gd, rare("Life1"), wants)
    assert [m["state"] for m in r["mods"]] == ["low tier", "missing"] and r["verdict"] == "go on" and "Exalted Orb" in r["next"]
    bench = [Want("IncreasedLife", 1), Want("ColdResistance", 99, bench=True)]
    assert "Bench craft: +(16-20)% to Cold" in check_item(gd, rare("Life3"), bench)["next"]
    assert "no open suffix" in check_item(gd, rare("Life3", "Fire1", "Str1", "ShaperCrit"), bench)["next"]


def test_recipe_advice_names_the_next_step(gd):
    wants = [Want("IncreasedLife", 1), Want("FireResistance", 1)]
    recipe = recipe_from_json("x", [
        {"action": "chaos", "repeat": "until_mods", "mods": ["IncreasedLife"]},
        {"action": "bench_craft", "params": {"mod_id": "XMasterItemGenerationCannotChangePrefixes"}},
        {"action": "scouring"},
        {"action": "exalted", "repeat": "until_mods", "mods": ["FireResistance"]},
    ], [ModRequirement(w.mod_type, w.max_tier) for w in wants])
    assert check_item(gd, rare("Str1"), wants, recipe)["next"].startswith("Step 1")
    after = check_item(gd, rare("Life3", "Str1"), wants, recipe)["next"]
    assert "If not done yet, step 2" in after and "Step 4: Exalted Orb" in after


def test_api_sets_goal_and_checks(gd, conn, monkeypatch):
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: started.append(a) or type("P", (), {"poll": lambda self: None})())
    c = TestClient(create_app(gd, conn))
    text = "Item Class: Rings\nRarity: Rare\nDoom Loop\nTest Ring\n--------\nItem Level: 84\n--------\n{ Suffix Modifier \"of the Magma\" (Tier: 1) }\n+43(42-45)% to Fire Resistance"
    assert c.post("/api/overlay/check", json={"text": text}).status_code == 422  # no goal yet
    assert c.get("/api/overlay").json()["mods"] == []
    goal = {"name": "Ring", "base": "Test Ring", "wants": [{"mod_type": "FireResistance", "max_tier": 1}]}
    for _ in range(2):
        assert c.post("/api/overlay", json=goal).status_code == 200
    assert len(started) <= 1  # an open window is reused
    r = c.post("/api/overlay/check", json={"text": text}).json()
    assert r["verdict"] == "done" and r["name"] == "Ring" and r["warning"] == ""
    assert c.post("/api/overlay/check", json={"text": "Item Class: Maps"}).status_code == 422
    shown = c.get("/api/overlay").json()
    assert shown["mods"] == [{"state": "wanted", "text": "+(42-45)% to Fire Resistance or better"}]


def test_screen_text_is_compared_with_the_goal(gd, conn, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: type("P", (), {"poll": lambda self: None})())
    c = TestClient(create_app(gd, conn))
    r = c.post("/api/overlay/screen", json={"lines": ["Test Ring"]}).json()  # no goal yet: only looks for an item to save
    assert r["seen"] == 0 and r["captured"] is None
    c.post("/api/overlay", json={"name": "Ring", "base": "Test Ring", "wants": [
        {"mod_type": "FireResistance", "max_tier": 1}, {"mod_type": "IncreasedLife", "max_tier": 1}, {"mod_type": "ColdResistance", "max_tier": 1}]})
    r = c.post("/api/overlay/screen", json={"lines": ["Test Ring", "+43% to Fire Resistance", "+45 to maximum Life", "+7% to Cld Resstance"]}).json()
    assert [m["state"] for m in r["mods"]] == ["hit", "low tier", "maybe"]
    assert r["mods"][2]["line"] == "+7% to Cld Resstance" and r["seen"] == 3


def test_captured_items_are_saved_and_their_analysis_reported(gd, conn):
    c = TestClient(create_app(gd, conn))
    assert c.get("/api/captures/latest").json() == {"id": 0}
    assert c.post("/api/captures", json={"text": "hello"}).status_code == 422  # not an item
    text = "Item Class: Rings\nRarity: Rare\nDoom Loop\nTest Ring\n--------\nItem Level: 84\n--------\n+43% to Fire Resistance"
    cap = c.post("/api/captures", json={"text": text}).json()
    assert (cap["id"], cap["name"], cap["base"], cap["item_level"], cap["status"]) == (1, "Doom Loop", "Test Ring", 84, "new")
    assert c.post("/api/captures/1/status", json={"status": "done", "note": "1 of 1 modifiers identified"}).json()["status"] == "done"
    assert c.post("/api/captures", json={"text": text}).json()["id"] == 2
    assert c.post("/api/captures/1/status", json={"status": "done"}).status_code == 404  # a newer item came in
    assert c.get("/api/captures/latest").json()["status"] == "new"


def test_screen_reading_saves_a_new_item_once(gd, conn):
    c = TestClient(create_app(gd, conn))
    lines = ["Doom Loop", "Test Ring", "Item Level: 84", "+43% to Fire Resistance"]
    cap = c.post("/api/overlay/screen", json={"lines": lines}).json()["captured"]
    assert cap["source"] == "screen" and cap["base"] == "Test Ring" and cap["name"] == "Doom Loop" and cap["item_level"] == 84
    assert "Rarity: Rare" in cap["text"] and "+43% to Fire Resistance" in cap["text"]
    assert c.post("/api/overlay/screen", json={"lines": lines}).json()["captured"] is None  # still the same tooltip


def test_server_stops_when_the_window_is_gone():
    from poeci.__main__ import stop_when_unused

    class Server:
        should_exit = False
    s = Server()
    stop_when_unused(s, [0.0], idle_s=0.01, tick_s=0.02)  # nobody asked since 0: stops
    assert s.should_exit
