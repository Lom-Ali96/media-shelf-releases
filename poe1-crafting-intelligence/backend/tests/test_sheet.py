"""The saved spreadsheet: a tiny made-up workbook is downloaded, read and served."""
import io
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from poeci.api.app import create_app
from poeci.knowledge import sheet

S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
RELS = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{}</Relationships>'
PARTS = {
    "xl/workbook.xml": f'<workbook {S}><sheets><sheet name="Gloves " r:id="r1"/></sheets></workbook>',
    "xl/_rels/workbook.xml.rels": RELS.format('<Relationship Id="r1" Target="worksheets/sheet1.xml"/>'),
    "xl/sharedStrings.xml": f"<sst {S}><si><t>Buy base</t></si></sst>",
    "xl/styles.xml": f'<styleSheet {S}><numFmts><numFmt numFmtId="164" formatCode="m.d"/></numFmts><fonts><font><sz val="12"/><b/></font></fonts>'
                     '<cellXfs><xf fontId="0" numFmtId="0"/><xf fontId="0" numFmtId="164"/></cellXfs></styleSheet>',
    "xl/worksheets/sheet1.xml": f'<worksheet {S}><sheetFormatPr defaultColWidth="10" defaultRowHeight="15"/><sheetData><row r="2">'
                                '<c r="B2" t="s"><v>0</v></c><c r="C2" s="1"><v>46110</v></c></row></sheetData>'
                                '<mergeCells><mergeCell ref="B2:C3"/></mergeCells><hyperlinks><hyperlink ref="B2" r:id="h"/></hyperlinks></worksheet>',
    "xl/worksheets/_rels/sheet1.xml.rels": RELS.format('<Relationship Id="h" Target="https://example.com/" TargetMode="External"/>'
                                                       '<Relationship Id="d" Target="../drawings/drawing1.xml"/>'),
    "xl/drawings/drawing1.xml": '<x:wsDr xmlns:x="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><x:oneCellAnchor><x:from><x:col>1</x:col><x:colOff>9525</x:colOff><x:row>2</x:row>'
                                '<x:rowOff>0</x:rowOff></x:from><x:ext cx="95250" cy="190500"/><x:pic><a:blip r:embed="p"/></x:pic></x:oneCellAnchor></x:wsDr>',
    "xl/drawings/_rels/drawing1.xml.rels": RELS.format('<Relationship Id="p" Target="../media/image1.png"/>'),
    "xl/media/image1.png": "picture",
}


def workbook() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in PARTS.items():
            z.writestr(name, text)
    return out.getvalue()


def client(body: bytes) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=body)))


def test_spreadsheet_is_saved_read_and_served(gd, conn, tmp_path, monkeypatch):
    monkeypatch.setattr(sheet, "FILE", tmp_path / "s.xlsx")
    c = TestClient(create_app(gd, conn))
    assert c.get("/api/sheet").json() == {"saved": None, "tabs": []}
    assert c.get("/api/sheet/image/image1.png").status_code == 404
    sheet.save(client(workbook()))
    with pytest.raises(zipfile.BadZipFile):
        sheet.save(client(b"<html>sign in</html>"))  # the saved version must survive a bad download
    tab, = c.get("/api/sheet").json()["tabs"]
    text, patch = tab["texts"]
    assert tab["name"] == "Gloves" and (text["text"], text["url"], text["bold"], text["x"], text["y"], text["h"]) == ("Buy base", "https://example.com/", True, 79, 20, 40)
    assert patch["text"] == "3.29"  # stored by the spreadsheet as the date 29 March
    assert tab["images"] == [{"file": "image1.png", "x": 80, "y": 40, "w": 10, "h": 20}]
    picture = c.get("/api/sheet/image/image1.png")
    assert picture.content == b"picture" and picture.headers["content-type"] == "image/png"
    assert c.get("/api/sheet/image/styles.xml").status_code == 404


def test_app_symbol_is_served(gd, conn):
    r = TestClient(create_app(gd, conn)).get("/icon.svg")
    assert r.headers["content-type"] == "image/svg+xml" and r.text.startswith("<svg")


