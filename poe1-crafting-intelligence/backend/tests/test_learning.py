"""Learning from your crafts: the correction moves slowly with few crafts and is kept per method."""
import math

from fastapi.testclient import TestClient

from poeci.api.app import create_app
from poeci.engine import learning
from poeci.storage import db


def test_one_craft_moves_the_estimate_only_a_little():
    r = learning.record([4.0])
    assert r["n"] == 1 and math.isclose(r["factor"], 4 ** (1 / 3)) and r["low"] is None  # prior of 2 matching crafts
    many = learning.record([2.0] * 30)
    assert 1.9 < many["factor"] < 2.0 and many["low"] <= many["factor"] <= many["high"]
    assert learning.record([]) is None


def test_record_per_method_and_overall_fallback():
    rows = [{"method": "Chaos Orb", "predicted_chaos": 100, "actual_chaos": 200}] * 3 + [{"method": "Fossil", "predicted_chaos": None, "actual_chaos": 50}]
    learn = learning.learned(rows)
    assert learning.correction(learn, "Chaos Orb")["based_on"] == "Chaos Orb"
    assert learning.correction(learn, "Essence")["based_on"] == "all your crafts"  # 3 crafts: enough for the overall record
    assert "Fossil" not in learn["methods"]  # no estimate: kept, but teaches nothing


def test_log_results_and_routes_carry_your_record(gd, tmp_path):
    from poeci.api import app as appmod
    from poeci.engine.planner import Route
    conn = db.connect(tmp_path / "t.sqlite3")
    c = TestClient(create_app(game_data=gd, conn=conn))
    body = {"label": "Chaos spam", "method": "Chaos Orb", "base": "Spine Bow", "predicted_chaos": 100, "actual_chaos": 300}
    rid = c.post("/api/crafts/results", json=body).json()["id"]
    assert c.post("/api/crafts/results", json={**body, "actual_chaos": 0}).status_code == 422
    got = c.get("/api/crafts/results").json()
    assert got["results"][0]["finished"] is True and got["learned"]["methods"]["Chaos Orb"]["n"] == 1
    route = Route("r", [], 10, 5, (0.3, 0.7), {"Chaos Orb": 50.0}, None, None, [])
    priced = appmod._price_routes(conn, "", [route])[0]
    assert priced["method"] == "Chaos Orb" and priced["your_record"]["n"] == 1 and priced["your_record"]["chaos"] is None  # no league: no price
    c.delete(f"/api/crafts/results/{rid}")
    assert c.get("/api/crafts/results").json()["results"] == []
