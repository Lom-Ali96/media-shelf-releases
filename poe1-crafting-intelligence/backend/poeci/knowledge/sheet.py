"""The "og itemcraft" spreadsheet with its pictures. It is saved as one file on this PC only (data/ is not
in the repository: the pictures belong to the author) and read without an extra spreadsheet library."""
from __future__ import annotations

import io
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from .. import config

URL = "https://docs.google.com/spreadsheets/d/12Q1N1E586NfLqoyzIHXU3Y-mCKtTISykeGBUv-HWi5w/export?format=xlsx"
FILE = config.DATA_DIR / "og-itemcraft.xlsx"
MAX_BYTES = 100_000_000
M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
D = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
COL_PX, ROW_PX, LINE = 7.92, 4 / 3, 1.35  # column width unit, points, line height
_cache: dict = {}


def save(client: httpx.Client | None = None) -> None:
    """Download the newest version. The saved one is only replaced by a file that can be read."""
    with client or httpx.Client(timeout=120, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True) as c, c.stream("GET", URL) as r:
        r.raise_for_status()
        data = bytearray()
        for chunk in r.iter_bytes():
            data += chunk
            if len(data) > MAX_BYTES:
                raise ValueError("the spreadsheet is unexpectedly large")
    if not _read(io.BytesIO(data)):
        raise ValueError("the spreadsheet has no tabs")
    tmp = FILE.with_suffix(".partial")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(data)
    tmp.replace(FILE)


def load() -> dict:
    """{"saved": time or None, "tabs": [{name, width, height, texts, images}]}"""
    if not FILE.exists():
        return {"saved": None, "tabs": []}
    stamp = FILE.stat().st_mtime
    if _cache.get("stamp") != stamp:
        _cache.update(stamp=stamp, tabs=_read(FILE))
    return {"saved": datetime.fromtimestamp(stamp, timezone.utc).isoformat(timespec="seconds"), "tabs": _cache["tabs"]}


def image(name: str) -> bytes | None:
    if not FILE.exists() or not re.fullmatch(r"image\d+\.(png|jpe?g|gif)", name):
        return None
    with zipfile.ZipFile(FILE) as z:
        return z.read(f"xl/media/{name}") if f"xl/media/{name}" in z.namelist() else None