def test_settings_are_remembered_and_german_texts_load(gd, conn):
    c = TestClient(create_app(gd, conn))
    assert c.get("/api/ui").json() == {}
    c.post("/api/ui", json={"page": "recipes", "theme": "light"})
    c.post("/api/ui", json={"language": "de", "window": {"x": -8, "y": 0, "width": 1200, "height": 800, "maximized": True}})
    assert c.get("/api/ui").json() == {"page": "recipes", "theme": "light", "language": "de",
                                       "window": {"x": -8, "y": 0, "width": 1200, "height": 800, "maximized": True}}
    for bad in ({"theme": "pink"}, {"language": "fr"}, {"page": "<script>"}, {"window": {"x": 0, "y": 0, "width": 10, "height": 800}}):
        assert c.post("/api/ui", json=bad).status_code == 422
    de = c.get("/api/i18n/de").json()
    assert de["texts"]["Settings"] == "Einstellungen" and all(len(p) == 2 for p in de["patterns"])


def test_bases_carry_the_game_picture(gd, conn):
    bases = TestClient(create_app(gd, conn)).get("/api/bases").json()
    assert {b["name"]: b["icon"] for b in bases} == {"Test Ring": "https://web.poecdn.com/image/Art/2DItems/Rings/Ring1.png"}


def test_craft_guide_keeps_ticks_and_sources(gd, conn):
    c = TestClient(create_app(gd, conn))
    body = {"name": "Ring", "base": "Test Ring", "wants": [{"mod_type": "Life", "max_tier": 1}],
            "steps": [{"action": "transmutation"}, {"action": "augmentation"}],
            "notes": "my note", "sources": [{"kind": "link", "ref": "https://example.org/post"}]}
    rid = c.post("/api/recipes", json=body).json()["id"]
    c.put(f"/api/recipes/{rid}/progress", json={"done": [2, 1, 99]})
    saved = c.get("/api/recipes").json()[0]
    assert (saved["progress"], saved["notes"], saved["sources"][0]["ref"]) == ([1, 2], "my note", "https://example.org/post")
    c.post("/api/recipes", json={**body, "id": rid, "steps": body["steps"][:1]})  # changing the plan keeps it, drops ticks of removed steps
    saved = c.get("/api/recipes").json()
    assert len(saved) == 1 and saved[0]["progress"] == [1]
    assert c.put("/api/recipes/999/progress", json={"done": []}).status_code == 404


def test_screen_lines_become_mods(gd):
    from poeci.parsing import screen
    r = screen.read_mods(gd, ["Test Ring", "Item Level:", "86", "Evasion Rating: 268", "+1OO to maximum Life", "+99 to maxlmum Lfe", "nonsense words"])
    assert (r["base"], r["item_level"]) == ("Test Ring", 86)
    assert [(m["line"], m["sure"]) for m in r["mods"]] == [("+1OO to maximum Life", True), ("+99 to maxlmum Lfe", False)]


def test_screenshots_are_kept_and_checked(gd, conn, tmp_path, monkeypatch):
    from poeci import config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    c = TestClient(create_app(gd, conn))
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
    ref = c.post("/api/recipes/pictures", content=png).json()["ref"]
    assert c.get(f"/api/recipes/pictures/{ref}").content == png
    assert c.post("/api/recipes/pictures", content=b"<html>").status_code == 422
    assert c.get("/api/recipes/pictures/..%2Fpoeci.sqlite3").status_code == 404


def test_simulator_says_how_sure_it_is_and_for_which_patch(gd, conn):
    r = TestClient(create_app(gd, conn)).post("/api/simulate", json={
        "base": "Test Ring", "item_level": 84, "rarity": "rare", "action": "exalted", "target": [{"mod_type": "IncreasedLife", "max_tier": 3}],
        "runs": 50, "max_attempts": 20}).json()
    assert r["exact"] is True and r["game_data"] == gd.version and r["rules_patch"] and r["action_status"]
