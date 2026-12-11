import base64
import zlib

import pytest
from fastapi.testclient import TestClient

from poeci.api.app import create_app
from poeci.parsing import pob

RING_ITEM = """Rarity: RARE
Doom Loop
Test Ring
Unique ID: abc
Item Level: 84
LevelReq: 60
Implicits: 1
{tags:life}+5 to maximum Life
{range:1}+(40-49) to maximum Life
+43% to Fire Resistance
{crafted}{range:0.5}+(16-20)% to Cold Resistance"""

PB_ITEM = """Rarity: MAGIC
Test Ring of the Brute
Implicits: 0
+10 to Strength"""

XML = f"""<PathOfBuilding><Items activeItemSet="2">
<Item id="1">{RING_ITEM}</Item><Item id="2">{PB_ITEM}</Item><Item id="3">Rarity: RARE
Unused
Test Ring
Implicits: 0</Item>
<ItemSet id="1" title="Leveling (acts 1-5)"><Slot name="Ring 1" itemId="3"/><Slot name="Ring 2" itemId="2"/></ItemSet>
<ItemSet id="2" title="Level 90 endgame"><Slot name="Ring 1" itemId="1"/><Slot name="Ring 2" itemId="2"/><Slot name="Amulet" itemId="0"/></ItemSet>
<ItemSet id="3" title="Swap"><Slot name="Ring 1" itemId="1"/></ItemSet>
</Items><Build level="92" className="Witch" ascendClassName="Necromancer"/>
<Tree><Spec title="Level 30"/><Spec title="Endgame"/></Tree></PathOfBuilding>"""


def code(xml: str) -> str:
    return base64.urlsafe_b64encode(zlib.compress(xml.encode())).decode()


def test_to_clipboard_resolves_ranges_tags_and_implicits():
    text = pob.to_clipboard(RING_ITEM)
    assert text.splitlines()[:3] == ["Rarity: Rare", "Doom Loop", "Test Ring"]
    assert "Item Level: 84" in text
    assert "+5 to maximum Life (implicit)" in text
    assert "+49 to maximum Life\n" in text  # {range:1} -> top of 40-49
    assert "+18% to Cold Resistance (crafted)" in text  # {range:0.5} of 16-20
    assert "Unique ID" not in text


def test_build_keeps_item_sets_and_only_names_clear_stages():
    b = pob.build(code(XML))
    assert b["character"] == {"class": "Necromancer", "level": 92, "tree_specs": ["Level 30", "Endgame"], "skill_sets": []}
    assert [(s["title"], s["stage"], s["level"], s["active"]) for s in b["sets"]] == [
        ("Leveling (acts 1-5)", "Leveling", None, False), ("Level 90 endgame", "Endgame", 90, True), ("Swap", None, None, False)]
    by_id = {e["id"]: e for e in b["items"]}
    assert set(by_id) == {"1", "2", "3"}  # each item once, empty slot skipped
    assert by_id["3"]["stage"] == "Leveling" and by_id["3"]["sets"] == ["1"]
    assert by_id["2"]["stage"] is None and by_id["2"]["sets"] == ["1", "2"]  # used in two stages: you choose
    assert by_id["1"]["stage"] is None  # one of its sets (Swap) names no stage: not guessed
    assert by_id["1"]["item_level_assumed"] is False and by_id["2"]["item_level_assumed"] is True
    assert f"Item Level: {pob.ASSUMED_ITEM_LEVEL}" in by_id["2"]["text"]


@pytest.mark.parametrize("title, stage, level", [
    ("Campaign", "Leveling", None), ("lvl 68 early maps", "Early maps", 68), ("BiS", "Endgame", None),
    ("Level 45", None, 45), ("Maps", None, None), ("early endgame", None, None), ("Set 2", None, None)])
def test_stage_comes_only_from_clear_words(title, stage, level):
    assert pob.stage_of(title) == (stage, level)


@pytest.mark.parametrize("bad, msg", [
    ("https://pobb.in/abc", "does not open links"),
    ("https://poe.ninja/poe1/builds/covens/character/a-1/B", "cannot open poe.ninja links.*Import code for Path of Building"),
    ("elliot1735#2647", "account name"),
    ("not a code!!", "not a Path of Building code"),
    (code("<PathOfBuilding><Items>"), "broken"),
    (code("<PathOfBuilding/>"), "no items"),
    ("<html><body/></html>", "not a Path of Building build"),
    ("  ", "Nothing pasted"),
])
def test_bad_input_gets_a_clear_message(bad, msg):
    with pytest.raises(pob.PobError, match=msg):
        pob.read(bad)


