import json
import re
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from poeci.api import app as app_module
from poeci.api.app import create_app
from poeci.engine.actions import ACTIONS
from poeci.knowledge import catalogue, importer
from poeci.knowledge.gamedata import GameData

RECIPE = {"name": "Ring from Reddit", "base": "Test Ring", "item_level": 84, "source_url": "https://example.org/post",
          "wants": [{"mod_type": "FireResistance", "max_tier": 2}],
          "steps": [{"action": "alchemy"}, {"action": "chaos", "repeat": "until_wanted"}]}


def test_hand_kept_lists_are_complete():
    assert len(catalogue.LISTS["beasts"]) == 78 and len(catalogue.LISTS["harvest"]) == 73
    engines = {r["engine"] for r in catalogue.LISTS["beasts"] + catalogue.LISTS["harvest"]} - {None}
    assert engines <= set(ACTIONS)


def test_harvest_costs_match_the_simulator():
    from poeci.engine.recipe import HARVEST
    names = HARVEST["_lifeforce"]
    for table, prefix in (("reforge", "Reforge a Rare item with random modifiers, including"), ("add_remove", "Add a new")):
        simulated = sorted(str(sorted((names[k], v) for k, v in c.items())) for c in HARVEST[table].values())
        listed = sorted(str(sorted(r["cost"].items())) for r in catalogue.LISTS["harvest"] if r["text"].startswith(prefix))
        assert simulated == listed


def test_every_bench_option_is_listed(real_gd):
    rows = catalogue.rows(real_gd)
    assert sum(r["group"] == "Bench" for r in rows) == len(real_gd.bench_options)
    assert all(r["text"] for r in rows)
    ring = catalogue.rows(real_gd, "Ring")
    assert 0 < sum(r["group"] == "Bench" for r in ring) < len(real_gd.bench_options)
    assert any(r["group"] == "Essence" and r["cost"] == {"Deafening Essence of Greed": 1} and "Life" in r["text"] for r in ring)


@pytest.mark.realdata
def test_every_bench_craft_says_where_it_is_unlocked(real_gd):
    rows = catalogue.rows(real_gd)
    bench = [r for r in rows if r["group"] == "Bench"]
    assert len(bench) == len(real_gd.bench_options) and all(r["unlock"] for r in bench)
    white = next(r for r in bench if r["text"] == "All sockets white")
    assert white["cost"] == {"Orb of Scouring": 1} and white["unlock"] == "The Mines Level 1"
    assert {r["affix"] for r in bench} == {"prefix", "suffix", ""}
    assert len([r for r in rows if r["group"] == "Map"]) == 18


@pytest.mark.realdata
def test_handbook_and_shopping_data(real_gd):
    guides = json.loads((Path(catalogue.__file__).parent / "guides.json").read_text(encoding="utf-8"))
    known = {b.name for b in real_gd.bases.values()} | {b for r in catalogue.LISTS["beasts"] for b in r["beasts"]}
    assert not {e["icon"] for e in guides["handbook"]["entries"]} - known - {""}
    affixes = {m.name for m in real_gd.mods.values()}
    for c in guides["sheet"]["crafts"]:
        assert c["tab"] and c["finished"]
        assert c["trade"] and all(name and re.fullmatch(r"\w{8,12}", sid) for name, sid in c["trade"]), c["name"]
        for s in c.get("stash_search", []):
            assert len(s) <= 250 and not set(re.findall(r"\^([^|\"]+)", s)) - affixes, (c["name"], s)


def test_catalogue_warns_after_a_patch(gd, conn, monkeypatch):
    c = TestClient(create_app(gd, conn))
    assert c.get("/api/catalogue").json()["hand_kept_lists_current"]
    monkeypatch.setitem(catalogue.LISTS, "reviewed_for_patch", "3.29")
    assert not c.get("/api/catalogue").json()["hand_kept_lists_current"]


def test_plan_tries_player_recipes_on_the_users_item(gd, conn):
    c = TestClient(create_app(gd, conn))
    c.post("/api/recipes", json=RECIPE)
    c.post("/api/recipes", json={**RECIPE, "name": "Other mods", "wants": [{"mod_type": "Strength"}]})
    c.post("/api/recipes", json={**RECIPE, "name": "Fractured", "wants": [{"mod_type": "FireResistance", "fractured": True}, {"mod_type": "Strength"}]})
    body = {"base": "Test Ring", "wants": [{"mod_type": "FireResistance"}, {"mod_type": "ColdResistance", "bench": True}], "budget_s": 0.2}
    r = c.post("/api/plan", json=body).json()
    tried = {s["name"]: s["tried"] for s in r["similar_recipes"]}
    assert tried == {"Ring from Reddit": True, "Fractured": False}
    route = next(x for x in r["routes"] if x["name"].startswith("Player recipe: Ring from Reddit"))
    assert route["successes"] > 0 and "Cold Resistance" in route["steps"][-1]