def _read(source: Path | io.BytesIO) -> list[dict]:
    with zipfile.ZipFile(source) as z:
        names = set(z.namelist())

        def links(part: str) -> dict[str, str]:
            folder, name = posixpath.split(part)
            rels = f"{folder}/_rels/{name}.rels"
            return {r.get("Id"): r.get("Target") if r.get("TargetMode") == "External" else posixpath.normpath(posixpath.join(folder, r.get("Target")))
                    for r in ET.fromstring(z.read(rels))} if rels in names else {}

        strings = [_text(s) for s in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        styles = _styles(ET.fromstring(z.read("xl/styles.xml")))
        book = links("xl/workbook.xml")
        tabs = []
        for s in ET.fromstring(z.read("xl/workbook.xml")).find(f"{M}sheets"):
            part = book[s.get(f"{R}id")]
            rels = links(part)
            tab, x_of, y_of = _cells(ET.fromstring(z.read(part)), strings, styles, rels)
            tab["images"] = []
            for drawing in (t for t in rels.values() if t in names and "/drawings/drawing" in t):
                files = links(drawing)
                for anchor in ET.fromstring(z.read(drawing)):
                    start, size, blip = anchor.find(f"{D}from"), anchor.find(f"{D}ext"), anchor.find(f".//{A}blip")
                    if start is None or size is None or blip is None:
                        continue
                    at = {c.tag.removeprefix(D): int(c.text) for c in start}
                    tab["images"].append({"file": posixpath.basename(files[blip.get(f"{R}embed")]),
                                          "x": x_of(at["col"]) + at["colOff"] // 9525, "y": y_of(at["row"]) + at["rowOff"] // 9525,
                                          "w": int(size.get("cx")) // 9525, "h": int(size.get("cy")) // 9525})
            boxes = tab["images"] + tab["texts"]
            tabs.append({"name": s.get("name").strip(), "width": max((b["x"] + b["w"] for b in boxes), default=0),
                         "height": max((b["y"] + b["h"] for b in boxes), default=0), **tab})
    return tabs


def _text(node: ET.Element) -> str:
    return "".join(t.text or "" for t in node.iter(f"{M}t"))


def _styles(root: ET.Element) -> list[dict]:
    formats = {f.get("numFmtId"): f.get("formatCode") for f in root.iter(f"{M}numFmt")} | {"9": "0%", "10": "0%"}
    fonts = [(float(f.find(f"{M}sz").get("val")) if f.find(f"{M}sz") is not None else 10, f.find(f"{M}b") is not None) for f in root.find(f"{M}fonts")]
    out = []
    for x in root.find(f"{M}cellXfs"):
        size, bold = fonts[int(x.get("fontId") or 0)]
        align = x.find(f"{M}alignment")
        align = {} if align is None else align.attrib
        out.append({"format": formats.get(x.get("numFmtId"), ""), "size": round(size * 4 / 3), "bold": bold,
                    "wrap": align.get("wrapText") == "1", "center": align.get("horizontal") == "center"})
    return out


def _value(cell: ET.Element, strings: list[str], fmt: str) -> str:
    v = cell.findtext(f"{M}v")
    if v is None:
        return _text(cell).strip()
    if cell.get("t") == "s":
        return strings[int(v)].strip()
    if cell.get("t") in ("str", "b", "e"):
        return v.strip()
    n = float(v)
    if fmt.endswith("%"):
        return f"{n * 100:g}%"
    if fmt.startswith("m.d"):  # a patch number such as 3.29 that the spreadsheet took for a date
        d = date(1899, 12, 30) + timedelta(days=int(n))
        return f"{d.month}.{d.day}"
    return f"{n:g}"


def _ref(ref: str) -> tuple[int, int]:
    letters, row = re.fullmatch(r"([A-Z]+)(\d+)", ref).groups()
    col = 0
    for c in letters:
        col = col * 26 + ord(c) - 64
    return col - 1, int(row) - 1


def _cells(root: ET.Element, strings: list[str], styles: list[dict], rels: dict[str, str]):
    default = root.find(f"{M}sheetFormatPr")
    col_w = float(default.get("defaultColWidth") or 12.63) * COL_PX
    row_h = float(default.get("defaultRowHeight") or 15.75) * ROW_PX
    widths = {i: float(c.get("width")) * COL_PX for c in root.iter(f"{M}col") if c.get("width")
              for i in range(int(c.get("min")) - 1, min(int(c.get("max")), 200))}

    def x_of(col: int) -> int:
        return round(sum(widths.get(i, col_w) for i in range(col)))

    merged = {}
    for m in root.iter(f"{M}mergeCell"):
        first, last = m.get("ref").split(":")
        merged[_ref(first)] = _ref(last)
    urls = {h.get("ref"): rels.get(h.get(f"{R}id")) or "#" + (h.get("location") or "") for h in root.iter(f"{M}hyperlink")}
    heights, found = {}, []
    for row in root.iter(f"{M}row"):
        r = int(row.get("r")) - 1
        need = row_h
        for cell in row:
            style = styles[int(cell.get("s") or 0)]
            text = _value(cell, strings, style["format"])
            if not text:
                continue
            c, _ = _ref(cell.get("r"))
            end = merged.get((c, r))
            width = x_of((end or (c, r))[0] + 1) - x_of(c)
            if not end and (style["wrap"] or "\n" in text):
                chars = max(width / (style["size"] * .5), 1) if style["wrap"] else 10_000
                need = max(need, sum(int(len(line) / chars) + 1 for line in text.split("\n")) * style["size"] * LINE)
            found.append((c, r, end, width, text, style, urls.get(cell.get("r"))))
        heights[r] = float(row.get("ht")) * ROW_PX if row.get("ht") else need

    def y_of(row: int) -> int:
        return round(sum(heights.get(i, row_h) for i in range(row)))

    texts = [{"x": x_of(c), "y": y_of(r), "w": width, "h": y_of((end or (c, r))[1] + 1) - y_of(r), "text": text, "url": url,
              "size": style["size"], "bold": style["bold"], "wrap": style["wrap"] or bool(end), "center": style["center"]}
             for c, r, end, width, text, style, url in found]
    return {"texts": texts}, x_of, y_of
