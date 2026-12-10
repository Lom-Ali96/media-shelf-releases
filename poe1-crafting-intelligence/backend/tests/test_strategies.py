"""Strategies tab: saved plans, the atlas tree with its official link, and the act route."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from poeci.api.app import STRATEGIES, create_app
from poeci.knowledge import act_route, atlas
from poeci.storage import db


@pytest.fixture()
def client(gd, tmp_path):
    return TestClient(create_app(game_data=gd, conn=db.connect(tmp_path / "t.sqlite3")))


def test_save_change_and_delete_a_strategy(client):
    body = {"category": "farming", "name": "Legion", "nodes": ["1", "2"], "cost_chaos": 90, "return_chaos": 200, "minutes": 4}
    sid = client.post("/api/strategies", json=body).json()["id"]
    assert client.post("/api/strategies", json={**body, "id": sid, "name": "Legion 8/8"}).json()["id"] == sid
    saved = client.get("/api/strategies").json()["saved"]
    assert [(s["name"], s["nodes"], s["minutes"]) for s in saved] == [("Legion 8/8", ["1", "2"], 4)]
    client.delete(f"/api/strategies/{sid}")
    assert client.get("/api/strategies").json()["saved"] == []
    assert client.post("/api/strategies", json={**body, "id": sid}).status_code == 404
    for bad in ({"category": "x"}, {"name": ""}, {"source_url": "javascript:alert(1)"}, {"minutes": 0}):
        assert client.post("/api/strategies", json={**body, **bad}).status_code == 422


def test_act_route_is_fully_readable():
    acts = act_route.route()
    texts = [t for a in acts for s in a["steps"] for t in (s["text"], *s["hints"])]
    assert len(acts) == 10 and len(texts) > 400
    assert not [t for t in texts if re.search(r"[{}|#]|\b[12]_\d+_|a\d+q\d", t)]
    assert acts[0]["steps"][0]["text"] == "Find and kill Hillock"
    assert {w.lstrip("!") for a in acts for s in a["steps"] for w in s["when"]} == {
        "LEAGUE_START", "LIBRARY", "BANDIT_KILL", "BANDIT_ALIRA", "BANDIT_KRAITYN", "BANDIT_OAK"}


@pytest.mark.realdata
def test_atlas_tree_and_official_link(real_gd):
    tree = atlas.layout(real_gd)
    nodes = {n["id"]: n for n in tree["nodes"]}
    assert tree["points"] == 150 and len(nodes) > 900 and not any("[" in s for n in tree["nodes"] for s in n["stats"])
    reached, todo = set(), [tree["start"]]
    while todo:
        n = todo.pop()
        if n not in reached:
            reached.add(n)
            todo += nodes[n]["links"]
    assert reached == set(nodes)  # every passive can be reached from the centre
    some = sorted(nodes[tree["start"]]["links"])
    link = atlas.encode(real_gd, some)
    assert link.count("/") == 4  # with a version number in the address the official site answers 404
    assert sorted(atlas.decode(real_gd, link)["nodes"]) == some
    assert atlas.decode(real_gd, atlas.encode(real_gd, []))["nodes"] == []
    for bad in ("https://poeplanner.com/a/abc", "hello", "https://www.pathofexile.com/fullscreen-atlas-skill-tree/3.30.0/AAAABgAAZQ=="):
        with pytest.raises(atlas.BadLink):
            atlas.decode(real_gd, bad)


@pytest.mark.realdata
def test_starter_strategies_use_things_that_exist(real_gd):
    info = json.loads(STRATEGIES.read_text(encoding="utf-8"))
    names = {n for s in info["starters"] for n in s["uses"]} | {r[0] for r in info["threads"]["rows"]} | {r[1] for r in info["bosses"]["rows"]}
    assert names <= set(real_gd.bases_by_name)
    text = " ".join(f"{n['name']} {' '.join(n['stats'])}" for n in atlas.layout(real_gd)["nodes"]).lower()
    assert all(s["tree_search"] in text for s in info["starters"])


def test_favourite_trees_come_first_and_survive_saving(client):
    a = client.post("/api/strategies", json={"category": "farming", "name": "A", "nodes": ["1"]}).json()["id"]
    b = client.post("/api/strategies", json={"category": "atlas", "name": "B"}).json()["id"]
    assert client.put(f"/api/strategies/{a}/favourite", json={"favourite": True}).json()["favourite"]
    assert client.put("/api/strategies/999/favourite", json={"favourite": True}).status_code == 404
    client.post("/api/strategies", json={"id": a, "category": "farming", "name": "A2", "nodes": ["1"], "favourite": True})
    saved = client.get("/api/strategies").json()["saved"]
    assert [(s["id"], s["favourite"]) for s in saved] == [(a, True), (b, False)]
