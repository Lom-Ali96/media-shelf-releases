"""Import items from a Path of Building code (also what poe.ninja character pages export).

A PoB code is url-safe base64 of zlib-compressed XML. Each <Item> holds PoB's
item text, which is converted here into the game's basic Ctrl+C format so the
normal clipboard parser identifies the mods (basic format: no tiers in the
text, so mods are matched by value and ambiguity is reported, never guessed).
Format checked against a PoB Community build saved on 2026-11-26.
"""
from __future__ import annotations

import base64
import re
import zlib
import xml.etree.ElementTree as ET

from .clipboard import INFLUENCE_LINES, SEP

MAX_XML_BYTES = 20_000_000  # a real build is well under 1 MB
ASSUMED_ITEM_LEVEL = 86  # shown as an assumption: PoB-made items carry no item level
_TAG = re.compile(r"\{(\w+)(?::([^}]*))?\}")
_RANGE = re.compile(r"\((-?[\d.]+)-(-?[\d.]+)\)")


class PobError(Exception):
    pass


NINJA_HELP = ('On the poe.ninja character page, copy the long code in the box "Import code for Path of Building" '
              "(the Copy button next to it) and paste that here.")


def decode(code: str) -> str:
    code = "".join(code.split())
    if code.startswith("http"):
        if "poe.ninja" in code:  # its character data comes from an internal, protected endpoint: not fetched
            raise PobError("The app cannot open poe.ninja links. " + NINJA_HELP)
        raise PobError("That is a link, and the app does not open links. Open it in your browser and copy the "
                       "Path of Building code shown there, or save the build in Path of Building and choose the file here.")
    if re.fullmatch(r"[^#\s]{2,}#\d{3,5}", code):
        raise PobError("That is an account name, not a build. " + NINJA_HELP)
    try:
        raw = base64.urlsafe_b64decode(code.replace("+", "-").replace("/", "_") + "=" * (-len(code) % 4))
        d = zlib.decompressobj()
        xml = d.decompress(raw, MAX_XML_BYTES)
        if d.unconsumed_tail:
            raise PobError("build is too large")
    except PobError:
        raise
    except Exception as e:  # noqa: BLE001 - any decoding failure means "not a PoB code"
        raise PobError("This is not a Path of Building code. Paste the whole code (it usually starts with \"eN\"), "
                       "a saved Path of Building file, or item texts copied from the game or poe.ninja.") from e
    return xml.decode("utf-8", "replace")


def _resolve_line(line: str) -> tuple[str, set[str]]:
    """Strip PoB {tags}; turn '(a-b)' ranges into the rolled value via {range:x}."""
    tags, r = set(), None
    while (m := _TAG.match(line)):
        tags.add(m.group(1))
        if m.group(1) == "range":
            r = float(m.group(2))
        line = line[m.end():]
    if r is not None:
        def roll(m):
            lo, hi = float(m.group(1)), float(m.group(2))
            v = lo + (hi - lo) * r
            return f"{v:g}" if "." in m.group(0) else str(int(round(v)))
        line = _RANGE.sub(roll, line)
    return line, tags


def to_clipboard(pob_text: str) -> str:
    """PoB item text -> game Ctrl+C (basic) text."""
    lines = [ln.strip() for ln in pob_text.strip().splitlines() if ln.strip()]
    if not lines or not lines[0].startswith("Rarity:"):
        raise PobError("item text has no Rarity line")
    rarity = lines[0].split(":", 1)[1].strip().title()
    names, i = [], 1
    while i < len(lines) and len(names) < (1 if rarity in ("Normal", "Magic") else 2) and ":" not in lines[i]:
        names.append(lines[i])
        i += 1
    ilvl, influences, implicits, mods = None, [], [], []
    n_implicit = None
    for ln in lines[i:]:
        if n_implicit is None:
            if ln.startswith("Item Level:"):
                ilvl = ln.split(":", 1)[1].strip()
            elif ln in INFLUENCE_LINES:
                influences.append(ln)
            elif ln.startswith("Implicits:"):
                n_implicit = int(ln.split(":", 1)[1])
            continue  # other PoB header lines (Unique ID, Sockets, Prefix: ..., Variant ...)
        text, tags = _resolve_line(ln)
        if "variant" in tags:
            continue  # variant lines need PoB's variant selection; not modelled
        suffix = " (crafted)" if "crafted" in tags else " (fractured)" if "fractured" in tags else ""
        if len(implicits) < n_implicit:
            implicits.append(text + " (implicit)")
        else:
            mods.append(text + suffix)
    sections = [[f"Rarity: {rarity}", *names]]
    # Items made inside PoB have no item level; the parser needs one to read mods.
    sections.append([f"Item Level: {ilvl or ASSUMED_ITEM_LEVEL}"])
    for block in (implicits, mods, influences):
        if block:
            sections.append(block)
    return f"\n{SEP}\n".join("\n".join(s) for s in sections) + "\n"


STAGES = ("Leveling", "Early maps", "Endgame")
# Only clear words in an item set's title set a stage; anything else is left for the user to assign.
_STAGE_WORDS = [
    ("Leveling", re.compile(r"\blevel+ing\b|\bcampaign\b|\bacts?\s*\d", re.I)),
    ("Early maps", re.compile(r"\bearly\b|\bstarter\b|\bleague ?start|\bbudget\b", re.I)),
    ("Endgame", re.compile(r"\bend ?game\b|\blate\b|\bbis\b|\bbest in slot\b|\bfinal\b|\bmirror", re.I)),
]
_LEVEL = re.compile(r"\b(?:level|lvl|lv)\.?\s*(\d{1,3})", re.I)