GAME_RING = """Item Class: Rings
Rarity: Rare
Doom Loop
Test Ring
--------
Item Level: 84
--------
+43% to Fire Resistance
"""


def test_saved_build_file_and_pasted_items_are_read():
    assert pob.read(XML)["character"]["class"] == "Necromancer"  # a saved PoB file is plain XML
    r = pob.read(GAME_RING + "\n" + PB_ITEM)  # game text and PoB item text, one after the other
    assert [e["slot"] for e in r["items"]] == ["Item 1", "Item 2"] and r["sets"][0]["title"] == "Pasted items"
    assert r["items"][0]["text"].startswith("Item Class: Rings") and "Item Level: 86" in r["items"][1]["text"]
    assert all(e["stage"] is None for e in r["items"]) and "no character" in r["notes"][0]


def test_decompression_bomb_is_refused(monkeypatch):
    monkeypatch.setattr(pob, "MAX_XML_BYTES", 1000)
    with pytest.raises(pob.PobError, match="too large"):
        pob.decode(code("<a>" + "x" * 5000 + "</a>"))


def test_pob_api_gives_wants_and_projects_keep_the_code(gd, conn):
    c = TestClient(create_app(gd, conn))
    r = c.post("/api/pob", json={"code": code(XML)}).json()
    ring = next(e for e in r["items"] if e["id"] == "1")
    assert ring["base"] == "Test Ring" and not ring["left_out"]
    assert {w["mod_type"] for w in ring["wants"]} >= {"IncreasedLife", "FireResistance", "ColdResistance"}
    assert next(w for w in ring["wants"] if w["mod_type"] == "ColdResistance")["bench"] is True
    assert c.post("/api/pob", json={"code": "garbage"}).status_code == 422
    pid = c.post("/api/builds", json={"name": "My witch", "code": code(XML), "items": r["items"][:2]}).json()["id"]
    edited = r["items"][:1]
    assert c.post("/api/builds", json={"id": pid, "name": "My witch 2", "code": "ignored", "items": edited}).status_code == 200
    saved = c.get(f"/api/builds/{pid}").json()
    assert saved["code"] == code(XML) and saved["name"] == "My witch 2" and saved["items"] == edited
    assert c.get("/api/builds").json()[0]["items"] == 1
    assert c.post("/api/builds", json={"name": "x", "items": []}).status_code == 422  # no build code
    c.delete(f"/api/builds/{pid}")
    assert c.get(f"/api/builds/{pid}").status_code == 404


def test_notes_say_what_was_not_read_and_items_can_be_corrected(gd, conn):
    c = TestClient(create_app(gd, conn))
    xml = XML.replace("<Tree>", '<Tree><Sockets><Socket nodeId="1" itemId="3"/></Sockets>').replace("Level 90 endgame", "Set 2").replace("Leveling (acts 1-5)", "Set 1")
    r = c.post("/api/pob", json={"code": code(xml)}).json()
    assert any("No item set names a stage" in n for n in r["notes"]) and any("1 jewel" in n for n in r["notes"])
    fixed = c.post("/api/pob/item", json={"text": GAME_RING}).json()
    assert fixed["base"] == "Test Ring" and fixed["wants"][0]["mod_type"] == "FireResistance"
    assert c.post("/api/pob/item", json={"text": "hello"}).status_code == 422


def test_journal_keeps_notes_pictures_items_and_trees(gd, conn):
    c = TestClient(create_app(gd, conn))
    note = {"kind": "farming", "title": "Legion juice", "body": "8 Threads", "league": "Covens", "items": [GAME_RING],
            "pictures": ["0123456789abcdef01234567.png"], "atlas_nodes": ["123", "456"], "links": ["https://example.com/guide"]}
    nid = c.post("/api/journal", json=note).json()["id"]
    got = c.get("/api/journal").json()[0]
    assert {k: got[k] for k in note} == note
    assert c.post("/api/journal", json={**note, "id": nid, "title": "Legion 2"}).status_code == 200
    assert c.get("/api/journal").json()[0]["title"] == "Legion 2"
    assert c.post("/api/journal", json={**note, "pictures": ["../secret.png"]}).status_code == 422  # only own screenshot names
    assert c.post("/api/journal", json={**note, "links": ["javascript:alert(1)"]}).status_code == 422
    c.delete(f"/api/journal/{nid}")
    assert c.get("/api/journal").json() == []