@pytest.fixture()
def market(monkeypatch):
    monkeypatch.setattr(app_module.poeninja.PoeNinja, "fetch", lambda self, league, category, *a, **k: 1)
    monkeypatch.setattr(app_module.patchnotes, "fetch", lambda: NOTES)


NOTES = app_module.patchnotes.parse("""
<div class="title"> <a href="/forum/view-thread/4021247">3.30.0e Patch Notes</a></div> x <span class="post_date">, Nov 30, 2026</span>
<div class="title"> <a href="/forum/view-thread/4019056">3.30.0d Hotfix 3</a></div> x <span class="post_date">, Nov 23, 2026</span>""")


def test_new_patch_notes_are_reported_until_read(gd, conn, market, monkeypatch):
    assert [n["id"] for n in NOTES] == [4021247, 4019056] and NOTES[1]["date"] == "Nov 23, 2026"
    c = TestClient(create_app(gd, conn))
    monkeypatch.setattr(importer, "fetch_remote_version", lambda client=None: gd.version)
    c.post("/api/updates/run")
    s = c.get("/api/status").json()
    assert [n["title"] for n in s["patch_notes"]["new"]] == ["3.30.0e Patch Notes"] and not s["patch_notes"]["newer_patches"]
    assert c.post("/api/patch-notes/seen").json()["new"] == []
    NOTES.insert(0, {"id": 4030000, "title": "3.31.0 Patch Notes", "date": "", "url": "u"})
    try:
        c.post("/api/updates/run")
        s = c.get("/api/status").json()
    finally:
        NOTES.pop(0)
    assert [n["id"] for n in s["patch_notes"]["new"]] == [4030000] and s["patch_notes"]["newer_patches"] == ["3.31"]
    assert any("New patch 3.31" in w for w in s["warnings"])


def test_update_installs_new_data_and_reports_problems(gd, conn, market, monkeypatch):
    c = TestClient(create_app(gd, conn))
    c.post("/api/settings", json={"league": "Covens"})
    monkeypatch.setattr(importer, "fetch_remote_version", lambda client=None: gd.version)
    assert c.post("/api/updates/run").json()["problems"] == []

    class Newer:
        version = "3.31.0.1"
        summary = staticmethod(dict)
    monkeypatch.setattr(importer, "fetch_remote_version", lambda client=None: "3.31.0.1")
    monkeypatch.setattr(importer, "install_latest", Newer)
    assert "installed game data 3.31.0.1" in c.post("/api/updates/run").json()["done"]
    s = c.get("/api/status").json()
    assert s["imported_game_data"] == "3.31.0.1" and not s["rules_verified_for_current_data"]

    def offline(client=None):
        raise OSError("offline")
    monkeypatch.setattr(importer, "fetch_remote_version", offline)
    assert c.post("/api/updates/run").json()["problems"] == ["could not reach the game-data source"]


def test_unreadable_new_data_is_put_aside(snapshot_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(importer.config, "SNAPSHOT_DIR", tmp_path)
    shutil.copytree(snapshot_dir, tmp_path / "3.30.0.1")
    shutil.copytree(snapshot_dir, tmp_path / "3.31.0.1")
    (tmp_path / "3.31.0.1" / "mods.json").write_text("{}")
    monkeypatch.setattr(importer, "import_snapshot", lambda **k: tmp_path / "3.31.0.1")
    with pytest.raises(ValueError):
        importer.install_latest()
    assert GameData.from_dir(importer.latest_snapshot()).version == "3.30.0.1"


def test_update_adds_files_an_older_snapshot_lacks(snapshot_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(importer.config, "SNAPSHOT_DIR", tmp_path)
    shutil.copytree(snapshot_dir, tmp_path / "3.30.0.1")
    (tmp_path / "3.30.0.1" / "manifest.json").write_text('{"game_version": "3.30.0.1", "files": {}}')
    monkeypatch.setattr(importer, "fetch_remote_version", lambda client=None: "3.30.0.1")
    before = (tmp_path / "3.30.0.1" / "mods.json").read_text()

    def fake_get(self, url, **k):
        return importer.httpx.Response(200, content=b"{}", request=importer.httpx.Request("GET", url))
    monkeypatch.setattr(importer.httpx.Client, "get", fake_get)
    assert "cluster_jewels.json" in importer.missing_files("3.30.0.1")
    importer.install_latest()
    assert importer.missing_files("3.30.0.1") == [] and (tmp_path / "3.30.0.1" / "mods.json").read_text() == before