def stage_of(title: str) -> tuple[str | None, int | None]:
    """(stage, character level) named in an item set or tree title; None where the title does not say."""
    hits = [name for name, rx in _STAGE_WORDS if rx.search(title)]
    m = _LEVEL.search(title)
    return (hits[0] if len(hits) == 1 else None), (int(m.group(1)) if m and 1 <= int(m.group(1)) <= 100 else None)


_ITEM_START = re.compile(r"\s*(Item Class|Rarity):")


def read(source: str) -> dict:
    """Whatever was pasted or chosen as a file: a Path of Building code, a saved PoB build file (XML),
    or one or more item texts (game Ctrl+C, or poe.ninja's "Copy Path of Building item code")."""
    text = source.strip()
    if not text:
        raise PobError("Nothing pasted yet.")
    if text.startswith("<"):
        if len(text) > MAX_XML_BYTES:
            raise PobError("build is too large")
        return build_xml(text)
    if _ITEM_START.match(text.splitlines()[0]):
        return pasted_items(text)
    return build_xml(decode(text))


def pasted_items(text: str) -> dict:
    """Item texts without a build around them: no character, no item sets, no stages."""
    blocks, cur = [], []
    for ln in text.splitlines():
        follows_class = ln.lstrip().startswith("Rarity:") and cur and cur[-1].lstrip().startswith("Item Class:")
        if _ITEM_START.match(ln) and not follows_class and any(x.strip() for x in cur):
            blocks.append(cur)
            cur = []
        cur.append(ln)
    blocks.append(cur)
    items = []
    for n, block in enumerate(blocks[:300], 1):
        raw = "\n".join(block).strip()
        e = {"id": str(n), "slot": f"Item {n}", "sets": ["pasted"], "pob_text": raw, "stage": None,
             "item_level_assumed": "Item Level:" not in raw}
        try:  # game text has "--------" separators; Path of Building's own item text does not
            e["text"] = raw + "\n" if SEP in raw else to_clipboard(raw)
        except PobError as err:
            e["error"] = str(err)
        items.append(e)
    return {"character": {"class": None, "level": None, "tree_specs": [], "skill_sets": []},
            "sets": [{"id": "pasted", "title": "Pasted items", "stage": None, "level": None, "active": True, "items": len(items)}],
            "items": items, "stages": list(STAGES),
            "notes": ["Only item texts were pasted, so there is no character, item set or stage information. "
                      "For a whole build use its Path of Building code. " + NINJA_HELP]}


def build(code: str) -> dict:
    return build_xml(decode(code))


def build_xml(xml: str) -> dict:
    """Everything a craft plan needs from a build: character, all item sets with their stage, and each
    equipped item once, listing the sets it is used in. An item's stage is only filled in when all its
    sets name the same stage."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise PobError("The build data is broken (the code or file is cut off or changed). Copy it again in full.") from e
    if root.tag != "PathOfBuilding":
        raise PobError("This file is not a Path of Building build.")
    node = root.find("Items")
    if node is None:
        raise PobError("This build has no items.")
    b = root.find("Build")
    names = [b.get(k) for k in ("ascendClassName", "className")] if b is not None else []
    char = {"class": next((x for x in names if x and x != "None"), None),
            "level": int(b.get("level")) if b is not None and (b.get("level") or "").isdigit() else None,
            "tree_specs": [t for s in root.iter("Spec") if (t := (s.get("title") or "").strip())],
            "skill_sets": [t for s in root.iter("SkillSet") if (t := (s.get("title") or "").strip())]}
    by_id = {it.get("id"): (it.text or "") for it in node.findall("Item")}
    sets, items = [], {}
    for n, st in enumerate(node.findall("ItemSet"), 1):
        title = (st.get("title") or "").strip()
        stage, level = stage_of(title)
        used = []
        for slot in st.findall("Slot"):
            iid = slot.get("itemId")
            if iid in (None, "0") or iid not in by_id:
                continue
            used.append(iid)
            e = items.get(iid)
            if e is None:
                text = by_id[iid]
                e = items[iid] = {"id": iid, "slot": slot.get("name"), "sets": [], "pob_text": text.strip(),
                                  "item_level_assumed": "Item Level:" not in text}
                try:
                    e["text"] = to_clipboard(text)
                except PobError as err:
                    e["error"] = str(err)
            if st.get("id") not in e["sets"]:
                e["sets"].append(st.get("id"))
        if used:
            sets.append({"id": st.get("id"), "title": title or f"Item set {n}", "stage": stage, "level": level,
                         "active": st.get("id") == node.get("activeItemSet"), "items": len(set(used))})
    if not items:
        raise PobError("This build has no equipped items.")
    stage_by_set = {s["id"]: s["stage"] for s in sets}
    for e in items.values():
        found = {stage_by_set[i] for i in e["sets"]}
        e["stage"] = found.pop() if len(found) == 1 and None not in found else None
    notes = []
    if not any(s["stage"] for s in sets):
        notes.append("No item set names a stage (like Leveling or Endgame): choose the stage for each item or item set.")
    jewels = sum(1 for sk in root.iter("Socket") if sk.get("itemId") not in (None, "0"))
    if jewels:
        notes.append(f"{jewels} jewel(s) socketed in the passive tree are not imported.")
    if bad := sum("error" in e for e in items.values()):
        notes.append(f"{bad} item(s) could not be read; they are marked below.")
    return {"character": char, "sets": sets, "items": list(items.values()), "stages": list(STAGES), "notes": notes}
